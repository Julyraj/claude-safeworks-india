"""Management review, the gap review opened by a new edition of a standard, and the site evidence pack.

A management review gathers the period's figures from the operational records (nobody retypes them), records
leadership decisions with an owner and a date, and is frozen when its chair approves it. Decisions that are still
open come back as an input to the next review.

A gap review lists every control the site wrote under the earlier edition, each with its owner and a date, and is
closed only when every line is carried over, revised, replaced or marked not applicable.

The evidence pack is one self-contained page for one site: references, controls with their evidence index, audits
and findings, actions and management decisions. It carries record numbers and dates, never the restricted content
of a record, and nothing from another site.
"""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from starlette.responses import Response

from .. import db
from ..audit import audit
from ..auth import require_user
from ..config import config
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, uuid_param
from ..numbers import next_case_no
from ..rbac import AuthUser, require_officer, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site, user_roles_at
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
REF = "st.code||':'||e.edition||case when e.amendment<>'' then ' + '||e.amendment else '' end"


# =================================================================== management review
class NewReview(In):
    client_id: UuidStr
    site_id: UuidStr
    period_from: date
    period_to: date
    held_on: date
    chair_id: UuidStr
    attendees: Str2000 = Field(min_length=1)
    resource_needs: Str2000 = ""


class Revision(In):
    revision: int = Field(ge=1)


class NewDecision(Revision):
    decision: Str2000 = Field(min_length=1)
    owner_user_id: UuidStr
    due_on: date


class Needs(Revision):
    resource_needs: Str2000 = Field(min_length=1)


class Done(In):
    follow_up: Str2000 = Field(min_length=1)


async def inputs_for(conn, site_id: str, start: date, end: date, review_id: str | None = None) -> dict:
    """The period's figures, read from the records themselves. Counts and record numbers only."""
    tz, after = config.timezone, end + timedelta(days=1)
    args = [site_id, start, after, tz]

    async def groups(sql: str) -> dict:
        return {r["k"]: r["n"] for r in await db.q(sql, args, conn)}

    exceptions = await db.q(
        """select case_no,kind,status,(resample_id is not null) as resample_passed from env_exceptions
            where site_id=$1 and (detected_at at time zone $4)::date>=$2 and (detected_at at time zone $4)::date<$3 order by detected_at""",
        args, conn)
    findings = await db.q(
        """select a.case_no||' / '||f.number as ref,f.kind,f.status,f.reference,f.clause_ref from ims_findings f join ims_audits a on a.id=f.audit_id
            where f.site_id=$1 and (f.raised_at at time zone $4)::date>=$2 and (f.raised_at at time zone $4)::date<$3 order by f.raised_at""",
        args, conn)
    acts = await db.one(
        """select count(*) filter (where status not in ('verified','cancelled'))::int as open,
                  count(*) filter (where status not in ('verified','cancelled') and due_at<now())::int as overdue,
                  count(*) filter (where status='verified' and (verified_at at time zone $4)::date>=$2 and (verified_at at time zone $4)::date<$3)::int as verified_in_period,
                  count(*) filter (where reopen_count>0 and (updated_at at time zone $4)::date>=$2 and (updated_at at time zone $4)::date<$3)::int as failed_verification
             from actions where site_id=$1""",
        args, conn)
    controls = await db.one(
        """select count(*)::int as applicable,count(*) filter (where rv.conclusion='current' and rv.next_review>=current_date
                         and exists(select 1 from evidence_links l where l.control_id=k.id))::int as current
             from ims_controls k left join lateral (select conclusion,next_review from ims_control_reviews r where r.control_id=k.id
                                                    order by reviewed_on desc,recorded_at desc limit 1) rv on true
            where k.site_id=$1 and k.active and exists(select 1 from site_standard_adoptions a where a.site_id=k.site_id and a.edition_id=k.edition_id and a.state='adopted')""",
        [site_id], conn)
    earlier = await db.q(
        f"""select d.id,m.case_no,d.decision,d.due_on,{NAME} as owner,(d.due_on<current_date) as overdue from review_decisions d
              join management_reviews m on m.id=d.review_id join users u on u.id=d.owner_user_id left join people p on p.id=u.person_id
             where d.site_id=$1 and d.done_at is null and m.status='approved' and ($2::uuid is null or m.id<>$2) order by d.due_on""",
        [site_id, review_id], conn)
    return {
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "workerFeedback": {
            "reportsByType": await groups("""select type as k,count(*)::int as n from observations where site_id=$1 and (captured_at at time zone $4)::date>=$2
                                              and (captured_at at time zone $4)::date<$3 group by type"""),
            "anonymousReports": await db._db(conn).fetchval(
                """select count(*) from observations where site_id=$1 and anonymous and (captured_at at time zone $4)::date>=$2
                      and (captured_at at time zone $4)::date<$3""", *args),
            "closedWithFeedbackToReporter": await db._db(conn).fetchval(
                """select count(*) from observations where site_id=$1 and status='closed' and closure_feedback_sent_at is not null
                      and (closed_at at time zone $4)::date>=$2 and (closed_at at time zone $4)::date<$3""", *args),
        },
        "incidents": {
            "byClass": await groups("""select event_class as k,count(*)::int as n from incidents where site_id=$1 and (learned_at at time zone $4)::date>=$2
                                        and (learned_at at time zone $4)::date<$3 group by event_class"""),
            "highPotential": await db._db(conn).fetchval(
                """select count(*) from incidents where site_id=$1 and high_potential and (learned_at at time zone $4)::date>=$2
                      and (learned_at at time zone $4)::date<$3""", *args),
            "openInvestigations": await db._db(conn).fetchval("select count(*) from incidents where site_id=$1 and status<>'closed'", site_id),
        },
        "environment": {
            "resultsValidated": await db._db(conn).fetchval(
                """select count(*) from env_results where site_id=$1 and status='validated' and (sampled_at at time zone $4)::date>=$2
                      and (sampled_at at time zone $4)::date<$3""", *args),
            "exceptions": exceptions,  # every exception detected in the period, whatever became of it
        },
        "fire": {"impairments": await db._db(conn).fetchval(
            """select count(*) from fire_impairments where site_id=$1 and (started_at at time zone $4)::date>=$2 and (started_at at time zone $4)::date<$3""", *args),
                 "open": await db._db(conn).fetchval("select count(*) from fire_impairments where site_id=$1 and status<>'closed'", site_id)},
        "approvals": {"renewalsPending": await db._db(conn).fetchval(
            "select count(*) from instrument_renewals where site_id=$1 and status in ('preparing','submitted','acknowledged')", site_id)},
        "audits": {
            "held": await db.q("""select case_no,title,status from ims_audits where site_id=$1 and planned_on>=$2 and planned_on<$3 order by planned_on""", args[:3], conn),
            "findings": findings,
        },
        "actions": acts,
        "controls": controls,
        "earlierDecisions": earlier,
        "notRecordedHere": ["objectives and targets", "safety committee minutes", "training coverage"],
    }


async def review_at(conn, user: AuthUser, rid: str, revision: int | None = None) -> dict:
    row = await db.one(
        f"""select m.*,s.code as site_code,{NAME} as chair from management_reviews m join sites s on s.id=m.site_id
              join users u on u.id=m.chair_id left join people p on p.id=u.person_id where m.id=$1 and m.org_id=$2"""
        + (" for update of m" if revision is not None else ""),
        [uuid_param(rid), user.org_id], conn)
    if not row or row["site_id"] not in view_sites(user):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The review was updated. Reload the current revision.")
    return row


async def review_detail(conn, user: AuthUser, rid: str) -> dict:
    row = await review_at(conn, user, rid)
    if row["status"] == "draft":  # live until the chair approves; afterwards the stored copy
        row["inputs"] = await inputs_for(conn, row["site_id"], row["period_from"], row["period_to"], row["id"])
    row["decisions"] = await db.q(
        f"""select d.id,d.decision,d.owner_user_id,d.due_on,d.done_at,d.follow_up,{NAME} as owner from review_decisions d
              join users u on u.id=d.owner_user_id left join people p on p.id=u.person_id where d.review_id=$1 order by d.created_at""",
        [row["id"]], conn)
    writer, site = not user.is_read_only, row["site_id"]
    row["canEdit"] = writer and row["status"] == "draft" and user.is_officer_plus(site)
    row["canApprove"] = writer and row["status"] == "draft" and user.id == row["chair_id"] and bool(row["decisions"])
    for d in row["decisions"]:
        d["canFollowUp"] = writer and row["status"] == "approved" and not d["done_at"] and (user.is_officer_plus(site) or user.id == d["owner_user_id"])
    if row["canEdit"]:
        row["people"] = await site_people(conn, user, site)
    return row


async def site_people(conn, user: AuthUser, site_id: str) -> list[dict]:
    return await db.q(
        f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
             where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
               and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
        [user.org_id, site_id], conn)


@router.get("/management-reviews")
async def reviews(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    sites = view_sites(user)
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select m.id,m.case_no,m.site_id,s.code as site_code,m.period_from,m.period_to,m.held_on,m.status,{NAME} as chair,
                   (select count(*) from review_decisions d where d.review_id=m.id)::int as decisions,
                   (select count(*) from review_decisions d where d.review_id=m.id and d.done_at is null)::int as open_decisions
              from management_reviews m join sites s on s.id=m.site_id join users u on u.id=m.chair_id left join people p on p.id=u.person_id
             where m.org_id=$1 and m.site_id=any($2::uuid[]) order by m.held_on desc""",
        [user.org_id, [siteId] if siteId else sites])
    heads = {s: await site_people(None, user, s) for s in user.officer_sites()[:20]}
    return JSON({"reviews": rows, "officerSites": user.officer_sites(), "people": heads}, headers=PRIVATE)


@router.post("/management-reviews")
async def new_review(body: NewReview, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    today = db.to_date(db.local_date())
    if body.period_to < body.period_from or body.period_to > today or body.held_on > today or body.held_on < body.period_to:
        raise bad_request("The review is held on or after the last day of a period that has ended.")
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from management_reviews where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The review identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        if not (await user_roles_at(c, body.chair_id, body.site_id) & {"site_head", "hse_manager"}):
            raise bad_request("The chair is a site head or the HSE manager.")
        case_no = await next_case_no(c, await c.fetchval("select code from sites where id=$1", body.site_id), "mrv", datetime.now(timezone.utc))
        row = await db.one(
            """insert into management_reviews(client_id,org_id,site_id,case_no,period_from,period_to,held_on,chair_id,attendees,resource_needs,created_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id,case_no""",
            [body.client_id, user.org_id, body.site_id, case_no, body.period_from, body.period_to, body.held_on, body.chair_id, body.attendees,
             body.resource_needs, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="management_review", record_id=row["id"],
                    changes={"caseNo": case_no, "from": body.period_from.isoformat(), "to": body.period_to.isoformat()})
        return JSON(row, headers=PRIVATE)


@router.get("/management-reviews/{rid}")
async def one_review(rid: str, user: AuthUser = Depends(require_user())):
    return JSON(await review_detail(None, user, rid), headers=PRIVATE)


async def review_step(conn, user: AuthUser, row: dict, event: str, changes: dict | None = None) -> None:
    await conn.execute("update management_reviews set revision=revision+1 where id=$1", row["id"])
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="management_review", record_id=row["id"],
                changes={"event": event, **(changes or {})})


@router.post("/management-reviews/{rid}/decisions")
async def add_decision(rid: str, body: NewDecision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await review_at(c, user, rid, body.revision)
        require_officer(user, row["site_id"])
        if row["status"] != "draft":
            raise conflict("The minutes are approved. Record new decisions in the next review.")
        if body.due_on < row["held_on"]:
            raise bad_request("The due date comes after the review.")
        if not await user_has_site(c, body.owner_user_id, row["site_id"]):
            raise bad_request("Choose an owner at this site.")
        await c.execute("insert into review_decisions(review_id,site_id,decision,owner_user_id,due_on,created_by) values($1,$2,$3,$4,$5,$6)",
                        row["id"], row["site_id"], body.decision, body.owner_user_id, body.due_on, user.id)
        await review_step(c, user, row, "decision_added", {"ownerUserId": body.owner_user_id, "dueOn": body.due_on.isoformat()})
        return JSON(await review_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/management-reviews/{rid}/needs")
async def set_needs(rid: str, body: Needs, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await review_at(c, user, rid, body.revision)
        require_officer(user, row["site_id"])
        if row["status"] != "draft":
            raise conflict("The minutes are approved.")
        await c.execute("update management_reviews set resource_needs=$2 where id=$1", row["id"], body.resource_needs)
        await review_step(c, user, row, "resource_needs")
        return JSON(await review_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/management-reviews/{rid}/approve")
async def approve_review(rid: str, body: Revision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await review_at(c, user, rid, body.revision)
        if user.id != row["chair_id"]:
            raise forbidden("The chair approves the minutes.")
        if row["status"] != "draft":
            raise conflict("The minutes are already approved.")
        if not await c.fetchval("select 1 from review_decisions where review_id=$1 limit 1", row["id"]):
            raise conflict("Record at least one decision, with its owner and date, before approving the minutes.")
        frozen = await inputs_for(c, row["site_id"], row["period_from"], row["period_to"], row["id"])
        await c.execute("update management_reviews set status='approved',inputs=$2,approved_at=now() where id=$1", row["id"], frozen)
        await review_step(c, user, row, "approved")
        return JSON(await review_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/management-reviews/decisions/{did}/done")
async def decision_done(did: str, body: Done, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        d = await db.one(
            """select d.*,m.status,m.org_id from review_decisions d join management_reviews m on m.id=d.review_id where d.id=$1 and m.org_id=$2 for update of d""",
            [uuid_param(did), user.org_id], c)
        if not d or not user.in_scope(d["site_id"]) or not (user.is_officer_plus(d["site_id"]) or user.id == d["owner_user_id"]):
            raise not_found()
        if d["status"] != "approved" or d["done_at"]:
            raise conflict("Only an open decision of approved minutes is followed up.")
        await c.execute("update review_decisions set done_at=now(),done_by=$2,follow_up=$3 where id=$1", d["id"], user.id, body.follow_up)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=d["site_id"], record_type="review_decision", record_id=d["id"],
                    changes={"event": "followed_up"})
        return JSON({"id": d["id"], "reviewId": d["review_id"]}, headers=PRIVATE)


# =================================================================== gap review for a new edition
class Resolve(In):
    outcome: Literal["carried_over", "revised", "not_applicable"]
    note: Str2000 = Field(min_length=1)
    clause_ref: Str200 = ""          # the clause number in the new edition, when it moved
    control: Str2000 = ""            # the revised wording of the control (outcome "revised")


class NewItem(In):
    clause_ref: Str200 = Field(min_length=1)
    summary: Str2000 = Field(min_length=1, max_length=400)
    owner_user_id: UuidStr
    due_on: date


async def open_gap_review(conn, user: AuthUser, site_id: str, to_edition_id: str, due_on: date) -> dict | None:
    """Called when a site records a decision on an edition: one line per control it holds under another edition of
    the same standard, each with that control's owner and the date given."""
    earlier = await db.q(
        """select k.id,k.edition_id,k.clause_ref,k.summary,k.owner_user_id from ims_controls k join standard_editions e on e.id=k.edition_id
            where k.site_id=$1 and k.active and e.id<>$2 and e.standard_id=(select standard_id from standard_editions where id=$2)
            order by k.clause_ref""",
        [site_id, to_edition_id], conn)
    if not earlier:
        return None
    by_edition: dict[str, list[dict]] = {}
    for k in earlier:
        by_edition.setdefault(k["edition_id"], []).append(k)
    site_code = await conn.fetchval("select code from sites where id=$1", site_id)
    made = None
    for from_edition, controls in by_edition.items():
        if await conn.fetchval("select 1 from gap_reviews where site_id=$1 and from_edition_id=$2 and to_edition_id=$3", site_id, from_edition, to_edition_id):
            continue
        case_no = await next_case_no(conn, site_code, "gap")
        made = await db.one(
            "insert into gap_reviews(org_id,site_id,case_no,from_edition_id,to_edition_id,due_on,opened_by) values($1,$2,$3,$4,$5,$6,$7) returning id,case_no",
            [user.org_id, site_id, case_no, from_edition, to_edition_id, due_on, user.id], conn)
        for k in controls:
            await conn.execute("insert into gap_review_items(review_id,control_id,clause_ref,summary,owner_user_id,due_on) values($1,$2,$3,$4,$5,$6)",
                               made["id"], k["id"], k["clause_ref"], k["summary"], k["owner_user_id"], due_on)
        await audit(conn, org_id=user.org_id, actor=user, action="create", site_id=site_id, record_type="gap_review", record_id=made["id"],
                    changes={"caseNo": case_no, "lines": len(controls), "dueOn": due_on.isoformat()})
    return made


async def gap_at(conn, user: AuthUser, gid: str, lock: bool = False) -> dict:
    row = await db.one(
        f"""select g.*,s.code as site_code,(select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.from_edition_id) as from_reference,
                   (select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.to_edition_id) as to_reference
              from gap_reviews g join sites s on s.id=g.site_id where g.id=$1 and g.org_id=$2""" + (" for update of g" if lock else ""),
        [uuid_param(gid), user.org_id], conn)
    if not row:
        raise not_found()
    # Officers and auditors of the site, and anyone who owns a line of this review.
    owns = user.in_scope(row["site_id"]) and await db._db(conn).fetchval(
        "select 1 from gap_review_items where review_id=$1 and owner_user_id=$2 limit 1", row["id"], user.id)
    if row["site_id"] not in view_sites(user) and not owns:
        raise not_found()
    return row


async def gap_detail(conn, user: AuthUser, gid: str) -> dict:
    row = await gap_at(conn, user, gid)
    row["items"] = await db.q(
        f"""select i.id,i.control_id,i.clause_ref,i.summary,i.owner_user_id,i.due_on,i.outcome,i.note,i.new_control_id,i.resolved_at,{NAME} as owner,
                   (i.outcome='pending' and i.due_on<current_date) as overdue from gap_review_items i
              join users u on u.id=i.owner_user_id left join people p on p.id=u.person_id where i.review_id=$1 order by i.clause_ref,i.id""",
        [row["id"]], conn)
    writer, site = not user.is_read_only, row["site_id"]
    for i in row["items"]:
        i["canResolve"] = writer and row["status"] == "open" and i["outcome"] == "pending" and (user.is_officer_plus(site) or user.id == i["owner_user_id"])
    row["canAdd"] = writer and row["status"] == "open" and user.is_officer_plus(site)
    row["canClose"] = writer and row["status"] == "open" and user.is_site_head(site) and all(i["outcome"] != "pending" for i in row["items"])
    if row["canAdd"]:
        row["people"] = await site_people(conn, user, site)
    return row


@router.get("/ims/sites/{site_id}/gap-reviews")
async def gap_reviews(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    if site_id not in view_sites(user):
        raise not_found()
    return JSON(await db.q(
        f"""select g.id,g.case_no,g.status,g.due_on,g.opened_at,
                   (select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.from_edition_id) as from_reference,
                   (select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.to_edition_id) as to_reference,
                   (select count(*) from gap_review_items i where i.review_id=g.id)::int as lines,
                   (select count(*) from gap_review_items i where i.review_id=g.id and i.outcome='pending')::int as pending
              from gap_reviews g where g.site_id=$1 order by g.opened_at desc""", [site_id]), headers=PRIVATE)


@router.get("/ims/gap-reviews/{gid}")
async def gap_review(gid: str, user: AuthUser = Depends(require_user())):
    return JSON(await gap_detail(None, user, gid), headers=PRIVATE)


@router.post("/ims/gap-reviews/{gid}/items")
async def add_gap_item(gid: str, body: NewItem, user: AuthUser = Depends(require_user())):
    """A requirement that is new in this edition and has no earlier control."""
    require_writer(user)
    async with db.tx() as c:
        row = await gap_at(c, user, gid, True)
        require_officer(user, row["site_id"])
        if row["status"] != "open":
            raise conflict("This gap review is closed.")
        if not await user_has_site(c, body.owner_user_id, row["site_id"]):
            raise bad_request("Choose an owner at this site.")
        await c.execute("insert into gap_review_items(review_id,clause_ref,summary,owner_user_id,due_on) values($1,$2,$3,$4,$5)",
                        row["id"], body.clause_ref, body.summary, body.owner_user_id, body.due_on)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=row["site_id"], record_type="gap_review", record_id=row["id"],
                    changes={"event": "line_added", "clause": body.clause_ref})
        return JSON(await gap_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/ims/gap-reviews/items/{iid}/resolve")
async def resolve_gap_item(iid: str, body: Resolve, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        i = await db.one("select * from gap_review_items where id=$1 for update", [uuid_param(iid)], c)
        if not i:
            raise not_found()
        row = await gap_at(c, user, i["review_id"], True)
        if not (user.is_officer_plus(row["site_id"]) or user.id == i["owner_user_id"]):
            raise forbidden()
        if row["status"] != "open" or i["outcome"] != "pending":
            raise conflict("This line is already decided.")
        new_id = None
        if body.outcome != "not_applicable":
            old = await db.one("select * from ims_controls where id=$1", [i["control_id"]], c) if i["control_id"] else None
            if body.outcome == "revised" and not body.control:
                raise bad_request("Give the revised wording of the control.")
            if not old and not body.control:
                raise bad_request("Write the control for this new requirement.")
            new_id = await c.fetchval(
                """insert into ims_controls(org_id,site_id,edition_id,clause_ref,summary,process,control,expected_evidence,owner_user_id,reviewer_user_id,created_by)
                   values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id""",
                user.org_id, row["site_id"], row["to_edition_id"], body.clause_ref or i["clause_ref"], i["summary"],
                old["process"] if old else i["summary"][:200], body.control or old["control"],
                old["expected_evidence"] if old else "To be defined at the first review", i["owner_user_id"], old["reviewer_user_id"] if old else None, user.id)
        outcome = "new_control" if (new_id and not i["control_id"]) else body.outcome
        await c.execute("update gap_review_items set outcome=$2,note=$3,new_control_id=$4,resolved_by=$5,resolved_at=now() where id=$1",
                        i["id"], outcome, body.note, new_id, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=row["site_id"], record_type="gap_review", record_id=row["id"],
                    changes={"event": "line_resolved", "clause": i["clause_ref"], "outcome": outcome, "newControlId": new_id})
        return JSON(await gap_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/ims/gap-reviews/{gid}/close")
async def close_gap_review(gid: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await gap_at(c, user, gid, True)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["status"] != "open":
            raise conflict("This gap review is already closed.")
        if await c.fetchval("select 1 from gap_review_items where review_id=$1 and outcome='pending' limit 1", row["id"]):
            raise conflict("Every line needs a decision before the gap review is closed.")
        await c.execute("update gap_reviews set status='closed',closed_by=$2,closed_at=now() where id=$1", row["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="gap_review", record_id=row["id"],
                    changes={"event": "closed"})
        return JSON(await gap_detail(c, user, row["id"]), headers=PRIVATE)


# =================================================================== evidence pack
def _table(head: list[str], rows: list[list]) -> str:
    if not rows:
        return "<p>None recorded.</p>"
    # stored codes such as minor_nonconformity read as words
    words = lambda v: v.replace("_", " ") if isinstance(v, str) and v.islower() and "_" in v and " " not in v else v
    cells = lambda tag, vals: "".join(f"<{tag}>{html.escape('' if v is None else str(words(v)))}</{tag}>" for v in vals)
    return "<table><thead><tr>" + cells("th", head) + "</tr></thead><tbody>" + "".join("<tr>" + cells("td", r) + "</tr>" for r in rows) + "</tbody></table>"


@router.get("/ims/sites/{site_id}/evidence-pack")
async def evidence_pack(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    if site_id not in view_sites(user):
        raise not_found()
    async with db.tx() as c:
        site = await db.one("select code,name_i18n->>'en' as name from sites where id=$1", [site_id], c)
        adoptions = await db.q(
            f"""select {REF} as reference,st.title,a.state,a.basis,a.adopted_on,a.retired_on,e.publication_status,e.verification from site_standard_adoptions a
                  join standard_editions e on e.id=a.edition_id join standards st on st.id=e.standard_id where a.site_id=$1 order by st.code,a.adopted_on""",
            [site_id], c)
        approvals = await db.q(
            """select reference_no,kind,authority,revision,effective_from,expires_on,(confirmed_at is not null) as confirmed
                 from regulatory_instruments where site_id=$1 order by reference_no,revision""", [site_id], c)
        controls = await db.q(
            f"""select k.id,{REF} as reference,k.clause_ref,k.process,k.control,{NAME} as owner,rv.conclusion,rv.reviewed_on,rv.next_review
                  from ims_controls k join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id
                  join users u on u.id=k.owner_user_id left join people p on p.id=u.person_id
                  left join lateral (select conclusion,reviewed_on,next_review from ims_control_reviews r where r.control_id=k.id
                                     order by reviewed_on desc,recorded_at desc limit 1) rv on true
                 where k.site_id=$1 order by st.code,e.edition,k.clause_ref""", [site_id], c)
        # The index names each record by its number and date only. The record itself opens under its own access rules.
        links = await db.q(
            """select l.control_id,l.record_type,l.label,l.record_date,l.origin from evidence_links l where l.site_id=$1 order by l.record_date""", [site_id], c)
        audits = await db.q(
            f"""select a.id,a.case_no,a.title,a.planned_on,a.status,a.editions,{NAME} as lead from ims_audits a join users u on u.id=a.lead_auditor_id
                  left join people p on p.id=u.person_id where a.site_id=$1 order by a.planned_on""", [site_id], c)
        findings = await db.q(
            """select a.case_no||' / '||f.number as ref,f.kind,f.reference,f.clause_ref,f.requirement,f.objective_evidence,f.status,f.correction,f.cause,f.closed_at,f.id
                 from ims_findings f join ims_audits a on a.id=f.audit_id where f.site_id=$1 order by a.planned_on,f.number""", [site_id], c)
        acts = await db.q(
            """select x.case_no,x.source_type,x.title,x.status,x.due_at::date as due,x.verified_at::date as verified,
                      coalesce((select a.case_no||' / '||f.number from ims_findings f join ims_audits a on a.id=f.audit_id where x.source_type='audit_finding' and f.id=x.source_id),
                               (select e.case_no from env_exceptions e where x.source_type='environmental_exception' and e.id=x.source_id),
                               (select o.case_no from observations o where x.source_type='observation' and o.id=x.source_id),'') as source
                 from actions x where x.site_id=$1 and (x.source_type in ('audit_finding','environmental_exception')
                       or exists(select 1 from evidence_links l where l.site_id=$1 and ((l.record_type='action' and l.record_id=x.id)
                                 or (l.record_type='observation' and x.source_type='observation' and l.record_id=x.source_id))))
                order by x.created_at""", [site_id], c)
        decisions = await db.q(
            f"""select m.case_no,m.held_on,d.decision,{NAME} as owner,d.due_on,d.done_at::date as done,d.follow_up from review_decisions d
                  join management_reviews m on m.id=d.review_id join users u on u.id=d.owner_user_id left join people p on p.id=u.person_id
                 where d.site_id=$1 and m.status='approved' order by m.held_on,d.created_at""", [site_id], c)
        gaps = await db.q(
            f"""select g.case_no,g.status,g.due_on,(select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.from_edition_id) as f,
                       (select {REF} from standard_editions e join standards st on st.id=e.standard_id where e.id=g.to_edition_id) as t,
                       (select count(*) from gap_review_items i where i.review_id=g.id and i.outcome='pending')::int as pending
                  from gap_reviews g where g.site_id=$1 order by g.opened_at""", [site_id], c)
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=site_id, record_type="evidence_pack",
                    changes={"controls": len(controls), "links": len(links), "findings": len(findings), "actions": len(acts), "decisions": len(decisions)})
    by_control: dict[str, list[dict]] = {}
    for link in links:
        by_control.setdefault(link["control_id"], []).append(link)
    now = datetime.now(db.TZ)
    e = html.escape
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Evidence pack " + e(site["code"]) + "</title>",
        "<style>body{font:14px/1.45 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#16202b}h1,h2{margin:1.4rem 0 .4rem}"
        "table{border-collapse:collapse;width:100%;margin:.4rem 0 1rem}th,td{border:1px solid #c9d0d6;padding:.3rem .5rem;text-align:left;vertical-align:top}"
        "th{background:#eef1f4}.note{border-left:4px solid #b24b29;padding:.4rem .8rem;background:#faf3f0}</style></head><body>",
        f"<h1>Evidence pack: {e(site['code'])} {e(site['name'] or '')}</h1>",
        f"<p>Generated {e(now.strftime('%d %b %Y %H:%M'))} (India time) by {e(user.name or user.employee_code)}. One site only.</p>",
        "<p class='note'>This pack lists records by number and date. It does not contain reporters' identities, witness statements, medical or "
        "health records, or any record of another site. Each listed record opens in SafeWorks under its own access rules.</p>",
        "<h2>1. Applicable references</h2>",
        _table(["Reference", "Title", "Site decision", "Basis", "From", "Retired", "Publication", "Catalogue check"],
               [[a["reference"], a["title"], a["state"], a["basis"], a["adopted_on"], a["retired_on"], a["publication_status"], a["verification"]] for a in adoptions]),
        "<h2>2. Regulatory approvals</h2>",
        _table(["Reference", "Kind", "Authority", "Revision", "In force from", "Expires", "Confirmed"],
               [[a["reference_no"], a["kind"], a["authority"], a["revision"], a["effective_from"], a["expires_on"], "yes" if a["confirmed"] else "no"] for a in approvals]),
        "<h2>3. Controls and evidence index</h2>",
    ]
    for k in controls:
        mine = by_control.get(k["id"], [])
        parts.append(f"<h3>{e(k['reference'])} · {e(k['clause_ref'])} · {e(k['process'])}</h3><p>{e(k['control'])}<br>Owner: {e(k['owner'] or '')} · "
                     f"Review: {e(k['conclusion'] or 'not reviewed')} {e(str(k['reviewed_on'] or ''))} · Next review: {e(str(k['next_review'] or ''))}</p>")
        parts.append(_table(["Record type", "Record", "Date", "Linked"], [[m["record_type"], m["label"], m["record_date"], m["origin"]] for m in mine]))
    parts += [
        "<h2>4. Audits</h2>",
        _table(["Audit", "Title", "Planned", "Status", "Lead auditor", "Audited against"],
               [[a["case_no"], a["title"], a["planned_on"], a["status"], a["lead"], "; ".join(x["reference"] for x in a["editions"])] for a in audits]),
        "<h2>5. Findings</h2>",
        _table(["Finding", "Kind", "Reference", "Clause", "Requirement", "Objective evidence", "Correction", "Cause", "Status", "Closed"],
               [[f["ref"], f["kind"], f["reference"], f["clause_ref"], f["requirement"], f["objective_evidence"], f["correction"], f["cause"], f["status"],
                 f["closed_at"].astimezone(db.TZ).date() if f["closed_at"] else ""] for f in findings]),
        "<h2>6. Corrective actions</h2>",
        _table(["Action", "From", "Source", "Title", "Status", "Due", "Verified"],
               [[a["case_no"], a["source_type"], a["source"], a["title"], a["status"], a["due"], a["verified"]] for a in acts]),
        "<h2>7. Management decisions</h2>",
        _table(["Review", "Held", "Decision", "Owner", "Due", "Done", "Follow-up"],
               [[d["case_no"], d["held_on"], d["decision"], d["owner"], d["due_on"], d["done"], d["follow_up"]] for d in decisions]),
        "<h2>8. Gap reviews for new editions</h2>",
        _table(["Gap review", "From", "To", "Due", "Status", "Lines pending"], [[g["case_no"], g["f"], g["t"], g["due_on"], g["status"], g["pending"]] for g in gaps]),
        "</body></html>",
    ]
    return Response("".join(parts), media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"evidence-pack-{site['code']}-{now.date().isoformat()}.html\"",
                             "Cache-Control": "private, no-store", "Vary": "Authorization", "X-Content-Type-Options": "nosniff"})
