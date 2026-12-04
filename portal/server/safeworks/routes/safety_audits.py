"""Safety audits: assigned by the EHS Head, recorded by a safety officer, reviewed once, then shared with the site.

    assigned ─▶ in_progress ─▶ submitted ─▶ shared ─▶ closed
                     ▲              │
                     └── returned ◀─┘        (cancelled: before anything is shared)

- The EHS Head names the site or plant, the date and the safety officer who audits it. The officer may come from
  another site; the assignment itself gives access to this one audit.
- The auditor records points from the audit date onward. They belong to this audit and never appear among the common
  observations or in the site group.
- Submitting sends the whole set to the EHS Head. Nobody at the site sees the points yet.
- The EHS Head reviews once: corrects wording, drops a point with a reason, or returns the audit to the auditor. To
  share, every remaining point needs a responsible person at the site and a due date. Sharing makes each point an
  action, so the responsible person closes it with an after-photo and a safety officer of the site approves the
  closure, as for an observation. The audit closes itself when its last point is closed.
- After sharing, the site's audit group reads it: plant or project head, the safety officers, department heads and
  in-charges, and the people responsible for a point.
"""
from __future__ import annotations

from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify, users_with_roles
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_writer
from ..schemas import ActionDraft, Band, In, Str200, Str2000, UuidStr
from ..workflow import actions as actions_wf
from ..workflow import observations as obs_wf
from ..workflow.common import get_site, new_uuid, user_has_site
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/safety-audits")
NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
VISIBLE_TO_SITE = ("shared", "closed")


class New(In):
    client_id: UuidStr
    site_id: UuidStr
    title: Str200 = Field(min_length=3)
    scope: Str2000 = ""
    audit_on: date
    auditor_id: UuidStr


class Point(In):
    client_id: UuidStr
    area_id: UuidStr | None = None
    location: Str200 = ""
    description: Str2000 = Field(min_length=3)
    recommendation: Str2000 = ""
    band: Band
    photo: EvidenceFile | None = None


class PointEdit(In):
    area_id: UuidStr | None = None
    location: Str200 = ""
    description: Str2000 = Field(min_length=3)
    recommendation: Str2000 = ""
    band: Band


class Reason(In):
    revision: int = Field(ge=1)
    reason: Str2000 = Field(min_length=3)


class Submit(In):
    revision: int = Field(ge=1)
    summary: Str2000 = ""


class Assignment(In):
    id: UuidStr
    owner_user_id: UuidStr
    department_id: UuidStr | None = None
    due_on: date


class Share(In):
    revision: int = Field(ge=1)
    review_note: Str2000 = ""
    points: list[Assignment] = Field(max_length=200)


def today() -> date:
    return datetime.now(db.TZ).date()


async def step(c, user: AuthUser | None, row: dict, kind: str, body: str = "") -> None:
    await c.execute("insert into safety_audit_events(audit_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id if user else None, body)
    await c.execute("update safety_audits set revision=revision+1,updated_at=now() where id=$1", row["id"])


async def tell(c, row: dict, people: list[str], key: str, **params) -> None:
    await notify(c, org_id=row["org_id"], recipients=people, event_type=key, record_type="safety_audit", record_id=row["id"], key=key,
                 params={"caseNo": row["case_no"], "title": row["title"][:120], "site": row.get("site_code") or "", "on": row["audit_on"].strftime("%d %b %Y"), **params},
                 link=f"/safety-audits/{row['id']}")


async def audit_at(c, user: AuthUser, aid: str, revision: int | None = None) -> dict:
    """The audit, for someone allowed to see it at all. 404 for everyone else."""
    row = await db.one(
        f"""select a.*,s.code as site_code,s.name_i18n as site_name,{NAME} as auditor_name,
                   (select coalesce(nullif(p2.full_name,''),u2.employee_code) from users u2 left join people p2 on p2.id=u2.person_id where u2.id=a.assigned_by) as assigned_by_name
              from safety_audits a join sites s on s.id=a.site_id join users u on u.id=a.auditor_id left join people p on p.id=u.person_id
             where a.id=$1 and a.org_id=$2""" + (" for update of a" if revision is not None else ""),
        [uuid_param(aid), user.org_id], c)
    if not row or not await sees(c, user, row):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("This audit changed. Reload it before acting.", key="pilot.stale")
    return row


async def sees(c, user: AuthUser, row: dict) -> bool:
    site = row["site_id"]
    if user.id == row["auditor_id"] or user.is_hse or user.is_overseer(site):
        return True
    if not user.in_scope(site):
        return False
    if user.can_view_site(site) or user.in_site_group(site):
        return True  # the site sees that an audit is planned; its points only once it is shared (see detail)
    return bool(await db._db(c).fetchval(
        "select 1 from safety_audit_points sp join actions x on x.id=sp.action_id where sp.audit_id=$1 and x.owner_user_id=$2 limit 1", row["id"], user.id))


def sees_points(user: AuthUser, row: dict) -> bool:
    return user.id == row["auditor_id"] or user.is_hse or user.is_overseer(row["site_id"]) or row["status"] in VISIBLE_TO_SITE


async def detail(c, user: AuthUser, aid: str) -> dict:
    row = await audit_at(c, user, aid)
    site, status = row["site_id"], row["status"]
    auditor, head = user.id == row["auditor_id"] and not user.is_read_only, user.is_hse
    out = {k: row[k] for k in ("id", "case_no", "site_id", "site_code", "site_name", "title", "scope", "audit_on", "auditor_id", "auditor_name",
                               "assigned_by_name", "assigned_at", "status", "summary", "submitted_at", "return_note", "review_note", "shared_at",
                               "closed_at", "cancel_reason", "revision")}
    points = []
    if sees_points(user, row):
        points = await db.q(
            f"""select sp.id,sp.number,sp.area_id,ar.name_i18n as area_name,sp.location,sp.description,sp.recommendation,sp.band,sp.status,sp.drop_reason,
                       sp.photo->>'name' as photo_name,sp.action_id,sp.raised_at,sp.closed_at,x.case_no as action_case_no,x.status as action_status,x.due_at,
                       x.owner_user_id,x.department_id,x.completed_at,x.verified_at,{NAME} as owner_name,
                       (select coalesce(nullif(p2.full_name,''),u2.employee_code) from users u2 left join people p2 on p2.id=u2.person_id
                         where u2.id=x.verifier_user_id and x.status='verified') as closure_approved_by
                  from safety_audit_points sp left join areas ar on ar.id=sp.area_id left join actions x on x.id=sp.action_id
                  left join users u on u.id=x.owner_user_id left join people p on p.id=u.person_id
                 where sp.audit_id=$1 order by sp.number""", [row["id"]], c)
        if status in VISIBLE_TO_SITE and not (head or auditor or user.is_overseer(site)):
            points = [p for p in points if p["status"] != "dropped"]  # dropped points stay with the EHS Head and the auditor
    live = [p for p in points if p["status"] != "dropped"]
    out.update({
        "points": points, "pointsHidden": not sees_points(user, row),
        "counts": {"points": len(live), "open": sum(1 for p in live if p["status"] == "open"), "closed": sum(1 for p in live if p["status"] == "closed")},
        "events": await db.q(
            f"""select e.kind,e.body,e.at,{NAME} as actor from safety_audit_events e left join users u on u.id=e.actor_id left join people p on p.id=u.person_id
                 where e.audit_id=$1 order by e.id""", [row["id"]], c) if sees_points(user, row) else [],
        "canRecord": auditor and status in ("assigned", "in_progress", "returned") and row["audit_on"] <= today(),
        "recordFrom": row["audit_on"] if auditor and status in ("assigned", "in_progress", "returned") and row["audit_on"] > today() else None,
        "canSubmit": auditor and status in ("in_progress", "returned"),
        "canReview": head and status == "submitted",
        "canCancel": head and status in ("assigned", "in_progress", "submitted", "returned"),
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site], c) if auditor else [],
    })
    if out["canReview"]:
        out["people"] = await db.q(
            f"""select u.id,{NAME} as name,p.department_id from users u join user_site_roles r on r.user_id=u.id left join people p on p.id=u.person_id
                 where u.org_id=$1 and u.status='active' and r.site_id=$2 and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer','reporter') and u.id<>$3
                 group by u.id,p.full_name,p.department_id order by name""", [user.org_id, site, row["auditor_id"]], c)
        out["departments"] = await db.q("select id,code,name_i18n from departments where org_id=$1 and deleted_at is null and active order by sort,code", [user.org_id], c)
    return out


@router.get("/setup")
async def setup(user: AuthUser = Depends(require_user())):
    """What the EHS Head needs to assign an audit: every site, and the safety officers who can be sent."""
    if not user.is_hse:
        return JSON({"canAssign": False, "sites": [], "auditors": []}, headers=PRIVATE)
    sites = await db.q("select id,code,name_i18n,establishment_type from sites where id=any($1::uuid[]) order by code", [user.sites_in_scope()])
    auditors = await db.q(
        f"""select u.id,{NAME} as name,array_agg(distinct s.code order by s.code) as sites from users u join user_site_roles r on r.user_id=u.id
              join sites s on s.id=r.site_id left join people p on p.id=u.person_id
             where u.org_id=$1 and u.status='active' and r.role='site_safety_officer' and (r.expires_at is null or r.expires_at>now())
             group by u.id,p.full_name order by name""", [user.org_id])
    return JSON({"canAssign": not user.is_read_only, "sites": sites, "auditors": auditors}, headers=PRIVATE)


@router.get("")
async def register(request: Request, user: AuthUser = Depends(require_user())):
    q = request.query_params
    scope = user.sites_in_scope()
    wide = [s for s in scope if user.is_hse or user.is_overseer(s) or user.can_view_site(s) or user.in_site_group(s)]
    site_id = uuid_param(q["siteId"]) if q.get("siteId") else None
    rows = await db.q(
        f"""select a.id,a.case_no,a.site_id,s.code as site_code,a.title,a.audit_on,a.status,a.auditor_id,{NAME} as auditor_name,a.submitted_at,a.shared_at,a.closed_at,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status<>'dropped')::int as points,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status='open')::int as open_points,
                   (select count(*) from safety_audit_points sp where sp.audit_id=a.id and sp.status='closed')::int as closed_points
              from safety_audits a join sites s on s.id=a.site_id join users u on u.id=a.auditor_id left join people p on p.id=u.person_id
             where a.org_id=$1 and ($2::uuid is null or a.site_id=$2) and ($3::text is null or a.status=$3)
               and ($4::date is null or a.audit_on>=$4) and ($5::date is null or a.audit_on<=$5)
               and (a.auditor_id=$6 or a.site_id=any($7::uuid[])
                    or exists(select 1 from safety_audit_points sp join actions x on x.id=sp.action_id where sp.audit_id=a.id and x.owner_user_id=$6))
             order by a.audit_on desc,a.case_no desc limit 500""",
        [user.org_id, site_id, q.get("status") or None, date.fromisoformat(q["from"]) if q.get("from") else None,
         date.fromisoformat(q["to"]) if q.get("to") else None, user.id, wide])
    for r in rows:
        if not (r["auditor_id"] == user.id or user.is_hse or user.is_overseer(r["site_id"]) or r["status"] in VISIBLE_TO_SITE):
            r["points"] = r["open_points"] = r["closed_points"] = None  # not shared with the site yet
        r["mine"] = r["auditor_id"] == user.id
    if q.get("export") == "csv":
        cols = ["case_no", "site_code", "title", "audit_on", "status", "auditor_name", "points", "open_points", "closed_points", "shared_at", "closed_at"]
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="safety_audit", changes={"rows": len(rows)})
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "safety-audits.csv")
    return JSON({"audits": rows, "canAssign": user.is_hse and not user.is_read_only}, headers=PRIVATE)


@router.post("")
async def assign(body: New, user: AuthUser = Depends(require_user())):
    require_writer(user)
    if not user.is_hse:
        raise forbidden("The EHS Head assigns safety audits.", key="err.saudit_head_only")
    if not user.in_scope(body.site_id):
        raise not_found()
    async with db.tx() as c:
        prior = await db.one("select id,assigned_by from safety_audits where client_id=$1", [body.client_id], c)
        if prior:
            if prior["assigned_by"] != user.id:
                raise conflict("The identifier is already in use.")
            return JSON(await detail(c, user, prior["id"]), headers=PRIVATE)
        site = await get_site(c, body.site_id)
        if not await c.fetchval(
                """select 1 from users u join user_site_roles r on r.user_id=u.id where u.id=$1 and u.org_id=$2 and u.status='active'
                    and r.role='site_safety_officer' and (r.expires_at is null or r.expires_at>now()) limit 1""", body.auditor_id, user.org_id):
            raise bad_request("Choose a safety officer as the auditor.", key="err.saudit_auditor")
        if body.audit_on < today():
            raise bad_request("Choose today or a later date for the audit.", key="err.saudit_date")
        case_no = await next_case_no(c, site["code"], "sau")
        row = await db.one(
            """insert into safety_audits(client_id,org_id,site_id,case_no,title,scope,audit_on,auditor_id,assigned_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9) returning *""",
            [body.client_id, user.org_id, body.site_id, case_no, body.title, body.scope, body.audit_on, body.auditor_id, user.id], c)
        row["site_code"] = site["code"]
        await step(c, user, row, "assigned", body.title)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="safety_audit", record_id=row["id"],
                    changes={"caseNo": case_no, "auditOn": body.audit_on, "auditorId": body.auditor_id})
        await tell(c, row, [body.auditor_id], "saudit_assigned", by=user.name)
        # the site is told an audit is planned (not its points: those go to the EHS Head first)
        site_team = await db.q(
            """select distinct r.user_id from user_site_roles r join users u on u.id=r.user_id where r.site_id=$1 and u.status='active'
                and r.role::text=any($2::text[]) and (r.expires_at is null or r.expires_at>now())""", [body.site_id, ["site_head", "site_safety_officer"]], c)
        auditor = await db.one(f"select {NAME} as n from users u left join people p on p.id=u.person_id where u.id=$1", [body.auditor_id], c)
        await tell(c, row, [x["user_id"] for x in site_team if x["user_id"] not in (body.auditor_id, user.id)], "saudit_planned", auditor=auditor["n"])
        return JSON(await detail(c, user, row["id"]), status_code=201, headers=PRIVATE)


@router.get("/{aid}")
async def get(aid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        return JSON(await detail(c, user, aid), headers=PRIVATE)


def _auditor(user: AuthUser, row: dict) -> None:
    require_writer(user)
    if user.id != row["auditor_id"]:
        raise forbidden("Only the safety officer assigned to this audit records its points.", key="err.saudit_auditor_only")


@router.post("/{aid}/points")
async def add_point(aid: str, body: Point, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid)
        _auditor(user, row)
        prior = await db.one("select audit_id from safety_audit_points where client_id=$1", [body.client_id], c)
        if prior:
            if prior["audit_id"] != row["id"]:
                raise conflict("The identifier is already in use.")
            return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
        await c.fetchval("select id from safety_audits where id=$1 for update", row["id"])
        if row["status"] not in ("assigned", "in_progress", "returned"):
            raise conflict("This audit has been sent to the EHS Head. Points can no longer be added.", key="err.saudit_sent")
        if row["audit_on"] > today():
            raise conflict("Points are recorded from the audit date onward.", key="err.saudit_not_yet")
        if body.area_id and not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.area_id, row["site_id"]):
            raise bad_request("Choose an area of the audited site.")
        number = await c.fetchval("select coalesce(max(number),0)+1 from safety_audit_points where audit_id=$1", row["id"])
        await c.execute(
            """insert into safety_audit_points(client_id,audit_id,number,area_id,location,description,recommendation,band,photo,raised_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
            body.client_id, row["id"], number, body.area_id, body.location, body.description, body.recommendation, body.band,
            body.photo.verified() if body.photo else None, user.id)
        if row["status"] == "assigned":
            await c.execute("update safety_audits set status='in_progress' where id=$1", row["id"])
        await step(c, user, row, "point_added", f"{number}: {body.description[:120]}")
        return JSON(await detail(c, user, row["id"]), status_code=201, headers=PRIVATE)


@router.put("/{aid}/points/{pid}")
async def edit_point(aid: str, pid: str, body: PointEdit, user: AuthUser = Depends(require_user())):
    """The auditor corrects a point before sending; the EHS Head may correct the wording during the review."""
    require_writer(user)
    async with db.tx() as c:
        row = await audit_at(c, user, aid)
        await c.fetchval("select id from safety_audits where id=$1 for update", row["id"])
        by_auditor = user.id == row["auditor_id"] and row["status"] in ("in_progress", "returned")
        by_head = user.is_hse and row["status"] == "submitted"
        if not (by_auditor or by_head):
            raise forbidden()
        p = await db.one("select * from safety_audit_points where id=$1 and audit_id=$2", [uuid_param(pid), row["id"]], c)
        if not p or p["status"] != "draft":
            raise not_found()
        if body.area_id and not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.area_id, row["site_id"]):
            raise bad_request("Choose an area of the audited site.")
        await c.execute(
            "update safety_audit_points set area_id=$2,location=$3,description=$4,recommendation=$5,band=$6,edited_by=$7,edited_at=now() where id=$1",
            p["id"], body.area_id, body.location, body.description, body.recommendation, body.band, user.id)
        await step(c, user, row, "point_edited", f"{p['number']}: {p['description'][:80]} -> {body.description[:80]}")
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=row["site_id"], record_type="safety_audit_point", record_id=p["id"],
                    changes={"description": [p["description"], body.description], "band": [p["band"], body.band]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/points/{pid}/drop")
async def drop_point(aid: str, pid: str, body: Reason, user: AuthUser = Depends(require_user())):
    """Take a point out, with the reason. It stays on the record for the EHS Head and the auditor."""
    require_writer(user)
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        by_auditor = user.id == row["auditor_id"] and row["status"] in ("in_progress", "returned")
        by_head = user.is_hse and row["status"] == "submitted"
        if not (by_auditor or by_head):
            raise forbidden()
        p = await db.one("select * from safety_audit_points where id=$1 and audit_id=$2", [uuid_param(pid), row["id"]], c)
        if not p or p["status"] != "draft":
            raise not_found()
        await c.execute("update safety_audit_points set status='dropped',drop_reason=$2,dropped_by=$3 where id=$1", p["id"], body.reason, user.id)
        await step(c, user, row, "point_dropped", f"{p['number']}: {body.reason}")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/{aid}/points/{pid}/photo")
async def photo(aid: str, pid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid)
        if not sees_points(user, row):
            raise not_found()
        p = await db.one("select photo from safety_audit_points where id=$1 and audit_id=$2", [uuid_param(pid), row["id"]], c)
        if not p or not p["photo"]:
            raise not_found()
        return download_file(p["photo"])


@router.post("/{aid}/submit")
async def submit(aid: str, body: Submit, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        _auditor(user, row)
        if row["status"] not in ("in_progress", "returned", "assigned"):
            raise conflict("This audit was already sent.")
        if row["audit_on"] > today():
            raise conflict("Points are recorded from the audit date onward.", key="err.saudit_not_yet")
        n = await c.fetchval("select count(*) from safety_audit_points where audit_id=$1 and status='draft'", row["id"])
        if not n and not body.summary.strip():
            raise bad_request("Record at least one point, or write in the summary that nothing was found.", key="err.saudit_empty")
        await c.execute("update safety_audits set status='submitted',summary=$2,submitted_at=now() where id=$1", row["id"], body.summary)
        await step(c, user, row, "submitted", f"{n} point(s). {body.summary[:300]}")
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="safety_audit", record_id=row["id"],
                    changes={"status": [row["status"], "submitted"], "points": n})
        heads = await users_with_roles(c, None, ["hse_manager"], user.org_id)
        await tell(c, row, list({row["assigned_by"], *heads}), "saudit_submitted", by=user.name, points=n)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


def _head(user: AuthUser) -> None:
    require_writer(user)
    if not user.is_hse:
        raise forbidden("The EHS Head reviews and shares safety audits.", key="err.saudit_head_only")


@router.post("/{aid}/return")
async def send_back(aid: str, body: Reason, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        _head(user)
        if row["status"] != "submitted":
            raise conflict("Only an audit waiting for review can be returned.")
        await c.execute("update safety_audits set status='returned',return_note=$2 where id=$1", row["id"], body.reason)
        await step(c, user, row, "returned", body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="safety_audit", record_id=row["id"],
                    changes={"status": ["submitted", "returned"]}, reason=body.reason)
        await tell(c, row, [row["auditor_id"]], "saudit_returned", by=user.name, reason=body.reason[:300])
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/cancel")
async def cancel(aid: str, body: Reason, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        _head(user)
        if row["status"] not in ("assigned", "in_progress", "submitted", "returned"):
            raise conflict("An audit that was shared with the site cannot be cancelled.")
        await c.execute("update safety_audits set status='cancelled',cancel_reason=$2 where id=$1", row["id"], body.reason)
        await step(c, user, row, "cancelled", body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="safety_audit", record_id=row["id"],
                    changes={"status": [row["status"], "cancelled"]}, reason=body.reason)
        await tell(c, row, [row["auditor_id"]], "saudit_cancelled", by=user.name, reason=body.reason[:300])
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/share")
async def share(aid: str, body: Share, user: AuthUser = Depends(require_user())):
    """The one review: every remaining point gets a responsible person and a due date, then the site sees the audit."""
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        _head(user)
        if row["status"] != "submitted":
            raise conflict("Only an audit waiting for review can be shared.")
        site = await get_site(c, row["site_id"])
        points = await db.q("select * from safety_audit_points where audit_id=$1 and status='draft' order by number", [row["id"]], c)
        given = {a.id: a for a in body.points}
        if set(given) != {p["id"] for p in points}:
            raise bad_request("Name a responsible person and a due date for every point, or drop the point with a reason.", key="err.saudit_assign_all")
        made = []
        for p in points:
            a = given[p["id"]]
            if a.owner_user_id == row["auditor_id"]:
                raise bad_request("The auditor does not close the points of their own audit. Choose someone at the site.", key="err.saudit_owner_auditor")
            if not await user_has_site(c, a.owner_user_id, row["site_id"]):
                raise bad_request("Choose a responsible person at this site.", key="err.owner_required")
            if a.due_on < today():
                raise bad_request("Choose today or a later date.", key="err.saudit_date")
            draft = ActionDraft(client_uuid=new_uuid(), title=f"{row['case_no']} / {p['number']}: {p['description']}"[:480], problem=p["recommendation"],
                                owner_user_id=a.owner_user_id, department_id=a.department_id, band=p["band"],
                                due_at=datetime.combine(a.due_on, time(23, 59), tzinfo=db.TZ),
                                interim_control=p["recommendation"] or "As recorded in the safety audit point.")
            act = await actions_wf.create(c, user, draft, org_id=user.org_id, site=site, area_id=p["area_id"], source_type="safety_audit_point", source_id=p["id"])
            await c.execute("update safety_audit_points set status='open',action_id=$2 where id=$1", p["id"], act["id"])
            made.append(act)
        final = "shared" if made else "closed"  # an audit with nothing to do is shared and closed in one step
        await c.execute("update safety_audits set status=$2,review_note=$3,reviewed_by=$4,shared_at=now(),closed_at=case when $2='closed' then now() end where id=$1",
                        row["id"], final, body.review_note, user.id)
        await step(c, user, row, "shared", f"{len(made)} point(s) assigned. {body.review_note[:300]}")
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="safety_audit", record_id=row["id"],
                    changes={"status": ["submitted", final], "actions": [m["case_no"] for m in made]})
        team = await users_with_roles(c, row["site_id"], ["site_safety_officer"], user.org_id)
        group = await obs_wf.group_members(c, row["site_id"], user.org_id, [m.get("department_id") for m in made])
        first_due = min((m["due_at"] for m in made), default=None)
        await tell(c, row, [x for x in {*team, *group, row["auditor_id"]} if x != user.id], "saudit_shared", by=user.name, points=len(made),
                   due=first_due.astimezone(db.TZ).strftime("%d %b %Y") if first_due else "-")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


async def point_done(c, actor: AuthUser | None, action: dict) -> None:
    """Called when an action from an audit point is verified or cancelled: close the point, and the audit with its last point."""
    p = await db.one("select * from safety_audit_points where id=$1", [action["source_id"]], c)
    if not p or p["status"] != "open":
        return
    row = await db.one("select a.*,s.code as site_code from safety_audits a join sites s on s.id=a.site_id where a.id=$1 for update of a", [p["audit_id"]], c)
    if action["status"] == "cancelled":
        await c.execute("update safety_audit_points set status='dropped',drop_reason=$2,dropped_by=$3 where id=$1", p["id"],
                        "Action cancelled: " + (action.get("cancel_reason") or ""), actor.id if actor else None)
        await step(c, actor, row, "point_dropped", f"{p['number']}: action {action['case_no']} cancelled")
    else:
        await c.execute("update safety_audit_points set status='closed',closed_at=now() where id=$1", p["id"])
        await step(c, actor, row, "point_closed", f"{p['number']}: {action['case_no']}")
    left = await c.fetchval("select count(*) from safety_audit_points where audit_id=$1 and status='open'", row["id"])
    if not left and row["status"] == "shared":
        await c.execute("update safety_audits set status='closed',closed_at=now() where id=$1", row["id"])
        await step(c, actor, row, "closed", "")
        await audit(c, org_id=row["org_id"], actor=actor, actor_role="system" if actor is None else "", action="transition", site_id=row["site_id"],
                    record_type="safety_audit", record_id=row["id"], changes={"status": ["shared", "closed"]})
        heads = await users_with_roles(c, None, ["hse_manager"], row["org_id"])
        await tell(c, row, list({row["assigned_by"], row["auditor_id"], *heads} - {actor.id if actor else None}), "saudit_closed")


REPORT_COLS = ["audit", "site", "audit_on", "auditor", "point", "area", "location", "description", "recommendation", "risk_band", "point_status",
               "responsible", "department", "due", "action", "action_status", "closed_on", "closure_approved_by"]


async def report_rows(c, user: AuthUser, audit_ids: list[str]) -> list[list]:
    rows = await db.q(
        f"""select a.case_no as audit,s.code as site,a.audit_on,coalesce(nullif(ap.full_name,''),au.employee_code) as auditor,sp.number as point,
                   ar.code as area,sp.location,sp.description,sp.recommendation,sp.band as risk_band,sp.status as point_status,{NAME} as responsible,
                   d.code as department,x.due_at as due,x.case_no as action,x.status as action_status,sp.closed_at as closed_on,
                   (select coalesce(nullif(p2.full_name,''),u2.employee_code) from users u2 left join people p2 on p2.id=u2.person_id
                     where u2.id=x.verifier_user_id and x.status='verified') as closure_approved_by
              from safety_audit_points sp join safety_audits a on a.id=sp.audit_id join sites s on s.id=a.site_id
              join users au on au.id=a.auditor_id left join people ap on ap.id=au.person_id left join areas ar on ar.id=sp.area_id
              left join actions x on x.id=sp.action_id left join users u on u.id=x.owner_user_id left join people p on p.id=u.person_id
              left join departments d on d.id=x.department_id
             where sp.audit_id=any($1::uuid[]) and sp.status<>'dropped' order by a.audit_on,a.case_no,sp.number""", [audit_ids], c)
    return [[r[k] for k in REPORT_COLS] for r in rows]


@router.get("/{aid}/report.csv")
async def report(aid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid)
        if not sees_points(user, row):
            raise not_found()
        rows = await report_rows(c, user, [row["id"]])
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="safety_audit", record_id=row["id"], changes={"rows": len(rows)})
        return csv_response([REPORT_COLS] + rows, f"{row['case_no']}.csv")
