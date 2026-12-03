"""Approved, versioned permit rules. Gas limits, role sequences and schedules come from the site."""

import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from pydantic import Field, model_validator
from .config import REPO_ROOT
from .errors import bad_request, conflict
from .schemas import In, Str2000, UuidStr

Text = Annotated[str, Field(min_length=1, max_length=220)]
# Who may request, approve and start work under a permit template. "reporter" is a worker with a login.
SafetyRole = Literal["site_head", "hse_manager", "site_safety_officer", "verifier", "action_owner", "department_head", "site_incharge", "reporter"]


class GasRequirement(In):
    name: Text
    unit: Text
    interval_minutes: int = Field(ge=1, le=525600)
    minimum: float | None = Field(default=None, allow_inf_nan=False)
    maximum: float | None = Field(default=None, allow_inf_nan=False)
    tester_skill: Text

    @model_validator(mode="after")
    def approved_range(self):
        if (
            self.minimum is None
            and self.maximum is None
            or (self.minimum is not None and self.maximum is not None and self.minimum > self.maximum)
        ):
            raise ValueError("Supply the approved range for this site.")
        return self


class PermitRules(In):
    controls: list[Text] = Field(min_length=1, max_length=50)
    evidence_controls: list[Text] = Field(default_factory=list, max_length=50)
    required_skills: list[Text] = Field(default_factory=list, max_length=30)
    gas_tests: list[GasRequirement] = Field(default_factory=list, max_length=12)
    isolation_required: bool = False
    approval_roles: list[SafetyRole] = Field(min_length=1, max_length=8)
    performer_roles: list[SafetyRole] = Field(min_length=1, max_length=5)
    activation_roles: list[SafetyRole] = Field(min_length=1, max_length=5)
    incompatible_categories: list[Text] = Field(default_factory=list, max_length=40)
    # The site's approved rule for this category: no authorisation or start while a fire system is impaired in the job's area.
    blocked_by_fire_impairment: bool = False

    @model_validator(mode="after")
    def validate_checks(self):
        if len(set(self.controls)) != len(self.controls) or not set(self.evidence_controls) <= set(
            self.controls
        ):
            raise ValueError("Evidence requirements must name a listed control.")
        if len({g.name for g in self.gas_tests}) != len(self.gas_tests):
            raise ValueError("Gas checks must have distinct names.")
        return self


class GasReading(In):
    name: Text
    value: float = Field(allow_inf_nan=False)
    unit: Text
    taken_at: datetime
    instrument: Text
    tester_id: UuidStr


class Job(In):
    scope: Text
    area_id: UuidStr
    asset_ids: list[UuidStr] = Field(default_factory=list, max_length=50)
    contractor_id: UuidStr
    crew: list[UuidStr] = Field(min_length=1, max_length=100)
    valid_from: datetime
    valid_until: datetime
    risk_form_id: UuidStr | None = None
    risk_assessment: Text
    controls: dict[str, bool] = Field(default_factory=dict, max_length=50)
    evidence_refs: dict[str, Text] = Field(default_factory=dict, max_length=50)
    isolation_ids: list[UuidStr] = Field(default_factory=list, max_length=50)
    gas: list[GasReading] = Field(default_factory=list, max_length=24)
    public_conditions: Str2000 = ""

    @model_validator(mode="after")
    def validity(self):
        if not self.valid_from.tzinfo or not self.valid_until.tzinfo or self.valid_until <= self.valid_from:
            raise ValueError("Enter a valid start and finish time with a time zone.")
        if any(not v.taken_at.tzinfo for v in self.gas):
            raise ValueError("Gas readings require a time zone.")
        return self


def library_procedure(procedure_id):
    if not procedure_id:
        return None
    from pathlib import Path

    data = Path(os.environ.get("DATA_DIR", REPO_ROOT / "data")) / "procedures.json"
    records = json.loads(data.read_text())
    entry = next((e for e in records if e.get("id") == procedure_id), None)
    if not entry:
        raise bad_request("Select an existing Library procedure.")
    raw = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"id": procedure_id, "sha256": hashlib.sha256(raw).hexdigest(), "procedure": entry}


async def scoped_job(c, site, job):
    if job.risk_form_id and not await c.fetchval(
        """select 1 from site_forms f join form_templates t on t.id=f.template_id where f.id=$1 and f.site_id=$2 and f.state='approved' and t.kind in ('jsa','risk_assessment')""",
        job.risk_form_id,
        site,
    ):
        raise bad_request("Link a signed risk assessment or job safety analysis from this site.")
    if not await c.fetchval(
        "select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", job.area_id, site
    ):
        raise bad_request("Choose an area at this site.")
    assets = await c.fetchval(
        "select count(*) from assets where site_id=$1 and id=any($2::uuid[]) and deleted_at is null",
        site,
        job.asset_ids,
    )
    if assets != len(set(job.asset_ids)):
        raise bad_request("Choose equipment registered at this site.")
    if not await c.fetchval(
        """select 1 from contractors k join sites s on s.org_id=k.org_id where k.id=$1 and s.id=$2 and k.active
                              and (k.is_own_company or exists(select 1 from contractor_sites cs where cs.contractor_id=k.id and cs.site_id=s.id))""",
        job.contractor_id,
        site,
    ):
        raise bad_request("Choose a contractor at this site.")
    people = set(job.crew) | {g.tester_id for g in job.gas}
    count = await c.fetchval(
        """select count(distinct u.id) from users u join sites s on s.org_id=u.org_id join user_site_roles r on r.user_id=u.id
                              where s.id=$1 and u.id=any($2::uuid[]) and u.status='active' and (r.site_id=s.id or r.site_id is null)
                              and (r.expires_at is null or r.expires_at>now())""",
        site,
        list(people),
    )
    if count != len(people):
        raise bad_request("Choose active people assigned to this site.")
    n = await c.fetchval(
        "select count(*) from site_isolations where site_id=$1 and id=any($2::uuid[]) and released_at is null",
        site,
        job.isolation_ids,
    )
    if n != len(set(job.isolation_ids)):
        raise conflict("An isolation is released or belongs to another site.")


async def prereqs(c, row, job, rules, now):
    await scoped_job(c, row["site_id"], job)
    if await c.fetchval(
        "select 1 from assets where id=any($1::uuid[]) and site_id=$2 and status<>'in_service' limit 1",
        job.asset_ids,
        row["site_id"],
    ):
        raise conflict("The selected equipment is out of service.", key="pilot.asset")
    if rules.blocked_by_fire_impairment:
        from .routes.fire import blocking

        open_case = await blocking(c, row["site_id"], job.area_id)
        if open_case:
            raise conflict(
                f"Fire system impairment {open_case['case_no']} is open in this area. This work cannot be authorised or started until the system is returned to service.",
                key="pilot.fire_impairment",
                caseNo=open_case["case_no"],
            )
    if any(job.controls.get(k) is not True for k in rules.controls):
        raise conflict("A required control is incomplete.", key="pilot.control")
    if any(not job.evidence_refs.get(k) for k in rules.evidence_controls):
        raise conflict("Record the required control evidence.", key="pilot.control_evidence")
    for name in rules.evidence_controls:
        if not await c.fetchval(
            "select 1 from permit_evidence where id::text=$1 and site_id=$2",
            job.evidence_refs[name],
            row["site_id"],
        ):
            raise conflict("Attach the required evidence from this site.", key="pilot.site_evidence")
    if rules.isolation_required and not job.isolation_ids:
        raise conflict("A confirmed isolation is required.", key="pilot.isolation")
    if row["responsible_id"] not in job.crew:
        raise conflict("Include the responsible supervisor in the crew.", key="pilot.crew")

    async def competent(uid, skill, day):
        return await c.fetchval(
            """select 1 from site_competencies where site_id=$1 and person_id=$2 and lower(skill)=lower($3)
                                  and valid_until>=$4 limit 1""",
            row["site_id"],
            uid,
            skill,
            day,
        )

    for uid in set(job.crew):
        for skill in rules.required_skills:
            if not await competent(uid, skill, job.valid_until.date()):
                raise conflict("A crew competency is missing or expires before handback.", key="pilot.skill")
    for check in rules.gas_tests:
        reading = next((g for g in job.gas if g.name == check.name), None)
        if not reading or reading.unit != check.unit or not math.isfinite(reading.value):
            raise conflict("A required gas reading or unit is missing.", key="pilot.gas_unit")
        if reading.taken_at > now or reading.taken_at + timedelta(minutes=check.interval_minutes) <= now:
            raise conflict("A gas reading needs to be taken again.", key="pilot.gas_repeat")
        if (check.minimum is not None and reading.value < check.minimum) or (
            check.maximum is not None and reading.value > check.maximum
        ):
            raise conflict("A gas reading is outside the approved site range.", key="pilot.gas_range")
        if not await competent(reading.tester_id, check.tester_skill, reading.taken_at.date()):
            raise conflict("The gas tester lacks the required current competency.", key="pilot.gas_tester")


def effective_state(row):
    if row["state"] in ("submitted", "authorized", "accepted", "active", "suspended") and row[
        "valid_until"
    ] <= datetime.now(timezone.utc):
        return "expired"
    return row["state"]
