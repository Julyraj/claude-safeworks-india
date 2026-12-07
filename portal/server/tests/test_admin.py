"""Admin console: audit chain (test 22), rule packs (test 20), exports with Tamil text, QR poster, site setup, health."""
from __future__ import annotations

import uuid

from datetime import datetime, timedelta, timezone

from conftest import now_iso, run, run_async, run_job


def test_audit_chain_verify_and_tamper(ctx):
    """Test 22: editing an audit row in the database fails chain verification."""
    r = ctx.post("HSE-admin", "/api/v1/admin/audit-log/verify")
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["rows"] > 10 and r.json()["firstBadId"] is None
    row = run(lambda c: c.fetchrow("select id from audit_log where org_id = $1 order by id limit 1", uuid.UUID(ctx.ids["org"])))
    run(lambda c: c.execute("update audit_log set changes = changes || '{\"tampered\": true}'::jsonb where id = $1", row["id"]))
    r = ctx.post("HSE-admin", "/api/v1/admin/audit-log/verify")
    assert r.json()["ok"] is False and r.json()["firstBadId"] == row["id"]
    run(lambda c: c.execute("update audit_log set changes = changes - 'tampered' where id = $1", row["id"]))
    assert ctx.post("HSE-admin", "/api/v1/admin/audit-log/verify").json()["ok"] is True
    log = ctx.get("HSE-admin", "/api/v1/admin/audit-log?action=login").json()
    assert log["total"] > 0 and log["items"][0]["hash"]
    # phones are masked inside changes
    assert "9876543210" not in ctx.get("HSE-admin", "/api/v1/admin/audit-log?recordType=media").text


def test_disabled_packs(ctx):
    """Test 20: a draft pack cannot be assigned until a reviewer is named; a KA factory timer without a reviewed deadline cannot be enabled."""
    sets = {s["code"]: s for s in ctx.get("HSE-admin", "/api/v1/admin/rule-sets").json()}
    assert sets["KA_OSH_DRAFT_2026"]["status"] == "draft_rule" and sets["KA_OSH_DRAFT_2026"]["enabled"] is False
    assert any(t["deadlineMinutes"] is None for t in sets["KA_FACTORY_LEGACY"]["timerRules"])
    r = ctx.post("HSE-admin", f"/api/v1/admin/sites/{ctx.ids['siteA']}/rule-set", {"code": "KA_OSH_DRAFT_2026", "effectiveFrom": "2026-11-01"})
    assert r.status_code == 400 and "reviewer" in r.json()["error"].lower()
    r = ctx.post("HSE-admin", "/api/v1/admin/rule-sets/KA_FACTORY_LEGACY/enable", {"reviewedBy": "Legal counsel"})
    assert r.status_code == 400 and "deadline" in r.json()["error"].lower()
    r = ctx.post("HSE-admin", f"/api/v1/admin/sites/{ctx.ids['siteA']}/rule-set", {"code": "OSH_CENTRAL", "effectiveFrom": "2026-11-01"})
    assert r.status_code == 200 and r.json()["ruleSetCode"] == "OSH_CENTRAL"
    assert ctx.post("AUD-admin", "/api/v1/admin/rule-sets/OSH_CENTRAL/disable").status_code == 403


def test_export_tamil_and_limits(ctx):
    obs = ctx.create_obs("W1", description="சாரக்கட்டில் நடுத் தண்டவாளம் இல்லை", descriptionLang="ta")
    r = ctx.get("HSE-admin", f"/api/v1/exports/observations.csv?siteId={ctx.ids['siteA']}")
    assert r.status_code == 200
    assert r.content[:3] == b"\xef\xbb\xbf" and "சாரக்கட்டில்" in r.text and obs["caseNo"] in r.text
    assert ctx.get("W1", "/api/v1/exports/observations.csv").status_code == 403
    assert ctx.get("HSE-admin", f"/api/v1/exports/actions.csv?siteId={ctx.ids['siteA']}").status_code == 200
    assert ctx.get("HSE-admin", f"/api/v1/exports/inspections.csv?siteId={ctx.ids['siteA']}").status_code == 200
    n = run(lambda c: c.fetchval("select count(*) from audit_log where action = 'export'"))
    assert n >= 3


def test_site_setup_and_poster(ctx):
    if "ADMIN" not in ctx.tokens:
        from test_auth_scope import test_mfa_flow
        test_mfa_flow(ctx)
    r = ctx.post("ADMIN", "/api/v1/admin/sites", {"code": "KA9", "name": {"en": "Warehouse 9", "kn": "ಗೋದಾಮು 9"}, "state": "KA", "district": "Hubballi", "establishmentType": "other"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = ctx.post("ADMIN", f"/api/v1/admin/sites/{sid}/setup", {"industryCode": "warehouse"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["site"]["industryCode"] == "warehouse" and len(out["areas"]) >= 8 and len(out["posters"]) == len(out["areas"]) + 1
    poster = ctx.get("ADMIN", f"/api/v1/admin/qr-codes/{out['posters'][1]['id']}/poster?lang=en,ta,kn&size=A4")
    assert poster.status_code == 200 and "<svg" in poster.text and "Scan to report in 30 seconds" in poster.text and "ஸ்கேன்" in poster.text
    assert ctx.post("ADMIN", f"/api/v1/admin/sites/{sid}/setup", {"industryCode": "warehouse"}).json()["areas"].__len__() == len(out["areas"])  # idempotent
    # areas import, assets, QR rotate
    csv = "code,name,type,parent\nDOCK1,Dock 1,loading_bay,\nDOCK2,Dock 2,loading_bay,\n"
    r = ctx.client.post(f"/api/v1/admin/sites/{sid}/areas/import", content=csv, headers={"authorization": f"Bearer {ctx.tokens['ADMIN']}", "content-type": "text/csv"})
    assert r.status_code == 200 and r.json()["created"] == 2
    r = ctx.post("ADMIN", "/api/v1/admin/assets", {"siteId": sid, "assetClass": "vehicle", "tagNo": "FLT-01", "makeModel": "Toyota 8FB"})
    assert r.status_code == 201
    q = ctx.post("ADMIN", "/api/v1/admin/qr-codes", {"targetType": "asset", "targetId": r.json()["id"], "label": "FLT-01"})
    assert q.status_code == 201 and q.json()["url"].endswith(q.json()["token"])
    rot = ctx.post("ADMIN", f"/api/v1/admin/qr-codes/{q.json()['id']}/rotate", {"reason": "Poster damaged"})
    assert rot.status_code == 201 and rot.json()["token"] != q.json()["token"]
    assert ctx.client.get(f"/api/v1/public/qr/{q.json()['token']}").status_code == 410
    assert ctx.client.get(f"/api/v1/public/qr/{rot.json()['token']}").json()["asset"]["tagNo"] == "FLT-01"
    # users: create, roles, reset, import
    r = ctx.post("ADMIN", "/api/v1/admin/users", {"name": "New Officer", "employeeCode": "SO9", "email": "so9@test.local", "loginType": "email", "language": "kn",
                                                   "roles": [{"siteId": sid, "role": "site_safety_officer"}]})
    assert r.status_code == 201 and r.json()["tempPassword"] and r.json()["roles"][0]["siteId"] == sid
    uid = r.json()["id"]
    assert ctx.post("ADMIN", f"/api/v1/admin/users/{uid}/roles", {"roles": [{"siteId": None, "role": "site_safety_officer"}]}).status_code == 400
    r = ctx.client.post("/api/v1/admin/users/import", content="name,employee_code,email,language,employer,trade,phone,role,site_code\nRam K,W90,,ta,,civil,9999999999,reporter,KA9\n",
                        headers={"authorization": f"Bearer {ctx.tokens['ADMIN']}", "content-type": "text/csv"})
    assert r.status_code == 200 and r.json()["created"] == 1
    assert ctx.get("ADMIN", "/api/v1/admin/users?q=Ram").json()["total"] == 1
    h = ctx.get("ADMIN", "/api/v1/admin/health").json()
    assert h["db"] == "ok" and "queuedEmails" in h
    assert ctx.get("ADMIN", "/api/v1/admin/translations?lang=ta").json()["total"] > 100
    r = ctx.put("ADMIN", "/api/v1/admin/translations/ta", {"overrides": {"poster.headline": "ஆபத்து கண்டீர்களா?"}})
    assert r.status_code == 200 and r.json()["overrides"]["poster.headline"]
    assert ctx.get("ADMIN", "/api/v1/admin/categories").json()[0]["code"] == "PPE"
    assert ctx.get("ADMIN", "/api/v1/admin/industries").json().__len__() == 23
    r = ctx.post("ADMIN", "/api/v1/admin/retention/dry-run")
    assert r.status_code == 200 and "observation" in r.json()["byRecordType"]
    assert ctx.get("ADMIN", "/api/v1/admin/settings").json()["criticalAckMinutes"] == 30


def test_ladder_job_marks_overdue(ctx):
    """Test 11 (job): owner reminders at D-7/D-3/D, escalation at D+1 to officer and site head, D+3 to the HSE manager."""
    obs = ctx.create_obs("W1")
    d = ctx.triage_assign(obs["id"], likelihood=1, severity=2)  # low: 90 days
    aid = d["actions"][0]["id"]
    run(lambda c: c.execute("update actions set due_at = now() - interval '3 days' - interval '1 hour', created_at = now() - interval '30 days' where id = $1", uuid.UUID(aid)))
    from safeworks.jobs import ladder_job
    run_job(ctx, ladder_job)
    run_job(ctx, ladder_job)
    ev = run(lambda c: c.fetch("select event_type, body from action_events where action_id = $1 and event_type in ('reminder_sent','escalated') order by id", uuid.UUID(aid)))
    bodies = [e["body"] for e in ev]
    assert any("owner +0" in b for b in bodies) and any("site_safety_officer +1440" in b for b in bodies) and any("hse_manager +4320" in b for b in bodies)
    assert run(lambda c: c.fetchval("select escalation_level from actions where id = $1", uuid.UUID(aid))) == 2
    assert any(x["recordId"] == aid and x["eventType"] == "action_overdue" for x in ctx.get("HSE", "/api/v1/me/notifications").json()["items"])
    # daily cap: a second run adds nothing (steps already marked)
    run_job(ctx, ladder_job)
    assert run(lambda c: c.fetchval("select count(*) from action_events where action_id = $1 and event_type in ('reminder_sent','escalated')", uuid.UUID(aid))) == len(ev)


def _reminders(aid: str) -> dict[str, int]:
    """How often each step of the reminder ladder has fired for an action, e.g. {"owner +0 min": 2}."""
    out: dict[str, int] = {}
    for r in run(lambda c: c.fetch("select body from action_events where action_id = $1 and event_type in ('reminder_sent','escalated')", uuid.UUID(aid))):
        out[r["body"]] = out.get(r["body"], 0) + 1
    return out


def _time_passes(aid: str, days: int) -> None:
    """Moves an action's whole timeline into the past, which is the same as waiting that long."""
    by = timedelta(days=days)
    run(lambda c: c.execute("""update actions set created_at = created_at - $2::interval, due_at = due_at - $2::interval,
                                      ladder_paused_until = ladder_paused_until - $2::interval where id = $1""", uuid.UUID(aid), by))
    run(lambda c: c.execute("update action_events set received_at = received_at - $2::interval where action_id = $1", uuid.UUID(aid), by))
    # a mark of the reminder ladder carries the due date it was written for (the number after the fourth colon)
    run(lambda c: c.execute("""update job_marks set at = at - $2::interval,
                                      key = case when length(key) - length(replace(key, ':', '')) = 4
                                                 then regexp_replace(key, ':[0-9]+$', '') || ':' || ((regexp_match(key, ':([0-9]+)$'))[1]::bigint - $3)::text
                                                 else key end
                                where key like $1""", f"ladder:{aid}:%", by, int(by.total_seconds())))


def test_reminders_start_again_for_a_new_due_date(ctx):
    """Each step of the reminder ladder fired once in an action's life. After an officer approved a new date, or after a
    closure was found not effective (which sets a new date), the reminders and escalations for the new date never came.
    A step now belongs to the due date it was counted from. A step whose time had passed before the date was set is not
    sent late, as at creation. A refused request changes nothing: what was held back while it waited is sent."""
    from safeworks.jobs import ladder_job
    OWNER_7, OWNER_3, OWNER_0, OFFICER, HEAD = "owner -10080 min", "owner -4320 min", "owner +0 min", "site_safety_officer +1440 min", "site_head +1440 min"
    obs = ctx.create_obs("W1")
    aid = ctx.triage_assign(obs["id"], likelihood=1, severity=2)["actions"][0]["id"]  # low band: the standard ladder
    request = lambda days: ctx.post("OWN1", f"/api/v1/actions/{aid}/requests", {
        "clientUuid": str(uuid.uuid4()), "type": "date_change", "proposedDueAt": (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(), "reasonCode": "material",
        "reason": "The rails arrive later", "capturedAt": now_iso()})
    pending = lambda r: next(x["id"] for x in r.json()["requests"] if x["status"] == "pending")
    decide = lambda r, decision: ctx.post("SO1", f"/api/v1/actions/{aid}/requests/{pending(r)}/decide", {"decision": decision, "note": "decided"})

    # 1. the action is due tomorrow; the owner has had the two early reminders
    run(lambda c: c.execute("update actions set created_at = now() - interval '30 days', due_at = now() + interval '1 day' - interval '1 hour' where id = $1", uuid.UUID(aid)))
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1}

    # 2. the owner asks for more time, which holds the reminders back; two days later the officer says no.
    #    What fell due meanwhile is sent then: a refusal does not start anything again, and loses nothing
    r = request(10)
    assert r.status_code == 200, r.text
    _time_passes(aid, 2)
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1}  # still held back
    assert decide(r, "rejected").status_code == 200
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1, OWNER_0: 1, OFFICER: 1, HEAD: 1}

    # 3. marks left by the build before this change (no date in them) still count for the date they were written for
    marks = run(lambda c: c.fetch("select key from job_marks where key like $1", f"ladder:{aid}:%"))
    assert len(marks) == 5 and all(m["key"].count(":") == 4 for m in marks), marks
    run(lambda c: c.execute("update job_marks set key = regexp_replace(key, ':[0-9]+$', '') where key like $1", f"ladder:{aid}:%"))
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1, OWNER_0: 1, OFFICER: 1, HEAD: 1}

    # 4. the owner asks again and the officer approves a date two days ahead. The reminders of seven and three days
    #    before that date are not sent late; the others come when their time comes
    r = request(2)
    assert r.status_code == 200, r.text
    assert decide(r, "approved").status_code == 200
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1, OWNER_0: 1, OFFICER: 1, HEAD: 1}
    _time_passes(aid, 3)  # the new date passed a day ago
    run_job(ctx, ladder_job)
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1, OWNER_0: 2, OFFICER: 2, HEAD: 2}
    assert any(x["recordId"] == aid and x["eventType"] == "action_overdue" for x in ctx.get("SH1", "/api/v1/me/notifications").json()["items"])

    # 5. the work is done, and the officer finds it not effective: the action is open again with a new date
    #    (90 days for this band), and every step of the ladder runs for that date
    assert ctx.post("OWN1", f"/api/v1/actions/{aid}/start").status_code == 200
    assert ctx.complete(aid).status_code == 200
    r = ctx.verify(aid, "SO2", result="not_effective", reason="The rail is loose again")
    assert r.status_code == 200 and r.json()["status"] == "reopened", r.text
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 1, OWNER_3: 1, OWNER_0: 2, OFFICER: 2, HEAD: 2}
    due = run(lambda c: c.fetchval("select due_at from actions where id = $1", uuid.UUID(aid)))
    _time_passes(aid, (due - datetime.now(timezone.utc)).days + 2)  # to a day after the new date
    run_job(ctx, ladder_job)
    run_job(ctx, ladder_job)
    assert _reminders(aid) == {OWNER_7: 2, OWNER_3: 2, OWNER_0: 3, OFFICER: 3, HEAD: 3}


def test_push_sender_without_vapid(ctx, monkeypatch):
    from safeworks.config import config
    from safeworks.jobs import send_pushes
    from safeworks.notify import notify

    monkeypatch.setattr(config, "vapid_public_key", "")
    monkeypatch.setattr(config, "vapid_private_key", "")
    event = "test_push_" + uuid.uuid4().hex

    async def queue_notification(conn):
        # A critical push is due immediately, including during the recipient's quiet hours.
        await notify(conn, org_id=ctx.ids["org"], recipients=[ctx.ids["w1"]], event_type=event,
                     key="observation_escalated", critical=True)

    run_job(ctx, queue_notification)
    run_async(ctx, send_pushes)
    rows = run(lambda c: c.fetch("select channel, status, attempts, error from notifications where event_type = $1", event))
    channels = {row["channel"]: row for row in rows}
    assert channels["push"]["status"] == "failed" and channels["push"]["error"].startswith("VAPID")
    assert channels["push"]["attempts"] == 1
    assert channels["inapp"]["status"] == "delivered"
    assert ctx.post("W1", "/api/v1/me/devices", {"deviceUuid": "dev-W1", "platform": "web", "appVersion": "2.0.0", "subscription": {"endpoint": "https://push.example/abc", "keys": {"p256dh": "x", "auth": "y"}}}).status_code == 200
    assert ctx.put("W1", "/api/v1/me/preferences", {"language": "kn", "digest": "weekly", "quietHours": False}).json()["language"] == "kn"
    assert ctx.post("W1", "/api/v1/me/privacy-ack", {"version": 1}).status_code == 200
    assert ctx.get("W1", "/api/v1/me").json()["privacyAckedVersion"] == 1
    assert ctx.put("W1", "/api/v1/me/preferences", {"language": "ta", "digest": "daily", "quietHours": True}).status_code == 200


def test_health_and_version(ctx):
    assert ctx.client.get("/api/v1/health").json()["ok"] is True
    assert ctx.client.get("/api/v1/version").json()["version"] == "2.0.0"
    assert ctx.client.get("/api/v1/nothing").status_code in (401, 404)
    _ = now_iso


def test_console_shapes_and_echoed_records(ctx):
    """The console PUTs back the record it loaded (ids, versions, timestamps included) and sends CSV imports as JSON {csv}."""
    hse = "HSE-admin"
    sid = ctx.ids["siteA"]
    site = ctx.get(hse, f"/api/v1/admin/sites/{sid}").json()
    assert ctx.put(hse, f"/api/v1/admin/sites/{sid}", {**site, "district": "Chennai"}).status_code == 403  # people/site config is admin-only
    area = ctx.get(hse, f"/api/v1/admin/sites/{sid}/areas").json()[0]
    r = ctx.put(hse, f"/api/v1/admin/areas/{area['id']}", {**area, "name": {**area["name"], "en": area["name"]["en"] + " "}})
    assert r.status_code == 200, r.text
    assert ctx.put(hse, f"/api/v1/admin/areas/{area['id']}", {**area, "bogus": 1}).status_code == 400  # unknown keys are still refused
    cat = ctx.get(hse, "/api/v1/admin/categories").json()[0]
    assert ctx.put(hse, f"/api/v1/admin/categories/{cat['id']}", cat).status_code == 200
    versions = ctx.get(hse, "/api/v1/admin/risk-matrices").json()
    assert versions and all("matrixId" in v and "bands" in v for v in versions)
    draft = ctx.post(hse, f"/api/v1/admin/risk-matrices/{versions[0]['matrixId']}/versions", {}).json()
    assert ctx.put(hse, f"/api/v1/admin/risk-matrix-versions/{draft['id']}", draft).status_code == 200
    rules = ctx.get(hse, "/api/v1/admin/due-date-rules").json()
    assert ctx.put(hse, "/api/v1/admin/due-date-rules", rules).status_code == 200
    ladders = ctx.get(hse, "/api/v1/admin/ladders").json()
    assert ctx.put(hse, "/api/v1/admin/ladders", ladders).status_code == 200
    # CSV as JSON {csv}; assets take the site from {siteId}
    r = ctx.post(hse, "/api/v1/admin/assets/import", {"siteId": sid, "csv": "tag_no,asset_class,next_exam_due\nHOIST-2,lifting_appliance,2027-02-28\n"})
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    assert run(lambda c: c.fetchval("select next_exam_due::text from assets where tag_no = 'HOIST-2'")) == "2027-02-28"
    r = ctx.post(hse, f"/api/v1/admin/sites/{sid}/areas/import", {"csv": "code,name,type,parent\nRAMP,Ramp,yard,\n"})
    assert r.status_code == 200 and r.json()["created"] == 1
    assert ctx.post(hse, "/api/v1/admin/assets/import", {"csv": 5}).status_code == 400
    # sorting and filters the registers use
    a = ctx.get(hse, "/api/v1/admin/audit-log?siteCode=TN1&sort=at&dir=asc&pageSize=5").json()
    assert a["items"] and all(x["siteCode"] == "TN1" for x in a["items"]) and a["items"][0]["id"] < a["items"][-1]["id"]
    assert ctx.get(hse, "/api/v1/admin/users?sort=lastLoginAt&dir=desc").status_code == 200
    assert ctx.get(hse, f"/api/v1/observations?siteId={sid}&sort=receivedAt&dir=asc").status_code == 200
    n = ctx.get(hse, "/api/v1/admin/notifications-log?pageSize=3").json()
    assert n["items"] and "at" in n["items"][0] and "createdAt" not in n["items"][0]
    # settings: the flat shape plus the organisation's own fields; unknown keys never reach organisations.settings
    st = ctx.get(hse, "/api/v1/admin/settings").json()
    assert {"orgName", "legalName", "address", "phone", "dailyPushCap"} <= set(st)
    r = ctx.put(hse, "/api/v1/admin/settings", {**st, "dailyPushCap": 7, "typo": True})
    assert r.status_code == 200 and r.json()["dailyPushCap"] == 7
    stored = run(lambda c: c.fetchval("select settings::text from organisations where id = $1", uuid.UUID(ctx.ids["org"])))
    assert "typo" not in stored and "orgName" not in stored
    assert ctx.put(hse, "/api/v1/admin/settings", {**st, "orgName": "Renamed"}).status_code == 403  # organisation fields: admin only
    # privacy requests and legal holds in the server's shapes
    if "ADMIN" not in ctx.tokens:
        from test_auth_scope import test_mfa_flow
        test_mfa_flow(ctx)
    reqs = ctx.post("ADMIN", "/api/v1/admin/privacy/requests", {"personName": "Selvi R", "identifier": "W1", "type": "access", "details": "Copy of my reports"}).json()
    rid = [x for x in reqs if x["personName"] == "Selvi R"][0]["id"]
    done = ctx.put("ADMIN", f"/api/v1/admin/privacy/requests/{rid}", {"status": "answered", "response": "Sent by email"}).json()
    row = [x for x in done if x["id"] == rid][0]
    assert row["status"] == "answered" and row["closedAt"] and row["handledByName"]
    holds = ctx.post("ADMIN", "/api/v1/admin/legal-holds", {"scopeType": "observation", "scopeId": None, "reason": "Claim"}).json()
    assert holds[0]["placedByName"] and holds[0]["scopeType"] == "observation"
    # a new user who signs in with enrolment codes gets the first code with the account
    r = ctx.post("ADMIN", "/api/v1/admin/users", {"name": "Code User", "employeeCode": "EC1", "loginType": "enrolment_code", "roles": [{"siteId": sid, "role": "reporter"}]})
    assert r.status_code == 201 and r.json()["tempPassword"] is None and r.json()["enrolmentCode"] and r.json()["enrolmentExpiresAt"]
    assert ctx.client.post("/api/v1/auth/enrol", json={"code": r.json()["enrolmentCode"], "newPassword": "Safe2026x"}).status_code == 200
