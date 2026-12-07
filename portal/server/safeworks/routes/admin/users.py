"""Admin: users (roles, passwords, enrolment codes, locks, MFA, devices, import), people and contractors."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ... import db, mfa
from ...audit import audit
from ...auth import forget_user_in_cache, revoke_user_sessions
from ...crypto import encrypt
from ...errors import HttpError, bad_request, forbidden, not_found
from ...http import JSON, json_body, page_params, sort_sql, uuid_param
from ...notify import notify
from ...rbac import ALL_SITES_ROLES, ROLES, SITE_ADMIN_GRANTS, STAFF_ROLES, AuthUser
from ...schemas import PHONE_RE, ContractorIn, DepartmentIn, MemberIn, PersonIn, RoleGrant, RolesBody, StatusBody, UserCreate, UserUpdate, parse
from ...security import hash_password, random_code, sha256, temp_password
from ...views import contractor as contractor_view, department as department_view, paged, person as person_view, user_admin
from ._common import console_user, need_admin, need_any_admin, need_people_admin, need_write, read_csv

router = APIRouter(prefix="/api/v1/admin")


async def _check_department(conn, org_id: str, department_id: str | None) -> None:
    if department_id and not await db.one("select 1 from departments where id = $1 and org_id = $2 and deleted_at is null", [department_id, org_id], conn):
        raise bad_request("departmentId: unknown department", key="err.unknown_department")

USER_SELECT = """select u.*, coalesce(nullif(p.full_name, ''), nullif(u.employee_code, ''), u.email) as name, p.employer_id, k.name as employer_name,
                          p.department_id, d.name_i18n->>'en' as department_name
                   from users u left join people p on p.id = u.person_id left join contractors k on k.id = p.employer_id left join departments d on d.id = p.department_id"""


async def _roles(conn, user_id: str, sites: list[str] | None = None) -> list[dict]:
    """The person's roles; with `sites`, only the roles held at those sites (what a site's own staff may see)."""
    rows = await db.q("select site_id, role::text as role, medical_data, expires_at from user_site_roles where user_id = $1 and ($2::uuid[] is null or site_id = any($2::uuid[])) order by granted_at",
                      [user_id, sites], conn)
    return [{"siteId": r["site_id"], "role": r["role"], "medicalData": r["medical_data"], "expiresAt": r["expires_at"]} for r in rows]


async def _manageable(conn, actor: AuthUser, user_id: str) -> bool:
    """May the actor change this account itself (name, password, lock, second factor, status)?
    The main administrator: always. A site administrator: only when every role of the person is at a site they
    administer. An account that also opens another site, or the whole company, is not theirs to reset."""
    if actor.is_admin:
        return True
    sites = actor.admin_sites()
    if not sites:
        return False
    row = await db.one("select count(*)::int as n, count(*) filter (where site_id is null or not (site_id = any($2::uuid[])))::int as outside from user_site_roles where user_id = $1",
                       [user_id, sites], conn)
    return row["n"] > 0 and row["outside"] == 0


OTHER_SITES = "This person also works at another site or holds a company-wide role. Only the main administrator can change their account."


async def _need_manage(conn, actor: AuthUser, user_id: str) -> None:
    need_any_admin(actor)
    if not await _manageable(conn, actor, user_id):
        raise forbidden(OTHER_SITES, key="err.person_other_sites")


async def _view(conn, row: dict, actor: AuthUser) -> dict:
    """What the actor sees of an account. Staff of one site see the roles held at their own sites and are told only
    that the person works elsewhere too, never where."""
    visible = None if actor.is_all_sites_role else actor.sites_in_scope()
    out = user_admin(row, await _roles(conn, row["id"], visible), await _devices(conn, row["id"]))
    out["manageable"] = await _manageable(conn, actor, row["id"])
    out["worksElsewhere"] = False
    if visible is not None:
        out["worksElsewhere"] = bool(await db.one("select 1 from user_site_roles where user_id = $1 and (site_id is null or not (site_id = any($2::uuid[]))) limit 1", [row["id"], visible], conn))
    return out


async def _devices(conn, user_id: str) -> list[dict]:
    return await db.q("select * from devices where user_id = $1 order by last_seen_at desc", [user_id], conn)


async def _user_out(conn, user_id: str, actor: AuthUser) -> dict:
    row = await db.one(USER_SELECT + " where u.id = $1", [user_id], conn)
    if not row:
        raise not_found()
    return await _view(conn, row, actor)


async def _load(user_id: str, actor: AuthUser) -> dict:
    row = await db.one(USER_SELECT + " where u.id = $1 and u.org_id = $2", [user_id, actor.org_id])
    if not row:
        raise not_found()
    if not actor.is_all_sites_role:
        # officers see users who hold a role at one of their sites
        ok = await db.one("select 1 from user_site_roles where user_id = $1 and site_id = any($2::uuid[]) limit 1", [user_id, actor.sites_in_scope()])
        if not ok:
            raise not_found()
    return row


def _validate_roles(roles: list[RoleGrant]) -> None:
    for r in roles:
        if r.role not in ROLES:
            raise bad_request(f"Unknown role {r.role}")
        if r.site_id is None and r.role not in ALL_SITES_ROLES:
            raise bad_request(f"Role {r.role} cannot be granted for all sites.", key="err.invalid_role_scope", role=r.role)


NOT_GRANTABLE = "A site administrator gives the roles of their own site only."
OWN_ROLES = "You cannot change your own roles."


def _check_site_grants(actor: AuthUser, roles: list[RoleGrant]) -> None:
    """A site administrator gives site roles at their own sites: not another site, not a company-wide role, and not
    the site administrator role itself (the main administrator names the site administrators)."""
    if actor.is_admin:
        return
    sites = actor.admin_sites()
    for r in roles:
        if r.site_id is None or r.site_id not in sites or r.role not in SITE_ADMIN_GRANTS:
            raise forbidden(NOT_GRANTABLE, key="err.role_not_grantable")


AUDITOR_NO_EXPIRY = "An auditor account needs an expiry date."


async def _set_roles(conn, actor: AuthUser, user_id: str, roles: list[RoleGrant]) -> None:
    _validate_roles(roles)
    if any(r.role == "auditor" for r in roles) and not await conn.fetchval("select expires_at from users where id = $1", user_id):
        raise bad_request(AUDITOR_NO_EXPIRY, key="err.auditor_expiry_required")  # external access must end on its own
    for r in roles:
        if r.site_id and not await db.one("select 1 from sites where id = $1 and org_id = $2", [r.site_id, actor.org_id], conn):
            raise not_found()
    before = await _roles(conn, user_id)
    await conn.execute("delete from user_site_roles where user_id = $1", user_id)
    for r in roles:
        await conn.execute(
            "insert into user_site_roles (user_id, site_id, role, medical_data, granted_by, expires_at) values ($1, $2, $3::role_t, $4, $5, $6) on conflict do nothing",
            user_id, r.site_id, r.role, r.medical_data, actor.id, r.expires_at,
        )
    await audit(conn, org_id=actor.org_id, actor=actor, action="permission_change", record_type="user", record_id=user_id,
                changes={"roles": [before, [x.model_dump(by_alias=True) for x in roles]]})
    forget_user_in_cache(user_id)


async def _set_site_roles(conn, actor: AuthUser, user_id: str, roles: list[RoleGrant]) -> None:
    """A site administrator's change: only the rows of their own sites are replaced. What the person holds at any
    other site, company-wide, or as site administrator stays exactly as it was."""
    _validate_roles(roles)
    _check_site_grants(actor, roles)
    if user_id == actor.id:
        raise forbidden(OWN_ROLES, key="err.own_roles")
    sites = actor.admin_sites()
    before = await _roles(conn, user_id, sites)
    await conn.execute("delete from user_site_roles where user_id = $1 and site_id = any($2::uuid[]) and role::text <> 'site_admin'", user_id, sites)
    for r in roles:
        await conn.execute(
            "insert into user_site_roles (user_id, site_id, role, medical_data, granted_by, expires_at) values ($1, $2, $3::role_t, $4, $5, $6) on conflict do nothing",
            user_id, r.site_id, r.role, r.medical_data, actor.id, r.expires_at,
        )
    for site_id in sites:
        await audit(conn, org_id=actor.org_id, actor=actor, action="permission_change", record_type="user", record_id=user_id, site_id=site_id,
                    changes={"roles": [[x for x in before if x["siteId"] == site_id], [x.model_dump(by_alias=True) for x in roles if x.site_id == site_id]]})
    forget_user_in_cache(user_id)


# ---------- users ----------

@router.get("/users")
async def list_users(request: Request, user: AuthUser = Depends(console_user)):
    q = request.query_params
    page, size = page_params(request, 50, 500)
    params: list = [user.org_id]
    where = ["u.org_id = $1"]
    own = ""
    if not user.is_all_sites_role:
        params.append(user.sites_in_scope())
        where.append(f"u.id in (select user_id from user_site_roles where site_id = any(${len(params)}::uuid[]))")
        own = f" and site_id = any(${len(params)}::uuid[])"  # a filter never tells what a person holds at another site
    if q.get("siteId"):
        params.append(uuid_param(q["siteId"]))
        where.append(f"u.id in (select user_id from user_site_roles where site_id = ${len(params)} or site_id is null)")
    if q.get("role"):
        params.append(q["role"])
        where.append(f"u.id in (select user_id from user_site_roles where role::text = ${len(params)}{own})")
    if q.get("status"):
        params.append(q["status"])
        where.append(f"u.status = ${len(params)}")
    if q.get("q"):
        params.append(f"%{q['q'].strip()}%")
        where.append(f"(u.employee_code ilike ${len(params)} or u.email ilike ${len(params)} or p.full_name ilike ${len(params)})")
    total = await db.one(f"select count(*)::int as n from users u left join people p on p.id = u.person_id where {' and '.join(where)}", params)
    rows = await db.q(USER_SELECT + f" where {' and '.join(where)} order by {sort_sql(request, {"lastLoginAt": "u.last_login_at", "name": "coalesce(nullif(p.full_name, ''), u.employee_code)", "status": "u.status"}, "u.employee_code, u.email")} limit {size} offset {(page - 1) * size}", params)
    items = []
    for r in rows:
        items.append(await _view(None, r, user))
    return JSON(paged(items, total["n"], page, size))


ADD_EXISTING = "This person already has an account. Add them to your site with their employee code or email instead."


@router.post("/users")
async def create_user(request: Request, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    inp = parse(UserCreate, await json_body(request))
    _check_site_grants(user, inp.roles)
    if not user.is_admin and not inp.roles:
        raise bad_request("roles: give at least one role at your site")
    taken = HttpError(409, "This code is already in use.", "conflict", key="err.duplicate_code") if user.is_admin else HttpError(409, ADD_EXISTING, "conflict", key="err.add_existing")
    if inp.login_type == "email" and not inp.email:
        raise bad_request("email: required for email login")
    if inp.login_type == "employee_code" and not inp.employee_code:
        raise bad_request("employeeCode: required")
    if inp.employee_code and await db.one("select 1 from users where org_id = $1 and lower(employee_code) = lower($2)", [user.org_id, inp.employee_code]):
        raise taken
    if inp.email and await db.one("select 1 from users where lower(email) = lower($1)", [inp.email]):
        raise taken if not user.is_admin else HttpError(409, "This email is already in use.", "conflict", key="err.duplicate_code")
    _validate_roles(inp.roles)
    if any(r.role == "auditor" for r in inp.roles) and not inp.expires_at:
        raise bad_request(AUDITOR_NO_EXPIRY, key="err.auditor_expiry_required")
    await _check_department(None, user.org_id, inp.department_id)
    temp = temp_password()
    pw_hash = await hash_password(temp)
    async with db.tx() as c:
        person = await db.one(
            "insert into people (org_id, full_name, employer_id, phone_enc, phone_last4, preferred_language, trade, worker_type, department_id) values ($1,$2,$3,$4,$5,$6,$7,'employee',$8) returning id",
            [user.org_id, inp.name, inp.employer_id, encrypt(inp.phone) if inp.phone else "", inp.phone[-4:] if inp.phone else "", inp.language, inp.trade, inp.department_id], c,
        )
        row = await db.one(
            """insert into users (org_id, person_id, login_type, employee_code, email, password_hash, must_change_password, language, expires_at, created_by)
               values ($1,$2,$3,$4,$5,$6,true,$7,$8,$9) returning id""",
            [user.org_id, person["id"], inp.login_type, inp.employee_code or "", inp.email or "", pw_hash, inp.language, inp.expires_at, user.id], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="user", record_id=row["id"],
                    changes={"name": inp.name, "employeeCode": inp.employee_code, "email": inp.email, "loginType": inp.login_type, "phone": inp.phone,
                             "departmentId": inp.department_id})
        await _set_roles(c, user, row["id"], inp.roles)
        enrol_code, enrol_exp = None, None
        if inp.login_type == "enrolment_code":
            # workers without a password: the first one-time code is issued with the account (24 h, shown once)
            raw = random_code(8)
            enrol_exp = await c.fetchval("insert into enrolment_codes (org_id, user_id, code_hash, issued_by, expires_at) values ($1, $2, $3, $4, now() + interval '24 hours') returning expires_at",
                                         user.org_id, row["id"], sha256(raw), user.id)
            enrol_code = f"{raw[:4]}-{raw[4:]}"
            await audit(c, org_id=user.org_id, actor=user, action="password_reset", record_type="user", record_id=row["id"], changes={"via": "enrolment_code", "expiresAt": enrol_exp})
        out = await _user_out(c, row["id"], user)
    # one-time secrets (shown once in the console): a temporary password, or an enrolment code for enrolment_code logins
    out["tempPassword"] = temp if inp.login_type != "enrolment_code" else None
    out["enrolmentCode"] = enrol_code
    out["enrolmentExpiresAt"] = enrol_exp
    return JSON(out, status_code=201)


@router.get("/users/{user_id}")
async def get_user(user_id: str, user: AuthUser = Depends(console_user)):
    row = await _load(uuid_param(user_id), user)
    return JSON(await _view(None, row, user))


@router.put("/users/{user_id}")
async def update_user(user_id: str, request: Request, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    inp = parse(UserUpdate, await json_body(request))
    set_department = "department_id" in inp.model_fields_set
    if set_department:
        await _check_department(None, user.org_id, inp.department_id)
    async with db.tx() as c:
        if row["person_id"] and set_department:
            await c.execute("update people set department_id = $2, updated_at = now() where id = $1", row["person_id"], inp.department_id)
        if row["person_id"]:
            await c.execute(
                """update people set full_name = coalesce($2, full_name), employer_id = coalesce($3, employer_id), trade = coalesce($4, trade),
                                     phone_enc = coalesce($5, phone_enc), phone_last4 = coalesce($6, phone_last4), preferred_language = coalesce($7, preferred_language),
                                     version = version + 1, updated_at = now() where id = $1""",
                row["person_id"], inp.name, inp.employer_id, inp.trade, encrypt(inp.phone) if inp.phone else ("" if inp.phone == "" else None),
                (inp.phone[-4:] if inp.phone else ("" if inp.phone == "" else None)), inp.language,
            )
        await c.execute(
            """update users set email = coalesce($2, email), employee_code = coalesce($3, employee_code), language = coalesce($4, language), expires_at = coalesce($5, expires_at),
                                login_type = coalesce($6, login_type), updated_at = now() where id = $1""",
            row["id"], inp.email.lower() if inp.email else None, inp.employee_code, inp.language, inp.expires_at, inp.login_type,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="user", record_id=row["id"], changes={k: v for k, v in inp.model_dump(by_alias=True).items() if v is not None or k == "departmentId" and set_department})
        out = await _user_out(c, row["id"], user)
    forget_user_in_cache(row["id"])
    return JSON(out)


@router.post("/users/{user_id}/roles")
async def set_roles(user_id: str, request: Request, user: AuthUser = Depends(console_user)):
    """The main administrator replaces all of a person's roles. A site administrator replaces the roles held at
    their own site and touches nothing else (an empty list takes the person off the site)."""
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    inp = parse(RolesBody, await json_body(request))
    async with db.tx() as c:
        if user.is_admin:
            await _set_roles(c, user, row["id"], inp.roles)
        else:
            await _set_site_roles(c, user, row["id"], inp.roles)
        out = await _user_out(c, row["id"], user)
    return JSON(out)


MEMBER_NOT_FOUND = "No account has this employee code or email."


@router.post("/sites/{site_id}/members")
async def add_member(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    """Add a person who already has an account to this site, by their exact employee code or email. This is how a
    manager who works at three sites is added at each one by that site's administrator: the administrator needs to
    know the code, and is shown nothing of what the person holds elsewhere. The main administrator uses it to name
    a site administrator."""
    sid = uuid_param(site_id)
    need_people_admin(user, sid)
    inp = parse(MemberIn, await json_body(request))
    if inp.role not in SITE_ADMIN_GRANTS and not (user.is_admin and inp.role == "site_admin"):
        raise forbidden(NOT_GRANTABLE, key="err.role_not_grantable")
    target = await db.one("select id from users where org_id = $1 and status <> 'deactivated' and (lower(employee_code) = lower($2) or lower(email) = lower($2)) and $2 <> ''",
                          [user.org_id, inp.login.strip()])
    if not target:
        raise HttpError(404, MEMBER_NOT_FOUND, "not_found", key="err.member_not_found")
    if target["id"] == user.id and not user.is_admin:
        raise forbidden(OWN_ROLES, key="err.own_roles")
    async with db.tx() as c:
        await c.execute("insert into user_site_roles (user_id, site_id, role, medical_data, granted_by) values ($1, $2, $3::role_t, $4, $5) on conflict do nothing",
                        target["id"], sid, inp.role, inp.medical_data, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="permission_change", record_type="user", record_id=target["id"], site_id=sid,
                    changes={"added": {"siteId": sid, "role": inp.role}})
        forget_user_in_cache(target["id"])
        out = await _user_out(c, target["id"], user)
    return JSON(out, status_code=201)


@router.delete("/sites/{site_id}/members/{user_id}")
async def remove_member(site_id: str, user_id: str, request: Request, user: AuthUser = Depends(console_user)):
    """Take one role at this site away from a person (`?role=`). Nothing they hold at another site is touched.
    Only the main administrator takes the site administrator role away."""
    sid, uid = uuid_param(site_id), uuid_param(user_id)
    need_people_admin(user, sid)
    role = request.query_params.get("role", "")
    if role not in SITE_ADMIN_GRANTS and not (user.is_admin and role == "site_admin"):
        raise forbidden(NOT_GRANTABLE, key="err.role_not_grantable")
    if uid == user.id and not user.is_admin:
        raise forbidden(OWN_ROLES, key="err.own_roles")
    async with db.tx() as c:
        gone = await c.fetchval("delete from user_site_roles where user_id = $1 and site_id = $2 and role::text = $3 returning user_id", uid, sid, role)
        if not gone:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="permission_change", record_type="user", record_id=uid, site_id=sid, changes={"removed": {"siteId": sid, "role": role}})
        forget_user_in_cache(uid)
    return JSON({"ok": True})


@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: str, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    temp = temp_password()
    pw_hash = await hash_password(temp)
    async with db.tx() as c:
        await c.execute("update users set password_hash = $2, must_change_password = true, failed_attempts = 0, locked_until = null, updated_at = now() where id = $1", row["id"], pw_hash)
        await revoke_user_sessions(row["id"], None, c)
        await audit(c, org_id=user.org_id, actor=user, action="password_reset", record_type="user", record_id=row["id"], changes={"via": "admin"})
    return JSON({"tempPassword": temp})


ENROL_RANK = {"reporter": 1, "action_owner": 1, "verifier": 1, "site_safety_officer": 2, "site_head": 3}


@router.post("/users/{user_id}/enrolment-code")
async def enrolment_code(user_id: str, user: AuthUser = Depends(console_user)):
    """A one-time code with which the holder of an account sets a new password. Whoever issues the code can use it, so
    issuing one is the power to sign in as that account:
    - the main administrator issues one for any account;
    - a site administrator for an account of their own site (every role of the person is at a site they administer);
    - a safety officer or site head for people below them at their own site (S2);
    - the EHS Head issues none (owner decision, 6 December 2026). The role is above every site, and with a code for an
      administrator's account it became that administrator."""
    need_write(user)
    row = await _load(uuid_param(user_id), user)
    if user.is_hse and not user.is_admin:
        raise forbidden("The EHS Head does not issue enrolment codes. Ask the main administrator or the administrator of the person's site.", key="err.enrol_code_hse")
    mine = not user.is_admin and bool(user.admin_sites()) and await _manageable(None, user, row["id"])  # a site administrator, for an account of their own site
    if not (user.is_admin or mine or any(user.is_officer_plus(s) for s in user.sites_in_scope())):
        raise forbidden()
    if not (user.is_admin or mine):
        # S2: an officer or site head may only issue codes for people below them, at sites where they are officer or above
        held = await db.q("select role::text as role, site_id::text as site_id from user_site_roles where user_id = $1", [row["id"]])
        if not held:  # an account without a role is nobody's subordinate
            raise forbidden("You can only issue codes for people below you at your sites.", key="err.enrol_code_not_allowed")
        for r in held:
            rank = max((ENROL_RANK.get(x, 0) for x in user.roles_at(r["site_id"])), default=0) if r["site_id"] else 0
            if r["site_id"] is None or r["role"] not in ENROL_RANK or rank < 2 or rank <= ENROL_RANK[r["role"]]:
                raise forbidden("You can only issue codes for people below you at your sites.", key="err.enrol_code_not_allowed")
    code = random_code(8)
    async with db.tx() as c:
        exp = await c.fetchval("insert into enrolment_codes (org_id, user_id, code_hash, issued_by, expires_at) values ($1, $2, $3, $4, now() + interval '24 hours') returning expires_at",
                               user.org_id, row["id"], sha256(code), user.id)
        await audit(c, org_id=user.org_id, actor=user, action="password_reset", record_type="user", record_id=row["id"], changes={"via": "enrolment_code", "expiresAt": exp})
    return JSON({"code": f"{code[:4]}-{code[4:]}", "expiresAt": exp})


@router.post("/users/{user_id}/unlock")
async def unlock(user_id: str, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    async with db.tx() as c:
        await c.execute("update users set failed_attempts = 0, locked_until = null, updated_at = now() where id = $1", row["id"])
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="user", record_id=row["id"], changes={"unlocked": True})
    return JSON(await _user_out(None, row["id"], user))


@router.post("/users/{user_id}/status")
async def set_status(user_id: str, request: Request, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    inp = parse(StatusBody, await json_body(request))
    async with db.tx() as c:
        await c.execute("update users set status = $2, updated_at = now() where id = $1", row["id"], inp.status)
        if inp.status != "active":
            await revoke_user_sessions(row["id"], None, c)
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="user", record_id=row["id"], changes={"status": [row["status"], inp.status]}, reason=inp.reason)
    forget_user_in_cache(row["id"])
    return JSON(await _user_out(None, row["id"], user))


@router.post("/users/{user_id}/mfa/reset")
async def mfa_reset(user_id: str, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    async with db.tx() as c:
        await mfa.reset(c, row["id"])
        await revoke_user_sessions(row["id"], None, c)
        await audit(c, org_id=user.org_id, actor=user, action="mfa_enrol", record_type="user", record_id=row["id"], changes={"reset": True})
        await notify(c, org_id=user.org_id, recipients=[row["id"]], event_type="mfa_reset", record_type="user", record_id=row["id"], key="mfa_reset", push=False, email=True)
    return JSON(await _user_out(None, row["id"], user))


@router.post("/users/{user_id}/devices/{device_id}/revoke")
async def revoke_device(user_id: str, device_id: str, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    row = await _load(uuid_param(user_id), user)
    await _need_manage(None, user, row["id"])
    async with db.tx() as c:
        d = await db.one("update devices set revoked_at = now(), push_subscription = null where id = $1 and user_id = $2 returning id", [uuid_param(device_id), row["id"]], c)
        if not d:
            raise not_found()
        await c.execute("update sessions set revoked_at = now() where device_id = $1 and revoked_at is null", d["id"])
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="device", record_id=d["id"], changes={"revoked": True, "userId": row["id"]})
    forget_user_in_cache(row["id"])
    return JSON(await _user_out(None, row["id"], user))


@router.post("/users/import")
async def import_users(request: Request, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    own_sites = None if user.is_admin else user.admin_sites()  # a site administrator imports into their own site only
    rows = await read_csv(request, ["name", "employee_code", "role", "site_code"])
    created = updated = skipped = 0
    errors = []
    temp_passwords = {}
    async with db.tx() as c:
        for i, r in enumerate(rows, start=2):
            name, code, role, site_code = r.get("name", ""), r.get("employee_code", ""), r.get("role", "").strip(), r.get("site_code", "").upper()
            if not name or not code or role not in ROLES:
                errors.append({"row": i, "message": "name, employee_code and a valid role are required"})
                skipped += 1
                continue
            site = None
            if role not in ALL_SITES_ROLES:
                site = await db.one("select id from sites where org_id = $1 and code = $2 and deleted_at is null", [user.org_id, site_code], c)
                if not site:
                    errors.append({"row": i, "message": f"unknown site_code {site_code}"})
                    skipped += 1
                    continue
            if own_sites is not None and (role not in SITE_ADMIN_GRANTS or not site or site["id"] not in own_sites):
                errors.append({"row": i, "message": "a site administrator imports the roles of their own site only" if site and site["id"] in own_sites else f"unknown site_code {site_code}"})
                skipped += 1
                continue
            employer = None
            if r.get("employer"):
                employer = await db.one("select id from contractors where org_id = $1 and lower(name) = lower($2) and deleted_at is null", [user.org_id, r["employer"]], c)
            department = None
            if r.get("department"):
                department = await db.one("select id from departments where org_id = $1 and lower(code) = lower($2) and deleted_at is null", [user.org_id, r["department"]], c)
                if not department:
                    errors.append({"row": i, "message": f"unknown department {r['department']}"})
                    skipped += 1
                    continue
            dept_id = department["id"] if department else None
            lang = r.get("language") if r.get("language") in ("en", "hi", "ta", "kn") else "en"
            phone = r.get("phone", "")
            if phone and not PHONE_RE.match(phone):
                errors.append({"row": i, "message": f"invalid phone {phone}"})
                skipped += 1
                continue
            existing = await db.one("select id, person_id from users where org_id = $1 and lower(employee_code) = lower($2)", [user.org_id, code], c)
            if existing and existing["id"] == user.id and own_sites is not None:
                errors.append({"row": i, "message": OWN_ROLES})
                skipped += 1
                continue
            if existing:
                if await _manageable(c, user, existing["id"]):  # an account that also opens another site keeps its details; it only gains the role here
                    await c.execute("update people set full_name = $2, employer_id = coalesce($3, employer_id), trade = $4, department_id = coalesce($5, department_id), updated_at = now() where id = $1",
                                    existing["person_id"], name, employer["id"] if employer else None, r.get("trade", ""), dept_id)
                    await c.execute("update users set email = coalesce(nullif($2, ''), email), language = $3, updated_at = now() where id = $1", existing["id"], r.get("email", "").lower(), lang)
                await c.execute("insert into user_site_roles (user_id, site_id, role, granted_by) values ($1, $2, $3::role_t, $4) on conflict do nothing",
                                existing["id"], site["id"] if site else None, role, user.id)
                if role == "auditor":
                    await c.execute("update users set expires_at = now() + interval '30 days' where id = $1 and expires_at is null", existing["id"])
                forget_user_in_cache(existing["id"])
                updated += 1
            else:
                temp = temp_password()
                person = await db.one(
                    "insert into people (org_id, full_name, employer_id, phone_enc, phone_last4, preferred_language, trade, department_id) values ($1,$2,$3,$4,$5,$6,$7,$8) returning id",
                    [user.org_id, name, employer["id"] if employer else None, encrypt(phone) if phone else "", phone[-4:] if phone else "", lang, r.get("trade", ""), dept_id], c,
                )
                login_type = "email" if r.get("email") and role in STAFF_ROLES else "employee_code"
                u = await db.one(
                    "insert into users (org_id, person_id, login_type, employee_code, email, password_hash, language, created_by) values ($1,$2,$3,$4,$5,$6,$7,$8) returning id",
                    [user.org_id, person["id"], login_type, code, r.get("email", "").lower(), await hash_password(temp), lang, user.id], c,
                )
                await c.execute("insert into user_site_roles (user_id, site_id, role, granted_by) values ($1, $2, $3::role_t, $4)", u["id"], site["id"] if site else None, role, user.id)
                if role == "auditor":  # an imported auditor gets 30 days, like the console form
                    await c.execute("update users set expires_at = now() + interval '30 days' where id = $1 and expires_at is null", u["id"])
                temp_passwords[code] = temp
                created += 1
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="user", record_id="import", changes={"created": created, "updated": updated, "skipped": skipped})
    return JSON({"created": created, "updated": updated, "skipped": skipped, "errors": errors, "tempPasswords": temp_passwords})


# ---------- people ----------

# The sites a person is listed under: the sites they were added to, and the sites where their login holds a role.
PERSON_SITES = """(select ps.site_id from person_sites ps where ps.person_id = p.id
                   union select r.site_id from users u join user_site_roles r on r.user_id = u.id where u.person_id = p.id and r.site_id is not null)"""


@router.get("/people")
async def list_people(request: Request, user: AuthUser = Depends(console_user)):
    """The worker directory. Staff of one site see the people of their own sites; the all-sites roles see everyone."""
    page, size = page_params(request, 100, 500)
    q = request.query_params.get("q", "").strip()
    scope = None if user.is_all_sites_role else user.sites_in_scope()
    site = request.query_params.get("siteId")
    if site:
        site = uuid_param(site)
        if scope is not None and site not in scope:
            raise not_found()
        scope = [site]
    params: list = [user.org_id, f"%{q}%", scope]
    where = f"p.org_id = $1 and p.deleted_at is null and ($2 = '%%' or p.full_name ilike $2) and ($3::uuid[] is null or exists (select 1 from {PERSON_SITES} x where x.site_id = any($3::uuid[])))"
    total = await db.one(f"select count(*)::int as n from people p where {where}", params)
    rows = await db.q(f"""select p.*, array(select x.site_id from {PERSON_SITES} x where $3::uuid[] is null or x.site_id = any($3::uuid[])) as site_ids
                          from people p where {where} order by p.full_name limit {size} offset {(page - 1) * size}""", params)
    return JSON(paged([person_view(p) for p in rows], total["n"], page, size))


PERSON_SITE_REQUIRED = "Choose the site this person works at."


def _person_sites(user: AuthUser, site_ids: list[str]) -> list[str]:
    """The sites a new or edited person is listed under. The main administrator may list them anywhere, or nowhere;
    a site administrator lists them under their own sites, and must name at least one."""
    if user.is_admin:
        for s in site_ids:
            if s not in user.all_site_ids:
                raise not_found()
        return site_ids
    mine = user.admin_sites()
    if not site_ids:
        raise bad_request(PERSON_SITE_REQUIRED, key="err.person_site_required")
    if any(s not in mine for s in site_ids):
        raise forbidden(NOT_GRANTABLE, key="err.role_not_grantable")
    return site_ids


async def _load_person(person_id: str, user: AuthUser) -> dict:
    """A person the caller may change: any for the main administrator; for a site administrator one who is listed
    under their sites and under no other (a person shared with another site is the main administrator's to edit)."""
    need_any_admin(user)
    p = await db.one(f"select p.*, array(select x.site_id from {PERSON_SITES} x) as site_ids from people p where p.id = $1 and p.org_id = $2", [person_id, user.org_id])
    if not p:
        raise not_found()
    if not user.is_admin:
        mine = user.admin_sites()
        if not any(s in mine for s in p["site_ids"]):
            raise not_found()
        if any(s not in mine for s in p["site_ids"]):
            raise forbidden(OTHER_SITES, key="err.person_other_sites")
    return p


async def _save_person_sites(conn, user: AuthUser, person_id: str, site_ids: list[str]) -> None:
    replace = user.all_site_ids if user.is_admin else user.admin_sites()
    await conn.execute("delete from person_sites where person_id = $1 and site_id = any($2::uuid[])", person_id, replace)
    for s in site_ids:
        # a site where the person's login already holds a role is not written down a second time: when that role
        # is taken away, the person leaves the site's list with it
        await conn.execute(
            """insert into person_sites (person_id, site_id, added_by)
               select $1, $2, $3 where not exists (select 1 from users u join user_site_roles r on r.user_id = u.id where u.person_id = $1 and r.site_id = $2)
               on conflict do nothing""", person_id, s, user.id)


def _worker_type(v: str) -> str:
    return "contract" if v == "contractor" else v


@router.post("/people")
async def create_person(request: Request, user: AuthUser = Depends(console_user)):
    need_any_admin(user)
    inp = parse(PersonIn, await json_body(request))
    site_ids = _person_sites(user, inp.site_ids)
    await _check_department(None, user.org_id, inp.department_id)
    async with db.tx() as c:
        row = await db.one(
            """insert into people (org_id, full_name, employer_id, phone_enc, phone_last4, preferred_language, trade, worker_type, active, department_id)
               values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) returning *""",
            [user.org_id, inp.full_name, inp.employer_id, encrypt(inp.phone) if inp.phone else "", inp.phone[-4:] if inp.phone else "", inp.preferred_language, inp.trade,
             _worker_type(inp.worker_type), inp.active, inp.department_id], c,
        )
        await _save_person_sites(c, user, row["id"], site_ids)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="person", record_id=row["id"], site_id=site_ids[0] if len(site_ids) == 1 else None,
                    changes={"fullName": inp.full_name, "phone": inp.phone, "employerId": inp.employer_id, "siteIds": site_ids})
    return JSON(person_view({**row, "site_ids": site_ids}), status_code=201)


@router.put("/people/{person_id}")
async def update_person(person_id: str, request: Request, user: AuthUser = Depends(console_user)):
    p = await _load_person(uuid_param(person_id), user)
    inp = parse(PersonIn, await json_body(request))
    site_ids = _person_sites(user, inp.site_ids) if "site_ids" in inp.model_fields_set else None  # left out: the sites stay as they are
    await _check_department(None, user.org_id, inp.department_id)
    dept = inp.department_id if "department_id" in inp.model_fields_set else p["department_id"]
    async with db.tx() as c:
        row = await db.one(
            """update people set full_name = $2, employer_id = $3, phone_enc = case when $4 = '' then phone_enc else $4 end, phone_last4 = case when $5 = '' then phone_last4 else $5 end,
                                preferred_language = $6, trade = $7, worker_type = $8, active = $9, department_id = $10, version = version + 1, updated_at = now() where id = $1 returning *""",
            [p["id"], inp.full_name, inp.employer_id, encrypt(inp.phone) if inp.phone else "", inp.phone[-4:] if inp.phone else "", inp.preferred_language, inp.trade,
             _worker_type(inp.worker_type), inp.active, dept], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="person", record_id=p["id"],
                    changes={"fullName": [p["full_name"], inp.full_name], "phone": inp.phone, "departmentId": [p["department_id"], dept]})
        if site_ids is not None:
            await _save_person_sites(c, user, p["id"], site_ids)
        linked = await c.fetchval("select id from users where person_id = $1", p["id"])
        listed = await db.one(f"select array(select x.site_id from {PERSON_SITES} x) as site_ids from people p where p.id = $1", [p["id"]], c)
    if linked:
        forget_user_in_cache(linked)
    return JSON(person_view({**row, "site_ids": listed["site_ids"]}))


@router.delete("/people/{person_id}")
async def delete_person(person_id: str, request: Request, user: AuthUser = Depends(console_user)):
    p = await _load_person(uuid_param(person_id), user)
    reason = (await json_body(request) or {}).get("reason") or ""
    async with db.tx() as c:
        await c.execute("update people set active = false, deleted_at = now(), deleted_by = $2, delete_reason = $3, updated_at = now() where id = $1", p["id"], user.id, reason)
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="person", record_id=p["id"], reason=reason)
    return JSON({"ok": True})


@router.post("/people/import")
async def import_people(request: Request, user: AuthUser = Depends(console_user)):
    """CSV of workers without a login. The optional site_code column lists each under a site; a site administrator
    must give one of their own sites on every row."""
    need_any_admin(user)
    own_sites = None if user.is_admin else user.admin_sites()
    rows = await read_csv(request, ["name"])
    created = updated = skipped = 0
    errors = []
    async with db.tx() as c:
        for i, r in enumerate(rows, start=2):
            name = r.get("name", "")
            if not name:
                errors.append({"row": i, "message": "name is required"})
                skipped += 1
                continue
            site = None
            if r.get("site_code"):
                site = await db.one("select id from sites where org_id = $1 and code = $2 and deleted_at is null", [user.org_id, r["site_code"].upper()], c)
            if (r.get("site_code") and not site) or (own_sites is not None and (not site or site["id"] not in own_sites)):
                errors.append({"row": i, "message": f"unknown site_code {r.get('site_code', '')}" if r.get("site_code") else "site_code is required"})
                skipped += 1
                continue
            employer = await db.one("select id from contractors where org_id = $1 and lower(name) = lower($2) and deleted_at is null", [user.org_id, r.get("employer", "")], c) if r.get("employer") else None
            phone = r.get("phone", "")
            if phone and not PHONE_RE.match(phone):
                errors.append({"row": i, "message": f"invalid phone {phone}"})
                skipped += 1
                continue
            lang = r.get("language") if r.get("language") in ("en", "hi", "ta", "kn") else "en"
            wt = _worker_type(r.get("worker_type", "employee")) if r.get("worker_type") in ("employee", "contract", "contractor", "temporary", "visitor") else "employee"
            # a site administrator's file matches the people of their own sites only: a namesake at another site is a different person
            existing = await db.one(
                f"""select p.id from people p where p.org_id = $1 and lower(p.full_name) = lower($2) and p.phone_last4 = $3 and p.deleted_at is null
                      and ($4::uuid[] is null or exists (select 1 from {PERSON_SITES} x where x.site_id = any($4::uuid[])))""",
                [user.org_id, name, phone[-4:] if phone else "", own_sites], c)
            if existing:
                await c.execute("update people set employer_id = coalesce($2, employer_id), trade = $3, preferred_language = $4, worker_type = $5, updated_at = now() where id = $1",
                                existing["id"], employer["id"] if employer else None, r.get("trade", ""), lang, wt)
                person_id = existing["id"]
                updated += 1
            else:
                person_id = await c.fetchval("insert into people (org_id, full_name, employer_id, phone_enc, phone_last4, preferred_language, trade, worker_type) values ($1,$2,$3,$4,$5,$6,$7,$8) returning id",
                                             user.org_id, name, employer["id"] if employer else None, encrypt(phone) if phone else "", phone[-4:] if phone else "", lang, r.get("trade", ""), wt)
                created += 1
            if site:
                await c.execute("insert into person_sites (person_id, site_id, added_by) values ($1, $2, $3) on conflict do nothing", person_id, site["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="person", record_id="import", changes={"created": created, "updated": updated, "skipped": skipped})
    return JSON({"created": created, "updated": updated, "skipped": skipped, "errors": errors})


# ---------- departments ----------

DEPARTMENT_SELECT = """select d.*, (select count(*) from people p join users u on u.person_id = p.id where p.department_id = d.id and u.status = 'active')::int as member_count
                         from departments d"""


@router.get("/departments")
async def list_departments(request: Request, user: AuthUser = Depends(console_user)):
    rows = await db.q(DEPARTMENT_SELECT + " where d.org_id = $1 and d.deleted_at is null order by d.sort, d.code", [user.org_id])
    return JSON([department_view(r) for r in rows])


async def _department_code_free(org_id: str, code: str, own_id: str | None = None) -> None:
    if await db.one("select 1 from departments where org_id = $1 and lower(code) = lower($2) and deleted_at is null and id is distinct from $3", [org_id, code, own_id]):
        raise HttpError(409, "This code is already in use.", "conflict", key="err.duplicate_code")


@router.post("/departments")
async def create_department(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(DepartmentIn, await json_body(request))
    if not inp.name.en:
        raise bad_request("name.en: required")
    await _department_code_free(user.org_id, inp.code)
    async with db.tx() as c:
        row = await db.one("insert into departments (org_id, code, name_i18n, sort, active) values ($1,$2,$3,$4,$5) returning id",
                           [user.org_id, inp.code.upper(), inp.name.dump(), inp.sort, inp.active], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="department", record_id=row["id"], changes={"code": inp.code.upper(), "name": inp.name.dump()})
        out = await db.one(DEPARTMENT_SELECT + " where d.id = $1", [row["id"]], c)
    return JSON(department_view(out), status_code=201)


@router.put("/departments/{did}")
async def update_department(did: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    d = await db.one("select * from departments where id = $1 and org_id = $2 and deleted_at is null", [uuid_param(did), user.org_id])
    if not d:
        raise not_found()
    inp = parse(DepartmentIn, await json_body(request))
    if not inp.name.en:
        raise bad_request("name.en: required")
    await _department_code_free(user.org_id, inp.code, d["id"])
    async with db.tx() as c:
        await c.execute("update departments set code = $2, name_i18n = $3, sort = $4, active = $5, version = version + 1, updated_at = now() where id = $1",
                        d["id"], inp.code.upper(), inp.name.dump(), inp.sort, inp.active)
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="department", record_id=d["id"],
                    changes={"code": [d["code"], inp.code.upper()], "name": [d["name_i18n"], inp.name.dump()], "active": [d["active"], inp.active]})
        out = await db.one(DEPARTMENT_SELECT + " where d.id = $1", [d["id"]], c)
    return JSON(department_view(out))


@router.delete("/departments/{did}")
async def delete_department(did: str, request: Request, user: AuthUser = Depends(console_user)):
    """Soft delete. Members lose the department; actions and reports keep the snapshot they were recorded with."""
    need_admin(user)
    d = await db.one("select * from departments where id = $1 and org_id = $2 and deleted_at is null", [uuid_param(did), user.org_id])
    if not d:
        raise not_found()
    reason = (await json_body(request) or {}).get("reason") or ""
    async with db.tx() as c:
        members = await c.fetch("select u.id from people p join users u on u.person_id = p.id where p.department_id = $1", d["id"])
        await c.execute("update people set department_id = null, updated_at = now() where department_id = $1", d["id"])
        await c.execute("update departments set active = false, deleted_at = now(), deleted_by = $2, delete_reason = $3, updated_at = now() where id = $1", d["id"], user.id, reason)
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="department", record_id=d["id"], reason=reason)
    for m in members:
        forget_user_in_cache(m["id"])
    return JSON({"ok": True})


# ---------- contractors ----------

CONTRACTOR_SELECT = """select k.*, coalesce(array_agg(cs.site_id::text) filter (where cs.site_id is not null), '{}') as site_ids
                         from contractors k left join contractor_sites cs on cs.contractor_id = k.id"""


@router.get("/contractors")
async def list_contractors(request: Request, user: AuthUser = Depends(console_user)):
    rows = await db.q(CONTRACTOR_SELECT + " where k.org_id = $1 and k.deleted_at is null group by k.id order by k.is_own_company desc, k.name", [user.org_id])
    return JSON([contractor_view(r) for r in rows])


async def _contractor_out(conn, cid: str) -> dict:
    row = await db.one(CONTRACTOR_SELECT + " where k.id = $1 group by k.id", [cid], conn)
    return contractor_view(row)


@router.post("/contractors")
async def create_contractor(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(ContractorIn, await json_body(request))
    if await db.one("select 1 from contractors where org_id = $1 and name = $2", [user.org_id, inp.name]):
        raise HttpError(409, "This code is already in use.", "conflict", key="err.duplicate_code")
    async with db.tx() as c:
        row = await db.one(
            "insert into contractors (org_id, name, is_own_company, parent_id, registration_no, contact_name, phone, email, trades, active) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) returning id",
            [user.org_id, inp.name, inp.is_own_company, inp.parent_id, inp.registration_no, inp.contact_name, inp.phone, inp.email, inp.trades, inp.active], c,
        )
        for sid in inp.site_ids:
            await c.execute("insert into contractor_sites (contractor_id, site_id) values ($1, $2) on conflict do nothing", row["id"], sid)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="contractor", record_id=row["id"], changes={"name": inp.name, "phone": inp.phone, "contactName": inp.contact_name})
        out = await _contractor_out(c, row["id"])
    return JSON(out, status_code=201)


@router.put("/contractors/{cid}")
async def update_contractor(cid: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    k = await db.one("select * from contractors where id = $1 and org_id = $2", [uuid_param(cid), user.org_id])
    if not k:
        raise not_found()
    inp = parse(ContractorIn, await json_body(request))
    async with db.tx() as c:
        await c.execute(
            """update contractors set name = $2, is_own_company = $3, parent_id = $4, registration_no = $5, contact_name = $6, phone = $7, email = $8, trades = $9, active = $10,
                                      version = version + 1, updated_at = now() where id = $1""",
            k["id"], inp.name, inp.is_own_company, inp.parent_id, inp.registration_no, inp.contact_name, inp.phone, inp.email, inp.trades, inp.active,
        )
        await c.execute("delete from contractor_sites where contractor_id = $1", k["id"])
        for sid in inp.site_ids:
            await c.execute("insert into contractor_sites (contractor_id, site_id) values ($1, $2) on conflict do nothing", k["id"], sid)
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="contractor", record_id=k["id"], changes={"name": [k["name"], inp.name], "phone": inp.phone, "active": [k["active"], inp.active]})
        out = await _contractor_out(c, k["id"])
    return JSON(out)


@router.delete("/contractors/{cid}")
async def delete_contractor(cid: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    k = await db.one("select * from contractors where id = $1 and org_id = $2", [uuid_param(cid), user.org_id])
    if not k:
        raise not_found()
    reason = (await json_body(request) or {}).get("reason") or ""
    async with db.tx() as c:
        await c.execute("update contractors set active = false, deleted_at = now(), deleted_by = $2, delete_reason = $3, updated_at = now() where id = $1", k["id"], user.id, reason)
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="contractor", record_id=k["id"], reason=reason)
    return JSON({"ok": True})


