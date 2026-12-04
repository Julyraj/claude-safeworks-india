"""ESG workspace for a site: metrics with their definition, figures per reporting period, review, approval and restatement.

A figure is either added up from the site's own records (water readings, plant volumes, waste entries and manifests,
trees, environmental exceptions) or entered by its owner with a reference or document. Each figure says whether it
is measured, estimated, missing or zero; a missing figure has no number.

Three different people act on a period: the figure's owner enters or refreshes it, the period's named reviewer checks
it against its source, and a site head who did neither approves the period. Approval freezes a copy. A later change
is a restatement: the period is reopened with a reason, reviewed and approved again as the next version, and every
earlier version stays retrievable.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from . import trees, water
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1/esg")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
KEY = Literal["water_withdrawal", "water_reused", "water_discharged", "waste_generated", "waste_dispatched", "tree_survival", "env_exceedances"]
ZERO = Decimal(0)


class Metric(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,24}$")
    name: Str200 = Field(min_length=2)
    pillar: Literal["environmental", "social", "governance"]
    unit: Str200 = Field(min_length=1)
    definition: Str2000 = Field(min_length=1)
    boundary: Str2000 = Field(min_length=1)
    method: Str2000 = Field(min_length=1)
    computed_key: KEY | None = None
    framework_ref: Str200 = ""
    owner_user_id: UuidStr


class Period(In):
    client_id: UuidStr
    site_id: UuidStr
    period_from: date
    period_to: date
    reviewer_user_id: UuidStr


class Revision(In):
    revision: int = Field(ge=1)


class Entered(Revision):
    qualifier: Literal["measured", "estimated", "missing", "zero"]
    value: Decimal | None = None
    note: Str2000 = ""
    reference: Str200 = ""
    document: EvidenceFile | None = None


class Review(Revision):
    outcome: Literal["verified", "returned"]
    note: Str2000 = ""


class Restate(Revision):
    reason: Str2000 = Field(min_length=1)


# ---------------------------------------------------------------- figures added up from the records
async def compute(conn, site_id: str, key: str, a: date, b: date) -> tuple[Decimal | None, str, dict]:
    """The figure for a period, how good it is, and the entries it comes from."""
    def done(value, rows, estimated=False, **more):
        return value, "estimated" if estimated else "zero" if value == 0 else "measured", {"rows": rows, **more}

    if key == "water_withdrawal":
        bal = await water.balance(conn, site_id, a, b)
        parts = [p for p in bal["meters"] if p["role"] in water.WITHDRAWAL]
        rows = [{"type": "water_reading", "id": e["id"], "meterId": p["id"], "meter": p["code"], "on": e["reading_on"], "entry": e["kind"], "reading": e["value"],
                 "volume": e["volume"], "flag": e["flag"], "by": e["entered_by"]} for p in parts for e in p["entries"]]
        gaps = [{"meter": p["code"], "gap": g} for p in parts for g in p["gaps"]]
        if not parts or gaps:
            return None, "missing", {"rows": rows, "gaps": gaps, "noSource": not parts}
        return done(bal["withdrawal"], rows, any(p["estimated"] for p in parts), bySource=bal["bySource"])
    if key in ("water_reused", "water_discharged"):
        stream = "reuse" if key == "water_reused" else "discharge"
        flows = await db.q(
            f"""select f.id,t.code as plant,f.flow_date,f.volume_kl,f.qualifier,f.revision,{NAME} as by from plant_flows f join treatment_plants t on t.id=f.plant_id
                  join users u on u.id=f.entered_by left join people p on p.id=u.person_id
                 where t.site_id=$1 and f.stream=$2 and f.superseded_at is null and f.flow_date between $3 and $4 order by f.flow_date,t.code""",
            [site_id, stream, a, b], conn)
        rows = [{"type": "plant_flow", "id": f["id"], "plant": f["plant"], "on": f["flow_date"], "volume": f["volume_kl"], "flag": f["qualifier"], "revision": f["revision"],
                 "by": f["by"]} for f in flows]
        total, estimated, gaps = sum((f["volume_kl"] or ZERO for f in flows), ZERO), any(f["qualifier"] == "estimated" for f in flows), []
        if key == "water_discharged":
            bal = await water.balance(conn, site_id, a, b)
            parts = [p for p in bal["meters"] if p["role"] == "discharge"]
            rows += [{"type": "water_reading", "id": e["id"], "meterId": p["id"], "meter": p["code"], "on": e["reading_on"], "entry": e["kind"], "reading": e["value"],
                      "volume": e["volume"], "flag": e["flag"], "by": e["entered_by"]} for p in parts for e in p["entries"]]
            total += sum((p["total"] for p in parts), ZERO)
            estimated = estimated or any(p["estimated"] for p in parts)
            gaps = [{"meter": p["code"], "gap": g} for p in parts for g in p["gaps"]]
        gaps += [{"plant": f["plant"], "gap": "missing_day", "on": f["flow_date"]} for f in flows if f["qualifier"] == "missing"]
        if not rows or gaps:
            return None, "missing", {"rows": rows, "gaps": gaps, "noSource": not rows}
        return done(total, rows, estimated)
    if key == "waste_generated":
        entries = await db.q(
            f"""select e.id,w.id as stream_id,w.code as stream,w.category,e.generated_on,e.quantity,{NAME} as by from waste_entries e
                  join waste_streams w on w.id=e.stream_id join users u on u.id=e.entered_by left join people p on p.id=u.person_id
                 where w.site_id=$1 and w.unit='kg' and e.voided_at is null and e.generated_on between $2 and $3 order by e.generated_on,w.code""", [site_id, a, b], conn)
        streams = await db.q("select code,unit from waste_streams where site_id=$1 order by code", [site_id], conn)
        if not any(s["unit"] == "kg" for s in streams):
            return None, "missing", {"rows": [], "noSource": True}
        rows = [{"type": "waste_entry", "id": e["id"], "streamId": e["stream_id"], "stream": e["stream"], "category": e["category"], "on": e["generated_on"],
                 "quantity": e["quantity"], "by": e["by"]} for e in entries]
        return done(sum((e["quantity"] for e in entries), ZERO), rows, notCounted=[s["code"] for s in streams if s["unit"] != "kg"])
    if key == "waste_dispatched":
        sent = await db.q(
            """select m.id,m.case_no,w.code as stream,m.dispatched_on,m.quantity,m.facility,m.route,m.status,m.received_quantity from waste_manifests m
                 join waste_streams w on w.id=m.stream_id where m.site_id=$1 and w.unit='kg' and m.dispatched_on between $2 and $3 order by m.dispatched_on""",
            [site_id, a, b], conn)
        rows = [{"type": "waste_manifest", "id": m["id"], "caseNo": m["case_no"], "stream": m["stream"], "on": m["dispatched_on"], "quantity": m["quantity"],
                 "facility": m["facility"], "route": m["route"], "status": m["status"], "received": m["received_quantity"]} for m in sent]
        # a load without the facility's receipt is not yet confirmed, so the figure is an estimate until every receipt is in
        return done(sum((m["quantity"] for m in sent), ZERO), rows, any(m["status"] == "dispatched" for m in sent))
    if key == "tree_survival":
        cohorts = [k for k in (await trees.reconcile(conn, site_id, a, b))["cohorts"] if k["kind"] == "planting" and k["planted"]]
        if not cohorts:
            return None, "missing", {"rows": [], "noSource": True}
        planted, alive = sum(k["planted"] for k in cohorts), sum(k["alive"] for k in cohorts)
        rows = [{"type": "tree_cohort", "id": k["id"], "cohort": k["code"], "plantedOn": k["planted_on"], "planted": k["planted"], "alive": k["alive"],
                 "survival": k["survival"], "replacementsNotCounted": k["replacements_planted"]} for k in cohorts]
        return round(Decimal(100 * alive) / planted, 1), "measured", {"rows": rows, "planted": planted, "alive": alive}
    cases = await db.q(
        f"""select id,case_no,status,(detected_at at time zone '{db.TZ.key}')::date as on_date from env_exceptions
             where site_id=$1 and kind='exceedance' and (detected_at at time zone '{db.TZ.key}')::date between $2 and $3 order by detected_at""", [site_id, a, b], conn)
    return done(Decimal(len(cases)), [{"type": "env_exception", "id": k["id"], "caseNo": k["case_no"], "on": k["on_date"], "status": k["status"]} for k in cases])


# ---------------------------------------------------------------- access and loading
def wide(user: AuthUser, site_id: str) -> bool:
    return site_id in view_sites(user)


async def period_at(conn, user: AuthUser, pid: str, revision: int | None = None) -> dict:
    row = await db.one(
        f"""select g.*,s.code as site_code,{NAME} as reviewer from esg_periods g join sites s on s.id=g.site_id
              join users u on u.id=g.reviewer_user_id left join people p on p.id=u.person_id where g.id=$1 and g.org_id=$2"""
        + (" for update of g" if revision is not None else ""), [uuid_param(pid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if not (wide(user, row["site_id"]) or row["reviewer_user_id"] == user.id or await db._db(conn).fetchval(
            "select 1 from esg_figures f join esg_metrics m on m.id=f.metric_id where f.period_id=$1 and m.owner_user_id=$2 limit 1", row["id"], user.id)):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The period was updated. Reload the current revision.")
    return row


FIGURES = f"""select f.id,f.metric_id,f.value,f.qualifier,f.note,f.reference,f.document->>'name' as document_name,f.document->>'sha256' as document_sha256,f.source,
                     f.entered_by,f.entered_at,f.reviewed_by,f.reviewed_at,f.review_note,m.code,m.name,m.pillar,m.unit,m.definition,m.boundary,m.method,m.source as kind,
                     m.computed_key,m.framework_ref,m.owner_user_id,{NAME} as owner,
                     (select {NAME} from users u left join people p on p.id=u.person_id where u.id=f.entered_by) as entered_name,
                     (select {NAME} from users u left join people p on p.id=u.person_id where u.id=f.reviewed_by) as reviewed_name
                from esg_figures f join esg_metrics m on m.id=f.metric_id join users u on u.id=m.owner_user_id left join people p on p.id=u.person_id
               where f.period_id=$1 order by m.pillar,m.code"""


def same(a, b) -> bool:
    return (a is None) == (b is None) and (a is None or Decimal(str(a)) == Decimal(str(b)))


async def detail(conn, user: AuthUser, pid: str) -> dict:
    row = await period_at(conn, user, pid)
    site, writer = row["site_id"], not user.is_read_only
    editable = row["status"] in ("open", "restating")
    figures = await db.q(FIGURES, [row["id"]], conn)
    versions = await db.q(
        f"""select v.version,v.kind,v.reason,v.approved_at,{NAME} as approved_by from esg_versions v join users u on u.id=v.approved_by
              left join people p on p.id=u.person_id where v.period_id=$1 order by v.version desc""", [row["id"]], conn)
    approved = {}
    if row["version"]:
        snap = await db._db(conn).fetchval("select snapshot from esg_versions where period_id=$1 and version=$2", row["id"], row["version"])
        approved = {f["metricId"]: f for f in snap["figures"]}
    for f in figures:
        mine = f["owner_user_id"] == user.id or user.is_officer_plus(site)
        f["canEnter"] = writer and editable and mine
        f["canReview"] = writer and editable and row["reviewer_user_id"] == user.id and f["entered_by"] is not None and f["reviewed_by"] is None and f["entered_by"] != user.id
        was = approved.get(str(f["metric_id"]))
        f["approvedValue"], f["approvedQualifier"] = (was["value"], was["qualifier"]) if was else (None, None)
        f["changedSinceApproval"] = bool(was) and not (same(was["value"], f["value"]) and was["qualifier"] == f["qualifier"])
        # for an approved period, say when the records behind a figure no longer add up to what was approved
        f["currentValue"] = f["currentQualifier"] = None
        f["drift"] = False
        if row["status"] == "approved" and f["computed_key"]:
            value, qualifier, _ = await compute(conn, site, f["computed_key"], row["period_from"], row["period_to"])
            f["currentValue"], f["currentQualifier"] = value, qualifier
            f["drift"] = not (same(value, f["value"]) and qualifier == f["qualifier"])
    row["figures"], row["versions"] = figures, versions
    entered_by_me = any(f["entered_by"] == user.id for f in figures)
    ready = all(f["entered_by"] and f["reviewed_by"] for f in figures) and bool(figures)
    row["ready"] = ready
    row["canApprove"] = writer and editable and ready and user.is_site_head(site) and user.id != row["reviewer_user_id"] and not entered_by_me
    row["canRestate"] = writer and row["status"] == "approved" and user.is_officer_plus(site)
    return row


async def touch(conn, user: AuthUser, row: dict, event: str, changes: dict, reason: str = "", action: str = "update") -> None:
    await conn.execute("update esg_periods set revision=revision+1 where id=$1", row["id"])
    await audit(conn, org_id=user.org_id, actor=user, action=action, site_id=row["site_id"], record_type="esg_period", record_id=row["id"],
                changes={"caseNo": row["case_no"], "event": event, **changes}, reason=reason)


# ---------------------------------------------------------------- metrics and periods
@router.get("")
async def workspace(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    seen = view_sites(user)
    periods = await db.q(
        f"""select g.id,g.case_no,g.site_id,s.code as site_code,g.period_from,g.period_to,g.status,g.version,{NAME} as reviewer,
                   (select count(*) from esg_figures f where f.period_id=g.id)::int as figures,
                   (select count(*) from esg_figures f where f.period_id=g.id and f.entered_by is null)::int as to_enter,
                   (select count(*) from esg_figures f where f.period_id=g.id and f.entered_by is not null and f.reviewed_by is null)::int as to_review,
                   g.reviewer_user_id=$3 as reviewer_is_me
              from esg_periods g join sites s on s.id=g.site_id join users u on u.id=g.reviewer_user_id left join people p on p.id=u.person_id
             where g.org_id=$1 and g.site_id=any($4::uuid[]) and ($5::uuid is null or g.site_id=$5)
               and (g.site_id=any($2::uuid[]) or g.reviewer_user_id=$3
                    or exists(select 1 from esg_figures f join esg_metrics m on m.id=f.metric_id where f.period_id=g.id and m.owner_user_id=$3))
             order by g.period_from desc,s.code limit 200""", [user.org_id, seen, user.id, sites, siteId])
    metrics = await db.q(
        f"""select m.id,m.site_id,s.code as site_code,m.code,m.name,m.pillar,m.unit,m.definition,m.boundary,m.method,m.source,m.computed_key,m.framework_ref,m.status,
                   {NAME} as owner from esg_metrics m join sites s on s.id=m.site_id join users u on u.id=m.owner_user_id left join people p on p.id=u.person_id
             where m.org_id=$1 and m.site_id=any($2::uuid[]) and ($3::uuid is null or m.site_id=$3) order by s.code,m.pillar,m.code""", [user.org_id, seen, siteId])
    return JSON({"periods": periods, "metrics": metrics, "sites": seen, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    require_officer(user, site_id)
    return JSON({"people": await db.q(
        f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
             where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
               and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site_id])}, headers=PRIVATE)


@router.post("/metrics")
async def add_metric(body: Metric, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        if await c.fetchval("select 1 from esg_metrics where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A metric with this code already exists at the site.")
        if not await user_has_site(c, body.owner_user_id, body.site_id):
            raise bad_request("Choose an owner who works at this site.")
        row = await db.one(
            """insert into esg_metrics(org_id,site_id,code,name,pillar,unit,definition,boundary,method,source,computed_key,framework_ref,owner_user_id,created_by)
               values($1,$2,upper($3),$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id""",
            [user.org_id, body.site_id, body.code, body.name, body.pillar, body.unit, body.definition, body.boundary, body.method,
             "computed" if body.computed_key else "entered", body.computed_key, body.framework_ref, body.owner_user_id, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="esg_metric", record_id=row["id"],
                    changes={"code": body.code.upper(), "unit": body.unit, "computedKey": body.computed_key, "ownerUserId": body.owner_user_id})
        return JSON(row, headers=PRIVATE)


@router.post("/metrics/{mid}/retire")
async def retire_metric(mid: str, user: AuthUser = Depends(require_user())):
    """Stop reporting a metric. Periods that already hold its figure keep it; new periods leave it out."""
    require_writer(user)
    async with db.tx() as c:
        m = await db.one("select id,site_id,code,status from esg_metrics where id=$1 and org_id=$2 for update", [uuid_param(mid), user.org_id], c)
        if not m:
            raise not_found()
        require_scope(user, m["site_id"])
        require_officer(user, m["site_id"])
        if m["status"] != "active":
            raise conflict("This metric is already retired.")
        await c.execute("update esg_metrics set status='retired' where id=$1", m["id"])
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=m["site_id"], record_type="esg_metric", record_id=m["id"],
                    changes={"code": m["code"], "status": "retired"})
        return JSON({"id": m["id"], "status": "retired"}, headers=PRIVATE)


@router.post("/periods")
async def open_period(body: Period, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    if body.period_to < body.period_from or body.period_to >= db.to_date(db.local_date()):
        raise bad_request("A reporting period has ended: its last day is before today and on or after its first day.")
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from esg_periods where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The period identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        if await c.fetchval("select 1 from esg_periods where site_id=$1 and period_from<=$3 and period_to>=$2", body.site_id, body.period_from, body.period_to):
            raise conflict("This period overlaps one that already exists for the site.")
        if not await user_has_site(c, body.reviewer_user_id, body.site_id):
            raise bad_request("Choose a reviewer who works at this site.")
        metrics = await db.q("select id from esg_metrics where site_id=$1 and status='active'", [body.site_id], c)
        if not metrics:
            raise conflict("Add the site's metrics before opening a period.")
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "esg")
        row = await db.one(
            "insert into esg_periods(client_id,org_id,site_id,case_no,period_from,period_to,reviewer_user_id,opened_by) values($1,$2,$3,$4,$5,$6,$7,$8) returning id,case_no",
            [body.client_id, user.org_id, body.site_id, case_no, body.period_from, body.period_to, body.reviewer_user_id, user.id], c)
        await c.executemany("insert into esg_figures(period_id,metric_id) values($1,$2)", [(row["id"], m["id"]) for m in metrics])
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="esg_period", record_id=row["id"],
                    changes={"caseNo": case_no, "from": body.period_from, "to": body.period_to, "reviewerUserId": body.reviewer_user_id, "metrics": len(metrics)})
        await notify(c, org_id=user.org_id, recipients=[body.reviewer_user_id], event_type="esg_review", record_type="esg_period", record_id=row["id"], key="esg_review",
                     params={"caseNo": case_no, "from": body.period_from.isoformat(), "to": body.period_to.isoformat()}, link=f"/esg/{row['id']}", exclude=[user.id])
        return JSON(row, headers=PRIVATE)


@router.get("/periods/{pid}")
async def period(pid: str, export: bool = False, user: AuthUser = Depends(require_user())):
    row = await detail(None, user, pid)
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="esg_period", record_id=row["id"], changes={"version": row["version"]})
        cols = ["code", "name", "pillar", "unit", "value", "qualifier", "kind", "owner", "entered_name", "reviewed_name", "reference", "document_sha256", "note",
                "approvedValue", "approvedQualifier", "framework_ref"]
        return csv_response([cols] + [[f[k] for k in cols] for f in row["figures"]], f"esg-{row['case_no']}.csv")
    return JSON(row, headers=PRIVATE)


@router.get("/periods/{pid}/versions/{version}")
async def version(pid: str, version: int, user: AuthUser = Depends(require_user())):
    row = await period_at(None, user, pid)
    v = await db.one(
        f"""select v.version,v.kind,v.reason,v.approved_at,v.snapshot,{NAME} as approved_by from esg_versions v join users u on u.id=v.approved_by
              left join people p on p.id=u.person_id where v.period_id=$1 and v.version=$2""", [row["id"], version])
    if not v:
        raise not_found()
    return JSON({**v, "case_no": row["case_no"], "site_code": row["site_code"]}, headers=PRIVATE)


async def figure_for(conn, user: AuthUser, pid: str, fid: str, revision: int) -> tuple[dict, dict]:
    require_writer(user)
    row = await period_at(conn, user, pid, revision)
    if row["status"] == "approved":
        raise conflict("This period is approved. Start a restatement to change a figure.")
    f = await db.one(
        """select f.*,m.code,m.source as kind,m.computed_key,m.owner_user_id from esg_figures f join esg_metrics m on m.id=f.metric_id
            where f.id=$1 and f.period_id=$2 for update of f""", [uuid_param(fid), row["id"]], conn)
    if not f:
        raise not_found()
    return row, f


def owner(user: AuthUser, row: dict, f: dict) -> None:
    if not (f["owner_user_id"] == user.id or user.is_officer_plus(row["site_id"])):
        raise forbidden("The metric's owner or a site officer enters this figure.")


@router.post("/periods/{pid}/figures/{fid}/refresh")
async def refresh(pid: str, fid: str, body: Revision, user: AuthUser = Depends(require_user())):
    """Add a computed figure up again from the records. A changed figure needs a fresh review."""
    async with db.tx() as c:
        row, f = await figure_for(c, user, pid, fid, body.revision)
        owner(user, row, f)
        if f["kind"] != "computed":
            raise bad_request("This figure is entered by its owner.")
        value, qualifier, source = await compute(c, row["site_id"], f["computed_key"], row["period_from"], row["period_to"])
        changed = f["entered_by"] is None or not (same(value, f["value"]) and qualifier == f["qualifier"])
        await c.execute(
            """update esg_figures set value=$2,qualifier=$3,source=$4,entered_by=case when $5 then $6 else entered_by end,
                      entered_at=case when $5 then now() else entered_at end,reviewed_by=case when $5 then null else reviewed_by end,
                      reviewed_at=case when $5 then null else reviewed_at end,review_note=case when $5 then '' else review_note end where id=$1""",
            f["id"], value, qualifier, source, changed, user.id)
        await touch(c, user, row, "figure_refreshed", {"metric": f["code"], "value": value, "qualifier": qualifier, "was": f["value"], "changed": changed})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/periods/{pid}/figures/{fid}")
async def enter(pid: str, fid: str, body: Entered, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row, f = await figure_for(c, user, pid, fid, body.revision)
        owner(user, row, f)
        if f["kind"] != "entered":
            raise bad_request("This figure is added up from the site's records. Refresh it instead.")
        if (body.qualifier == "missing") != (body.value is None) or (body.qualifier == "zero" and body.value != 0):
            raise bad_request("A missing figure has no number, a zero figure is 0, and a measured or estimated figure has its number.")
        if body.qualifier in ("missing", "estimated") and not body.note:
            raise bad_request("Say why the figure is missing or how it was estimated.")
        if body.qualifier in ("measured", "zero") and not (body.reference or body.document or f["document"]):
            raise bad_request("Give the source of the figure: a reference number or the document.")
        doc = body.document.verified() if body.document else f["document"]
        await c.execute(
            """update esg_figures set value=$2,qualifier=$3,note=$4,reference=$5,document=$6,entered_by=$7,entered_at=now(),reviewed_by=null,reviewed_at=null,
                      review_note='' where id=$1""", f["id"], body.value, body.qualifier, body.note, body.reference, doc, user.id)
        await touch(c, user, row, "figure_entered", {"metric": f["code"], "value": body.value, "qualifier": body.qualifier, "was": f["value"],
                                                    "sha256": doc["sha256"] if doc else None}, body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/periods/{pid}/figures/{fid}/review")
async def review(pid: str, fid: str, body: Review, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row, f = await figure_for(c, user, pid, fid, body.revision)
        if row["reviewer_user_id"] != user.id:
            raise forbidden("Only the period's named reviewer checks its figures.")
        if f["entered_by"] is None:
            raise conflict("This figure has not been entered yet.")
        if f["entered_by"] == user.id:
            raise forbidden("A different person from the one who entered the figure reviews it.")
        if f["reviewed_by"]:
            raise conflict("This figure is already reviewed.")
        if body.outcome == "returned":
            if not body.note:
                raise bad_request("Say what the owner has to correct.")
            await c.execute("update esg_figures set entered_by=null,entered_at=null,review_note=$2 where id=$1", f["id"], body.note)
            await notify(c, org_id=user.org_id, recipients=[f["owner_user_id"]], event_type="esg_returned", record_type="esg_period", record_id=row["id"], key="esg_returned",
                         params={"caseNo": row["case_no"], "metric": f["code"], "note": body.note[:200]}, link=f"/esg/{row['id']}", exclude=[user.id])
        else:
            await c.execute("update esg_figures set reviewed_by=$2,reviewed_at=now(),review_note=$3 where id=$1", f["id"], user.id, body.note)
        await touch(c, user, row, "figure_" + body.outcome, {"metric": f["code"], "value": f["value"], "qualifier": f["qualifier"]}, body.note, "transition")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/periods/{pid}/figures/{fid}/document")
async def figure_document(pid: str, fid: str, user: AuthUser = Depends(require_user())):
    row = await period_at(None, user, pid)
    doc = await db._db(None).fetchval("select document from esg_figures where id=$1 and period_id=$2", uuid_param(fid), row["id"])
    if not doc:
        raise not_found()
    return download_file(doc)


@router.post("/periods/{pid}/approve")
async def approve(pid: str, body: Revision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await period_at(c, user, pid, body.revision)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["status"] == "approved":
            raise conflict("This period is already approved.")
        figures = await db.q(FIGURES, [row["id"]], c)
        if user.id == row["reviewer_user_id"] or any(f["entered_by"] == user.id for f in figures):
            raise forbidden("The period is approved by someone who neither entered nor reviewed its figures.")
        if not figures or not all(f["entered_by"] and f["reviewed_by"] for f in figures):
            raise conflict("Every figure must be entered (or marked missing with its reason) and reviewed before the period is approved.")
        if row["version"]:
            was = {f["metricId"]: f for f in (await c.fetchval("select snapshot from esg_versions where period_id=$1 and version=$2", row["id"], row["version"]))["figures"]}
            if all(str(f["metric_id"]) in was and same(was[str(f["metric_id"])]["value"], f["value"]) and was[str(f["metric_id"])]["qualifier"] == f["qualifier"] for f in figures):
                raise conflict("No figure differs from the approved version, so there is nothing to restate.")
        number = row["version"] + 1
        kind = "restatement" if row["version"] else "approval"
        snapshot = {
            "caseNo": row["case_no"], "site": row["site_code"], "from": row["period_from"], "to": row["period_to"], "version": number, "kind": kind,
            "reason": row["restate_reason"], "reviewer": row["reviewer"],
            "figures": [{"metricId": f["metric_id"], "code": f["code"], "name": f["name"], "pillar": f["pillar"], "unit": f["unit"], "definition": f["definition"],
                         "boundary": f["boundary"], "method": f["method"], "kind": f["kind"], "computedKey": f["computed_key"], "frameworkRef": f["framework_ref"],
                         "value": f["value"], "qualifier": f["qualifier"], "note": f["note"], "reference": f["reference"], "documentName": f["document_name"],
                         "documentSha256": f["document_sha256"], "source": f["source"], "owner": f["owner"], "enteredBy": f["entered_name"], "enteredAt": f["entered_at"],
                         "reviewedBy": f["reviewed_name"], "reviewedAt": f["reviewed_at"], "reviewNote": f["review_note"]} for f in figures],
        }
        await c.execute("insert into esg_versions(period_id,version,kind,reason,snapshot,approved_by) values($1,$2,$3,$4,$5,$6)",
                        row["id"], number, kind, row["restate_reason"], snapshot, user.id)
        await c.execute("update esg_periods set status='approved',version=$2,restate_reason='' where id=$1", row["id"], number)
        await touch(c, user, row, "approved", {"version": number, "kind": kind}, row["restate_reason"], "transition")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/periods/{pid}/restate")
async def restate(pid: str, body: Restate, user: AuthUser = Depends(require_user())):
    """Reopen an approved period to correct it. The approved version stays; the correction becomes the next version."""
    require_writer(user)
    async with db.tx() as c:
        row = await period_at(c, user, pid, body.revision)
        require_officer(user, row["site_id"])
        if row["status"] != "approved":
            raise conflict("Only an approved period is restated.")
        await c.execute("update esg_periods set status='restating',restate_reason=$2 where id=$1", row["id"], body.reason)
        await touch(c, user, row, "restatement_started", {"fromVersion": row["version"]}, body.reason, "transition")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
