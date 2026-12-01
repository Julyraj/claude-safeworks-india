"""The `Me` payload shared by /me, login responses and sync pull."""
from __future__ import annotations

from datetime import datetime, timezone

from . import db
from .config import config
from .rbac import AuthUser
from .settings import get_org
from .views import site as site_view


async def me_payload(user: AuthUser, conn=None) -> dict:
    org = await get_org(user.org_id, conn)
    scope = user.sites_in_scope()
    sites = await db.q("select * from sites where id = any($1::uuid[]) and deleted_at is null order by code", [scope], conn) if scope else []
    emergencies = {r["site_id"]: r for r in await db.q("""select distinct on (site_id) site_id,procedure_ref,revision,instructions,approved_at
                       from site_emergency_instructions where site_id=any($1::uuid[]) and approved_at is not null order by site_id,revision desc""", [scope], conn)}
    notice = await db.one("select max(version) as v from privacy_notices where org_id = $1 and status = 'active'", [user.org_id], conn)
    acked = await db.one("select max(notice_version) as v from privacy_acks where user_id = $1", [user.id], conn)
    prefs_row = await db.one("select preferences from users where id = $1", [user.id], conn)
    prefs = (prefs_row["preferences"] if prefs_row and isinstance(prefs_row["preferences"], dict) else {}) or {}
    return {
        "id": user.id, "name": user.name, "employeeCode": user.employee_code, "email": user.email, "language": user.language, "loginType": user.login_type,
        "mfaEnabled": user.mfa_enabled, "mustChangePassword": user.must_change_password, "roles": [r.to_json() for r in user.roles], "sites": [site_view(s) for s in sites],
        "approvedEmergencyInstructions": emergencies,
        "employerId": user.employer_id, "departmentId": user.department_id, "org": {"id": org["id"], "name": org["name"], "settings": org["settings"]},
        "privacyNoticeVersion": (notice["v"] if notice and notice["v"] else 0), "privacyAckedVersion": (acked["v"] if acked and acked["v"] else None),
        "preferences": {"digest": prefs.get("digest", "daily"), "quietHours": bool(prefs.get("quietHours", True))},
        "pushPublicKey": config.vapid_public_key or None,  # Web Push (VAPID) application server key; None = push not configured
        "serverTime": datetime.now(timezone.utc),
    }
