"""The due list on screen, and the organisation's reminder rules.

Everyone sees what they themselves are being reminded of. Officers and auditors also see the rest of their sites'
due list, except health examinations, which stay with the person and the custodian. An HSE manager sets how early
each kind of reminder starts and how often it repeats; none of these numbers is a legal deadline.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db, reminders
from ..audit import audit
from ..auth import require_user
from ..errors import forbidden, not_found
from ..http import JSON, uuid_param
from ..rbac import AuthUser, require_writer
from ..schemas import In
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1/reminders")

KIND = Literal["consent_expiry", "renewal_submit", "renewal_step", "sds_review", "plan_review", "drill_planned", "fire_restore", "waste_receipt", "meter_reading",
               "health_exam", "health_exam_self"]


class Rule(In):
    lead_days: int = Field(ge=0, le=365)
    repeat_days: int = Field(ge=0, le=90)
    enabled: bool = True


def hse(user: AuthUser) -> bool:
    return user.is_hse and user.role_set() != {"auditor"}


@router.get("")
async def due(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    chosen = [siteId] if siteId else sites
    wide = set(view_sites(user))
    items = []
    for i in await reminders.collect(None, user.org_id, db.to_date(db.local_date()), chosen):
        mine = user.id in i["recipients"]
        if mine or (i["site_id"] in wide and i["kind"] not in reminders.PRIVATE):
            items.append({k: i[k] for k in ("kind", "site_id", "site_code", "record_id", "label", "due_on", "days", "stage", "link")} | {"mine": mine})
    return JSON({"items": items, "rules": list((await reminders.rules(None, user.org_id)).values()) if wide or hse(user) else [], "canEdit": hse(user)}, headers=PRIVATE)


@router.put("/rules/{kind}")
async def set_rule(kind: KIND, body: Rule, user: AuthUser = Depends(require_user())):
    require_writer(user)
    if not hse(user):
        raise forbidden("The HSE manager sets the reminder rules.")
    async with db.tx() as c:
        before = (await reminders.rules(c, user.org_id))[kind]
        await c.execute(
            """insert into reminder_rules(org_id,kind,lead_days,repeat_days,enabled,updated_by) values($1,$2,$3,$4,$5,$6)
               on conflict (org_id,kind) do update set lead_days=$3,repeat_days=$4,enabled=$5,updated_by=$6,updated_at=now()""",
            user.org_id, kind, body.lead_days, body.repeat_days, body.enabled, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="reminder_rule",
                    changes={"kind": kind, "leadDays": [before["lead_days"], body.lead_days], "repeatDays": [before["repeat_days"], body.repeat_days],
                             "enabled": [before["enabled"], body.enabled]})
        return JSON((await reminders.rules(c, user.org_id))[kind], headers=PRIVATE)


@router.post("/run")
async def run_now(user: AuthUser = Depends(require_user())):
    """Send today's reminders now instead of waiting for the morning job. Sending twice tells nobody twice."""
    require_writer(user)
    if not hse(user):
        raise forbidden("The HSE manager sends reminders by hand.")
    async with db.tx() as c:
        sent = await reminders.send(c, user.org_id, db.to_date(db.local_date()))
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="reminder_run", changes={"sent": sent})
        return JSON({"sent": sent}, headers=PRIVATE)
