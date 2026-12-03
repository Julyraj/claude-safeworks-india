"""The site group: what the safety officer has approved and posted for the people who run the site.

A report from a worker, an employee or a supervisor is seen first by the safety officers of the same location. When
one of them approves it and names the responsible person, the department and the due date, it is posted here. The
group is the site / department in-charge, the department head / site manager and the plant or project head; the safety
team and the people above the site (EHS Head, head-office safety officers, CEO, auditors) see it too. Everyone in a
plant's group sees the whole plant and can narrow the list to one department.

Nothing is changed from this list: the responsible person closes their action and a safety officer approves the
closure on the action itself.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from .. import db
from ..auth import require_user
from ..errors import bad_request, not_found
from ..http import JSON, parse_dt, uuid_param
from ..rbac import AuthUser

router = APIRouter(prefix="/api/v1/site-group")
PRIVATE = {"Cache-Control": "private, no-store"}
STATES = ("open", "awaiting", "closed")


def post_state(status: str, actions: list[dict]) -> str:
    """open: someone still has work to do; awaiting: done, waiting for the safety officer's approval; closed."""
    live = [a for a in actions if a["status"] != "cancelled"]
    if status == "closed" or (live and all(a["status"] == "verified" for a in live)):
        return "closed"
    if live and all(a["status"] in ("completed", "verified") for a in live):
        return "awaiting"
    return "open"


async def posts(user: AuthUser, sites: list[str], *, department_id: str | None = None, origin: str | None = None,
                date_from: datetime | None = None, date_to: datetime | None = None, conn=None) -> list[dict]:
    """Posted observations of these sites with their actions, newest first. Shared by the list and the dashboards."""
    rows = await db.q(
        """select o.id, o.case_no, o.site_id, s.code as site_code, o.area_id, a.name_i18n as area_name, o.type, o.description, o.status, o.risk_band,
                  o.origin, o.origin_note, o.shared_at, o.received_at, o.closed_at, o.triaged_by,
                  coalesce(tp.full_name, tu.employee_code) as approved_by
             from observations o join sites s on s.id = o.site_id left join areas a on a.id = o.area_id
             left join users tu on tu.id = o.triaged_by left join people tp on tp.id = tu.person_id
            where o.org_id = $1 and o.site_id = any($2::uuid[]) and o.shared_at is not null
              and ($3::text is null or o.origin = $3) and ($4::timestamptz is null or o.shared_at >= $4) and ($5::timestamptz is null or o.shared_at <= $5)
            order by o.shared_at desc limit 500""",
        [user.org_id, sites, origin, date_from, date_to], conn)
    if not rows:
        return []
    acts = await db.q(
        """select x.id, x.case_no, x.source_id, x.title, x.status, x.due_at, x.band, x.owner_user_id, x.department_id, x.completed_at, x.verified_at,
                  coalesce(p.full_name, u.employee_code) as owner_name, coalesce(vp.full_name, vu.employee_code) as approved_by
             from actions x join users u on u.id = x.owner_user_id left join people p on p.id = u.person_id
             left join users vu on vu.id = x.verifier_user_id and x.status = 'verified' left join people vp on vp.id = vu.person_id
            where x.source_type = 'observation' and x.source_id = any($1::uuid[]) order by x.created_at""",
        [[r["id"] for r in rows]], conn)
    by_obs: dict[str, list[dict]] = {}
    now = datetime.now(timezone.utc)
    for a in acts:
        by_obs.setdefault(a["source_id"], []).append({
            "id": a["id"], "caseNo": a["case_no"], "title": a["title"], "status": a["status"], "dueAt": a["due_at"], "band": a["band"],
            "ownerUserId": a["owner_user_id"], "ownerName": a["owner_name"], "departmentId": a["department_id"], "completedAt": a["completed_at"],
            "closureApprovedAt": a["verified_at"], "closureApprovedBy": a["approved_by"],
            "overdue": a["status"] in ("open", "in_progress", "reopened", "disputed") and a["due_at"] < now, "mine": a["owner_user_id"] == user.id})
    out = []
    for r in rows:
        mine = by_obs.get(r["id"], [])
        if department_id and not any(a["departmentId"] == department_id for a in mine):
            continue
        out.append({
            "id": r["id"], "caseNo": r["case_no"], "siteId": r["site_id"], "siteCode": r["site_code"], "areaId": r["area_id"], "areaName": r["area_name"],
            "type": r["type"], "description": r["description"], "status": r["status"], "riskBand": r["risk_band"], "origin": r["origin"],
            "originNote": r["origin_note"], "postedAt": r["shared_at"], "receivedAt": r["received_at"], "closedAt": r["closed_at"],
            "approvedByUserId": r["triaged_by"], "approvedBy": r["approved_by"], "actions": mine, "state": post_state(r["status"], mine)})
    return out


@router.get("")
async def site_group(request: Request, user: AuthUser = Depends(require_user())):
    q = request.query_params
    sites = user.group_sites()
    if q.get("siteId"):
        site_id = uuid_param(q["siteId"])
        if site_id not in sites:
            raise not_found()
        chosen = [site_id]
    else:
        chosen = sites
    state = q.get("state") or None
    if state and state not in STATES:
        raise bad_request("Unknown state.")
    origin = q.get("origin") or None
    if origin and origin not in ("general", "safety_walk", "checklist"):
        raise bad_request("Unknown origin.")
    department_id = uuid_param(q["departmentId"]) if q.get("departmentId") else None
    rows = await posts(user, chosen, department_id=department_id, origin=origin, date_from=parse_dt(q["from"]) if q.get("from") else None,
                       date_to=parse_dt(q["to"], end_of_day=True) if q.get("to") else None) if chosen else []
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in STATES}
    if state:
        rows = [r for r in rows if r["state"] == state]
    site_rows = await db.q("select id, code, name_i18n, establishment_type from sites where id = any($1::uuid[]) order by code", [sites])
    departments = await db.q("select id, code, name_i18n from departments where org_id = $1 and deleted_at is null and active order by sort, code", [user.org_id])
    return JSON({
        "sites": [{"id": s["id"], "code": s["code"], "name": s["name_i18n"], "establishmentType": s["establishment_type"],
                   "member": user.in_site_group(s["id"])} for s in site_rows],
        "departments": [{"id": d["id"], "code": d["code"], "name": d["name_i18n"]} for d in departments],
        "myDepartmentId": user.department_id, "counts": counts, "posts": rows}, headers=PRIVATE)
