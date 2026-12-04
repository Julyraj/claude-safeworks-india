"""Management of change: a proposal is reviewed topic by topic by named people before a site head decides.

A new chemical always gets five reviews: its safety data sheet, where it will be stored, who is competent to
handle it, the emergency response, and the environmental conditions it touches. The server checks what it can:
the SDS review cannot pass without an approved SDS, and the storage review cannot pass while the site's own
storage rules forbid the planned area. Until the change is approved the chemical cannot be received on site.
"""

from __future__ import annotations

from datetime import date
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
from ..rbac import AuthUser, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .chemicals import HAZARD, approved_sds, can_read_register, can_store, storage_conflicts
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/changes")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
TOPIC = Literal["sds", "storage", "competence", "emergency_response", "environmental_conditions", "permits", "risk_assessment"]
CHEMICAL_TOPICS = ["sds", "storage", "competence", "emergency_response", "environmental_conditions"]


class ReviewLine(In):
    topic: TOPIC
    reviewer_user_id: UuidStr
    due_on: date


class NewChemical(In):
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    name: Str200 = Field(min_length=1)
    cas_no: Str200 = ""
    supplier: Str200 = ""
    hazard_classes: list[HAZARD] = Field(default_factory=list, max_length=9)
    unit: Literal["kg", "L"]
    planned_area_id: UuidStr


class Proposal(In):
    client_id: UuidStr
    site_id: UuidStr
    kind: Literal["chemical", "equipment", "process", "contractor", "plant_modification"]
    title: Str200 = Field(min_length=1)
    description: Str2000 = Field(min_length=1)
    target_on: date
    chemical: NewChemical | None = None
    reviews: list[ReviewLine] = Field(min_length=1, max_length=7)


class Revision(In):
    revision: int = Field(ge=1)


class Outcome(Revision):
    outcome: Literal["acceptable", "conditions", "not_acceptable"]
    note: Str2000 = Field(min_length=1)


class Decision(Revision):
    note: Str2000 = Field(min_length=1)


async def change_at(conn, user: AuthUser, cid: str, revision: int | None = None) -> dict:
    row = await db.one(
        f"""select g.*,s.code as site_code,{NAME} as proposer from change_requests g join sites s on s.id=g.site_id
              join users u on u.id=g.proposed_by left join people p on p.id=u.person_id where g.id=$1 and g.org_id=$2"""
        + (" for update of g" if revision is not None else ""),
        [uuid_param(cid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    mine = row["proposed_by"] == user.id or await db._db(conn).fetchval(
        "select 1 from change_reviews where change_id=$1 and reviewer_user_id=$2 limit 1", row["id"], user.id)
    if not (can_read_register(user, row["site_id"]) or mine):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The change request was updated. Reload the current revision.")
    return row


async def bump(conn, user: AuthUser, row: dict, event: str, changes: dict | None = None) -> None:
    await conn.execute("update change_requests set revision=revision+1 where id=$1", row["id"])
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="change_request", record_id=row["id"],
                changes={"event": event, **(changes or {})})


async def detail(conn, user: AuthUser, cid: str) -> dict:
    row = await change_at(conn, user, cid)
    site = row["site_id"]
    row["reviews"] = await db.q(
        f"""select r.id,r.topic,r.reviewer_user_id,r.due_on,r.outcome,r.note,r.decided_at,{NAME} as reviewer,(r.outcome='pending' and r.due_on<current_date) as overdue
              from change_reviews r join users u on u.id=r.reviewer_user_id left join people p on p.id=u.person_id where r.change_id=$1
             order by array_position(array['sds','storage','competence','emergency_response','environmental_conditions','permits','risk_assessment'],r.topic)""",
        [row["id"]], conn)
    writer = not user.is_read_only
    for r in row["reviews"]:
        r["canDecide"] = writer and row["status"] == "in_review" and r["outcome"] == "pending" and r["reviewer_user_id"] == user.id
    if row["chemical_id"]:
        chem = await db.one("select id,code,name,cas_no,supplier,hazard_classes,unit,status from chemicals where id=$1", [row["chemical_id"]], conn)
        chem["sds"] = await approved_sds(conn, chem["id"])
        chem["sdsRecorded"] = await db._db(conn).fetchval("select max(revision) from chemical_sds where chemical_id=$1", chem["id"])
        row["chemical"] = chem
        row["planned_area"] = await db.one("select code,name_i18n from areas where id=$1", [row["planned_area_id"]], conn)
        row["storageConflicts"] = await storage_conflicts(conn, site, row["planned_area_id"], chem["hazard_classes"], chem["id"])
    # What the reviewers look at: the site's confirmed consent conditions, its approved permit categories and the skills it recognises.
    row["context"] = {
        "conditions": await db.q(
            """select distinct on (i.series_id,k.condition_no) i.id,i.reference_no,k.condition_no,k.summary from regulatory_instruments i
                 join instrument_conditions k on k.instrument_id=i.id where i.site_id=$1 and i.confirmed_at is not null
                order by i.series_id,k.condition_no,i.revision desc""", [site], conn),
        "permitCategories": await db.q("select category,title from permit_templates where site_id=$1 and status='approved' order by category", [site], conn),
        "skills": [r["skill"] for r in await db.q("select distinct skill from site_competencies where site_id=$1 order by skill", [site], conn)],
        "emergencyRevision": await db._db(conn).fetchval(
            "select max(revision) from site_emergency_instructions where site_id=$1 and approved_at is not null", site),
    }
    decided = all(r["outcome"] != "pending" for r in row["reviews"])
    head = writer and row["status"] == "in_review" and user.is_site_head(site) and user.id != row["proposed_by"]
    row["canApprove"] = head and decided and all(r["outcome"] != "not_acceptable" for r in row["reviews"])
    row["canReject"] = head
    return row


@router.get("")
async def changes(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    wide = [s for s in sites if can_read_register(user, s)]
    rows = await db.q(
        f"""select g.id,g.case_no,g.site_id,s.code as site_code,g.kind,g.title,g.target_on,g.status,{NAME} as proposer,
                   (select count(*) from change_reviews r where r.change_id=g.id)::int as reviews,
                   (select count(*) from change_reviews r where r.change_id=g.id and r.outcome='pending')::int as pending,
                   exists(select 1 from change_reviews r where r.change_id=g.id and r.reviewer_user_id=$3 and r.outcome='pending') as waits_for_me
              from change_requests g join sites s on s.id=g.site_id join users u on u.id=g.proposed_by left join people p on p.id=u.person_id
             where g.org_id=$1 and g.site_id=any($4::uuid[]) and ($5::uuid is null or g.site_id=$5)
               and (g.site_id=any($2::uuid[]) or g.proposed_by=$3 or exists(select 1 from change_reviews r where r.change_id=g.id and r.reviewer_user_id=$3))
               and ($6='all' or g.status='in_review') order by (g.status<>'in_review'),g.target_on""",
        [user.org_id, wide, user.id, sites, siteId, status])
    if export:
        if not wide:
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="change_request", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "kind", "title", "target_on", "status", "proposer", "reviews", "pending"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "change-requests.csv")
    return JSON({"changes": rows, "proposerSites": [s for s in sites if can_store(user, s)]}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_store(user, site_id):
        raise forbidden()
    return JSON({
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "people": await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site_id]),
    }, headers=PRIVATE)


@router.post("")
async def propose(body: Proposal, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_scope(user, body.site_id)
    if not can_store(user, body.site_id):
        raise forbidden()
    topics = [r.topic for r in body.reviews]
    if len(set(topics)) != len(topics):
        raise bad_request("Each review topic is listed once.")
    if (body.kind == "chemical") != bool(body.chemical):
        raise bad_request("A chemical change describes the chemical; other changes do not.")
    if body.kind == "chemical" and not set(CHEMICAL_TOPICS) <= set(topics):
        raise bad_request("A new chemical is reviewed for its SDS, storage, competence, emergency response and environmental conditions.")
    if body.target_on < db.to_date(db.local_date()) or any(r.due_on > body.target_on for r in body.reviews):
        raise bad_request("The change is planned for today or later, and every review is due by then.")
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from change_requests where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The change identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        for r in body.reviews:
            if not await user_has_site(c, r.reviewer_user_id, body.site_id):
                raise bad_request("Choose reviewers who work at this site.")
        chemical_id = None
        if body.chemical:
            k = body.chemical
            if not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", k.planned_area_id, body.site_id):
                raise bad_request("Choose a storage area of this site.")
            if await c.fetchval("select 1 from chemicals where site_id=$1 and upper(code)=upper($2)", body.site_id, k.code):
                raise conflict("A chemical with this code is already in the register.")
            chemical_id = str(await c.fetchval(
                """insert into chemicals(org_id,site_id,code,name,cas_no,supplier,hazard_classes,unit,status,basis,created_by)
                   values($1,$2,$3,$4,$5,$6,$7,$8,'proposed','change_request',$9) returning id""",
                user.org_id, body.site_id, k.code.upper(), k.name, k.cas_no, k.supplier, sorted(set(k.hazard_classes)), k.unit, user.id))
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "moc")
        row = await db.one(
            """insert into change_requests(client_id,org_id,site_id,case_no,kind,title,description,target_on,chemical_id,planned_area_id,proposed_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id,case_no""",
            [body.client_id, user.org_id, body.site_id, case_no, body.kind, body.title, body.description, body.target_on, chemical_id,
             body.chemical.planned_area_id if body.chemical else None, user.id], c)
        for r in body.reviews:
            await c.execute("insert into change_reviews(change_id,topic,reviewer_user_id,due_on) values($1,$2,$3,$4)", row["id"], r.topic, r.reviewer_user_id, r.due_on)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="change_request", record_id=row["id"],
                    changes={"caseNo": case_no, "kind": body.kind, "topics": topics, "chemicalId": chemical_id})
        await notify(c, org_id=user.org_id, recipients=[r.reviewer_user_id for r in body.reviews], event_type="change_request", record_type="change_request",
                     record_id=row["id"], key="change_review", params={"caseNo": case_no, "title": body.title[:150], "on": body.target_on.isoformat()},
                     link=f"/changes/{row['id']}", exclude=[user.id])
        return JSON({**row, "chemicalId": chemical_id}, headers=PRIVATE)


@router.get("/{cid}")
async def change(cid: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, cid), headers=PRIVATE)


@router.post("/{cid}/reviews/{rid}")
async def decide_review(cid: str, rid: str, body: Outcome, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await change_at(c, user, cid, body.revision)
        if row["status"] != "in_review":
            raise conflict("This change request is already decided.")
        r = await db.one("select * from change_reviews where id=$1 and change_id=$2 for update", [uuid_param(rid), row["id"]], c)
        if not r:
            raise not_found()
        if r["reviewer_user_id"] != user.id:
            raise forbidden("Only the named reviewer records this review.")
        if r["outcome"] != "pending":
            raise conflict("This review is already recorded.")
        if body.outcome != "not_acceptable" and row["chemical_id"]:
            chem = await db.one("select id,hazard_classes from chemicals where id=$1", [row["chemical_id"]], c)
            if r["topic"] == "sds" and not await approved_sds(c, chem["id"]):
                raise conflict("The safety data sheet for this chemical has not been recorded and approved yet.")
            if r["topic"] == "storage" and body.outcome == "acceptable":
                clash = await storage_conflicts(c, row["site_id"], row["planned_area_id"], chem["hazard_classes"], chem["id"])
                if clash:
                    k = clash[0]
                    raise conflict(f"The site's storage rule {k['rule_ref']} does not allow this chemical in the same area as {k['code']} {k['name']}. "
                                   "Record conditions, or that the storage is not acceptable.")
        await c.execute("update change_reviews set outcome=$2,note=$3,decided_at=now() where id=$1", r["id"], body.outcome, body.note)
        await bump(c, user, row, "review_recorded", {"topic": r["topic"], "outcome": body.outcome})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{cid}/{operation}")
async def decide(cid: str, operation: Literal["approve", "reject"], body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await change_at(c, user, cid, body.revision)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["proposed_by"] == user.id:
            raise forbidden("A different person from the proposer decides the change.")
        if row["status"] != "in_review":
            raise conflict("This change request is already decided.")
        outcomes = [r["outcome"] for r in await c.fetch("select outcome from change_reviews where change_id=$1", row["id"])]
        if operation == "approve":
            if "pending" in outcomes:
                raise conflict("Every review must be recorded before the change is approved.")
            if "not_acceptable" in outcomes:
                raise conflict("A review found the change not acceptable. Reject it, or raise a new request once that is resolved.")
        status = "approved" if operation == "approve" else "rejected"
        await c.execute("update change_requests set status=$2,decided_by=$3,decided_at=now(),decision_note=$4 where id=$1", row["id"], status, user.id, body.note)
        if row["chemical_id"]:
            await c.execute("update chemicals set status=$2 where id=$1", row["chemical_id"], "approved" if status == "approved" else "withdrawn")
        await bump(c, user, row, status)
        await notify(c, org_id=user.org_id, recipients=[row["proposed_by"]], event_type="change_request", record_type="change_request", record_id=row["id"],
                     key="change_decided", params={"caseNo": row["case_no"], "title": row["title"][:150]}, link=f"/changes/{row['id']}", exclude=[user.id])
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
