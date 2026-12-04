"""Site dashboard and EHS Head dashboard: what was done in a period, and the report of it.

One question, asked for one site or for all of them: in this day, week, month or chosen range, which observation
points were raised and where do they stand, which permits were asked for, which checklists and inspections and safety
walks were done, and which safety audits were held.

- A site or plant dashboard is the same answer narrowed to one site. Its readers are the people who may see the site:
  the safety officers, the plant or project head, the site group (in-charges and department heads), and everyone above.
- The EHS Head's dashboard is every site side by side, with filters for site, location, safety officer and open or
  closed. The CEO and the head-office safety officers read the same page.
- A member of the site group sees only observation points the safety officer has approved and posted, as everywhere.
- Reporter names are not on these pages or in these files.
- Reports: CSV from here; the PDF is the printed page (the browser's "Save as PDF"), which renders Tamil, Kannada and
  Hindi correctly. Every export is written to the audit log.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Request

from .. import db
from ..audit import audit
from ..auth import require_user
from ..config import config
from ..errors import bad_request, not_found
from ..http import JSON, csv_response, parse_dt, uuid_param
from ..permit_rules import effective_state
from ..rbac import AuthUser
from .dashboard import export_limiter
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/overview")
NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
OPEN_OBS = ("submitted", "returned", "action_assigned", "escalated")
MAX_DAYS = 400


def _scope(request: Request, user: AuthUser) -> tuple[list[str], list[str], bool]:
    """(sites asked for, every site this person may see on a dashboard, whether they see all sites of the company)."""
    allowed = user.group_sites()
    raw = request.query_params.get("siteIds") or request.query_params.get("siteId") or ""
    ids = [uuid_param(s) for s in raw.split(",") if s]
    if any(s not in allowed for s in ids):
        raise not_found()
    return ids or allowed, allowed, user.is_all_sites_role


def _period(request: Request) -> tuple[datetime, datetime]:
    q = request.query_params
    to = parse_dt(q.get("to"), end_of_day=True) or datetime.now(db.TZ).replace(hour=23, minute=59, second=59, microsecond=0)
    frm = parse_dt(q.get("from")) or to.replace(hour=0, minute=0, second=0)
    if frm > to:
        raise bad_request("The start date is after the end date.")
    if to - frm > timedelta(days=MAX_DAYS):
        raise bad_request("Choose a period of up to 13 months.")
    return frm, to


async def _observations(user: AuthUser, sites: list[str], frm: datetime, to: datetime, q) -> list[dict]:
    full = [s for s in sites if user.can_view_site(s)]  # elsewhere (site group only): what the safety officer has posted
    area = uuid_param(q["areaId"]) if q.get("areaId") else None
    officer = uuid_param(q["officerId"]) if q.get("officerId") else None
    rows = await db.q(
        f"""select o.id,o.case_no,o.site_id,s.code as site_code,o.area_id,ar.name_i18n as area_name,o.type,o.description,o.status,o.risk_band,o.origin,
                   o.received_at,o.triaged_at,o.shared_at,o.closed_at,o.triaged_by,{NAME} as officer,
                   (select coalesce(nullif(p2.full_name,''),u2.employee_code) from users u2 left join people p2 on p2.id=u2.person_id
                     where u2.id=o.reporter_user_id and o.origin<>'general') as raised_by_officer,
                   x.owner_name,x.department_id,x.due_at,x.open_actions,x.done_actions,x.total_actions
              from observations o join sites s on s.id=o.site_id left join areas ar on ar.id=o.area_id
              left join users u on u.id=o.triaged_by left join people p on p.id=u.person_id
              left join lateral (
                   select min(a.due_at) filter (where a.status in ('open','in_progress','reopened','disputed')) as due_at,
                          count(*) filter (where a.status in ('open','in_progress','reopened','disputed'))::int as open_actions,
                          count(*) filter (where a.status='completed')::int as done_actions,
                          count(*) filter (where a.status<>'cancelled')::int as total_actions,
                          (array_agg(coalesce(nullif(po.full_name,''),uo.employee_code) order by a.created_at))[1] as owner_name,
                          (array_agg(a.department_id order by a.created_at))[1] as department_id
                     from actions a join users uo on uo.id=a.owner_user_id left join people po on po.id=uo.person_id
                    where a.source_type='observation' and a.source_id=o.id) x on true
             where o.org_id=$1 and o.site_id=any($2::uuid[]) and o.received_at between $3 and $4 and o.status not in ('merged','discarded')
               and (o.site_id=any($5::uuid[]) or o.shared_at is not null)
               and ($6::uuid is null or o.area_id=$6) and ($7::uuid is null or o.triaged_by=$7 or (o.reporter_user_id=$7 and o.origin<>'general'))
             order by o.received_at desc limit 2000""",
        [user.org_id, sites, frm, to, full, area, officer])
    now = datetime.now(timezone.utc)
    for r in rows:
        if r["status"] == "closed":
            r["state"] = "closed"
        elif r["total_actions"] and not r["open_actions"] and r["done_actions"]:
            r["state"] = "awaiting"  # done by the responsible person, waiting for the safety officer's approval
        elif r["status"] in ("submitted", "returned"):
            r["state"] = "new"  # not yet approved by the safety officer
        else:
            r["state"] = "open"
        r["overdue"] = bool(r["due_at"] and r["due_at"] < now and r["state"] == "open")
    want = q.get("state")
    if want == "open":
        rows = [r for r in rows if r["state"] != "closed"]
    elif want == "closed":
        rows = [r for r in rows if r["state"] == "closed"]
    elif want:
        raise bad_request("Unknown state.")
    return rows


async def _permits(user: AuthUser, sites: list[str], frm: datetime, to: datetime) -> list[dict]:
    rows = await db.q(
        f"""select w.id,w.case_no,w.site_id,s.code as site_code,w.state,w.valid_from,w.valid_until,w.created_at,w.payload->>'scope' as scope,t.category,
                   {NAME} as requested_by,d.code as department,
                   (select string_agg(coalesce(nullif(p2.full_name,''),u2.employee_code),', ' order by pd.ordinal) from permit_decisions pd
                      join users u2 on u2.id=pd.person_id left join people p2 on p2.id=u2.person_id where pd.permit_id=w.id and pd.revision=w.revision) as approved_by,
                   (select e.detail->>'reason' from permit_events e where e.permit_id=w.id and e.operation in ('suspend','cancel') order by e.version desc limit 1) as stop_reason,
                   (select e.detail->>'by' from permit_events e where e.permit_id=w.id and e.operation in ('suspend','cancel') order by e.version desc limit 1) as stopped_by
              from work_permits w join sites s on s.id=w.site_id join permit_templates t on t.id=w.template_id
              join users u on u.id=w.created_by left join people p on p.id=u.person_id left join departments d on d.id=w.department_id
             where s.org_id=$1 and w.site_id=any($2::uuid[]) and w.created_at between $3 and $4 order by w.created_at desc limit 2000""",
        [user.org_id, sites, frm, to])
    for r in rows:
        r["state"] = effective_state(r)
    return rows


async def _inspections(user: AuthUser, sites: list[str], frm: datetime, to: datetime, officer: str | None) -> list[dict]:
    return await db.q(
        f"""select r.id,r.case_no,r.site_id,s.code as site_code,r.status,r.result,r.score_pct,r.started_at,r.completed_at,r.trigger,
                   t.code as template_code,t.name_i18n as template_name,ar.name_i18n as area_name,{NAME} as inspector,
                   (select count(*) from actions a join inspection_answers ia on ia.id=a.source_id where a.source_type='inspection_answer' and ia.run_id=r.id)::int as actions,
                   (select count(*) from observations o where o.origin_run_id=r.id)::int as points
              from inspection_runs r join sites s on s.id=r.site_id join inspection_template_versions v on v.id=r.template_version_id
              join inspection_templates t on t.id=v.template_id left join areas ar on ar.id=r.area_id
              left join users u on u.id=r.inspector_user_id left join people p on p.id=u.person_id
             where r.org_id=$1 and r.site_id=any($2::uuid[]) and r.status in ('completed','closed','reopened','in_progress')
               and coalesce(r.completed_at,r.started_at) between $3 and $4 and ($5::uuid is null or r.inspector_user_id=$5)
             order by coalesce(r.completed_at,r.started_at) desc limit 2000""",
        [user.org_id, sites, frm, to, officer])


async def _audits(user: AuthUser, sites: list[str], frm: datetime, to: datetime, officer: str | None) -> list[dict]:
    rows = await db.q(
        f"""select a.id,a.case_no,a.site_id,s.code as site_code,a.title,a.audit_on,a.status,a.auditor_id,{NAME} as auditor,a.shared_at,a.closed_at,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status<>'dropped')::int as points,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status='open')::int as open_points,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status='closed')::int as closed_points
              from safety_audits a join sites s on s.id=a.site_id join users u on u.id=a.auditor_id left join people p on p.id=u.person_id
             where a.org_id=$1 and a.site_id=any($2::uuid[]) and a.audit_on between $3::date and $4::date and a.status<>'cancelled'
               and ($5::uuid is null or a.auditor_id=$5)
             order by a.audit_on desc,a.case_no desc limit 1000""",
        [user.org_id, sites, frm.astimezone(db.TZ).date(), to.astimezone(db.TZ).date(), officer])
    for r in rows:
        if not (user.is_hse or user.is_overseer(r["site_id"]) or r["auditor_id"] == user.id or r["status"] in ("shared", "closed")):
            r["points"] = r["open_points"] = r["closed_points"] = None  # still with the auditor or the EHS Head
    return rows


def _count(obs: list[dict], permits: list[dict], runs: list[dict], audits: list[dict]) -> dict:
    return {
        "observations": {"raised": len(obs), "new": sum(o["state"] == "new" for o in obs), "open": sum(o["state"] == "open" for o in obs),
                         "awaiting": sum(o["state"] == "awaiting" for o in obs), "closed": sum(o["state"] == "closed" for o in obs),
                         "overdue": sum(o["overdue"] for o in obs),
                         "general": sum(o["origin"] == "general" for o in obs), "checklist": sum(o["origin"] == "checklist" for o in obs)},
        "safetyWalks": {"points": sum(o["origin"] == "safety_walk" for o in obs),
                        "open": sum(o["origin"] == "safety_walk" and o["state"] != "closed" for o in obs)},
        "permits": {"requested": len(permits), "waiting": sum(p["state"] in ("draft", "submitted", "returned") for p in permits),
                    "approved": sum(p["state"] in ("authorized", "accepted") for p in permits), "active": sum(p["state"] == "active" for p in permits),
                    "stopped": sum(p["state"] in ("suspended", "cancelled") for p in permits),
                    "finished": sum(p["state"] in ("handed_back", "closed", "expired") for p in permits)},
        "inspections": {"done": sum(r["status"] in ("completed", "closed") for r in runs), "inProgress": sum(r["status"] in ("in_progress", "reopened") for r in runs),
                        "failed": sum(r["result"] == "fail" for r in runs), "actions": sum(r["actions"] for r in runs)},
        "audits": {"held": len(audits), "withEhsHead": sum(a["status"] == "submitted" for a in audits), "shared": sum(a["status"] in ("shared", "closed") for a in audits),
                   "openPoints": sum(a["open_points"] or 0 for a in audits), "closedPoints": sum(a["closed_points"] or 0 for a in audits)},
    }


async def _load(request: Request, user: AuthUser) -> dict:
    sites, allowed, wide = _scope(request, user)
    if not allowed:
        raise not_found()
    frm, to = _period(request)
    q = request.query_params
    officer = uuid_param(q["officerId"]) if q.get("officerId") else None
    obs = await _observations(user, sites, frm, to, q)
    permits = await _permits(user, sites, frm, to)
    runs = await _inspections(user, sites, frm, to, officer)
    audits = await _audits(user, sites, frm, to, officer)
    return {"sites": sites, "allowed": allowed, "wide": wide, "from": frm, "to": to, "observations": obs, "permits": permits, "inspections": runs, "audits": audits}


@router.get("")
async def overview(request: Request, user: AuthUser = Depends(require_user())):
    d = await _load(request, user)
    sites = await db.q("select id,code,name_i18n,establishment_type from sites where id=any($1::uuid[]) order by code", [d["allowed"]])
    by_site = []
    for s in sites:
        if s["id"] not in d["sites"]:
            continue
        pick = lambda rows: [r for r in rows if r["site_id"] == s["id"]]
        by_site.append({"siteId": s["id"], "code": s["code"], "name": s["name_i18n"],
                        **_count(pick(d["observations"]), pick(d["permits"]), pick(d["inspections"]), pick(d["audits"]))})
    officers = await db.q(
        f"""select u.id,{NAME} as name,array_agg(distinct s.code order by s.code) as sites from users u join user_site_roles r on r.user_id=u.id
              join sites s on s.id=r.site_id left join people p on p.id=u.person_id
             where u.org_id=$1 and u.status='active' and r.role='site_safety_officer' and r.site_id=any($2::uuid[]) and (r.expires_at is null or r.expires_at>now())
             group by u.id,p.full_name order by name""", [user.org_id, d["sites"]])
    areas = await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [d["sites"][0]]) if len(d["sites"]) == 1 else []
    departments = await db.q("select id,code,name_i18n from departments where org_id=$1 and deleted_at is null and active order by sort,code", [user.org_id])
    return JSON({
        "wide": d["wide"], "from": d["from"], "to": d["to"],
        "sites": [{"id": s["id"], "code": s["code"], "name": s["name_i18n"], "establishmentType": s["establishment_type"]} for s in sites],
        "totals": _count(d["observations"], d["permits"], d["inspections"], d["audits"]), "bySite": by_site,
        "officers": officers, "areas": areas, "departments": departments,
        "observations": d["observations"][:500], "permits": d["permits"][:500], "inspections": d["inspections"][:500], "audits": d["audits"][:500],
    }, headers=PRIVATE)


COLS = {
    "observations": ["case_no", "site_code", "received_at", "origin", "type", "area", "description", "risk_band", "state", "officer", "responsible",
                     "department", "due_at", "overdue", "closed_at"],
    "permits": ["case_no", "site_code", "created_at", "category", "scope", "state", "requested_by", "department", "approved_by", "valid_from", "valid_until",
                "stopped_by", "stop_reason"],
    "inspections": ["case_no", "site_code", "template_code", "template", "area", "inspector", "started_at", "completed_at", "status", "result", "score_pct",
                    "actions", "points"],
    "audits": ["case_no", "site_code", "audit_on", "title", "auditor", "status", "points", "open_points", "closed_points", "shared_at", "closed_at"],
}


def _en(v) -> str:
    """A name stored per language, as plain text for a file."""
    if isinstance(v, dict):
        return v.get("en") or next(iter(v.values()), "")
    return v or ""


@router.get("/report.csv")
async def report(request: Request, what: Literal["observations", "permits", "inspections", "audits", "audit_points"], user: AuthUser = Depends(require_user())):
    """The period's records as a file. `audit_points` lists every point of the safety audits held in the period."""
    export_limiter.check(f"export:{user.id}", config.exports_per_hour)
    d = await _load(request, user)
    stamp = f"{d['from'].astimezone(db.TZ).date().isoformat()}_{d['to'].astimezone(db.TZ).date().isoformat()}"
    if what == "audit_points":
        from .safety_audits import REPORT_COLS, report_rows
        ids = [a["id"] for a in d["audits"] if a["points"] is not None]
        async with db.tx() as c:
            rows = await report_rows(c, user, ids)
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="safety_audit", changes={"rows": len(rows), "report": what, "period": stamp})
        return csv_response([REPORT_COLS] + rows, f"safety-audit-points_{stamp}.csv")
    departments = {x["id"]: x["code"] for x in await db.q("select id,code from departments where org_id=$1", [user.org_id])}
    rows = d[what]
    for r in rows:
        if what == "observations":
            r.update({"area": _en(r["area_name"]), "responsible": r["owner_name"], "department": departments.get(r["department_id"], ""),
                      "officer": r["officer"] or r["raised_by_officer"]})
        elif what == "inspections":
            r.update({"template": _en(r["template_name"]), "area": _en(r["area_name"])})
    async with db.tx() as c:
        await audit(c, org_id=user.org_id, actor=user, action="export", record_type=what, changes={"rows": len(rows), "report": what, "period": stamp})
    return csv_response([COLS[what]] + [[r.get(k) for k in COLS[what]] for r in rows], f"{what}_{stamp}.csv")
