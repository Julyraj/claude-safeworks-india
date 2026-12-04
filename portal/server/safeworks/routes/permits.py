"""Controlled, online permit transitions. Site locking serializes overlapping work and isolation release."""

import secrets
from datetime import date, datetime, timezone
from typing import Literal
from ..pilot_files import EvidenceFile, download_file
from fastapi import APIRouter, Depends
from pydantic import Field
from .. import db
from ..auth import require_user
from ..audit import audit
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify, users_with_roles
from ..numbers import next_case_no
from ..permit_rules import Job, PermitRules, Text, effective_state, library_procedure, prereqs, scoped_job
from ..rbac import GROUP_ROLES, OVERSIGHT_ROLES, AuthUser, require_scope, require_writer
from ..schemas import In, Str2000, UuidStr
from ..workflow.common import get_site, user_roles_at, user_has_site
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/permits")
public = APIRouter(prefix="/api/v1/public/permit-status")


class Template(In):
    site_id: UuidStr
    category: Text
    title: Text
    procedure_ref: Text
    library_procedure_id: str = ""
    config: PermitRules


class New(In):
    client_id: UuidStr
    template_id: UuidStr
    job: Job


class Edit(In):
    version: int = Field(ge=1)
    job: Job


class Move(In):
    version: int = Field(ge=1)
    reason: Str2000 = ""
    incoming_id: UuidStr | None = None


class Isolation(In):
    site_id: UuidStr
    tag: Text
    record: Text


class Release(In):
    record: Text


class Grant(In):
    site_id: UuidStr
    person_id: UuidStr
    skill: Text
    evidence_ref: Text
    valid_until: date


class Approver(In):
    site_id: UuidStr
    user_id: UuidStr
    department_id: UuidStr | None = None


# The first approval of a permit: the person named for the location or the department when it was set up.
LINE = "line_approver"
LINE_CANDIDATES = {"site_incharge", "department_head", "site_head"}
NAME = "coalesce(p.full_name,u.employee_code)"


async def line_approvers(c, site, department_id) -> list[str]:
    """The named approvers for this department, and those named for the whole site."""
    rows = await db.q(
        "select user_id from permit_approvers where site_id=$1 and ended_at is null and (department_id is null or department_id=$2)",
        [site, department_id],
        c,
    )
    return [r["user_id"] for r in rows]


def may_line_approve(user, row) -> bool:
    """A named approver, or the plant / project head (the EHS Head may act anywhere)."""
    return user.id in row["lineApprovers"] or user.is_site_head(row["site_id"])


def approval_chain(row, rules) -> list[str]:
    """Head of the location or department first (when the permit needs it), then the template's roles in order."""
    return ([LINE] if row["line_approval"] else []) + list(rules.approval_roles)


async def tell(c, row, people, key, **params):
    """One line to the people who have to act next, or who must know work was stopped."""
    await notify(
        c,
        org_id=(await get_site(c, row["site_id"]))["org_id"],
        recipients=people,
        event_type=key,
        record_type="work_permit",
        record_id=row["id"],
        key=key,
        params={"caseNo": row["case_no"], "scope": row["payload"].get("scope", "")[:120], **params},
        link=f"/permits/{row['id']}",
    )


async def site_lock(c, site):
    await c.execute("select pg_advisory_xact_lock(hashtextextended($1,0))", "permits:" + site)


async def permit(c, actor, pid, version=None):
    base = await db.one("select site_id from work_permits where id=$1", [uuid_param(pid)], c)
    if not base:
        raise not_found()
    require_scope(actor, base["site_id"])
    if version is not None:
        require_writer(actor)
        await site_lock(c, base["site_id"])
    row = await db.one(
        """select p.*,t.category,t.title,t.config,t.procedure_ref,t.revision as template_revision,t.library_snapshot,
                        ar.name_i18n as area_name from work_permits p join permit_templates t on t.id=p.template_id
                        left join areas ar on ar.id=(p.payload->>'areaId')::uuid where p.id=$1"""
        + (" for update of p" if version is not None else ""),
        [pid],
        c,
    )
    if version is not None and row["version"] != version:
        raise conflict("This permit changed. Reload its current version before acting.", key="pilot.stale")
    row["lineApprovers"] = await line_approvers(c, row["site_id"], row["department_id"])
    return row


async def event(c, actor, row, op, detail):
    r = await db.one(
        "update work_permits set version=version+1,updated_at=now() where id=$1 returning revision,version",
        [row["id"]],
        c,
    )
    await c.execute(
        "insert into permit_events(permit_id,revision,version,operation,actor_id,detail) values($1,$2,$3,$4,$5,$6)",
        row["id"],
        r["revision"],
        r["version"],
        op,
        actor.id,
        detail,
    )
    await audit(
        c,
        org_id=actor.org_id,
        actor=actor,
        action="transition",
        record_type="work_permit",
        record_id=row["id"],
        site_id=row["site_id"],
        changes={"operation": op, **r},
    )


def roles(actor, site, required):
    if not actor.roles_at(site).intersection(required):
        raise forbidden()


@router.get("/setup/{sid}")
async def setup(sid: str, user: AuthUser = Depends(require_user())):
    sid = uuid_param(sid)
    require_scope(user, sid)
    templates = await db.q(
        """select id,category,revision,title,procedure_ref,status,config,library_snapshot->>'sha256' as library_version
                            from permit_templates where site_id=$1 order by category,revision desc""",
        [sid],
    )
    if not user.roles_at(sid).intersection(
        {"site_safety_officer", "site_head", "hse_manager", "action_owner", "verifier"} | OVERSIGHT_ROLES | GROUP_ROLES
    ):
        return JSON(
            {
                "templates": [],
                "areas": [],
                "assets": [],
                "people": [],
                "contractors": [],
                "isolations": [],
                "riskForms": [],
                "canConfigure": False,
                "canApprove": False,
                "canReadRegisters": False,
            },
            headers=PRIVATE,
        )
    areas = await db.q(
        "select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [sid]
    )
    assets = await db.q(
        "select id,tag_no from assets where site_id=$1 and deleted_at is null order by tag_no", [sid]
    )
    people = await db.q(
        """select distinct u.id,u.employee_code as name from users u join sites s on s.org_id=u.org_id join user_site_roles r on r.user_id=u.id
                         where s.id=$1 and u.status='active' and (r.site_id=s.id or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                         order by name""",
        [sid],
    )
    contractors = await db.q(
        """select k.id,k.name from contractors k join sites s on s.org_id=k.org_id where s.id=$1 and k.active
                              and (k.is_own_company or exists(select 1 from contractor_sites cs where cs.contractor_id=k.id and cs.site_id=s.id)) order by k.name""",
        [sid],
    )
    isolations = await db.q(
        "select id,tag,reason from site_isolations where site_id=$1 and released_at is null order by tag",
        [sid],
    )
    return JSON(
        {
            "riskForms": await db.q(
                """select f.id,f.case_no,t.title,t.revision from site_forms f join form_templates t on t.id=f.template_id where f.site_id=$1 and t.kind in ('jsa','risk_assessment') and f.state='approved' order by f.created_at desc""",
                [sid],
            ),
            "templates": templates,
            "areas": areas,
            "assets": assets,
            "people": people,
            "contractors": contractors,
            "isolations": isolations,
            "canReadRegisters": user.is_officer_plus(sid) or user.is_overseer(sid),
            "canConfigure": user.is_officer_plus(sid),
            "canApprove": user.is_site_head(sid),
        },
        headers=PRIVATE,
    )


def full_detail(user, r):
    return (
        user.can_view_site(r["site_id"])
        or user.in_site_group(r["site_id"])
        or user.id in r.get("lineApprovers", [])
        or user.id in r["payload"]["crew"]
        or bool(
            user.roles_at(r["site_id"]) & set(r["config"]["activationRoles"] + r["config"]["approvalRoles"])
        )
    )


class FileUpload(In):
    site_id: UuidStr
    file: EvidenceFile


@router.post("/evidence")
async def evidence(body: FileUpload, user: AuthUser = Depends(require_user())):
    require_scope(user, body.site_id)
    require_writer(user)
    roles(user, body.site_id, {"site_head", "hse_manager", "site_safety_officer", "verifier", "action_owner"})
    f = body.file.verified()
    async with db.tx() as c:
        r = await db.one(
            "insert into permit_evidence(site_id,evidence,recorded_by) values($1,$2,$3) returning id",
            [body.site_id, f, user.id],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=body.site_id,
            record_type="permit_evidence",
            record_id=r["id"],
            changes={"sha256": f["sha256"]},
        )
        return JSON({**r, "sha256": f["sha256"]}, headers=PRIVATE)


@router.get("/{pid}/evidence/{eid}")
async def get_file(pid: str, eid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await permit(c, user, pid)
        if not full_detail(user, r):
            raise forbidden()
        f = await db.one(
            """select e.evidence from permit_evidence e join permit_revisions v on v.permit_id=$1
                     where e.id=$2 and e.site_id=$3 and exists(select 1 from jsonb_each_text(v.payload->'evidenceRefs') x where x.value=e.id::text) limit 1""",
            [pid, uuid_param(eid), r["site_id"]],
            c,
        )
        if not f:
            raise not_found()
        return download_file(f["evidence"])


@router.post("/templates")
async def template(body: Template, user: AuthUser = Depends(require_user())):
    require_scope(user, body.site_id)
    roles(user, body.site_id, {"site_safety_officer", "site_head", "hse_manager"})
    snapshot = library_procedure(body.library_procedure_id)
    async with db.tx() as c:
        await site_lock(c, body.site_id)
        rev = await c.fetchval(
            "select coalesce(max(revision),0)+1 from permit_templates where site_id=$1 and category=$2",
            body.site_id,
            body.category,
        )
        r = await db.one(
            """insert into permit_templates(site_id,category,revision,title,config,procedure_ref,library_snapshot,author_id)
                          values($1,$2,$3,$4,$5,$6,$7,$8) returning id,revision,status""",
            [
                body.site_id,
                body.category,
                rev,
                body.title,
                body.config.model_dump(by_alias=True),
                body.procedure_ref,
                snapshot,
                user.id,
            ],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=body.site_id,
            record_type="permit_template",
            record_id=r["id"],
            changes={"revision": rev},
        )
        return JSON(r, headers=PRIVATE)


@router.post("/templates/{tid}/approve")
async def approve_template(tid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await db.one("select * from permit_templates where id=$1", [uuid_param(tid)], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        await site_lock(c, r["site_id"])
        r = await db.one("select * from permit_templates where id=$1 for update", [tid], c)
        if not user.is_site_head(r["site_id"]) or user.id == r["author_id"]:
            raise forbidden()
        if r["status"] != "draft":
            raise conflict("Only draft templates can be approved.")
        latest = await c.fetchval(
            "select max(revision) from permit_templates where site_id=$1 and category=$2 and status='approved'",
            r["site_id"],
            r["category"],
        )
        if latest and latest >= r["revision"]:
            raise conflict("A newer procedure is already approved.")
        await c.execute(
            "update permit_templates set status='retired' where site_id=$1 and category=$2 and status='approved'",
            r["site_id"],
            r["category"],
        )
        await c.execute(
            "update permit_templates set status='approved',approver_id=$2,approved_at=now() where id=$1",
            tid,
            user.id,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            site_id=r["site_id"],
            record_type="permit_template",
            record_id=tid,
            changes={"approvedRevision": r["revision"]},
        )
        return JSON({"id": tid, "status": "approved", "revision": r["revision"]}, headers=PRIVATE)


@router.post("/competencies")
async def grant(body: Grant, user: AuthUser = Depends(require_user())):
    require_scope(user, body.site_id)
    if not user.is_site_head(body.site_id) or body.person_id == user.id:
        raise forbidden()
    async with db.tx() as c:
        if not await user_has_site(c, body.person_id, body.site_id):
            raise not_found()
        rid = await c.fetchval(
            """insert into site_competencies(site_id,person_id,skill,evidence_ref,valid_until,issued_by)
                                  values($1,$2,$3,$4,$5,$6) returning id""",
            body.site_id,
            body.person_id,
            body.skill,
            body.evidence_ref,
            body.valid_until,
            user.id,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=body.site_id,
            record_type="competency",
            record_id=str(rid),
            changes={"skill": body.skill},
        )
        return JSON({"id": str(rid)}, headers=PRIVATE)


@router.post("/isolations")
async def apply_isolation(body: Isolation, user: AuthUser = Depends(require_user())):
    require_scope(user, body.site_id)
    roles(user, body.site_id, {"site_safety_officer", "site_head", "hse_manager"})
    async with db.tx() as c:
        await site_lock(c, body.site_id)
        rid = await c.fetchval(
            """insert into site_isolations(site_id,tag,reason,applied_by) values($1,$2,$3,$4)
                                 on conflict (site_id,tag) where released_at is null do nothing returning id""",
            body.site_id,
            body.tag,
            body.record,
            user.id,
        )
        if not rid:
            raise conflict("This isolation is already in force.")
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=body.site_id,
            record_type="isolation",
            record_id=str(rid),
            changes={"tag": body.tag, "record": body.record},
        )
        return JSON({"id": str(rid), "state": "in_force"}, headers=PRIVATE)


@router.post("/isolations/{iso}/release")
async def release(iso: str, body: Release, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await db.one("select * from site_isolations where id=$1", [uuid_param(iso)], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        if not user.is_site_head(r["site_id"]):
            raise forbidden()
        await site_lock(c, r["site_id"])
        if await c.fetchval(
            "select 1 from permit_isolations where isolation_id=$1 and handed_back_at is null", iso
        ):
            raise conflict("A permit still depends on this isolation.", key="pilot.dependents")
        done = await c.fetchval(
            "update site_isolations set released_at=now(),released_by=$2,release_record=$3 where id=$1 and released_at is null returning id",
            iso,
            user.id,
            body.record,
        )
        if not done:
            raise conflict("This isolation was already released.")
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="transition",
            site_id=r["site_id"],
            record_type="isolation",
            record_id=iso,
            changes={"state": "released", "record": body.record},
        )
        return JSON({"state": "released"}, headers=PRIVATE)


@router.get("/approvers/{sid}")
async def approvers(sid: str, user: AuthUser = Depends(require_user())):
    """Who gives the first approval of a permit at this site, by department. Read by anyone who works with permits."""
    sid = uuid_param(sid)
    require_scope(user, sid)
    site = await get_site(None, sid)
    rows = await db.q(
        f"""select a.id,a.user_id,a.department_id,a.assigned_at,{NAME} as name,d.code as department_code,d.name_i18n as department_name
              from permit_approvers a join users u on u.id=a.user_id left join people p on p.id=u.person_id
              left join departments d on d.id=a.department_id where a.site_id=$1 and a.ended_at is null order by d.code nulls first,name""",
        [sid],
    )
    can = (user.is_admin or user.is_site_head(sid)) and not user.is_read_only
    candidates = []
    if can:
        candidates = await db.q(
            f"""select u.id,{NAME} as name,p.department_id,array_agg(distinct r.role::text) as roles from users u
                  join user_site_roles r on r.user_id=u.id left join people p on p.id=u.person_id
                 where r.site_id=$1 and r.role::text=any($2::text[]) and u.status='active' and (r.expires_at is null or r.expires_at>now())
                 group by u.id,p.full_name,p.department_id order by name""",
            [sid, sorted(LINE_CANDIDATES)],
        )
    departments = await db.q(
        "select id,code,name_i18n from departments where org_id=$1 and deleted_at is null and active order by sort,code",
        [site["org_id"]],
    )
    heads = await db.q(
        f"""select u.id,{NAME} as name from users u join user_site_roles r on r.user_id=u.id left join people p on p.id=u.person_id
             where r.site_id=$1 and r.role='site_head' and u.status='active' and (r.expires_at is null or r.expires_at>now()) order by name""",
        [sid],
    )
    return JSON(
        {
            "establishmentType": site["establishment_type"],
            "approvers": rows,
            "siteHeads": heads,
            "candidates": candidates,
            "departments": departments,
            "canAssign": can,
        },
        headers=PRIVATE,
    )


@router.post("/approvers")
async def name_approver(body: Approver, user: AuthUser = Depends(require_user())):
    """Part of setting up a site or a department: name who approves its permits before the safety officer."""
    require_scope(user, body.site_id)
    require_writer(user)
    if not (user.is_admin or user.is_site_head(body.site_id)):
        raise forbidden("The plant or project head, the EHS Head or an administrator names the permit approvers.")
    async with db.tx() as c:
        site = await get_site(c, body.site_id)
        held = await user_roles_at(c, body.user_id, body.site_id)
        if not await user_has_site(c, body.user_id, body.site_id) or not held & LINE_CANDIDATES:
            raise bad_request(
                "Choose a site in-charge, department in-charge, department head, site manager or the plant or project head of this site.",
                key="pilot.approver_role",
            )
        if body.department_id and not await c.fetchval(
            "select 1 from departments where id=$1 and org_id=$2 and deleted_at is null", body.department_id, site["org_id"]
        ):
            raise bad_request("Choose a department from the list.")
        rid = await c.fetchval(
            """insert into permit_approvers(org_id,site_id,department_id,user_id,assigned_by) values($1,$2,$3,$4,$5)
               on conflict (site_id, coalesce(department_id, '00000000-0000-0000-0000-000000000000'::uuid), user_id) where ended_at is null
               do nothing returning id""",
            site["org_id"],
            body.site_id,
            body.department_id,
            body.user_id,
            user.id,
        )
        if not rid:
            raise conflict("This person is already named for this department.")
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            site_id=body.site_id,
            record_type="permit_approver",
            record_id=str(rid),
            changes={"userId": body.user_id, "departmentId": body.department_id},
        )
        return JSON({"id": str(rid)}, headers=PRIVATE)


@router.post("/approvers/{aid}/end")
async def end_approver(aid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await db.one("select * from permit_approvers where id=$1", [uuid_param(aid)], c)
        if not row:
            raise not_found()
        require_scope(user, row["site_id"])
        require_writer(user)
        if not (user.is_admin or user.is_site_head(row["site_id"])):
            raise forbidden()
        if row["ended_at"]:
            raise conflict("This approver was already removed.")
        await c.execute("update permit_approvers set ended_at=now(),ended_by=$2 where id=$1", row["id"], user.id)
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            site_id=row["site_id"],
            record_type="permit_approver",
            record_id=str(row["id"]),
            changes={"ended": True, "userId": row["user_id"], "departmentId": row["department_id"]},
        )
        return JSON({"ended": True}, headers=PRIVATE)


@router.get("")
async def register(
    siteId: str | None = None,
    status: str | None = None,
    contractorId: str | None = None,
    export: bool = False,
    user: AuthUser = Depends(require_user()),
):
    sites = user.sites_in_scope()
    if siteId:
        require_scope(user, siteId)
    rows = await db.q(
        """select p.id,p.site_id,p.case_no,p.revision,p.version,p.state,p.valid_until,p.valid_from,p.handover_to,
                              p.payload->>'scope' as scope,t.category from work_permits p join permit_templates t on t.id=p.template_id
                       where p.site_id=any($1::uuid[]) and ($2::text is null or p.payload->>'contractorId'=$2) order by p.updated_at desc""",
        [[siteId] if siteId else sites, contractorId],
    )
    for r in rows:
        r["state"] = effective_state(r)
    if status:
        rows = [r for r in rows if r["state"] == status]
    if export:
        allowed = [
            r for r in rows if user.is_officer_plus(r["site_id"]) or user.is_overseer(r["site_id"])
        ]
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                record_type="work_permit",
                changes={"rows": len(allowed)},
            )
        cols = ["case_no", "scope", "state", "revision", "valid_from", "valid_until"]
        return csv_response([cols] + [[r[k] for k in cols] for r in allowed], "permits.csv")
    return JSON(rows, headers=PRIVATE)


@router.post("")
async def new(body: New, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        t = await db.one("select * from permit_templates where id=$1", [body.template_id], c)
        if not t:
            raise not_found()
        site = t["site_id"]
        require_scope(user, site)
        await site_lock(c, site)
        t = await db.one("select * from permit_templates where id=$1", [body.template_id], c)
        roles(user, site, PermitRules.model_validate(t["config"]).performer_roles)
        require_writer(user)
        prior = await db.one(
            "select id,site_id,created_by from work_permits where client_id=$1", [body.client_id], c
        )
        if prior:
            if prior["site_id"] != site or prior["created_by"] != user.id:
                raise conflict("Draft identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if t["status"] != "approved":
            raise conflict("Choose a site-approved template.")
        await scoped_job(c, site, body.job)
        data = body.job.model_dump(mode="json", by_alias=True)
        number = await next_case_no(c, (await get_site(c, site))["code"], "PTW")
        r = await db.one(
            """insert into work_permits(client_id,site_id,case_no,template_id,payload,responsible_id,valid_from,valid_until,public_token,created_by)
                          values($1,$2,$3,$4,$5,$6,$7,$8,$9,$6) returning *""",
            [
                body.client_id,
                site,
                number,
                t["id"],
                data,
                user.id,
                body.job.valid_from,
                body.job.valid_until,
                secrets.token_urlsafe(24),
            ],
            c,
        )
        await c.execute(
            "update work_permits set department_id=sw_department_of($2) where id=$1", r["id"], user.id
        )
        await c.execute(
            "insert into permit_revisions(permit_id,revision,payload,template_id,recorded_by) values($1,1,$2,$3,$4)",
            r["id"],
            data,
            t["id"],
            user.id,
        )
        await event(c, user, r, "create", {})
        return JSON({"id": r["id"], "case_no": number}, headers=PRIVATE)


@router.get("/site-registry/{sid}/{kind}")
async def site_registry(
    sid: str,
    kind: Literal["competencies", "isolations"],
    export: bool = False,
    user: AuthUser = Depends(require_user()),
):
    sid = uuid_param(sid)
    require_scope(user, sid)
    if not (user.is_officer_plus(sid) or user.is_overseer(sid)):
        raise forbidden()
    if kind == "competencies":
        rows = await db.q(
            """select u.employee_code as person,c.skill,c.evidence_ref,c.valid_until,c.issued_at,i.employee_code as issuer
                           from site_competencies c join users u on u.id=c.person_id join users i on i.id=c.issued_by
                           where c.site_id=$1 order by c.valid_until,u.employee_code""",
            [sid],
        )
        keys = ["person", "skill", "evidence_ref", "valid_until", "issued_at", "issuer"]
    else:
        rows = await db.q(
            """select s.tag,s.reason,s.applied_at,a.employee_code as applied_by,s.released_at,r.employee_code as released_by,s.release_record,
                           (select string_agg(distinct p.case_no,', ' order by p.case_no) from permit_isolations h join work_permits p on p.id=h.permit_id
                            where h.isolation_id=s.id and h.handed_back_at is null) as dependent_permits from site_isolations s
                            join users a on a.id=s.applied_by left join users r on r.id=s.released_by where s.site_id=$1 order by s.applied_at desc""",
            [sid],
        )
        keys = [
            "tag",
            "reason",
            "applied_at",
            "applied_by",
            "released_at",
            "released_by",
            "release_record",
            "dependent_permits",
        ]
    if export:
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                site_id=sid,
                record_type=kind,
                changes={"rows": len(rows)},
            )
        return csv_response([keys] + [[r[k] for k in keys] for r in rows], kind + ".csv")
    return JSON({"columns": keys, "rows": rows}, headers=PRIVATE)


@router.get("/{pid}")
async def detail(pid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await permit(c, user, pid)
        if not full_detail(user, r):
            return JSON({"publicOnly": True, "public_token": r["public_token"]}, headers=PRIVATE)
        r["state"] = effective_state(r)
        r["approvals"] = await db.q(
            "select revision,ordinal,approving_role,person_id,at from permit_decisions where permit_id=$1 order by revision,ordinal",
            [pid],
            c,
        )
        r["events"] = await db.q(
            "select revision,version,operation,actor_id,at,detail from permit_events where permit_id=$1 order by version",
            [pid],
            c,
        )
        r["revisions"] = await db.q(
            "select revision,recorded_at from permit_revisions where permit_id=$1 order by revision", [pid], c
        )
        r["myRoles"] = list(user.roles_at(r["site_id"]))
        chain = approval_chain(r, PermitRules.model_validate(r["config"]))
        current = [a for a in r["approvals"] if a["revision"] == r["revision"]]
        r["approvalChain"] = chain
        r["nextApproval"] = chain[len(current)] if len(current) < len(chain) and r["state"] == "submitted" else None
        people = {a["person_id"] for a in r["approvals"]} | set(r["lineApprovers"]) | {e["actor_id"] for e in r["events"] if e["actor_id"]}
        r["names"] = {
            x["id"]: x["name"]
            for x in await db.q(
                f"select u.id,{NAME} as name from users u left join people p on p.id=u.person_id where u.id=any($1::uuid[])",
                [list(people)],
                c,
            )
        }
        r["allowedOperations"] = available_ops(r, user)
        r["isResponsible"] = user.id == r["responsible_id"]
        r["isIncoming"] = user.id == r["handover_to"]
        return JSON(r, headers=PRIVATE)


@router.put("/{pid}/job")
async def edit(pid: str, body: Edit, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await permit(c, user, pid, body.version)
        if r["responsible_id"] != user.id:
            raise forbidden()
        if effective_state(r) in ("active", "closed", "cancelled", "handed_back"):
            raise conflict("Suspend this job before changing a safety-critical condition.")
        if effective_state(r) in ("expired", "suspended"):
            raise conflict(
                "Explicitly open revalidation before editing or extending this permit.",
                key="pilot.revalidate",
            )
        await scoped_job(c, r["site_id"], body.job)
        data = body.job.model_dump(mode="json", by_alias=True)
        await c.execute(
            """update work_permits set payload=$2,valid_from=$3,valid_until=$4,revision=revision+1,state='draft',handover_to=null
                           where id=$1""",
            pid,
            data,
            body.job.valid_from,
            body.job.valid_until,
        )
        await c.execute(
            "insert into permit_revisions(permit_id,revision,payload,template_id,recorded_by) values($1,$2,$3,$4,$5)",
            pid,
            r["revision"] + 1,
            data,
            r["template_id"],
            user.id,
        )
        await event(c, user, r, "edit", {"invalidatedApprovalsOnRevision": r["revision"]})
        return JSON({"revision": r["revision"] + 1, "version": r["version"] + 1}, headers=PRIVATE)


@router.get("/{pid}/revisions/{rev}")
async def copy(pid: str, rev: int, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        p = await permit(c, user, pid)
        if not full_detail(user, p):
            raise forbidden()
        r = await db.one(
            """select r.revision,r.recorded_at,r.payload,t.procedure_ref,t.revision as template_revision,t.library_snapshot
                          from permit_revisions r join permit_templates t on t.id=r.template_id where permit_id=$1 and r.revision=$2""",
            [pid, rev],
            c,
        )
        if not r:
            raise not_found()
        r["approvals"] = await db.q(
            "select ordinal,approving_role,person_id,at from permit_decisions where permit_id=$1 and revision=$2 order by ordinal",
            [pid, rev],
            c,
        )
        r.update(
            {
                "case_no": p["case_no"],
                "generatedAt": datetime.now(timezone.utc),
                "currentState": effective_state(p),
                "currentRevision": p["revision"],
            }
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="export",
            site_id=p["site_id"],
            record_type="work_permit",
            record_id=pid,
            changes={"revision": rev},
        )
        return JSON(r, headers=PRIVATE)


@public.get("/{token}")
async def public_status(token: str):
    if len(token) > 90:
        raise not_found()
    r = await db.one(
        """select p.case_no,p.revision,p.state,p.valid_from,p.valid_until,p.payload->>'publicConditions' as conditions,
                             a.name_i18n as location from work_permits p join areas a on a.id=(p.payload->>'areaId')::uuid where p.public_token=$1""",
        [token],
    )
    if not r:
        raise not_found()
    r.update({"state": effective_state(r), "checkedAt": datetime.now(timezone.utc)})
    return JSON(r, headers={"Cache-Control": "no-store"})


TRANSITIONS = {
    "submit": ({"draft", "returned"}, "submitted"),
    "return": ({"submitted"}, "returned"),
    "authorize": ({"submitted"}, "authorized"),
    "accept": ({"authorized"}, "accepted"),
    "activate": ({"accepted"}, "active"),
    "suspend": ({"active"}, "suspended"),
    "revalidate": ({"suspended", "expired"}, "draft"),
    "hand_back": ({"active", "suspended", "expired"}, "handed_back"),
    "close": ({"handed_back"}, "closed"),
    "cancel": ({"draft", "returned", "submitted", "authorized", "accepted"}, "cancelled"),
    "handover": ({"active"}, "active"),
    "accept_handover": ({"active"}, "active"),
}


def available_ops(row, user):
    rules = PermitRules.model_validate(row["config"])
    site = row["site_id"]
    held = user.roles_at(site)
    responsible = user.id == row["responsible_id"]
    approved = [a for a in row["approvals"] if a["revision"] == row["revision"]]
    chain = approval_chain(row, rules)
    next_role = chain[len(approved)] if len(approved) < len(chain) else None
    actor = bool(held & set(rules.activation_roles))
    performer = responsible and bool(held & set(rules.performer_roles))
    line = may_line_approve(user, row) and not user.is_read_only
    holds = line if next_role == LINE else next_role in held
    checker = holds and not responsible and user.id not in [a["person_id"] for a in approved]
    stopper = actor or line  # the safety officer, or the head of the location or department, may stop the work
    permissions = {
        "submit": performer,
        "accept": performer,
        "hand_back": performer,
        "handover": performer and not row["handover_to"],
        "accept_handover": user.id == row["handover_to"],
        "authorize": checker,
        "return": checker,
        "activate": actor,
        "close": actor,
        "revalidate": actor or responsible,
        "suspend": stopper or responsible,
        "cancel": stopper or responsible,
    }
    return [op for op, (states, _) in TRANSITIONS.items() if row["state"] in states and permissions[op]]


@router.post("/{pid}/transition/{op}")
async def move(pid: str, op: str, body: Move, user: AuthUser = Depends(require_user())):
    if op not in TRANSITIONS:
        raise not_found()
    async with db.tx() as c:
        r = await permit(c, user, pid, body.version)
        states, target = TRANSITIONS[op]
        state = effective_state(r)
        if state not in states:
            raise conflict("This operation is unavailable for the current permit status.", key="pilot.status")
        rules = PermitRules.model_validate(r["config"])
        job = Job.model_validate(r["payload"])
        now = datetime.now(timezone.utc)
        site = r["site_id"]
        responsible = r["responsible_id"] == user.id
        decisions = await db.q(
            "select ordinal,person_id from permit_decisions where permit_id=$1 and revision=$2 order by ordinal",
            [pid, r["revision"]],
            c,
        )
        if op in ("submit", "accept", "handover", "hand_back"):
            if not responsible:
                raise forbidden()
            roles(user, site, rules.performer_roles)
        chain = approval_chain(r, rules)
        if op in ("return", "authorize"):
            if len(decisions) >= len(chain):
                raise conflict("All approvals for this revision have been recorded.")
            if chain[len(decisions)] == LINE:
                if not may_line_approve(user, r):
                    raise forbidden(
                        "This permit first needs the approver named for its location or department, or the plant or project head.",
                        key="pilot.line_approver",
                    )
            else:
                roles(user, site, [chain[len(decisions)]])
            if responsible or any(x["person_id"] == user.id for x in decisions):
                raise forbidden()
        if op in ("activate", "close", "revalidate") and not (op == "revalidate" and responsible):
            roles(user, site, rules.activation_roles)
        if op in ("suspend", "cancel") and not responsible and not may_line_approve(user, r):
            roles(user, site, rules.activation_roles)
        if op in ("return", "suspend", "revalidate", "cancel", "hand_back") and not body.reason.strip():
            raise bad_request("Record the reason or handback evidence.", key="pilot.reason")
        if op == "submit":
            if job.valid_until <= now:
                raise conflict("Choose a future finish time.")
            await scoped_job(c, site, job)
            # Fixed now: a site that has named its permit approvers asks for that approval first.
            r["line_approval"] = bool(
                await c.fetchval("select 1 from permit_approvers where site_id=$1 and ended_at is null limit 1", site)
            )
            await c.execute("update work_permits set line_approval=$2 where id=$1", pid, r["line_approval"])
            chain = approval_chain(r, rules)
        if op in ("authorize", "activate"):
            if not await c.fetchval(
                "select 1 from permit_templates where id=$1 and status='approved'", r["template_id"]
            ):
                raise conflict(
                    "The referenced procedure is no longer approved. Request a permit against the current template."
                )
            await prereqs(c, r, job, rules, now)
        if op == "authorize":
            step = len(decisions)
            await c.execute(
                "insert into permit_decisions(permit_id,revision,ordinal,approving_role,person_id) values($1,$2,$3,$4,$5)",
                pid,
                r["revision"],
                step,
                chain[step],
                user.id,
            )
            if step + 1 < len(chain):
                target = "submitted"
        if op == "accept" and len(decisions) != len(chain):
            raise conflict("The permit is missing current approvals.")
        if op == "activate":
            if not (job.valid_from <= now < job.valid_until) or len(decisions) != len(chain):
                raise conflict("Activation requires current validity and every approval.", key="pilot.fresh")
            # Serialize incompatible starts at this site. Same-area and shared-equipment work are both relevant.
            other = await db.q(
                """select p.payload,t.category,t.config from work_permits p join permit_templates t on p.template_id=t.id
                                 where p.site_id=$1 and p.id<>$2 and p.state in ('active','suspended') and p.valid_until>$3
                                   and p.valid_from<$4 and p.valid_until>$5""",
                [site, pid, now, job.valid_until, job.valid_from],
                c,
            )
            for o in other:
                overlaps = job.area_id == o["payload"]["areaId"] or bool(
                    set(job.asset_ids) & set(o["payload"].get("assetIds", []))
                )
                if overlaps and (
                    o["category"] in rules.incompatible_categories
                    or r["category"] in o["config"]["incompatibleCategories"]
                ):
                    raise conflict(
                        "Incompatible work overlaps this permit's area or equipment.", key="pilot.conflict"
                    )
        if op in ("submit", "activate"):
            for iso in set(job.isolation_ids):
                await c.execute(
                    """insert into permit_isolations(permit_id,isolation_id,revision) values($1,$2,$3)
                                   on conflict(permit_id,isolation_id,revision) do update set handed_back_at=null""",
                    pid,
                    iso,
                    r["revision"],
                )
        if op in ("hand_back", "cancel"):
            await c.execute(
                "update permit_isolations set handed_back_at=now() where permit_id=$1 and handed_back_at is null",
                pid,
            )
        # Revision changes preserve isolation holds until handback. They invalidate every prior approval.
        if op in ("return", "revalidate"):
            await c.execute("update work_permits set revision=revision+1 where id=$1", pid)
            await c.execute(
                "insert into permit_revisions(permit_id,revision,payload,template_id,recorded_by) values($1,$2,$3,$4,$5)",
                pid,
                r["revision"] + 1,
                r["payload"],
                r["template_id"],
                user.id,
            )
        if op == "handover":
            if (
                not body.incoming_id
                or body.incoming_id == user.id
                or r["handover_to"]
                or body.incoming_id not in job.crew
            ):
                raise bad_request("Choose a different crew member for the pending handover.")
            if not await user_has_site(c, body.incoming_id, site) or not (
                await user_roles_at(c, body.incoming_id, site) & set(rules.performer_roles)
            ):
                raise bad_request("The incoming supervisor needs an approved performing role at this site.")
            await c.execute("update work_permits set handover_to=$2 where id=$1", pid, body.incoming_id)
        if op == "accept_handover":
            if r["handover_to"] != user.id:
                raise forbidden()
            roles(user, site, rules.performer_roles)
            await prereqs(c, r, job, rules, now)
            await c.execute(
                "update work_permits set responsible_id=$2,handover_to=null where id=$1", pid, user.id
            )
        if op in ("suspend", "revalidate", "cancel", "hand_back"):
            await c.execute("update work_permits set handover_to=null where id=$1", pid)
        await c.execute("update work_permits set state=$2 where id=$1", pid, target)
        await event(
            c,
            user,
            r,
            op,
            {
                "from": state,
                "to": target,
                "reason": body.reason,
                "by": user.name,
                "outgoing": r["responsible_id"],
                "incoming": body.incoming_id or r["handover_to"],
            },
        )
        # Who has to act next, and who must know that work was stopped and why.
        if op in ("submit", "authorize") and target == "submitted":
            step = len(decisions) + (1 if op == "authorize" else 0)
            org = (await get_site(c, site))["org_id"]
            waiting = (
                r["lineApprovers"] or await users_with_roles(c, site, ["site_head"], org)
                if chain[step] == LINE
                else await users_with_roles(c, site, [chain[step]], org)
            )
            await tell(c, r, [x for x in waiting if x != user.id], "permit_approval_needed", by=user.name)
        elif op == "authorize":
            await tell(c, r, [r["responsible_id"]], "permit_approved", by=user.name)
        elif op in ("return", "suspend", "cancel") and not responsible:
            crew = [r["responsible_id"]] + (list(job.crew) if op != "return" else [])
            await tell(c, r, [x for x in crew if x != user.id], "permit_" + op, by=user.name, reason=body.reason[:300])
        return JSON({"state": target, "version": r["version"] + 1}, headers=PRIVATE)
