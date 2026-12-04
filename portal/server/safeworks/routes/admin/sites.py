"""Admin: sites (with the 3-step setup wizard), areas, assets, site risk matrix and rule set."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request

from ... import db
from ...audit import audit
from ...auth import forget_all
from ...defaults import default_areas
from ...errors import HttpError, bad_request, not_found
from ...http import JSON, json_body, opt_uuid, page_params, uuid_param
from ...rbac import AuthUser
from ...schemas import AreaIn, AssetIn, SiteIn, SiteRuleSetBody, SiteSetupIn, VersionIdBody, parse
from ...security import qr_token
from ...settings import clear_org_cache
from ...views import area as area_view, asset as asset_view, paged, qr_code as qr_view, site as site_view
from ...config import config
from ._common import console_user, csv_body, need_admin, need_people_admin, need_safety_config, need_site_config, need_write, read_csv, scope_sites

router = APIRouter(prefix="/api/v1/admin")


async def _site(site_id: str, user: AuthUser) -> dict:
    s = await db.one("select * from sites where id = $1 and org_id = $2", [site_id, user.org_id])
    if not s or site_id not in user.sites_in_scope() and not user.is_admin:
        raise not_found()
    return s


# ---------- sites ----------

# Each site with what has been set up in it: the people added (logins with a role at the site, and workers listed in
# the directory without a login), the locations, and who administers it. `worker_count` is the planned number of
# employees the main administrator gave the site; the console shows "added of planned".
SITE_SELECT = """select s.*,
    (select count(distinct r.user_id)::int from user_site_roles r join users u on u.id = r.user_id where r.site_id = s.id and u.status = 'active')
      + (select count(*)::int from person_sites ps join people p on p.id = ps.person_id where ps.site_id = s.id and p.deleted_at is null and p.active
           and not exists (select 1 from users u join user_site_roles r on r.user_id = u.id where u.person_id = p.id and r.site_id = s.id and u.status = 'active')) as people_count,
    (select count(*)::int from areas a where a.site_id = s.id and a.deleted_at is null) as area_count
  from sites s"""


async def _site_admins(org_id: str, site_ids: list[str]) -> dict[str, list[dict]]:
    rows = await db.q(
        """select r.site_id, u.id, coalesce(nullif(p.full_name, ''), nullif(u.employee_code, ''), u.email) as name, u.employee_code
             from user_site_roles r join users u on u.id = r.user_id left join people p on p.id = u.person_id
            where u.org_id = $1 and r.role::text = 'site_admin' and r.site_id = any($2::uuid[]) and u.status = 'active' order by name""", [org_id, site_ids])
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["site_id"], []).append({"id": r["id"], "name": r["name"], "employeeCode": r["employee_code"]})
    return out


def _site_out(s: dict, admins: dict[str, list[dict]]) -> dict:
    return {**site_view(s), "peopleCount": s.get("people_count"), "areaCount": s.get("area_count"), "admins": admins.get(s["id"], [])}


@router.get("/sites")
async def list_sites(request: Request, user: AuthUser = Depends(console_user)):
    include_deleted = request.query_params.get("deleted") == "1" and user.is_admin
    rows = await db.q(SITE_SELECT + " where s.org_id = $1 and ($2 or s.deleted_at is null) order by s.code", [user.org_id, include_deleted])
    scope = set(user.sites_in_scope())
    rows = [s for s in rows if user.is_admin or s["id"] in scope]
    admins = await _site_admins(user.org_id, [s["id"] for s in rows])
    return JSON([_site_out(s, admins) for s in rows])


@router.post("/sites")
async def create_site(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(SiteIn, await json_body(request))
    if not inp.code:
        raise bad_request("Site code: 2 to 6 capital letters or digits.", key="err.site_code")
    if not inp.name or not inp.name.en.strip():
        raise bad_request("name: required")
    if await db.one("select 1 from sites where org_id = $1 and code = $2", [user.org_id, inp.code]):
        raise HttpError(409, "This code is already in use.", "conflict", key="err.duplicate_code")
    async with db.tx() as c:
        row = await db.one(
            """insert into sites (org_id, code, name_i18n, address, state, district, lat, lng, geofence_radius_m, industry_code, establishment_type, appropriate_government,
                                  rule_set_code, rule_set_effective_from, risk_matrix_version_id, hazardous_process, working_calendar, worker_count, site_head_user_id, created_by, updated_by)
               values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::text::date,$15,$16,$17,$18,$19,$20,$20) returning *""",
            [user.org_id, inp.code, inp.name.dump(), inp.address, inp.state, inp.district, inp.lat, inp.lng, inp.geofence_radius_m, inp.industry_code, inp.establishment_type,
             inp.appropriate_government, inp.rule_set_code, inp.rule_set_effective_from, inp.risk_matrix_version_id, inp.hazardous_process,
             inp.working_calendar.model_dump(by_alias=True) if inp.working_calendar else {"weeklyOff": [0], "shiftStart": "08:00", "shiftEnd": "17:00"}, inp.worker_count,
             inp.site_head_user_id, user.id], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="site", record_id=row["id"], site_id=row["id"], changes={"code": inp.code, "name": inp.name.dump()})
    forget_all()  # all-sites roles see the new site at once
    return JSON(site_view(row), status_code=201)


@router.get("/sites/{site_id}")
async def get_site(site_id: str, user: AuthUser = Depends(console_user)):
    s = await _site(uuid_param(site_id), user)
    s = await db.one(SITE_SELECT + " where s.id = $1", [s["id"]])
    areas = await db.q("select * from areas where site_id = $1 and deleted_at is null order by sort, code", [s["id"]])
    qrs = await db.q("select * from qr_codes where target_type = 'site' and target_id = $1 and active", [s["id"]])
    out = _site_out(s, await _site_admins(user.org_id, [s["id"]]))
    out["areas"] = [area_view(a) for a in areas]
    out["qrCodes"] = [qr_view({**q, "target_name": s["code"]}, config.public_url) for q in qrs]
    return JSON(out)


@router.put("/sites/{site_id}")
async def update_site(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    """The main administrator edits any site. A site administrator edits the details of their own site; the planned
    number of employees and whether the site is active stay with the main administrator."""
    need_people_admin(user, uuid_param(site_id))
    s = await _site(uuid_param(site_id), user)
    inp = parse(SiteIn, await json_body(request))
    if not user.is_admin:
        inp.worker_count, inp.active = s["worker_count"], s["active"]
    name = inp.name.dump() if inp.name else s["name_i18n"]
    async with db.tx() as c:
        row = await db.one(
            """update sites set name_i18n = $2, address = $3, state = $4, district = $5, lat = $6, lng = $7, geofence_radius_m = $8, industry_code = $9, establishment_type = $10,
                               appropriate_government = $11, hazardous_process = $12, working_calendar = coalesce($13, working_calendar), worker_count = $14, site_head_user_id = $15,
                               active = $16, version = version + 1, updated_at = now(), updated_by = $17 where id = $1 returning *""",
            [s["id"], name, inp.address, inp.state, inp.district, inp.lat, inp.lng, inp.geofence_radius_m, inp.industry_code, inp.establishment_type, inp.appropriate_government,
             inp.hazardous_process, inp.working_calendar.model_dump(by_alias=True) if inp.working_calendar else None, inp.worker_count, inp.site_head_user_id, inp.active, user.id], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="site", record_id=s["id"], site_id=s["id"],
                    changes={k: [s[k], row[k]] for k in ("address", "state", "district", "industry_code", "establishment_type", "active", "worker_count") if s[k] != row[k]})
    return JSON(site_view(row))


@router.delete("/sites/{site_id}")
async def delete_site(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    s = await _site(uuid_param(site_id), user)
    reason = (await json_body(request) or {}).get("reason") or request.query_params.get("reason") or ""
    if not reason:
        raise bad_request("A reason code and text are required.", key="err.reason_required")
    async with db.tx() as c:
        await c.execute("update sites set active = false, deleted_at = now(), deleted_by = $2, delete_reason = $3, version = version + 1, updated_at = now() where id = $1", s["id"], user.id, reason)
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="site", record_id=s["id"], site_id=s["id"], reason=reason)
    forget_all()
    return JSON({"ok": True})


@router.post("/sites/{site_id}/setup")
async def setup_site(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    """The 3-step wizard: industry → default areas → templates/categories enabled and a QR per area (plus one for the site)."""
    need_admin(user)
    s = await _site(uuid_param(site_id), user)
    inp = parse(SiteSetupIn, await json_body(request))
    ind = await db.one("select * from industry_profiles where code = $1", [inp.industry_code])
    if not ind:
        raise bad_request("Unknown industry code.", key="err.industry_unknown")
    posters: list[dict] = []
    async with db.tx() as c:
        est = ind["establishment_types"][0] if ind["establishment_types"] else s["establishment_type"]
        await c.execute("update sites set industry_code = $2, establishment_type = $3, version = version + 1, updated_at = now(), updated_by = $4 where id = $1", s["id"], ind["code"], est, user.id)
        site_areas = []   # every area of the setup (new or already there), each gets a QR
        new_areas = 0
        defaults = default_areas(ind["code"])
        if inp.areas:
            # names chosen in the wizard; a name that matches a default area keeps that area's code, translations and type
            by_name = {d[1]["en"].strip().lower(): d for d in defaults}
            spec, used = [], set()
            for i, n in enumerate(x.strip() for x in inp.areas if x and x.strip()):
                d = by_name.get(n.lower())
                code = d[0] if d and d[0] not in used else f"A{i + 1:02d}"
                used.add(code)
                spec.append((code, d[1] if d else {"en": n}, d[2] if d else "other"))
        else:
            spec = defaults
        for i, (code, name, atype) in enumerate(spec):
            existing = await db.one("select id from areas where site_id = $1 and (code = $2 or name_i18n->>'en' = $3) and deleted_at is null", [s["id"], code, name["en"]], c)
            if existing:
                site_areas.append(existing["id"])
                continue
            row = await db.one("insert into areas (site_id, code, name_i18n, area_type, sort) values ($1, $2, $3, $4, $5) returning id", [s["id"], code, name, atype, i], c)
            site_areas.append(row["id"])
            new_areas += 1
        # categories and templates: the industry profile lists what applies; activate them (they stay available to every site of the org)
        categories_enabled: list[str] = []
        if ind["category_codes"]:
            rows = await db.q("update categories set active = true, updated_at = now() where org_id = $1 and code = any($2::text[]) and deleted_at is null returning code",
                              [user.org_id, list(ind["category_codes"])], c)
            categories_enabled = sorted(r["code"] for r in rows)
        templates_enabled: list[str] = []
        if ind["template_codes"]:
            # a template that lists industries gains this one; a template with no industry list already applies everywhere
            await c.execute(
                """update inspection_templates t set applies_to = jsonb_set(applies_to, '{industries}', (applies_to->'industries') || to_jsonb($3::text)), updated_at = now()
                    where t.org_id = $1 and t.code = any($2::text[]) and t.deleted_at is null
                      and jsonb_typeof(applies_to->'industries') = 'array' and jsonb_array_length(applies_to->'industries') > 0
                      and not (applies_to->'industries') ? $3""", user.org_id, list(ind["template_codes"]), ind["code"])
            rows = await db.q("""select t.code from inspection_templates t join inspection_template_versions v on v.id = t.active_version_id
                                  where t.org_id = $1 and t.code = any($2::text[]) and t.deleted_at is null order by t.code""", [user.org_id, list(ind["template_codes"])], c)
            templates_enabled = [r["code"] for r in rows]
        # QR codes: one for the site, one per area
        async def ensure_qr(target_type: str, target_id: str, label: str) -> dict:
            q = await db.one("select * from qr_codes where target_type = $1 and target_id = $2 and active", [target_type, target_id], c)
            if q:
                return q
            return await db.one("insert into qr_codes (org_id, token, target_type, target_id, label, created_by) values ($1, $2, $3, $4, $5, $6) returning *",
                                [user.org_id, qr_token(), target_type, target_id, label, user.id], c)
        q = await ensure_qr("site", s["id"], s["code"])
        posters.append(qr_view({**q, "target_name": s["code"]}, config.public_url))
        for aid in site_areas:
            a = await db.one("select * from areas where id = $1", [aid], c)
            q = await ensure_qr("area", aid, f"{s['code']} / {a['name_i18n'].get('en', '')}")
            posters.append(qr_view({**q, "target_name": a["name_i18n"].get("en", "")}, config.public_url))
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="site", record_id=s["id"], site_id=s["id"],
                    changes={"setup": True, "industryCode": ind["code"], "areas": len(site_areas), "areasCreated": new_areas, "qrCodes": len(posters)})
    clear_org_cache(user.org_id)
    forget_all()
    site = await db.one("select * from sites where id = $1", [s["id"]])
    return JSON({"site": site_view(site), "areas": [area_view(a) for a in await db.q("select * from areas where site_id = $1 and deleted_at is null order by sort", [s["id"]])],
                 "areasCreated": new_areas, "categoriesEnabled": categories_enabled, "templatesEnabled": templates_enabled, "posters": posters})


@router.post("/sites/{site_id}/risk-matrix")
async def site_matrix(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    need_safety_config(user)
    s = await _site(uuid_param(site_id), user)
    inp = parse(VersionIdBody, await json_body(request))
    v = await db.one("select v.id from risk_matrix_versions v join risk_matrices m on m.id = v.matrix_id where v.id = $1 and m.org_id = $2 and v.status = 'active'", [inp.version_id, user.org_id])
    if not v:
        raise not_found()
    async with db.tx() as c:
        await c.execute("update sites set risk_matrix_version_id = $2, version = version + 1, updated_at = now(), updated_by = $3 where id = $1", s["id"], inp.version_id, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="site", record_id=s["id"], site_id=s["id"], changes={"riskMatrixVersionId": [s["risk_matrix_version_id"], inp.version_id]})
    return JSON(site_view(await db.one("select * from sites where id = $1", [s["id"]])))


@router.post("/sites/{site_id}/rule-set")
async def site_rule_set(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    need_safety_config(user)
    s = await _site(uuid_param(site_id), user)
    inp = parse(SiteRuleSetBody, await json_body(request))
    rs = await db.one("select * from rule_sets where code = $1", [inp.code])
    if not rs:
        raise not_found()
    if rs["status"] == "draft_rule":
        if not rs["reviewed_by"]:  # brief §17.2 test 20: a draft pack cannot be assigned until a reviewer is named
            raise bad_request("A draft rule pack needs a named reviewer before it can be enabled.", key="err.rule_set_draft")
    elif not rs["enabled"]:
        raise bad_request("This rule set is not enabled.", key="err.rule_set_disabled")
    async with db.tx() as c:
        await c.execute("update sites set rule_set_code = $2, rule_set_effective_from = $3::text::date, version = version + 1, updated_at = now(), updated_by = $4 where id = $1",
                        s["id"], inp.code, inp.effective_from, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="site", record_id=s["id"], site_id=s["id"],
                    changes={"ruleSetCode": [s["rule_set_code"], inp.code], "effectiveFrom": inp.effective_from})
    return JSON(site_view(await db.one("select * from sites where id = $1", [s["id"]])))


# ---------- areas ----------

@router.get("/sites/{site_id}/areas")
async def list_areas(site_id: str, user: AuthUser = Depends(console_user)):
    s = await _site(uuid_param(site_id), user)
    rows = await db.q("select * from areas where site_id = $1 and deleted_at is null order by sort, code", [s["id"]])
    return JSON([area_view(a) for a in rows])


@router.post("/sites/{site_id}/areas")
async def create_area(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    s = await _site(uuid_param(site_id), user)
    need_site_config(user, s["id"])
    inp = parse(AreaIn, await json_body(request))
    async with db.tx() as c:
        row = await db.one(
            "insert into areas (site_id, parent_area_id, code, name_i18n, area_type, hazardous_process, owner_user_id, sort) values ($1,$2,$3,$4,$5,$6,$7,$8) returning *",
            [s["id"], inp.parent_area_id, inp.code, inp.name.dump(), inp.area_type, inp.hazardous_process, inp.owner_user_id, inp.sort], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="area", record_id=row["id"], site_id=s["id"], changes={"name": inp.name.dump(), "code": inp.code})
    return JSON(area_view(row), status_code=201)


@router.put("/areas/{area_id}")
async def update_area(area_id: str, request: Request, user: AuthUser = Depends(console_user)):
    a = await db.one("select * from areas where id = $1", [uuid_param(area_id)])
    if not a:
        raise not_found()
    need_site_config(user, a["site_id"])
    inp = parse(AreaIn, await json_body(request))
    async with db.tx() as c:
        row = await db.one(
            """update areas set parent_area_id = $2, code = $3, name_i18n = $4, area_type = $5, hazardous_process = $6, owner_user_id = $7, sort = $8, active = $9,
                               version = version + 1, updated_at = now() where id = $1 returning *""",
            [a["id"], inp.parent_area_id, inp.code, inp.name.dump(), inp.area_type, inp.hazardous_process, inp.owner_user_id, inp.sort, inp.active], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="area", record_id=a["id"], site_id=a["site_id"], changes={"name": [a["name_i18n"], row["name_i18n"]], "active": [a["active"], row["active"]]})
    return JSON(area_view(row))


@router.delete("/areas/{area_id}")
async def delete_area(area_id: str, request: Request, user: AuthUser = Depends(console_user)):
    a = await db.one("select * from areas where id = $1", [uuid_param(area_id)])
    if not a:
        raise not_found()
    need_site_config(user, a["site_id"])
    reason = (await json_body(request) or {}).get("reason") or request.query_params.get("reason") or ""
    async with db.tx() as c:
        await c.execute("update areas set active = false, deleted_at = now(), deleted_by = $2, delete_reason = $3, version = version + 1, updated_at = now() where id = $1", a["id"], user.id, reason)
        await c.execute("update qr_codes set active = false where target_type = 'area' and target_id = $1", a["id"])
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="area", record_id=a["id"], site_id=a["site_id"], reason=reason)
    return JSON({"ok": True})


@router.post("/sites/{site_id}/areas/import")
async def import_areas(site_id: str, request: Request, user: AuthUser = Depends(console_user)):
    s = await _site(uuid_param(site_id), user)
    need_site_config(user, s["id"])
    rows = await read_csv(request, ["code", "name"])
    created = updated = skipped = 0
    errors = []
    valid_types = {"production", "utilities", "store", "yard", "scaffold_zone", "excavation_zone", "substation", "office", "canteen", "gate", "labour_camp", "loading_bay", "other"}
    async with db.tx() as c:
        for i, r in enumerate(rows, start=2):
            code, name = r.get("code", ""), r.get("name", "")
            if not code or not name:
                errors.append({"row": i, "message": "code and name are required"})
                skipped += 1
                continue
            atype = r.get("type") or "other"
            if atype not in valid_types:
                atype = "other"
            parent_id = None
            if r.get("parent"):
                p = await db.one("select id from areas where site_id = $1 and code = $2 and deleted_at is null", [s["id"], r["parent"]], c)
                parent_id = p["id"] if p else None
            existing = await db.one("select id from areas where site_id = $1 and code = $2 and deleted_at is null", [s["id"], code], c)
            name_i18n = {"en": name}
            for lang in ("hi", "ta", "kn"):
                if r.get(f"name_{lang}"):
                    name_i18n[lang] = r[f"name_{lang}"]
            if existing:
                await c.execute("update areas set name_i18n = $2, area_type = $3, parent_area_id = $4, version = version + 1, updated_at = now() where id = $1", existing["id"], name_i18n, atype, parent_id)
                updated += 1
            else:
                await c.execute("insert into areas (site_id, code, name_i18n, area_type, parent_area_id, sort) values ($1,$2,$3,$4,$5,$6)", s["id"], code, name_i18n, atype, parent_id, i)
                created += 1
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="area", record_id="import", site_id=s["id"], changes={"created": created, "updated": updated, "skipped": skipped})
    return JSON({"created": created, "updated": updated, "skipped": skipped, "errors": errors})


# ---------- assets ----------

@router.get("/assets")
async def list_assets(request: Request, user: AuthUser = Depends(console_user)):
    site_id = opt_uuid(request.query_params.get("siteId"))
    sites = scope_sites(user, site_id)
    page, size = page_params(request, 100, 500)
    rows = await db.q(
        """select a.*, (select token from qr_codes q where q.target_type = 'asset' and q.target_id = a.id and q.active order by created_at desc limit 1) as qr_token
             from assets a where a.site_id = any($1::uuid[]) and a.deleted_at is null order by a.tag_no limit $2 offset $3""", [sites, size, (page - 1) * size])
    total = await db.one("select count(*)::int as n from assets where site_id = any($1::uuid[]) and deleted_at is null", [sites])
    return JSON(paged([asset_view(a) for a in rows], total["n"], page, size))


@router.post("/assets")
async def create_asset(request: Request, user: AuthUser = Depends(console_user)):
    inp = parse(AssetIn, await json_body(request))
    if not inp.site_id:
        raise bad_request("Choose the site.", key="err.site_required")
    need_site_config(user, inp.site_id)
    if await db.one("select 1 from assets where site_id = $1 and tag_no = $2", [inp.site_id, inp.tag_no]):
        raise HttpError(409, "This code is already in use.", "conflict", key="err.duplicate_code")
    async with db.tx() as c:
        row = await db.one(
            """insert into assets (org_id, site_id, area_id, asset_class, tag_no, serial_no, make_model, swl_kg, owner_employer_id, status, status_reason, next_exam_due)
               values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::text::date) returning *""",
            [user.org_id, inp.site_id, inp.area_id, inp.asset_class, inp.tag_no, inp.serial_no, inp.make_model, inp.swl_kg, inp.owner_employer_id, inp.status, inp.status_reason, inp.next_exam_due], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="asset", record_id=row["id"], site_id=inp.site_id, changes={"tagNo": inp.tag_no, "assetClass": inp.asset_class})
    return JSON(asset_view(row), status_code=201)


@router.put("/assets/{asset_id}")
async def update_asset(asset_id: str, request: Request, user: AuthUser = Depends(console_user)):
    a = await db.one("select * from assets where id = $1", [uuid_param(asset_id)])
    if not a:
        raise not_found()
    need_site_config(user, a["site_id"])
    inp = parse(AssetIn, await json_body(request))
    async with db.tx() as c:
        row = await db.one(
            """update assets set area_id = $2, asset_class = $3, tag_no = $4, serial_no = $5, make_model = $6, swl_kg = $7, owner_employer_id = $8, status = $9, status_reason = $10,
                                next_exam_due = $11::text::date, version = version + 1, updated_at = now() where id = $1 returning *""",
            [a["id"], inp.area_id, inp.asset_class, inp.tag_no, inp.serial_no, inp.make_model, inp.swl_kg, inp.owner_employer_id, inp.status, inp.status_reason, inp.next_exam_due], c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="asset", record_id=a["id"], site_id=a["site_id"],
                    changes={k: [a[k], row[k]] for k in ("tag_no", "status", "status_reason", "asset_class") if a[k] != row[k]})
    return JSON(asset_view(row))


@router.delete("/assets/{asset_id}")
async def delete_asset(asset_id: str, request: Request, user: AuthUser = Depends(console_user)):
    a = await db.one("select * from assets where id = $1", [uuid_param(asset_id)])
    if not a:
        raise not_found()
    need_site_config(user, a["site_id"])
    reason = (await json_body(request) or {}).get("reason") or request.query_params.get("reason") or ""
    async with db.tx() as c:
        await c.execute("update assets set status = 'retired', deleted_at = now(), deleted_by = $2, delete_reason = $3, version = version + 1, updated_at = now() where id = $1", a["id"], user.id, reason)
        await c.execute("update qr_codes set active = false where target_type = 'asset' and target_id = $1", a["id"])
        await audit(c, org_id=user.org_id, actor=user, action="delete", record_type="asset", record_id=a["id"], site_id=a["site_id"], reason=reason)
    return JSON({"ok": True})


@router.post("/assets/import")
async def import_assets(request: Request, user: AuthUser = Depends(console_user)):
    need_write(user)
    text, fields = await csv_body(request)
    # the console imports into the site on screen: `siteId` in the body stands for a missing site_code column
    default_site = None
    if fields.get("siteId"):
        default_site = await db.one("select id, code from sites where id = $1 and org_id = $2 and deleted_at is null", [uuid_param(str(fields["siteId"])), user.org_id])
        if not default_site or not user.in_scope(default_site["id"]):
            raise not_found()
    rows = await read_csv(request, ["tag_no", "asset_class"] if default_site else ["site_code", "tag_no", "asset_class"], text)
    created = updated = skipped = 0
    errors = []
    classes = {"lifting_appliance", "lifting_gear", "pressure_plant", "boiler", "extinguisher", "first_aid_box", "ladder", "scaffold", "harness", "earth_pit", "insulating_mat", "rcd", "earth_moving", "vehicle", "machine", "other", "hydrant", "hose_reel", "fire_alarm", "smoke_detector", "sprinkler", "fire_pump", "emergency_light", "fire_exit", "assembly_point"}
    async with db.tx() as c:
        for i, r in enumerate(rows, start=2):
            code = (r.get("site_code") or (default_site["code"] if default_site else "")).upper()
            site = await db.one("select id from sites where org_id = $1 and code = $2 and deleted_at is null", [user.org_id, code], c)
            if not site or not (user.is_admin or user.is_hse or user.is_officer_plus(site["id"])):
                errors.append({"row": i, "message": f"unknown site {r.get('site_code')}"})
                skipped += 1
                continue
            if not r.get("tag_no") or r.get("asset_class") not in classes:
                errors.append({"row": i, "message": "tag_no and a valid asset_class are required"})
                skipped += 1
                continue
            area_id = None
            if r.get("area_code"):
                ar = await db.one("select id from areas where site_id = $1 and code = $2 and deleted_at is null", [site["id"], r["area_code"]], c)
                area_id = ar["id"] if ar else None
            try:
                swl = float(r["swl_kg"]) if r.get("swl_kg") else None
                exam = date.fromisoformat(r["next_exam_due"]) if r.get("next_exam_due") else None
            except ValueError:
                errors.append({"row": i, "message": "swl_kg must be a number and next_exam_due a date (YYYY-MM-DD)"})
                skipped += 1
                continue
            existing = await db.one("select id from assets where site_id = $1 and tag_no = $2", [site["id"], r["tag_no"]], c)
            if existing:
                await c.execute("""update assets set asset_class = $2, serial_no = $3, make_model = $4, swl_kg = $5, area_id = coalesce($6, area_id), next_exam_due = coalesce($7, next_exam_due),
                                          deleted_at = null, version = version + 1, updated_at = now() where id = $1""",
                                existing["id"], r["asset_class"], r.get("serial_no", ""), r.get("make_model", ""), swl, area_id, exam)
                updated += 1
            else:
                await c.execute("insert into assets (org_id, site_id, area_id, asset_class, tag_no, serial_no, make_model, swl_kg, next_exam_due) values ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
                                user.org_id, site["id"], area_id, r["asset_class"], r["tag_no"], r.get("serial_no", ""), r.get("make_model", ""), swl, exam)
                created += 1
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="asset", record_id="import", changes={"created": created, "updated": updated, "skipped": skipped})
    return JSON({"created": created, "updated": updated, "skipped": skipped, "errors": errors})


