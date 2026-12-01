"""Renewal of a regulatory approval, and what was submitted under each condition.

Preparation, submission, acknowledgement and grant are separate recorded steps. Submission and acknowledgement each
need the document that proves them. A grant is not a tick-box: it points at a new revision of the approval that an
officer recorded from the authority's document and a second person confirmed. Until that exists the renewal stays
pending, and the earlier revision with its conditions stays retrievable for ever.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .incidents import PRIVATE, view_sites
from .regulatory import load as load_instrument

router = APIRouter(prefix="/api/v1/regulatory")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
OPEN = ("preparing", "submitted", "acknowledged")
COLS = f"""r.id,r.site_id,s.code as site_code,r.series_id,r.from_instrument_id,r.case_no,r.status,r.revision,r.responsible_user_id,
          r.submit_by,r.notes,r.started_at,r.submitted_on,r.submission_ref,r.submission_document->>'name' as submission_name,
          r.acknowledged_on,r.acknowledgement_ref,r.acknowledgement_document->>'name' as acknowledgement_name,r.decided_on,r.decision_note,
          r.decision_document->>'name' as decision_name,r.granted_instrument_id,i.reference_no,i.kind,i.authority,i.revision as from_revision,
          i.effective_from,i.expires_on,{NAME} as responsible"""
FROM = """from instrument_renewals r join sites s on s.id=r.site_id join regulatory_instruments i on i.id=r.from_instrument_id
          join users u on u.id=r.responsible_user_id left join people p on p.id=u.person_id"""


class Milestone(In):
    title: Str200 = Field(min_length=1)
    due_on: date


class Start(In):
    client_id: UuidStr
    responsible_user_id: UuidStr
    submit_by: date
    notes: Str2000 = ""
    milestones: list[Milestone] = Field(default_factory=list, max_length=40)


class Revision(In):
    revision: int = Field(ge=1)


class AddMilestone(Revision, Milestone):
    pass


class Done(Revision):
    note: Str2000 = ""


class Proof(Revision):
    on: date
    reference: Str200 = Field(min_length=1)
    document: EvidenceFile


class Grant(Revision):
    instrument_id: UuidStr


class Refusal(Revision):
    on: date
    note: Str2000 = Field(min_length=1)
    document: EvidenceFile


class Withdraw(Revision):
    note: Str2000 = Field(min_length=1)


class Submission(In):
    client_id: UuidStr
    period: Str200 = Field(min_length=1)
    submitted_on: date
    reference: Str200 = Field(min_length=1)
    document: EvidenceFile


async def load(conn, user: AuthUser, rid: str, revision: int | None = None) -> dict:
    row = await db.one(f"select {COLS} {FROM} where r.id=$1 and r.org_id=$2" + (" for update of r" if revision is not None else ""),
                       [uuid_param(rid), user.org_id], conn)
    # Officers and auditors of the site, and the person named as responsible for this renewal.
    if not row or not (row["site_id"] in view_sites(user) or (row["responsible_user_id"] == user.id and user.in_scope(row["site_id"]))):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The renewal was updated. Reload the current revision.")
    return row


async def step(conn, user: AuthUser, row: dict, kind: str, body: str = "", changes: dict | None = None) -> None:
    await conn.execute("update instrument_renewals set revision=revision+1,updated_at=now() where id=$1", row["id"])
    await conn.execute("insert into renewal_events(renewal_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id, body)
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="instrument_renewal",
                record_id=row["id"], changes={"event": kind, **(changes or {})})


def writer(user: AuthUser, row: dict) -> None:
    require_writer(user)
    require_officer(user, row["site_id"])


async def detail(conn, user: AuthUser, rid: str) -> dict:
    row = await load(conn, user, rid)
    row["milestones"] = await db.q(
        f"""select m.id,m.title,m.due_on,m.done_at,m.note,(select {NAME} from users u left join people p on p.id=u.person_id where u.id=m.done_by) as done_by
              from renewal_milestones m where m.renewal_id=$1 order by m.due_on,m.created_at""",
        [row["id"]],
        conn,
    )
    row["events"] = await db.q(
        f"""select e.kind,e.at,e.body,{NAME} as actor from renewal_events e left join users u on u.id=e.actor_id
              left join people p on p.id=u.person_id where e.renewal_id=$1 order by e.at,e.id""",
        [row["id"]],
        conn,
    )
    # Revisions of the approval recorded after the one being renewed: the candidates a grant can point at.
    row["laterRevisions"] = await db.q(
        """select id,revision,reference_no,effective_from,expires_on,confirmed_at from regulatory_instruments
            where series_id=$1 and revision>$2 order by revision""",
        [row["series_id"], row["from_revision"]],
        conn,
    )
    row["granted"] = next((x for x in row["laterRevisions"] if x["id"] == row["granted_instrument_id"]), None)
    can = user.is_officer_plus(row["site_id"]) and user.role_set() != {"auditor"}
    row["canPrepare"] = can and row["status"] == "preparing"
    row["canSubmit"] = can and row["status"] == "preparing"
    row["canAcknowledge"] = can and row["status"] == "submitted"
    row["canDecide"] = can and row["status"] in ("submitted", "acknowledged")
    row["canWithdraw"] = can and row["status"] in OPEN
    row["today"] = db.local_date()
    return row


@router.get("/renewals")
async def renewals(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = view_sites(user)
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select {COLS},(select count(*) from renewal_milestones m where m.renewal_id=r.id and m.done_at is null and m.due_on<current_date)::int as late_milestones
              {FROM} where r.org_id=$1 and r.site_id=any($2::uuid[]) and ($3='all' or r.status=any($4::text[]))
             order by (r.status=any($4::text[])) desc,r.submit_by""",
        [user.org_id, [siteId] if siteId else sites, status, list(OPEN)],
    )
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="instrument_renewal", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "reference_no", "from_revision", "expires_on", "status", "submit_by", "submitted_on", "submission_ref",
                "acknowledged_on", "acknowledgement_ref", "decided_on", "responsible"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "renewals.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/renewals/{rid}")
async def renewal(rid: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, rid), headers=PRIVATE)


@router.post("/instruments/{iid}/renewals")
async def start(iid: str, body: Start, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        inst = await load_instrument(c, user, iid, True)
        require_officer(user, inst["site_id"])
        prior = await db.one("select id,case_no,series_id from instrument_renewals where client_id=$1", [body.client_id], c)
        if prior:
            if prior["series_id"] != inst["series_id"]:
                raise conflict("The renewal identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        if not inst["confirmed_at"]:
            raise conflict("Confirm the approval record before renewing it.")
        if await c.fetchval("select 1 from regulatory_instruments where series_id=$1 and revision>$2 and confirmed_at is not null", inst["series_id"], inst["revision"]):
            raise conflict("A later revision of this approval is in force. Renew that one.")
        if await c.fetchval("select 1 from instrument_renewals where series_id=$1 and status=any($2::text[])", inst["series_id"], list(OPEN)):
            raise conflict("A renewal of this approval is already in progress.")
        if not await user_has_site(c, body.responsible_user_id, inst["site_id"]):
            raise bad_request("Choose a responsible person at this site.")
        case_no = await next_case_no(c, inst["site_code"], "ren")
        row = await db.one(
            """insert into instrument_renewals(client_id,org_id,site_id,series_id,from_instrument_id,case_no,responsible_user_id,submit_by,notes,started_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) returning id,case_no""",
            [body.client_id, user.org_id, inst["site_id"], inst["series_id"], inst["id"], case_no, body.responsible_user_id, body.submit_by, body.notes, user.id],
            c,
        )
        for m in body.milestones:
            await c.execute("insert into renewal_milestones(renewal_id,title,due_on,created_by) values($1,$2,$3,$4)", row["id"], m.title, m.due_on, user.id)
        await c.execute("insert into renewal_events(renewal_id,kind,actor_id,body) values($1,'started',$2,$3)", row["id"], user.id, body.notes)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=inst["site_id"], record_type="instrument_renewal", record_id=row["id"],
                    changes={"caseNo": case_no, "referenceNo": inst["reference_no"], "fromRevision": inst["revision"], "submitBy": body.submit_by.isoformat(),
                             "milestones": len(body.milestones)})
        await notify(c, org_id=user.org_id, recipients=[body.responsible_user_id], event_type="renewal", record_type="instrument_renewal", record_id=row["id"],
                     key="renewal_assigned", params={"caseNo": case_no, "reference": inst["reference_no"], "submitBy": body.submit_by.isoformat()},
                     link=f"/environment/renewals/{row['id']}", exclude=[user.id])
        return JSON(row, headers=PRIVATE)


@router.post("/renewals/{rid}/milestones")
async def add_milestone(rid: str, body: AddMilestone, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] != "preparing":
            raise conflict("Preparation steps are added before submission.")
        await c.execute("insert into renewal_milestones(renewal_id,title,due_on,created_by) values($1,$2,$3,$4)", row["id"], body.title, body.due_on, user.id)
        await step(c, user, row, "milestone_added", body.title)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/milestones/{mid}/done")
async def milestone_done(rid: str, mid: str, body: Done, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        require_writer(user)
        if not (user.is_officer_plus(row["site_id"]) or user.id == row["responsible_user_id"]):
            raise not_found()
        title = await c.fetchval(
            "update renewal_milestones set done_at=now(),done_by=$3,note=$4 where id=$1 and renewal_id=$2 and done_at is null returning title",
            uuid_param(mid), row["id"], user.id, body.note,
        )
        if not title:
            raise conflict("This step is already done.")
        await step(c, user, row, "milestone_done", title)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/submit")
async def submit(rid: str, body: Proof, user: AuthUser = Depends(require_user())):
    doc = body.document.verified()
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] != "preparing":
            raise conflict("This renewal has already been submitted.")
        if body.on > db.to_date(db.local_date()):
            raise bad_request("The submission date cannot be in the future.")
        open_steps = await c.fetchval("select count(*) from renewal_milestones where renewal_id=$1 and done_at is null", row["id"])
        if open_steps:
            raise conflict("Finish or record every preparation step before recording the submission.")
        await c.execute(
            "update instrument_renewals set status='submitted',submitted_on=$2,submission_ref=$3,submission_document=$4,submitted_by=$5 where id=$1",
            row["id"], body.on, body.reference, doc, user.id,
        )
        await step(c, user, row, "submitted", body.reference, {"sha256": doc["sha256"], "on": body.on.isoformat()})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/acknowledge")
async def acknowledge(rid: str, body: Proof, user: AuthUser = Depends(require_user())):
    doc = body.document.verified()
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] != "submitted":
            raise conflict("Record the submission first. An acknowledgement is recorded once.")
        if body.on > db.to_date(db.local_date()) or body.on < row["submitted_on"]:
            raise bad_request("The acknowledgement date lies between the submission date and today.")
        await c.execute(
            """update instrument_renewals set status='acknowledged',acknowledged_on=$2,acknowledgement_ref=$3,acknowledgement_document=$4,
                      acknowledged_by=$5 where id=$1""",
            row["id"], body.on, body.reference, doc, user.id,
        )
        await step(c, user, row, "acknowledged", body.reference, {"sha256": doc["sha256"], "on": body.on.isoformat()})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/grant")
async def grant(rid: str, body: Grant, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] not in ("submitted", "acknowledged"):
            raise conflict("A grant is recorded for a submitted renewal.")
        new = await db.one("select id,series_id,revision,confirmed_at,reference_no,effective_from from regulatory_instruments where id=$1", [body.instrument_id], c)
        if not new or new["series_id"] != row["series_id"] or new["revision"] <= row["from_revision"]:
            raise bad_request("Choose the new revision of this approval, recorded from the authority's grant.")
        if not new["confirmed_at"]:
            raise conflict("The granted approval is recorded but not yet confirmed by a second person. The renewal stays pending until it is.")
        await c.execute("update instrument_renewals set status='granted',decided_on=$2,decided_by=$3,granted_instrument_id=$4 where id=$1",
                        row["id"], new["effective_from"], user.id, new["id"])
        await step(c, user, row, "granted", f"{new['reference_no']} revision {new['revision']}", {"grantedInstrumentId": new["id"]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/refuse")
async def refuse(rid: str, body: Refusal, user: AuthUser = Depends(require_user())):
    doc = body.document.verified()
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] not in ("submitted", "acknowledged"):
            raise conflict("A refusal is recorded for a submitted renewal.")
        if body.on > db.to_date(db.local_date()) or body.on < row["submitted_on"]:
            raise bad_request("The decision date lies between the submission date and today.")
        await c.execute("update instrument_renewals set status='refused',decided_on=$2,decision_note=$3,decision_document=$4,decided_by=$5 where id=$1",
                        row["id"], body.on, body.note, doc, user.id)
        await step(c, user, row, "refused", body.note, {"sha256": doc["sha256"]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/renewals/{rid}/withdraw")
async def withdraw(rid: str, body: Withdraw, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, rid, body.revision)
        writer(user, row)
        if row["status"] not in OPEN:
            raise conflict("This renewal is already decided.")
        await c.execute("update instrument_renewals set status='withdrawn',decision_note=$2,decided_by=$3,decided_on=current_date where id=$1", row["id"], body.note, user.id)
        await step(c, user, row, "withdrawn", body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/renewals/{rid}/documents/{kind}")
async def renewal_document(rid: str, kind: Literal["submission", "acknowledgement", "decision"], user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, rid)
        stored = await c.fetchval(f"select {kind}_document from instrument_renewals where id=$1", row["id"])
        if not stored:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="instrument_renewal", record_id=row["id"],
                    changes={"document": kind})
        return download_file(stored)


# ---------------------------------------------------------------- what was sent to the authority under one condition
@router.get("/instruments/{iid}/submissions")
async def submissions(iid: str, user: AuthUser = Depends(require_user())):
    inst = await load_instrument(None, user, iid)
    rows = await db.q(
        f"""select x.id,x.condition_no,x.period,x.submitted_on,x.reference,x.document->>'name' as document_name,x.document->>'sha256' as sha256,
                   i.revision as under_revision,{NAME} as recorded_by from condition_submissions x join regulatory_instruments i on i.id=x.instrument_id
              join users u on u.id=x.recorded_by left join people p on p.id=u.person_id
             where x.series_id=$1 order by x.condition_no,x.submitted_on desc""",
        [inst["series_id"]],
    )
    return JSON(rows, headers=PRIVATE)


@router.post("/instruments/{iid}/conditions/{condition_no}/submissions")
async def record_submission(iid: str, condition_no: str, body: Submission, user: AuthUser = Depends(require_user())):
    require_writer(user)
    doc = body.document.verified()
    async with db.tx() as c:
        inst = await load_instrument(c, user, iid)
        require_officer(user, inst["site_id"])
        prior = await db.one("select id,series_id from condition_submissions where client_id=$1", [body.client_id], c)
        if prior:
            if prior["series_id"] != inst["series_id"]:
                raise conflict("The submission identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if not inst["confirmed_at"] or not await c.fetchval("select 1 from instrument_conditions where instrument_id=$1 and condition_no=$2", inst["id"], condition_no):
            raise bad_request("Choose a condition of a confirmed approval.")
        if body.submitted_on > db.to_date(db.local_date()):
            raise bad_request("The submission date cannot be in the future.")
        row = await db.one(
            """insert into condition_submissions(client_id,org_id,site_id,series_id,condition_no,instrument_id,period,submitted_on,reference,document,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id""",
            [body.client_id, user.org_id, inst["site_id"], inst["series_id"], condition_no, inst["id"], body.period, body.submitted_on, body.reference, doc, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=inst["site_id"], record_type="condition_submission", record_id=row["id"],
                    changes={"referenceNo": inst["reference_no"], "conditionNo": condition_no, "period": body.period, "sha256": doc["sha256"]})
        return JSON(row, headers=PRIVATE)


@router.get("/submissions/{sid}/document")
async def submission_document(sid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await db.one("select site_id,document from condition_submissions where id=$1 and org_id=$2", [uuid_param(sid), user.org_id], c)
        if not row or row["site_id"] not in view_sites(user):
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="condition_submission", record_id=sid)
        return download_file(row["document"])
