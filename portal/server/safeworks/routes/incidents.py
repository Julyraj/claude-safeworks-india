"""Site investigations over the original observation and the existing corrective-action register."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import load_roles, require_user
from ..crypto import decrypt_json, encrypt_json
from ..errors import bad_request, conflict, not_found
from ..http import JSON, csv_response, uuid_param
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, OFFICER_PLUS, require_officer
from ..schemas import ActionDraft, In, Str2000, Str5000, UuidStr
from ..workflow import actions
from ..workflow.common import get_site, user_has_site, user_roles_at

router = APIRouter(prefix="/api/v1/incidents")
PRIVATE = {"Cache-Control": "private, no-store", "Vary": "Authorization"}
CLASSES = Literal[
    "near_miss",
    "accident",
    "injury",
    "occupational_illness",
    "property_damage",
    "environmental_event",
    "dangerous_occurrence",
    "other",
]


class Revision(In):
    revision: int = Field(ge=1)


class Assessment(Revision):
    event_class: CLASSES
    investigator_id: UuidStr
    actual_consequence: Str2000 = Field(min_length=1)
    high_potential: bool = False
    potential_severity: int = Field(ge=1, le=5)
    immediate_measures: Str2000 = Field(min_length=1)
    contributing_causes: Str2000 = ""
    root_causes: Str2000 = ""


class Entry(Revision):
    body: Str5000 = Field(min_length=1)
    happened_at: datetime


class CorrectiveAction(Revision):
    action: ActionDraft


class Decision(Revision):
    reason: Str2000 = Field(min_length=1)


class Confidential(Revision):
    kind: Literal["witness", "medical"]
    attachment: EvidenceFile | None = None
    body: Str5000 = Field(min_length=1)


def view_sites(actor):
    return [
        site
        for site in actor.sites_in_scope()
        if actor.is_officer_plus(site) or actor.is_overseer(site)
    ]


SELECT_CASE = """select i.*, o.description, o.area_id, o.captured_at, o.reporter_department_id as department_id,
                        o.employer_involved_id, s.code as site_code, s.state as jurisdiction,
                        s.establishment_type, s.rule_set_code
                 from incidents i join sites s on s.id=i.site_id
                 left join observations o on o.id=i.observation_id"""


async def load_case(conn, actor, iid, *, revision=None, allow_closed=False):
    row = await db.one(
        SELECT_CASE + " where i.id=$1 and i.org_id=$2" + (" for update of i" if revision is not None else ""),
        [uuid_param(iid), actor.org_id],
        conn,
    )
    if not row or row["site_id"] not in view_sites(actor):
        raise not_found()
    if revision is not None:
        require_officer(actor, row["site_id"])
        if row["revision"] != revision:
            raise conflict("The investigation was updated. Reload the current revision.")
        if row["status"] == "closed" and not allow_closed:
            raise conflict("Reopen the investigation before editing it.")
    return row


async def private_kinds(conn, actor, row):
    if actor.id != row["investigator_id"]:
        return []
    # Read the grant again for confidential content, even during the ordinary session cache window.
    roles = await load_roles(actor.id, conn)
    if any(r.role == "admin" for r in roles):
        return []
    grants = [r for r in roles if r.site_id in (None, row["site_id"]) and r.role in OFFICER_PLUS]
    if not grants:
        return []
    return ["witness", "medical"] if any(r.medical_data for r in grants) else ["witness"]


async def record_event(c, actor, row, kind, body="", happened=None):
    rev = await c.fetchval(
        "update incidents set revision=revision+1, updated_at=now() where id=$1 returning revision", row["id"]
    )
    await c.execute(
        """insert into incident_events(incident_id,revision,kind,author_id,happened_at,body)
                       values ($1,$2,$3,$4,$5,$6)""",
        row["id"],
        rev,
        kind,
        actor.id,
        happened or datetime.now(timezone.utc),
        body,
    )
    await audit(
        c,
        org_id=actor.org_id,
        actor=actor,
        action="transition",
        site_id=row["site_id"],
        record_type="incident",
        record_id=row["id"],
        changes={"event": kind, "revision": rev},
    )
    return rev


async def case_detail(c, actor, iid):
    row = await load_case(c, actor, iid)
    row["events"] = await db.q(
        """select e.revision,e.kind,e.happened_at,e.recorded_at,e.body,u.employee_code as actor
                                  from incident_events e join users u on u.id=e.author_id
                                  where incident_id=$1 order by revision""",
        [iid],
        c,
    )
    row["actions"] = await db.q(
        """select id,case_no,title,status,owner_user_id,verified_at from actions
                                   where (source_type='incident' and source_id=$1)
                                   or (source_type='observation' and source_id=$2) order by created_at""",
        [iid, row["observation_id"]],
        c,
    )
    row["evidence"] = await db.q(
        """select id,kind,sha256_capture,sha256_server,hash_match,upload_status
                                    from media where owner_type='observation' and owner_id=$1 order by received_at""",
        [row["observation_id"]],
        c,
    )
    row["notices"] = await db.q(
        """select id,state,revision,rule_snapshot,due_at,submitted_at,receipt,acknowledgement
                                   from incident_notices where incident_id=$1 order by updated_at,id""",
        [iid],
        c,
    )
    row["reports"] = await db.q(
        "select revision,created_at from incident_reports where incident_id=$1 order by revision", [iid], c
    )
    row["privateKinds"] = await private_kinds(c, actor, row)
    row["canEdit"] = actor.is_officer_plus(row["site_id"])
    return row


@router.get("")
async def register(
    siteId: str | None = None,
    status: str | None = None,
    departmentId: str | None = None,
    contractorId: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    q: str = "",
    requiresReview: bool = False,
    export: bool = False,
    user: AuthUser = Depends(require_user()),
):
    sites = view_sites(user)
    if siteId and siteId not in sites:
        raise not_found()
    rows = await db.q(
        """select i.id,i.site_id,i.case_no,i.status,i.event_class,i.learned_at,i.potential_severity,i.revision,
                                exists(select 1 from incident_notices n where n.incident_id=i.id and n.state='requires_review') as requires_review
                         from incidents i left join observations o on o.id=i.observation_id
                         where i.org_id=$1 and i.site_id=any($2::uuid[]) and ($3::text is null or i.status=$3)
                           and ($4::uuid is null or o.reporter_department_id=$4) and ($5::uuid is null or o.employer_involved_id=$5)
                           and ($6::timestamptz is null or i.learned_at >= $6) and ($7::timestamptz is null or i.learned_at < $7)
                           and i.case_no ilike $8 and (not $9::bool or exists(select 1 from incident_notices n where n.incident_id=i.id and n.state='requires_review')) order by i.learned_at desc,i.id""",
        [
            user.org_id,
            [siteId] if siteId else sites,
            status,
            uuid_param(departmentId) if departmentId else None,
            uuid_param(contractorId) if contractorId else None,
            since,
            until,
            "%" + q[:150] + "%",
            requiresReview,
        ],
    )
    if export:
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                record_type="incident",
                changes={"rows": len(rows)},
            )
        columns = [
            "case_no",
            "event_class",
            "status",
            "potential_severity",
            "learned_at",
            "revision",
            "requires_review",
        ]
        result = csv_response([columns] + [[r[k] for k in columns] for r in rows], "investigations.csv")
        result.headers.update(PRIVATE)
        return result
    return JSON(rows, headers=PRIVATE)


@router.get("/{iid}")
async def detail(iid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        return JSON(await case_detail(c, user, uuid_param(iid)), headers=PRIVATE)


@router.get("/{iid}/people")
async def people(iid: str, user: AuthUser = Depends(require_user())):
    row = await load_case(None, user, iid)
    require_officer(user, row["site_id"])
    return JSON(
        await db.q(
            """select u.id, u.employee_code as name, bool_or(r.role::text=any($3::text[])) as investigator
                              from users u join user_site_roles r on r.user_id=u.id where u.org_id=$1 and u.status='active'
                              and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                              and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id order by name""",
            [user.org_id, row["site_id"], list(OFFICER_PLUS)],
        ),
        headers=PRIVATE,
    )


@router.put("/{iid}/assessment")
async def assess(iid: str, body: Assessment, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.revision)
        if not (
            await user_has_site(c, body.investigator_id, row["site_id"])
            and await user_roles_at(c, body.investigator_id, row["site_id"]) & OFFICER_PLUS
        ):
            raise bad_request("Choose an active investigator at this site.")
        await c.execute(
            """update incidents set event_class=$2, investigator_id=$3, actual_consequence=$4,
                           potential_severity=$5, immediate_measures=$6, contributing_causes=$7, root_causes=$8,
                           high_potential=$9,status='investigating' where id=$1""",
            row["id"],
            body.event_class,
            body.investigator_id,
            body.actual_consequence,
            body.potential_severity,
            body.immediate_measures,
            body.contributing_causes,
            body.root_causes,
            body.high_potential,
        )
        await record_event(c, user, row, "assessment")
        return JSON(await case_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{iid}/timeline")
async def timeline(iid: str, body: Entry, user: AuthUser = Depends(require_user())):
    if not body.happened_at.tzinfo:
        raise bad_request("Include the time zone.")
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.revision)
        await record_event(c, user, row, "timeline", body.body, body.happened_at)
        return JSON(await case_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{iid}/actions")
async def add_action(iid: str, body: CorrectiveAction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.revision)
        if row["status"] != "investigating":
            raise conflict("Assess the incident before assigning an action.")
        existing = await db.one(
            "select id,source_type,source_id from actions where client_uuid=$1", [body.action.client_uuid], c
        )
        if existing:
            if existing["source_type"] != "incident" or existing["source_id"] != row["id"]:
                raise conflict("The action identifier is already in use.")
            return JSON(await case_detail(c, user, row["id"]), headers=PRIVATE)
        await actions.create(
            c,
            user,
            body.action,
            org_id=user.org_id,
            site=await get_site(c, row["site_id"]),
            area_id=row["area_id"],
            source_type="incident",
            source_id=row["id"],
        )
        await record_event(c, user, row, "action_assigned")
        return JSON(await case_detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/{iid}/private/{kind}")
async def read_private(
    iid: str, kind: Literal["witness", "medical"], user: AuthUser = Depends(require_user())
):
    async with db.tx() as c:
        row = await load_case(c, user, iid)
        if kind not in await private_kinds(c, user, row):
            raise not_found()
        entries = await db.q(
            "select id,payload_enc,created_at from incident_private_notes where incident_id=$1 and kind=$2 order by created_at",
            [row["id"], kind],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="view_sensitive",
            site_id=row["site_id"],
            record_type="incident",
            record_id=row["id"],
        )
        result = []
        for entry in entries:
            note = decrypt_json(entry["payload_enc"])
            file = note.get("attachment")
            result.append(
                {
                    "id": entry["id"],
                    "at": entry["created_at"],
                    "body": note["body"],
                    "attachment": {k: file[k] for k in ("name", "sha256")} if file else None,
                }
            )
        return JSON(result, headers=PRIVATE)


@router.post("/{iid}/private")
async def write_private(iid: str, body: Confidential, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.revision)
        if body.kind not in await private_kinds(c, user, row):
            raise not_found()
        await c.execute(
            "insert into incident_private_notes(incident_id,kind,payload_enc,author_id) values($1,$2,$3,$4)",
            row["id"],
            body.kind,
            encrypt_json(
                {"body": body.body, "attachment": body.attachment.verified() if body.attachment else None}
            ),
            user.id,
        )
        await record_event(c, user, row, "restricted_entry")
        return JSON({"revision": row["revision"] + 1}, headers=PRIVATE)


@router.post("/{iid}/{operation}")
async def change_state(
    iid: str, operation: Literal["close", "reopen"], body: Decision, user: AuthUser = Depends(require_user())
):
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.revision, allow_closed=True)
        if operation == "close":
            if row["status"] != "investigating" or not row["root_causes"] or not row["contributing_causes"]:
                raise conflict("Complete the investigation and record the causes first.")
            linked = await c.fetch(
                """select status from actions where (source_type='incident' and source_id=$1)
                                      or (source_type='observation' and source_id=$2) for share""",
                row["id"],
                row["observation_id"],
            )
            if (
                not linked
                or any(a["status"] != "verified" for a in linked if a["status"] != "cancelled")
                or not any(a["status"] == "verified" for a in linked)
            ):
                raise conflict(
                    "At least one independently verified action is required and all outstanding actions must be verified."
                )
        elif row["status"] != "closed":
            raise conflict("Only a closed investigation can be reopened.")
        await c.execute(
            "update incidents set status=$2 where id=$1",
            row["id"],
            "closed" if operation == "close" else "investigating",
        )
        if row["observation_id"]:
            if operation == "close":
                await c.execute(
                    """update observations set status='closed',closed_at=now(),closure_summary=$2,
                                   closure_feedback_sent_at=null,updated_at=now(),version=version+1 where id=$1""",
                    row["observation_id"],
                    body.reason,
                )
            else:
                await c.execute(
                    """update observations set status='escalated',closed_at=null,closure_summary='',
                                   closure_feedback_sent_at=null,updated_at=now(),version=version+1 where id=$1""",
                    row["observation_id"],
                )
        rev = await record_event(c, user, row, operation, body.reason)
        result = await case_detail(c, user, row["id"])
        if operation == "close":
            snapshot = {k: v for k, v in result.items() if k not in ("canEdit", "privateKinds", "reports")}
            await c.execute(
                "insert into incident_reports(incident_id,revision,created_by,snapshot) values($1,$2,$3,$4)",
                row["id"],
                rev,
                user.id,
                snapshot,
            )
            result = await case_detail(c, user, row["id"])
        return JSON(result, headers=PRIVATE)


@router.get("/{iid}/reports/{rev}")
async def final_report(iid: str, rev: int, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid)
        snapshot = await c.fetchval(
            "select snapshot from incident_reports where incident_id=$1 and revision=$2", row["id"], rev
        )
        if not snapshot:
            raise not_found()
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="export",
            site_id=row["site_id"],
            record_type="incident",
            record_id=row["id"],
            changes={"revision": rev},
        )
        return JSON(snapshot, headers=PRIVATE)


@router.get("/{iid}/private-files/{file_id}")
async def private_file(iid: str, file_id: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid)
        note = await db.one(
            "select kind,payload_enc from incident_private_notes where incident_id=$1 and id=$2",
            [row["id"], uuid_param(file_id)],
            c,
        )
        if not note or note["kind"] not in await private_kinds(c, user, row):
            raise not_found()
        file = decrypt_json(note["payload_enc"]).get("attachment")
        if not file:
            raise not_found()
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="view_sensitive",
            site_id=row["site_id"],
            record_type="incident_attachment",
            record_id=file_id,
        )
        return download_file(file)
