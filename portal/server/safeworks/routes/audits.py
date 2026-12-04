"""Internal audits of the management system, their findings, and the approved audit report.

An audit is planned against named controls and keeps the standard editions those controls belonged to on that day;
adopting a newer edition later changes nothing in it. The lead auditor may not own or review a control in scope.
A finding states the requirement, the objective evidence, the owner's correction and cause, corrective actions in
the one action register, and a closure by someone other than its owner. The report is approved by a site head who
is not the lead auditor and is then a frozen copy.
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
from ..rbac import AuthUser, require_officer, require_writer
from ..schemas import ActionDraft, In, Str200, Str2000, UuidStr
from ..workflow import actions
from ..workflow.common import get_site, user_has_site
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1/audits")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
KIND = Literal["major_nonconformity", "minor_nonconformity", "observation", "opportunity"]
NONCONFORMITY = ("major_nonconformity", "minor_nonconformity")


class Plan(In):
    client_id: UuidStr
    site_id: UuidStr
    title: Str200 = Field(min_length=1)
    scope: Str2000 = Field(min_length=1)
    criteria: Str2000 = Field(min_length=1)
    planned_on: date
    lead_auditor_id: UuidStr
    team: Str2000 = ""
    control_ids: list[UuidStr] = Field(min_length=1, max_length=300)


class Revision(In):
    revision: int = Field(ge=1)


class Sample(Revision):
    control_id: UuidStr
    sampled: Str2000 = Field(min_length=1)


class Finding(Revision):
    client_id: UuidStr
    kind: KIND
    control_id: UuidStr
    requirement: Str2000 = Field(min_length=1)
    objective_evidence: Str2000 = Field(min_length=1)
    owner_user_id: UuidStr


class Meeting(Revision):
    meeting_on: date
    attendees: Str2000 = Field(min_length=1)
    summary: Str2000 = Field(min_length=1)


class Answer(Revision):
    correction: Str2000 = Field(min_length=1)
    cause: Str2000 = ""


class FindingAction(Revision):
    action: ActionDraft


class Decision(Revision):
    note: Str2000 = Field(min_length=1)


# ---------------------------------------------------------------- access
async def audit_at(conn, user: AuthUser, aid: str, revision: int | None = None) -> dict:
    row = await db.one(
        f"""select a.*,s.code as site_code,{NAME} as lead_auditor from ims_audits a join sites s on s.id=a.site_id
              join users u on u.id=a.lead_auditor_id left join people p on p.id=u.person_id where a.id=$1 and a.org_id=$2"""
        + (" for update of a" if revision is not None else ""),
        [uuid_param(aid), user.org_id],
        conn,
    )
    if not row or not (row["site_id"] in view_sites(user) or (row["lead_auditor_id"] == user.id and user.in_scope(row["site_id"]))):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The audit was updated. Reload the current revision.")
    return row


def require_lead(user: AuthUser, row: dict) -> None:
    require_writer(user)
    if user.id != row["lead_auditor_id"]:
        raise forbidden("Only the lead auditor records this.")


async def bump(conn, user: AuthUser, row: dict, event: str, changes: dict | None = None) -> None:
    await conn.execute("update ims_audits set revision=revision+1,updated_at=now() where id=$1", row["id"])
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="ims_audit", record_id=row["id"],
                changes={"event": event, **(changes or {})})


async def finding_at(conn, user: AuthUser, fid: str, revision: int | None = None) -> tuple[dict, dict]:
    f = await db.one("select * from ims_findings where id=$1 and org_id=$2" + (" for update" if revision is not None else ""),
                     [uuid_param(fid), user.org_id], conn)
    if not f:
        raise not_found()
    a = await db.one("select id,site_id,case_no,lead_auditor_id,status from ims_audits where id=$1", [f["audit_id"]], conn)
    mine = user.in_scope(f["site_id"]) and user.id in (f["owner_user_id"], a["lead_auditor_id"])
    if f["site_id"] not in view_sites(user) and not mine:
        raise not_found()
    if revision is not None and f["revision"] != revision:
        raise conflict("The finding was updated. Reload the current revision.")
    return f, a


async def finding_step(conn, user: AuthUser, f: dict, event: str, changes: dict | None = None) -> None:
    await conn.execute("update ims_findings set revision=revision+1 where id=$1", f["id"])
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=f["site_id"], record_type="ims_finding", record_id=f["id"],
                changes={"event": event, **(changes or {})})


def can_close(user: AuthUser, f: dict, a: dict) -> bool:
    return (f["status"] == "answered" and user.id != f["owner_user_id"] and not user.is_read_only
            and (user.id == a["lead_auditor_id"] or user.is_site_head(f["site_id"])))


FINDING_LIST = f"""select f.id,f.audit_id,f.number,f.kind,f.reference,f.clause_ref,f.requirement,f.objective_evidence,f.status,f.owner_user_id,
                          f.revision,f.correction,f.cause,f.closure_note,f.closed_at,f.reopen_count,f.control_id,{NAME} as owner,
                          (select count(*) from actions x where x.source_type='audit_finding' and x.source_id=f.id and x.status not in ('verified','cancelled'))::int as open_actions
                     from ims_findings f join users u on u.id=f.owner_user_id left join people p on p.id=u.person_id"""


async def audit_detail(conn, user: AuthUser, aid: str) -> dict:
    row = await audit_at(conn, user, aid)
    row["controls"] = await db.q("select control_id,reference,clause_ref,process,sampled from ims_audit_controls where audit_id=$1 order by reference,clause_ref", [row["id"]], conn)
    row["findings"] = await db.q(FINDING_LIST + " where f.audit_id=$1 order by f.number", [row["id"]], conn)
    row["reports"] = await db.q(
        f"""select r.revision,r.approved_at,{NAME} as approved_by from ims_audit_reports r join users u on u.id=r.approved_by
              left join people p on p.id=u.person_id where r.audit_id=$1 order by r.revision desc""",
        [row["id"]],
        conn,
    )
    lead = user.id == row["lead_auditor_id"] and not user.is_read_only
    row["canStart"] = lead and row["status"] == "planned"
    row["canRecord"] = lead and row["status"] == "in_progress"
    row["canApprove"] = (row["status"] == "in_progress" and bool(row["meeting_on"]) and user.is_site_head(row["site_id"])
                         and user.id != row["lead_auditor_id"] and not user.is_read_only)
    if row["canRecord"]:
        row["people"] = await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
            [user.org_id, row["site_id"]],
            conn,
        )
    return row


# ---------------------------------------------------------------- programme
@router.get("")
async def programme(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    sites = view_sites(user)
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select a.id,a.case_no,a.site_id,s.code as site_code,a.title,a.planned_on,a.status,a.editions,a.meeting_on,{NAME} as lead_auditor,
                   (select count(*) from ims_findings f where f.audit_id=a.id)::int as findings,
                   (select count(*) from ims_findings f where f.audit_id=a.id and f.status<>'closed')::int as open_findings
              from ims_audits a join sites s on s.id=a.site_id join users u on u.id=a.lead_auditor_id left join people p on p.id=u.person_id
             where a.org_id=$1 and (a.site_id=any($2::uuid[]) or (a.lead_auditor_id=$3 and a.site_id=any($4::uuid[])))
               and ($5::uuid is null or a.site_id=$5) order by a.planned_on desc""",
        [user.org_id, sites, user.id, user.sites_in_scope(), siteId],
    )
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="ims_audit", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "title", "planned_on", "status", "lead_auditor", "findings", "open_findings", "meeting_on"]
        return csv_response([cols + ["standards"]] + [[r[k] for k in cols] + ["; ".join(e["reference"] for e in r["editions"])] for r in rows], "audit-programme.csv")
    return JSON({"audits": rows, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.post("")
async def plan(body: Plan, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from ims_audits where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The audit identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        ids = sorted(set(body.control_ids))
        controls = await db.q(
            """select k.id,k.edition_id,k.clause_ref,k.process,k.owner_user_id,k.reviewer_user_id,
                      st.code||':'||e.edition||case when e.amendment<>'' then ' + '||e.amendment else '' end as reference
                 from ims_controls k join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id
                where k.site_id=$1 and k.id=any($2::uuid[])""",
            [body.site_id, ids],
            c,
        )
        if len(controls) != len(ids):
            raise bad_request("Choose controls of this site.")
        if not await user_has_site(c, body.lead_auditor_id, body.site_id):
            raise bad_request("Choose a lead auditor who works at this site.")
        # Independence: nobody audits their own work.
        if any(body.lead_auditor_id in (k["owner_user_id"], k["reviewer_user_id"]) for k in controls):
            raise conflict("The lead auditor owns or reviews a control in this audit's scope. Choose someone independent of it.")
        editions: dict[str, str] = {}
        for k in controls:
            editions[k["edition_id"]] = k["reference"]
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "aud")
        row = await db.one(
            """insert into ims_audits(client_id,org_id,site_id,case_no,title,scope,criteria,planned_on,lead_auditor_id,team,editions,created_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) returning id,case_no""",
            [body.client_id, user.org_id, body.site_id, case_no, body.title, body.scope, body.criteria, body.planned_on, body.lead_auditor_id, body.team,
             [{"editionId": k, "reference": v} for k, v in sorted(editions.items(), key=lambda x: x[1])], user.id],
            c,
        )
        for k in controls:
            await c.execute("insert into ims_audit_controls(audit_id,control_id,edition_id,reference,clause_ref,process) values($1,$2,$3,$4,$5,$6)",
                            row["id"], k["id"], k["edition_id"], k["reference"], k["clause_ref"], k["process"])
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="ims_audit", record_id=row["id"],
                    changes={"caseNo": case_no, "leadAuditorId": body.lead_auditor_id, "controls": len(controls), "editions": sorted(editions.values())})
        await notify(c, org_id=user.org_id, recipients=[body.lead_auditor_id], event_type="audit", record_type="ims_audit", record_id=row["id"],
                     key="audit_assigned", params={"caseNo": case_no, "title": body.title[:150], "on": body.planned_on.isoformat()},
                     link=f"/audits/{row['id']}", exclude=[user.id])
        return JSON(row, headers=PRIVATE)


@router.get("/findings")
async def findings(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    """Findings across audits: every one for the site's officers and auditors, their own for owners."""
    sites = view_sites(user)
    if siteId and uuid_param(siteId) not in user.sites_in_scope():
        raise not_found()
    rows = await db.q(
        FINDING_LIST + """ where f.org_id=$1 and (f.site_id=any($2::uuid[]) or (f.owner_user_id=$3 and f.site_id=any($4::uuid[])))
                             and ($5::uuid is null or f.site_id=$5) and ($6='all' or f.status<>'closed') order by (f.status='closed'),f.raised_at desc limit 500""",
        [user.org_id, sites, user.id, user.sites_in_scope(), siteId, status],
    )
    cases = {a["id"]: a["case_no"] for a in await db.q("select id,case_no from ims_audits where id=any($1::uuid[])", [[r["audit_id"] for r in rows]])}
    for r in rows:
        r["audit_case"] = cases.get(r["audit_id"])
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="ims_finding", changes={"rows": len(rows)})
        cols = ["audit_case", "number", "kind", "reference", "clause_ref", "requirement", "objective_evidence", "owner", "status", "correction", "cause", "open_actions", "closed_at"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "audit-findings.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/{aid}")
async def one_audit(aid: str, user: AuthUser = Depends(require_user())):
    return JSON(await audit_detail(None, user, aid), headers=PRIVATE)


@router.post("/{aid}/start")
async def start(aid: str, body: Revision, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        require_lead(user, row)
        if row["status"] != "planned":
            raise conflict("This audit has already started.")
        await c.execute("update ims_audits set status='in_progress',started_at=now() where id=$1", row["id"])
        await bump(c, user, row, "started")
        return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/samples")
async def sample(aid: str, body: Sample, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        require_lead(user, row)
        if row["status"] != "in_progress":
            raise conflict("Evidence is sampled while the audit is in progress.")
        if not await c.fetchval("update ims_audit_controls set sampled=$3 where audit_id=$1 and control_id=$2 returning true", row["id"], body.control_id, body.sampled):
            raise bad_request("This control is not in the audit's scope.")
        await bump(c, user, row, "sampled", {"controlId": body.control_id})
        return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/findings")
async def raise_finding(aid: str, body: Finding, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        require_lead(user, row)
        prior = await db.one("select id,audit_id from ims_findings where client_id=$1", [body.client_id], c)
        if prior:
            if prior["audit_id"] != row["id"]:
                raise conflict("The finding identifier is already in use.")
            return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)
        if row["status"] != "in_progress":
            raise conflict("Findings are raised while the audit is in progress.")
        k = await db.one("select edition_id,reference,clause_ref from ims_audit_controls where audit_id=$1 and control_id=$2", [row["id"], body.control_id], c)
        if not k:
            raise bad_request("Raise the finding against a control in the audit's scope.")
        if not await user_has_site(c, body.owner_user_id, row["site_id"]):
            raise bad_request("Choose a finding owner at this site.")
        if body.owner_user_id == row["lead_auditor_id"]:
            raise bad_request("The lead auditor does not own the findings of their own audit.")
        number = await c.fetchval("select coalesce(max(number),0)+1 from ims_findings where audit_id=$1", row["id"])
        f = await db.one(
            """insert into ims_findings(client_id,audit_id,org_id,site_id,number,kind,control_id,edition_id,reference,clause_ref,requirement,
                      objective_evidence,owner_user_id,raised_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id""",
            [body.client_id, row["id"], user.org_id, row["site_id"], number, body.kind, body.control_id, k["edition_id"], k["reference"], k["clause_ref"],
             body.requirement, body.objective_evidence, body.owner_user_id, user.id],
            c,
        )
        await bump(c, user, row, "finding_raised", {"findingId": f["id"], "kind": body.kind, "number": number})
        await notify(c, org_id=user.org_id, recipients=[body.owner_user_id], event_type="audit", record_type="ims_finding", record_id=f["id"],
                     key="finding_assigned", params={"caseNo": f"{row['case_no']} / {number}", "clause": f"{k['reference']} {k['clause_ref']}"},
                     link=f"/audits/findings/{f['id']}", exclude=[user.id])
        return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/meeting")
async def closing_meeting(aid: str, body: Meeting, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        require_lead(user, row)
        if row["status"] != "in_progress":
            raise conflict("The close-out meeting is recorded while the audit is in progress.")
        if body.meeting_on > db.to_date(db.local_date()):
            raise bad_request("The meeting date cannot be in the future.")
        if await c.fetchval("select 1 from ims_audit_controls where audit_id=$1 and sampled='' limit 1", row["id"]):
            raise conflict("Record what was sampled for every control in scope before the close-out meeting.")
        await c.execute("update ims_audits set meeting_on=$2,meeting_attendees=$3,meeting_summary=$4 where id=$1", row["id"], body.meeting_on, body.attendees, body.summary)
        await bump(c, user, row, "meeting")
        return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{aid}/report")
async def approve_report(aid: str, body: Revision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await audit_at(c, user, aid, body.revision)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if user.id == row["lead_auditor_id"]:
            raise forbidden("A different person from the lead auditor approves the report.")
        if row["status"] != "in_progress" or not row["meeting_on"]:
            raise conflict("Record the close-out meeting before approving the report.")
        full = await audit_detail(c, user, row["id"])
        snapshot = {k: full[k] for k in ("case_no", "site_code", "title", "scope", "criteria", "planned_on", "lead_auditor", "team", "editions",
                                         "meeting_on", "meeting_attendees", "meeting_summary", "controls", "findings")}
        rev = await c.fetchval("select coalesce(max(revision),0)+1 from ims_audit_reports where audit_id=$1", row["id"])
        await c.execute("insert into ims_audit_reports(audit_id,revision,snapshot,approved_by) values($1,$2,$3,$4)", row["id"], rev, snapshot, user.id)
        await c.execute("update ims_audits set status='reported' where id=$1", row["id"])
        await bump(c, user, row, "report_approved", {"reportRevision": rev, "findings": len(full["findings"])})
        return JSON(await audit_detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/{aid}/report/{revision}")
async def report(aid: str, revision: int, user: AuthUser = Depends(require_user())):
    row = await audit_at(None, user, aid)
    rep = await db.one(
        f"""select r.revision,r.snapshot,r.approved_at,{NAME} as approved_by from ims_audit_reports r join users u on u.id=r.approved_by
              left join people p on p.id=u.person_id where r.audit_id=$1 and r.revision=$2""",
        [row["id"], revision],
    )
    if not rep:
        raise not_found()
    return JSON(rep, headers=PRIVATE)


# ---------------------------------------------------------------- findings
async def finding_detail(conn, user: AuthUser, fid: str) -> dict:
    f, a = await finding_at(conn, user, fid)
    f["audit_case"], f["lead_auditor_id"] = a["case_no"], a["lead_auditor_id"]
    f["owner"] = await db._db(conn).fetchval(f"select {NAME} from users u left join people p on p.id=u.person_id where u.id=$1", f["owner_user_id"])
    f["actions"] = await db.q(
        "select id,case_no,title,status,verified_at from actions where source_type='audit_finding' and source_id=$1 order by created_at", [f["id"]], conn
    )
    officer = user.is_officer_plus(f["site_id"])
    writer = not user.is_read_only
    f["canAnswer"] = writer and f["status"] != "closed" and (officer or user.id == f["owner_user_id"])
    f["canAssign"] = writer and f["status"] == "answered" and officer
    f["canClose"] = can_close(user, f, a)
    f["canReopen"] = writer and f["status"] == "closed" and (user.id == a["lead_auditor_id"] or user.is_site_head(f["site_id"]))
    if f["canAssign"]:
        f["people"] = await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
            [user.org_id, f["site_id"]],
            conn,
        )
    return f


@router.get("/findings/{fid}")
async def one_finding(fid: str, user: AuthUser = Depends(require_user())):
    return JSON(await finding_detail(None, user, fid), headers=PRIVATE)


@router.post("/findings/{fid}/answer")
async def answer(fid: str, body: Answer, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        f, _ = await finding_at(c, user, fid, body.revision)
        if f["status"] == "closed":
            raise conflict("Reopen the finding before editing it.")
        if not (user.is_officer_plus(f["site_id"]) or user.id == f["owner_user_id"]):
            raise forbidden()
        if f["kind"] in NONCONFORMITY and not body.cause:
            raise bad_request("A nonconformity needs its cause analysis.")
        await c.execute("update ims_findings set status='answered',correction=$2,cause=$3,answered_by=$4,answered_at=now() where id=$1",
                        f["id"], body.correction, body.cause, user.id)
        await finding_step(c, user, f, "answered")
        return JSON(await finding_detail(c, user, f["id"]), headers=PRIVATE)


@router.post("/findings/{fid}/actions")
async def assign(fid: str, body: FindingAction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        f, _ = await finding_at(c, user, fid, body.revision)
        require_officer(user, f["site_id"])
        if f["status"] != "answered":
            raise conflict("Record the correction and cause before assigning an action.")
        existing = await db.one("select source_type,source_id from actions where client_uuid=$1", [body.action.client_uuid.lower()], c)
        if existing:
            if existing["source_type"] != "audit_finding" or existing["source_id"] != f["id"]:
                raise conflict("The action identifier is already in use.")
            return JSON(await finding_detail(c, user, f["id"]), headers=PRIVATE)
        made = await actions.create(c, user, body.action, org_id=user.org_id, site=await get_site(c, f["site_id"]), area_id=None,
                                    source_type="audit_finding", source_id=f["id"])
        await finding_step(c, user, f, "action_assigned", {"action": made["case_no"]})
        return JSON(await finding_detail(c, user, f["id"]), headers=PRIVATE)


@router.post("/findings/{fid}/{operation}")
async def decide(fid: str, operation: Literal["close", "reopen"], body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        f, a = await finding_at(c, user, fid, body.revision)
        if operation == "reopen":
            if f["status"] != "closed":
                raise conflict("Only a closed finding can be reopened.")
            if not (user.id == a["lead_auditor_id"] or user.is_site_head(f["site_id"])):
                raise forbidden()
            await c.execute("update ims_findings set status='answered',closed_by=null,closed_at=null,reopen_count=reopen_count+1 where id=$1", f["id"])
            await finding_step(c, user, f, "reopened", {"reason": body.note})
            return JSON(await finding_detail(c, user, f["id"]), headers=PRIVATE)
        if f["status"] != "answered":
            raise conflict("The owner records the correction first.")
        if not can_close(user, f, a):
            raise forbidden("The lead auditor or a site head closes a finding, never its owner.")
        linked = [x["status"] for x in await c.fetch("select status from actions where source_type='audit_finding' and source_id=$1 for share", f["id"]) if x["status"] != "cancelled"]
        if any(s != "verified" for s in linked) or (f["kind"] in NONCONFORMITY and not linked):
            raise conflict("A nonconformity needs at least one corrective action, and every action must be independently verified before closure.")
        await c.execute("update ims_findings set status='closed',closed_by=$2,closed_at=now(),closure_note=$3 where id=$1", f["id"], user.id, body.note)
        await finding_step(c, user, f, "closed")
        return JSON(await finding_detail(c, user, f["id"]), headers=PRIVATE)
