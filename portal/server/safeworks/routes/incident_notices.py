"""Draft, authorize, submit and acknowledge a notice. An unresolved rule never produces a due date."""

from datetime import datetime, timedelta
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field
from .. import db
from ..auth import require_user
from ..audit import audit
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, uuid_param
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer
from ..schemas import In, Str2000, UuidStr
from .incidents import PRIVATE, load_case

router = APIRouter(prefix="/api/v1/incident-notices")


class Draft(In):
    incident_revision: int = Field(ge=1)
    rule_id: UuidStr
    confirmed_conditions: list[str] = Field(default_factory=list, max_length=30)
    condition_met_at: datetime | None = None


class Move(In):
    revision: int = Field(ge=1)
    evidence: Str2000 = ""
    document: EvidenceFile | None = None


def rule_matches(trigger, event):
    return trigger.get("event_class") == {
        "occupational_illness": "injury_illness",
        "injury": "injury_illness",
    }.get(event, event)


@router.get("/{iid}/rules")
async def rules(iid: str, user: AuthUser = Depends(require_user())):
    row = await load_case(None, user, iid)
    require_officer(user, row["site_id"])
    rows = await db.q(
        """select t.id,t.trigger,t.recipient,t.form_code,t.deadline_basis,t.status,t.source_note,
                               r.reviewed_by,r.version,r.enabled
                        from timer_rules t join rule_sets r on r.code=t.rule_set_code where r.code=$1 order by t.form_code,t.id""",
        [row["rule_set_code"]],
    )
    return JSON([rule for rule in rows if rule_matches(rule["trigger"], row["event_class"])], headers=PRIVATE)


@router.post("/{iid}/draft")
async def draft(iid: str, body: Draft, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load_case(c, user, iid, revision=body.incident_revision)
        rule = await db.one(
            """select t.*,r.code as pack,r.version as pack_version,r.reviewed_by,r.reviewed_at,
                                 r.enabled,r.status as pack_status,r.effective_from,r.site_type,r.state as pack_state
                               from timer_rules t join rule_sets r on r.code=t.rule_set_code
                               where t.id=$1 and r.code=$2 for share of r,t""",
            [body.rule_id, row["rule_set_code"]],
            c,
        )
        if not rule or not rule_matches(rule["trigger"], row["event_class"]):
            raise bad_request("Choose a rule for the site's assigned rule set and event.")
        required = set(rule["trigger"].get("conditions", []))
        if required != set(body.confirmed_conditions):
            raise bad_request("Confirm every condition in the selected rule.")
        site_type = (
            "factory"
            if row["establishment_type"] == "hazardous_process_factory"
            else row["establishment_type"]
        )
        effective = rule["effective_from"] is None or rule["effective_from"] <= row["learned_at"].date()
        appropriate = rule["pack_state"] in (row["jurisdiction"], "ALL") and rule["site_type"] in (
            site_type,
            "any",
        )
        approved = (
            rule["enabled"]
            and rule["pack_status"] == "verified_primary"
            and rule["status"] == "verified_primary"
            and rule["reviewed_by"].strip()
            and rule["reviewed_at"]
            and rule["source_note"].strip()
            and rule["deadline_minutes"] is not None
            and effective
            and appropriate
        )
        start = row["learned_at"] if rule["deadline_basis"] == "from_learned_at" else body.condition_met_at
        if start is not None and start.tzinfo is None:
            raise bad_request("Include the time zone of the triggering event.")
        due = start + timedelta(minutes=rule["deadline_minutes"]) if approved and start else None
        snapshot = {
            "jurisdiction": row["jurisdiction"],
            "siteType": row["establishment_type"],
            "ruleSet": rule["pack"],
            "version": rule["pack_version"],
            "source": rule["source_note"],
            "status": rule["status"],
            "reviewer": rule["reviewed_by"],
            "trigger": rule["trigger"],
            "eventClass": row["event_class"],
            "recipient": rule["recipient"],
            "form": rule["form_code"],
            "basis": rule["deadline_basis"],
            "triggerTime": start,
            "deadlineMinutes": rule["deadline_minutes"],
        }
        saved = await db.one(
            """insert into incident_notices(incident_id,timer_rule_id,state,rule_snapshot,due_at,drafted_by)
                               values($1,$2,$3,$4,$5,$6) on conflict (incident_id,timer_rule_id) where timer_rule_id is not null
                               do update set state=excluded.state,rule_snapshot=excluded.rule_snapshot,due_at=excluded.due_at,
                               drafted_by=excluded.drafted_by, revision=incident_notices.revision+1,updated_at=now()
                               where incident_notices.state in ('requires_review','draft') returning id,state,due_at,revision""",
            [row["id"], rule["id"], "draft" if due else "requires_review", snapshot, due, user.id],
            c,
        )
        if not saved:
            raise conflict("This notice has already been authorized.")
        # The placeholder carries no evidence or decision and is superseded by the actual rule assessment.
        await c.execute(
            "delete from incident_notices where incident_id=$1 and timer_rule_id is null and state='requires_review'",
            row["id"],
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            record_type="incident_notice",
            record_id=saved["id"],
            site_id=row["site_id"],
            changes={"state": saved["state"], "rule": rule["id"], "version": rule["pack_version"]},
        )
        return JSON(saved, headers=PRIVATE)


@router.post("/{notice_id}/state/{operation}")
async def transition(
    notice_id: str,
    operation: Literal["authorize", "submit", "acknowledge"],
    body: Move,
    user: AuthUser = Depends(require_user()),
):
    previous, target = {
        "authorize": ("draft", "authorized"),
        "submit": ("authorized", "submitted"),
        "acknowledge": ("submitted", "acknowledged"),
    }[operation]
    async with db.tx() as c:
        n = await db.one("select * from incident_notices where id=$1 for update", [uuid_param(notice_id)], c)
        if not n:
            raise not_found()
        row = await load_case(c, user, n["incident_id"])
        require_officer(user, row["site_id"])
        if n["state"] != previous or n["revision"] != body.revision:
            raise conflict("The notice cannot move from its current revision or state.")
        if operation == "authorize":
            if not user.is_site_head(row["site_id"]) or user.id == n["drafted_by"]:
                raise forbidden()
            await c.execute("update incident_notices set authorized_by=$2 where id=$1", n["id"], user.id)
        else:
            if not body.evidence.strip():
                raise bad_request("Record the authority's submission receipt or acknowledgement reference.")
            if body.document is None:
                raise bad_request("Attach the authority receipt or acknowledgement.", key="pilot.receipt")
            saved = body.document.verified()
            await c.execute(
                "insert into notice_receipts(notice_id,stage,document,actor_id) values($1,$2,$3,$4)",
                notice_id,
                operation,
                saved,
                user.id,
            )
            if operation == "submit":
                await c.execute(
                    "update incident_notices set submitted_by=$2,submitted_at=now(),receipt=$3 where id=$1",
                    n["id"],
                    user.id,
                    body.evidence,
                )
            else:
                await c.execute(
                    "update incident_notices set acknowledgement=$2 where id=$1", n["id"], body.evidence
                )
        await c.execute(
            "update incident_notices set state=$2,revision=revision+1,updated_at=now() where id=$1",
            n["id"],
            target,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="transition",
            site_id=row["site_id"],
            record_type="incident_notice",
            record_id=n["id"],
            changes={"from": previous, "to": target, "revision": n["revision"] + 1},
        )
        return JSON({"state": target, "revision": n["revision"] + 1}, headers=PRIVATE)


@router.get("/{notice_id}/receipt/{stage}")
async def receipt(
    notice_id: str, stage: Literal["submit", "acknowledge"], user: AuthUser = Depends(require_user())
):
    n = await db.one("select incident_id from incident_notices where id=$1", [uuid_param(notice_id)])
    if not n:
        raise not_found()
    row = await load_case(None, user, n["incident_id"])
    if not (user.is_officer_plus(row["site_id"]) or "auditor" in user.roles_at(row["site_id"])):
        raise forbidden()
    doc = await db.one(
        "select document from notice_receipts where notice_id=$1 and stage=$2", [notice_id, stage]
    )
    if not doc:
        raise not_found()
    return download_file(doc["document"])
