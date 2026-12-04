"""Emergency plans, the site's emergency contacts, and drills.

A plan and the contact list are written by an officer and approved by a site head who did not write them; everyone
at the site sees only the approved revision. A drill exercises one approved plan revision. Its record holds who took
part, the headcount at the assembly point against the number expected, what worked and what did not, the corrective
actions for each gap, and a closure by someone who did not coordinate the drill.

Names on the attendance list are shown to the coordinator, officers, verifiers, site heads and auditors. Any other
person at the site sees the drill, and whether they themselves were recorded as taking part.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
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
from ..schemas import ActionDraft, In, Str200, Str2000, UuidStr
from ..workflow import actions
from ..workflow.common import get_site, user_has_site
from .chemicals import can_read_register
from .incidents import PRIVATE

plans = APIRouter(prefix="/api/v1/emergency-plans")
router = APIRouter(prefix="/api/v1/drills")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
SCENARIO = Literal["fire", "evacuation", "chemical_release", "medical", "electrical", "structural", "gas_release", "flood", "other"]


# ================================================================ plans and contacts
class Content(In):
    summary: Str2000 = Field(min_length=1)
    roles: Str2000 = ""
    assembly_point: Str200 = ""
    procedure_ref: Str200 = ""
    review_due: date | None = None
    document: EvidenceFile | None = None


class NewPlan(Content):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    title: Str200 = Field(min_length=2)
    scenario: SCENARIO


class PlanRevision(Content):
    previous_revision: int = Field(ge=0)


class Contact(In):
    role: Str200 = Field(min_length=1)
    name: Str200 = Field(min_length=1)
    phone: str = Field(pattern=r"^[0-9+ ()-]{3,24}$")
    kind: Literal["internal", "external"]


class Contacts(In):
    site_id: UuidStr
    previous_revision: int = Field(ge=0)
    contacts: list[Contact] = Field(min_length=1, max_length=40)


REVISION = """select d.id,d.revision,d.summary,d.roles,d.assembly_point,d.procedure_ref,d.review_due,d.document->>'name' as document_name,d.recorded_at,d.approved_at,
                     d.author_id from emergency_plan_revisions d where d.plan_id=$1"""


async def plan_at(conn, user: AuthUser, pid: str, lock: bool = False) -> dict:
    row = await db.one("select e.*,s.code as site_code from emergency_plans e join sites s on s.id=e.site_id where e.id=$1 and e.org_id=$2"
                       + (" for update of e" if lock else ""), [uuid_param(pid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    return row


async def add_revision(conn, user: AuthUser, plan: dict, body: Content, number: int) -> dict:
    if body.review_due and body.review_due <= db.to_date(db.local_date()):
        raise bad_request("The review date is in the future.")
    doc = body.document.verified() if body.document else None
    saved = await db.one(
        """insert into emergency_plan_revisions(plan_id,revision,summary,roles,assembly_point,procedure_ref,review_due,document,author_id)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9) returning id,revision""",
        [plan["id"], number, body.summary, body.roles, body.assembly_point, body.procedure_ref, body.review_due, doc, user.id], conn)
    await audit(conn, org_id=user.org_id, actor=user, action="create", site_id=plan["site_id"], record_type="emergency_plan", record_id=plan["id"],
                changes={"code": plan["code"], "revision": number, "sha256": doc["sha256"] if doc else None})
    return saved


@plans.get("")
async def plan_list(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    chosen = [siteId] if siteId else sites
    officer_sites = user.officer_sites()
    rows = await db.q(
        """select e.id,e.site_id,s.code as site_code,e.code,e.title,e.scenario,d.revision,d.summary,d.assembly_point,d.review_due,d.approved_at,
                  (d.review_due is not null and d.review_due < current_date) as review_overdue,
                  exists(select 1 from emergency_plan_revisions x where x.plan_id=e.id and x.approved_at is null and x.revision > coalesce(d.revision,0)) as waiting,
                  (select max(coalesce(g.started_at,g.planned_at)) from drills g where g.plan_id=e.id and g.status in ('held','reviewed','closed')) as last_drill_at
             from emergency_plans e join sites s on s.id=e.site_id
             left join lateral (select * from emergency_plan_revisions x where x.plan_id=e.id and x.approved_at is not null order by x.revision desc limit 1) d on true
            where e.org_id=$1 and e.site_id=any($2::uuid[]) and e.status='active' and (d.revision is not null or e.site_id=any($3::uuid[]))
            order by s.code,e.code""", [user.org_id, chosen, officer_sites])
    lists = await db.q(
        """select distinct on (c.site_id) c.id,c.site_id,s.code as site_code,c.revision,c.contacts,c.approved_at from emergency_contact_lists c
             join sites s on s.id=c.site_id where c.site_id=any($1::uuid[]) and c.approved_at is not null order by c.site_id,c.revision desc""", [chosen])
    waiting = await db.q(
        f"""select c.id,c.site_id,s.code as site_code,c.revision,c.contacts,c.author_id,{NAME} as author from emergency_contact_lists c join sites s on s.id=c.site_id
              join users u on u.id=c.author_id left join people p on p.id=u.person_id
             where c.site_id=any($1::uuid[]) and c.approved_at is null
               and c.revision > coalesce((select max(x.revision) from emergency_contact_lists x where x.site_id=c.site_id and x.approved_at is not null),0)
             order by s.code,c.revision""", [[s for s in chosen if s in officer_sites]])
    writer = not user.is_read_only
    for w in waiting:
        w["canApprove"] = writer and user.is_site_head(w["site_id"]) and w["author_id"] != user.id
    return JSON({"plans": rows, "contacts": lists, "waitingContacts": waiting, "sites": sites, "officerSites": officer_sites if writer else []}, headers=PRIVATE)


@plans.post("")
async def add_plan(body: NewPlan, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        if await c.fetchval("select 1 from emergency_plans where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A plan with this code already exists at the site.")
        plan = await db.one("insert into emergency_plans(org_id,site_id,code,title,scenario,created_by) values($1,$2,upper($3),$4,$5,$6) returning id,site_id,code",
                            [user.org_id, body.site_id, body.code, body.title, body.scenario, user.id], c)
        await add_revision(c, user, plan, body, 1)
        return JSON({"id": plan["id"]}, headers=PRIVATE)


@plans.post("/contacts")
async def propose_contacts(body: Contacts, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        await c.execute("select pg_advisory_xact_lock(hashtext($1))", "emergency-contacts:" + body.site_id)
        latest = await c.fetchval("select coalesce(max(revision),0) from emergency_contact_lists where site_id=$1", body.site_id)
        if latest != body.previous_revision:
            raise conflict("A newer contact list was recorded. Reload it.")
        saved = await db.one("insert into emergency_contact_lists(site_id,revision,contacts,author_id) values($1,$2,$3,$4) returning id,revision",
                             [body.site_id, latest + 1, [k.model_dump() for k in body.contacts], user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="emergency_contacts", record_id=saved["id"],
                    changes={"revision": saved["revision"], "contacts": len(body.contacts)})
        return JSON(saved, headers=PRIVATE)


@plans.post("/contacts/{cid}/approve")
async def approve_contacts(cid: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        r = await db.one("select * from emergency_contact_lists where id=$1 for update", [uuid_param(cid)], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        if not user.is_site_head(r["site_id"]):
            raise forbidden()
        if r["author_id"] == user.id:
            raise forbidden("A different person approves the contact list.")
        if r["approved_at"] or await c.fetchval("select 1 from emergency_contact_lists where site_id=$1 and revision>$2", r["site_id"], r["revision"]):
            raise conflict("Only the latest recorded contact list can be approved.")
        await c.execute("update emergency_contact_lists set approved_by=$2,approved_at=now() where id=$1", r["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=r["site_id"], record_type="emergency_contacts", record_id=r["id"],
                    changes={"approvedRevision": r["revision"]})
        return JSON({"revision": r["revision"]}, headers=PRIVATE)


@plans.get("/{pid}")
async def plan(pid: str, user: AuthUser = Depends(require_user())):
    row = await plan_at(None, user, pid)
    site, wide = row["site_id"], user.is_officer_plus(row["site_id"]) or user.is_overseer(row["site_id"])
    row["approved"] = await db.one(REVISION + " and d.approved_at is not null order by d.revision desc limit 1", [row["id"]])
    if not row["approved"] and not wide:
        raise not_found()  # a plan nobody has approved yet is not shown to the site
    row["revisions"] = await db.q(
        f"""select d.revision,d.recorded_at,d.approved_at,d.author_id,d.document->>'name' as document_name,d.summary,{NAME} as author from emergency_plan_revisions d
              join users u on u.id=d.author_id left join people p on p.id=u.person_id where d.plan_id=$1 order by d.revision desc""", [row["id"]]) if wide else []
    row["drills"] = await db.q(
        "select id,case_no,kind,planned_at,started_at,status,plan_revision from drills where plan_id=$1 and status<>'cancelled' order by planned_at desc limit 20", [row["id"]])
    writer = not user.is_read_only
    latest = row["revisions"][0] if row["revisions"] else None
    row["canRevise"] = writer and user.is_officer_plus(site) and row["status"] == "active"
    row["canApprove"] = bool(writer and latest and not latest["approved_at"] and user.is_site_head(site) and latest["author_id"] != user.id)
    row["wide"] = wide
    return JSON(row, headers=PRIVATE)


@plans.post("/{pid}/revisions")
async def revise(pid: str, body: PlanRevision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await plan_at(c, user, pid, lock=True)
        require_officer(user, row["site_id"])
        latest = await c.fetchval("select coalesce(max(revision),0) from emergency_plan_revisions where plan_id=$1", row["id"])
        if latest != body.previous_revision:
            raise conflict("A newer revision of this plan was recorded. Reload it.")
        return JSON(await add_revision(c, user, row, body, latest + 1), headers=PRIVATE)


@plans.post("/{pid}/revisions/{revision}/approve")
async def approve_revision(pid: str, revision: int, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await plan_at(c, user, pid, lock=True)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        d = await db.one("select id,author_id,approved_at from emergency_plan_revisions where plan_id=$1 and revision=$2", [row["id"], revision], c)
        if not d or d["approved_at"] or await c.fetchval("select 1 from emergency_plan_revisions where plan_id=$1 and revision>$2", row["id"], revision):
            raise conflict("Only the latest recorded revision can be approved.")
        if d["author_id"] == user.id:
            raise forbidden("A different person approves the emergency plan.")
        await c.execute("update emergency_plan_revisions set approved_by=$2,approved_at=now() where id=$1", d["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=row["site_id"], record_type="emergency_plan", record_id=row["id"],
                    changes={"code": row["code"], "approvedRevision": revision})
        return JSON({"revision": revision}, headers=PRIVATE)


@plans.get("/{pid}/revisions/{revision}/document")
async def plan_document(pid: str, revision: int, user: AuthUser = Depends(require_user())):
    row = await plan_at(None, user, pid)
    d = await db.one("select document,approved_at from emergency_plan_revisions where plan_id=$1 and revision=$2", [row["id"], revision])
    if not d or not d["document"] or not (d["approved_at"] or user.is_officer_plus(row["site_id"]) or user.is_overseer(row["site_id"])):
        raise not_found()
    return download_file(d["document"])


# ================================================================ drills
class Plan(In):
    client_id: UuidStr
    site_id: UuidStr
    plan_id: UuidStr
    kind: Literal["evacuation", "tabletop", "functional"]
    scenario: Str2000 = Field(min_length=1)
    planned_at: datetime
    area_ids: list[UuidStr] = Field(default_factory=list, max_length=50)
    coordinator_user_id: UuidStr


class Revision(In):
    revision: int = Field(ge=1)


class Attendee(In):
    user_id: UuidStr | None = None
    name: Str200 = ""
    employer: Str200 = ""


class Held(Revision):
    started_at: datetime
    ended_at: datetime
    expected_count: int = Field(ge=0, le=100000)
    accounted_count: int = Field(ge=0, le=100000)
    minutes_to_account: Decimal | None = Field(default=None, ge=0, le=1440)
    headcount_source: Str200 = Field(min_length=1)
    unaccounted_note: Str2000 = ""
    summary: Str2000 = Field(min_length=1)
    attendees: list[Attendee] = Field(min_length=1, max_length=2000)


class Attendance(Revision):
    attendees: list[Attendee] = Field(min_length=1, max_length=2000)
    reason: Str2000 = Field(min_length=1)


class Finding(Revision):
    kind: Literal["gap", "worked_well"]
    description: Str2000 = Field(min_length=1)


class FindingAction(Revision):
    action: ActionDraft


class Note(Revision):
    note: Str2000 = Field(min_length=1)


def wide(user: AuthUser, row: dict) -> bool:
    return can_read_register(user, row["site_id"]) or row["coordinator_user_id"] == user.id


async def drill_at(conn, user: AuthUser, did: str, revision: int | None = None) -> dict:
    row = await db.one(
        f"""select g.*,s.code as site_code,e.code as plan_code,e.title as plan_title,e.scenario as plan_scenario,{NAME} as coordinator
              from drills g join sites s on s.id=g.site_id join emergency_plans e on e.id=g.plan_id
              join users u on u.id=g.coordinator_user_id left join people p on p.id=u.person_id where g.id=$1 and g.org_id=$2"""
        + (" for update of g" if revision is not None else ""), [uuid_param(did), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if revision is not None and row["revision"] != revision:
        raise conflict("The drill record was updated. Reload the current revision.")
    return row


async def step(conn, user: AuthUser, row: dict, kind: str, body: str = "", changes: dict | None = None, reason: str = "") -> None:
    await conn.execute("update drills set revision=revision+1 where id=$1", row["id"])
    await conn.execute("insert into drill_events(drill_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id, body)
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="drill", record_id=row["id"],
                changes={"caseNo": row["case_no"], "event": kind, **(changes or {})}, reason=reason)


def runs(user: AuthUser, row: dict) -> None:
    """The coordinator or a site officer records the drill."""
    require_writer(user)
    if not (row["coordinator_user_id"] == user.id or user.is_officer_plus(row["site_id"])):
        raise forbidden("The drill's coordinator or a site officer records this.")


def can_close(user: AuthUser, row: dict) -> bool:
    return (row["status"] == "reviewed" and not user.is_read_only and (user.can_verify(row["site_id"]) or user.is_site_head(row["site_id"]))
            and user.id not in (row["coordinator_user_id"], row["held_by"]))


async def set_attendance(conn, user: AuthUser, row: dict, attendees: list[Attendee]) -> int:
    seen, rows = set(), []
    for a in attendees:
        if a.user_id:
            if a.user_id in seen:
                continue
            seen.add(a.user_id)
            name = await conn.fetchval(f"select {NAME} from users u left join people p on p.id=u.person_id where u.id=$1 and u.org_id=$2", a.user_id, user.org_id)
            if not name or not await user_has_site(conn, a.user_id, row["site_id"]):
                raise bad_request("Choose people who work at this site, or write the name of a visitor or contract worker.")
            rows.append((row["id"], a.user_id, name, a.employer, user.id))
        elif a.name:
            rows.append((row["id"], None, a.name, a.employer, user.id))
        else:
            raise bad_request("Each person on the attendance list has a name.")
    await conn.execute("delete from drill_attendance where drill_id=$1", row["id"])
    await conn.executemany("insert into drill_attendance(drill_id,user_id,name,employer,recorded_by) values($1,$2,$3,$4,$5)", rows)
    return len(rows)


async def detail(conn, user: AuthUser, did: str) -> dict:
    row = await drill_at(conn, user, did)
    site, full = row["site_id"], wide(user, row)
    row["areas"] = await db.q("select code,name_i18n from areas where id=any($1::uuid[]) order by code", [row["area_ids"]], conn)
    row["attended"] = await db._db(conn).fetchval("select count(*) from drill_attendance where drill_id=$1", row["id"])
    row["iAttended"] = bool(await db._db(conn).fetchval("select 1 from drill_attendance where drill_id=$1 and user_id=$2", row["id"], user.id))
    row["full"] = full
    writer = not user.is_read_only
    is_officer = writer and user.is_officer_plus(site)
    mine = writer and (row["coordinator_user_id"] == user.id or is_officer)
    row["canHold"] = mine and row["status"] == "planned"
    row["canRecord"] = mine and row["status"] == "held"
    row["canCorrect"] = mine and row["status"] in ("held", "reviewed")
    row["canAssign"] = is_officer and row["status"] in ("held", "reviewed")
    row["canCancel"] = is_officer and row["status"] == "planned"
    row["canClose"] = can_close(user, row)
    if not full:
        for k in ("unaccounted_note", "debrief", "closure_note", "headcount_source"):
            row[k] = ""
        row["attendance"], row["findings"], row["events"] = [], [], []
        return row
    row["attendance"] = await db.q("select user_id,name,employer from drill_attendance where drill_id=$1 order by name", [row["id"]], conn)
    row["findings"] = await db.q("select id,number,kind,description,at from drill_findings where drill_id=$1 order by number", [row["id"]], conn)
    linked = await db.q(
        """select a.id,a.case_no,a.title,a.status,a.source_id from actions a join drill_findings f on f.id=a.source_id
            where a.source_type='drill_finding' and f.drill_id=$1 order by a.created_at""", [row["id"]], conn)
    for f in row["findings"]:
        f["actions"] = [a for a in linked if a["source_id"] == f["id"]]
    row["events"] = await db.q(
        f"""select e.kind,e.at,e.body,{NAME} as actor from drill_events e left join users u on u.id=e.actor_id left join people p on p.id=u.person_id
             where e.drill_id=$1 order by e.at,e.id""", [row["id"]], conn)
    if row["canHold"] or row["canCorrect"] or row["canAssign"]:
        row["people"] = await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site], conn)
    return row


@router.get("")
async def drills(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select g.id,g.case_no,g.site_id,s.code as site_code,e.code as plan_code,e.title as plan_title,g.plan_revision,g.kind,g.scenario,g.planned_at,g.started_at,
                   g.status,g.expected_count,g.accounted_count,g.minutes_to_account,{NAME} as coordinator,g.coordinator_user_id=$3 as mine,
                   (g.status='planned' and g.planned_at < now()) as overdue,
                   (select count(*) from drill_attendance a where a.drill_id=g.id)::int as attended,
                   (select count(*) from drill_findings f where f.drill_id=g.id and f.kind='gap')::int as gaps,
                   exists(select 1 from drill_attendance a where a.drill_id=g.id and a.user_id=$3) as i_attended
              from drills g join sites s on s.id=g.site_id join emergency_plans e on e.id=g.plan_id join users u on u.id=g.coordinator_user_id
              left join people p on p.id=u.person_id
             where g.org_id=$1 and g.site_id=any($2::uuid[]) and ($4='all' or g.status not in ('closed','cancelled'))
             order by (g.status in ('closed','cancelled')),g.planned_at desc limit 500""", [user.org_id, [siteId] if siteId else sites, user.id, status])
    seen = [s for s in sites if can_read_register(user, s)]
    if export:
        if not seen:
            raise forbidden()
        rows = [r for r in rows if r["site_id"] in seen]
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="drill", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "plan_code", "plan_revision", "kind", "planned_at", "started_at", "status", "coordinator", "expected_count", "accounted_count",
                "minutes_to_account", "attended", "gaps"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "drill-register.csv")
    return JSON({"drills": rows, "sites": sites, "officerSites": user.officer_sites() if not user.is_read_only else []}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    require_officer(user, site_id)
    return JSON({
        "plans": await db.q(
            """select e.id,e.code,e.title,(select max(d.revision) from emergency_plan_revisions d where d.plan_id=e.id and d.approved_at is not null) as revision
                 from emergency_plans e where e.site_id=$1 and e.status='active' order by e.code""", [site_id]),
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "people": await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site_id]),
    }, headers=PRIVATE)


@router.post("")
async def plan_drill(body: Plan, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    if body.planned_at.tzinfo is None:
        raise bad_request("Give the planned time with its time zone.")
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from drills where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The drill identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        revision = await c.fetchval(
            """select max(d.revision) from emergency_plan_revisions d join emergency_plans e on e.id=d.plan_id
                where e.id=$1 and e.site_id=$2 and e.status='active' and d.approved_at is not null""", body.plan_id, body.site_id)
        if not revision:
            raise conflict("A drill exercises an approved emergency plan of this site. Have the plan approved first.")
        if not await user_has_site(c, body.coordinator_user_id, body.site_id):
            raise bad_request("Choose a coordinator who works at this site.")
        areas = sorted(set(body.area_ids))
        if areas and await c.fetchval("select count(*) from areas where id=any($1::uuid[]) and site_id=$2 and deleted_at is null", areas, body.site_id) != len(areas):
            raise bad_request("Choose areas of this site.")
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "drl", body.planned_at)
        row = await db.one(
            """insert into drills(client_id,org_id,site_id,case_no,plan_id,plan_revision,kind,scenario,planned_at,area_ids,coordinator_user_id,planned_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) returning id,case_no""",
            [body.client_id, user.org_id, body.site_id, case_no, body.plan_id, revision, body.kind, body.scenario, body.planned_at, areas, body.coordinator_user_id, user.id], c)
        await c.execute("insert into drill_events(drill_id,kind,actor_id,body) values($1,'planned',$2,$3)", row["id"], user.id, body.scenario[:300])
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="drill", record_id=row["id"],
                    changes={"caseNo": case_no, "planId": body.plan_id, "planRevision": revision, "kind": body.kind, "plannedAt": body.planned_at,
                             "coordinatorUserId": body.coordinator_user_id})
        await notify(c, org_id=user.org_id, recipients=[body.coordinator_user_id], event_type="drill_planned", record_type="drill", record_id=row["id"], key="drill_planned",
                     params={"caseNo": case_no, "on": body.planned_at.astimezone(db.TZ).strftime("%Y-%m-%d %H:%M")}, link=f"/drills/{row['id']}", exclude=[user.id])
        return JSON(row, headers=PRIVATE)


@router.get("/{did}")
async def drill(did: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, did), headers=PRIVATE)


@router.post("/{did}/held")
async def held(did: str, body: Held, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await drill_at(c, user, did, body.revision)
        runs(user, row)
        if row["status"] != "planned":
            raise conflict("This drill is already recorded as held, or was cancelled.")
        if body.started_at.tzinfo is None or body.ended_at.tzinfo is None or not body.started_at <= body.ended_at <= datetime.now(timezone.utc) + timedelta(minutes=5):
            raise bad_request("The drill ends after it starts, and not in the future.")
        if body.accounted_count > body.expected_count:
            raise bad_request("More people cannot be accounted for than were expected. Correct the number expected.")
        if body.accounted_count < body.expected_count and not body.unaccounted_note:
            raise bad_request("Not everyone was accounted for. Say who was missing and how each was found.")
        count = await set_attendance(c, user, row, body.attendees)
        await c.execute(
            """update drills set status='held',started_at=$2,ended_at=$3,expected_count=$4,accounted_count=$5,minutes_to_account=$6,headcount_source=$7,
                      unaccounted_note=$8,summary=$9,held_by=$10,held_at=now() where id=$1""",
            row["id"], body.started_at, body.ended_at, body.expected_count, body.accounted_count, body.minutes_to_account, body.headcount_source,
            body.unaccounted_note, body.summary, user.id)
        await step(c, user, row, "held", f"{body.accounted_count}/{body.expected_count}",
                   {"expected": body.expected_count, "accounted": body.accounted_count, "attendance": count, "minutesToAccount": body.minutes_to_account})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{did}/attendance")
async def correct_attendance(did: str, body: Attendance, user: AuthUser = Depends(require_user())):
    """Correct the attendance list after the drill. The reason and the count before and after go to the audit trail."""
    async with db.tx() as c:
        row = await drill_at(c, user, did, body.revision)
        runs(user, row)
        if row["status"] not in ("held", "reviewed"):
            raise conflict("The attendance list can be corrected after the drill is held and until it is closed.")
        before = await c.fetchval("select count(*) from drill_attendance where drill_id=$1", row["id"])
        after = await set_attendance(c, user, row, body.attendees)
        await step(c, user, row, "attendance_corrected", f"{before} → {after}", {"before": before, "after": after}, body.reason)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{did}/findings")
async def add_finding(did: str, body: Finding, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await drill_at(c, user, did, body.revision)
        runs(user, row)
        if row["status"] != "held":
            raise conflict("Findings are recorded after the drill is held and before its review is completed.")
        number = await c.fetchval("select coalesce(max(number),0)+1 from drill_findings where drill_id=$1", row["id"])
        await c.execute("insert into drill_findings(drill_id,number,kind,description,raised_by) values($1,$2,$3,$4,$5)", row["id"], number, body.kind, body.description, user.id)
        await step(c, user, row, "finding_" + body.kind, f"{number}: {body.description[:200]}", {"number": number})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/findings/{fid}/actions")
async def assign(fid: str, body: FindingAction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        f = await db.one("select id,drill_id,number,kind from drill_findings where id=$1", [uuid_param(fid)], c)
        if not f:
            raise not_found()
        row = await drill_at(c, user, f["drill_id"], body.revision)
        require_writer(user)
        require_officer(user, row["site_id"])
        if row["status"] not in ("held", "reviewed"):
            raise conflict("Actions are assigned after the drill is held and until it is closed.")
        if f["kind"] != "gap":
            raise bad_request("A corrective action belongs to a gap, not to something that worked well.")
        existing = await db.one("select source_type,source_id from actions where client_uuid=$1", [body.action.client_uuid.lower()], c)
        if existing:
            if existing["source_type"] != "drill_finding" or existing["source_id"] != f["id"]:
                raise conflict("The action identifier is already in use.")
            return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
        made = await actions.create(c, user, body.action, org_id=user.org_id, site=await get_site(c, row["site_id"]),
                                    area_id=row["area_ids"][0] if row["area_ids"] else None, source_type="drill_finding", source_id=f["id"])
        await step(c, user, row, "action_assigned", f"{f['number']}: {made['case_no']}")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{did}/{operation}")
async def decide(did: str, operation: Literal["review", "close", "cancel"], body: Note, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await drill_at(c, user, did, body.revision)
        if operation == "cancel":
            require_officer(user, row["site_id"])
            if row["status"] != "planned":
                raise conflict("Only a drill that has not been held can be cancelled.")
            await c.execute("update drills set status='cancelled',cancel_reason=$2 where id=$1", row["id"], body.note)
            await step(c, user, row, "cancelled", body.note, reason=body.note)
        elif operation == "review":
            runs(user, row)
            if row["status"] != "held":
                raise conflict("The review follows the drill and is recorded once.")
            if not await c.fetchval("select 1 from drill_findings where drill_id=$1", row["id"]):
                raise conflict("Record at least one finding first: what worked well, or a gap.")
            await c.execute("update drills set status='reviewed',debrief=$2,reviewed_by=$3,reviewed_at=now() where id=$1", row["id"], body.note, user.id)
            await step(c, user, row, "reviewed", body.note[:300])
        else:
            if row["status"] != "reviewed":
                raise conflict("Complete the review of the drill first.")
            if not can_close(user, row):
                raise forbidden("Closure is an independent check by a safety officer or site head who did not coordinate or record the drill.")
            gaps = await db.q(
                """select f.number,(select count(*) from actions a where a.source_type='drill_finding' and a.source_id=f.id and a.status<>'cancelled')::int as actions,
                          (select count(*) from actions a where a.source_type='drill_finding' and a.source_id=f.id and a.status not in ('cancelled','verified','closed'))::int as open
                     from drill_findings f where f.drill_id=$1 and f.kind='gap' order by f.number""", [row["id"]], c)
            if any(g["actions"] == 0 for g in gaps):
                raise conflict("Every gap needs at least one corrective action.")
            if any(g["open"] for g in gaps):
                raise conflict("Every corrective action must be independently verified before the drill is closed.")
            await c.execute("update drills set status='closed',closed_by=$2,closed_at=now(),closure_note=$3 where id=$1", row["id"], user.id, body.note)
            await step(c, user, row, "closed", body.note[:300], reason=body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
