"""Security defects S1–S4 found in the detailed review (Nov 2026). Each test shows the attack and expects it refused."""
import uuid

import pyotp

from conftest import PHOTO, PHOTO2, run


def _admin_login(ctx, code: str, pw: str):
    return ctx.login(code, pw, "admin")


def _main_admin(ctx) -> str:
    """A full console session of the main administrator: ADMIN01 with a freshly enrolled second step. Kept as the
    token "ADMIN", so this file also runs on its own."""
    run(lambda c: c.execute("update users set mfa_enabled = false, mfa_secret_enc = '' where employee_code = 'ADMIN01'"))
    h = {"authorization": f"Bearer {_admin_login(ctx, 'ADMIN01', 'Admin-Pass-2026').json()['token']}"}
    secret = ctx.client.post("/api/v1/auth/mfa/enrol", headers=h).json()["secret"]
    r = ctx.client.post("/api/v1/auth/mfa/confirm", json={"code": pyotp.TOTP(secret).now()}, headers=h)
    assert r.status_code == 200, r.text
    ctx.tokens["ADMIN"] = r.json()["token"]
    return ctx.tokens["ADMIN"]


def test_s1_mfa_cannot_be_reenrolled_with_password_only(ctx):
    """S1: with only the password, a pre-auth session could enrol a new authenticator and get a full session."""
    run(lambda c: c.execute("update users set mfa_enabled = false, mfa_secret_enc = '' where employee_code = 'ADMIN01'"))
    r = _admin_login(ctx, "ADMIN01", "Admin-Pass-2026")
    pre = r.json()["token"]
    secret = ctx.client.post("/api/v1/auth/mfa/enrol", headers={"authorization": f"Bearer {pre}"}).json()["secret"]
    r = ctx.client.post("/api/v1/auth/mfa/confirm", json={"code": pyotp.TOTP(secret).now()}, headers={"authorization": f"Bearer {pre}"})
    assert r.status_code == 200  # first enrolment is allowed
    # the attacker knows the password only
    r = _admin_login(ctx, "ADMIN01", "Admin-Pass-2026")
    body = r.json()
    assert body["mfaRequired"] is True and body["mfaEnrolled"] is True
    pre2 = body["token"]
    r = ctx.client.post("/api/v1/auth/mfa/enrol", headers={"authorization": f"Bearer {pre2}"})
    assert r.status_code == 403, r.text
    r = ctx.client.post("/api/v1/auth/mfa/confirm", json={"code": "123456"}, headers={"authorization": f"Bearer {pre2}"})
    assert r.status_code == 403, r.text
    # the real authenticator still works and the secret was not replaced
    r = ctx.client.post("/api/v1/auth/mfa", json={"code": pyotp.TOTP(secret).now()}, headers={"authorization": f"Bearer {pre2}"})
    assert r.status_code in (200, 401)  # 401 only if the same 30-second code was just used
    assert run(lambda c: c.fetchval("select mfa_enabled from users where employee_code = 'ADMIN01'")) is True


def test_s2_officer_cannot_issue_enrolment_code_for_peer_or_superior(ctx):
    """S2: an officer could issue an enrolment code for the site head (or another officer) and sign in as them."""
    so1 = ctx.tokens["SO1-admin"]
    h = {"authorization": f"Bearer {so1}"}
    for target in ("sh1", "so2"):
        r = ctx.client.post(f"/api/v1/admin/users/{ctx.ids[target]}/enrolment-code", headers=h)
        assert r.status_code in (403, 404), f"{target}: {r.status_code} {r.text}"
    # a worker or owner at the officer's site is still fine
    r = ctx.client.post(f"/api/v1/admin/users/{ctx.ids['w2']}/enrolment-code", headers=h)
    assert r.status_code == 200, r.text
    # the main administrator issues one for a site head; signing in with that code still asks for MFA when the role needs it
    from safeworks.settings import clear_org_cache
    admin = {"authorization": f"Bearer {_main_admin(ctx)}"}
    run(lambda c: c.execute("update organisations set settings = settings || '{\"mfaRequiredRoles\": [\"admin\", \"site_head\"]}'::jsonb"))
    clear_org_cache()
    try:
        r = ctx.client.post(f"/api/v1/admin/users/{ctx.ids['sh1']}/enrolment-code", headers=admin)
        assert r.status_code == 200, r.text
        r = ctx.client.post("/api/v1/auth/enrol", json={"code": r.json()["code"], "newPassword": "Site-Head-New-2026x", "deviceUuid": "dev-sh1-enrol", "platform": "test", "appVersion": "2.0.0"})
        assert r.status_code == 200, r.text
        assert r.json().get("mfaRequired") is True and "me" not in r.json(), r.text
    finally:
        run(lambda c: c.execute("update organisations set settings = settings || '{\"mfaRequiredRoles\": [\"admin\"]}'::jsonb"))
        clear_org_cache()
        from safeworks.security import hash_password
        from conftest import PW
        run(lambda c: _reset_pw(c, ctx.ids["sh1"], PW, hash_password))


async def _reset_pw(c, uid, pw, hasher):
    await c.execute("update users set password_hash = $2 where id = $1", uuid.UUID(uid), await hasher(pw))


def test_c1_ehs_head_cannot_become_the_main_administrator(ctx):
    """C1 (review of 6 December 2026). The EHS Head took the administrator off the second sign-in step, issued an
    enrolment code for the administrator's account, set a password with it and signed in as the administrator.
    Owner decision: the EHS Head issues no enrolment codes, and only the main administrator changes the list."""
    def codes():
        return run(lambda c: c.fetchval("select count(*) from enrolment_codes where issued_by = $1", uuid.UUID(ctx.ids["hse"])))

    def stored():
        return run(lambda c: c.fetchval("select settings->'mfaRequiredRoles' from organisations where id = $1", uuid.UUID(ctx.ids["org"])))

    before = ctx.get("HSE-admin", "/api/v1/admin/settings").json()
    assert before["mfaRequiredRoles"] == ["admin"]
    list_before, codes_before = stored(), codes()

    # step 1 of the attack: change who must use the second step. Refused whatever the new list is, and nothing is saved
    for roles in ([], ["hse_manager"], ["admin", "site_head"]):
        r = ctx.put("HSE-admin", "/api/v1/admin/settings", {**before, "mfaRequiredRoles": roles, "dailyPushCap": 9})
        assert r.status_code == 403 and "main administrator" in r.json()["error"], f"{roles}: {r.status_code} {r.text}"
    assert stored() == list_before
    assert ctx.get("HSE-admin", "/api/v1/admin/settings").json()["dailyPushCap"] == before["dailyPushCap"]

    # step 2 of the attack: a code for the administrator's account. Refused for every account, and no code is made
    for target in ("admin", "sh1", "so1", "w1", "hse"):
        r = ctx.post("HSE-admin", f"/api/v1/admin/users/{ctx.ids[target]}/enrolment-code")
        assert r.status_code == 403 and "EHS Head" in r.json()["error"], f"{target}: {r.status_code} {r.text}"
    assert codes() == codes_before

    # the EHS Head's own work is untouched: the console sends the whole settings back, the list among them, unchanged
    r = ctx.put("HSE-admin", "/api/v1/admin/settings", {**before, "dailyPushCap": 7})
    assert r.status_code == 200 and r.json()["dailyPushCap"] == 7 and r.json()["mfaRequiredRoles"] == ["admin"], r.text
    assert ctx.put("HSE-admin", "/api/v1/admin/settings", {"dailyPushCap": before["dailyPushCap"]}).status_code == 200  # the list left out
    r = ctx.put("HSE-admin", "/api/v1/admin/settings", {**before, "mfaRequiredRoles": ["admin", "admin"]})  # the same list, written twice
    assert r.status_code == 200 and r.json()["mfaRequiredRoles"] == ["admin"], r.text

    # the main administrator decides the list, their own role included, and issues codes for any account
    _main_admin(ctx)
    try:
        r = ctx.put("ADMIN", "/api/v1/admin/settings", {**before, "mfaRequiredRoles": ["site_head"]})
        assert r.status_code == 200 and r.json()["mfaRequiredRoles"] == ["site_head"], r.text
        # with the list changed by the administrator, the EHS Head still cannot move it, back or further
        assert ctx.put("HSE-admin", "/api/v1/admin/settings", {**before}).status_code == 403
        assert ctx.put("HSE-admin", "/api/v1/admin/settings", {"mfaRequiredRoles": []}).status_code == 403
    finally:
        r = ctx.put("ADMIN", "/api/v1/admin/settings", {**before})
        assert r.status_code == 200 and r.json()["mfaRequiredRoles"] == ["admin"], r.text
    assert ctx.post("ADMIN", f"/api/v1/admin/users/{ctx.ids['w1']}/enrolment-code").status_code == 200

    # an account without any role is nobody's subordinate: an officer gets no code for it
    r = ctx.post("ADMIN", "/api/v1/admin/users", {"name": "No Role Yet", "employeeCode": "NR1", "loginType": "employee_code", "language": "en", "roles": []})
    assert r.status_code == 201, r.text
    for who in ("SO1-admin", "HSE-admin"):
        assert ctx.post(who, f"/api/v1/admin/users/{r.json()['id']}/enrolment-code").status_code in (403, 404), who


def test_s3_reporter_site_is_not_visible_in_lists(ctx):
    """S3: an officer at site A who is only a reporter at site B could list every record of site B with ?siteId=B."""
    run(lambda c: c.execute("insert into user_site_roles (user_id, site_id, role) values ($1, $2, 'reporter') on conflict do nothing", uuid.UUID(ctx.ids["so1"]), uuid.UUID(ctx.ids["siteB"])))
    try:
        ctx.tokens["SO1"] = ctx.login("SO1").json()["token"]
        ctx.create_obs("SOB", site="siteB", area="areaB1", description="Site B private report S3B")
        b = ctx.ids["siteB"]
        for path in (f"/api/v1/observations?siteId={b}", f"/api/v1/actions?siteId={b}", f"/api/v1/inspections/runs?siteId={b}"):
            r = ctx.get("SO1", path)
            assert r.status_code == 404 or "S3B" not in r.text, f"{path}: {r.status_code}"
        r = ctx.get("SO1", f"/api/v1/observations?siteId={b}&mine=1")  # their own reports at B are fine
        assert r.status_code == 200
        r = ctx.get("SO1", f"/api/v1/dashboard?siteId={b}")
        assert r.status_code in (403, 404), r.status_code
    finally:
        run(lambda c: c.execute("delete from user_site_roles where user_id = $1 and site_id = $2 and role = 'reporter'", uuid.UUID(ctx.ids["so1"]), uuid.UUID(ctx.ids["siteB"])))
        ctx.tokens["SO1"] = ctx.login("SO1").json()["token"]


def test_s4_only_the_uploader_can_send_photo_bytes(ctx):
    """S4: anyone who could view a photo (verifier, auditor, officer) could overwrite its bytes."""
    payload = ctx.obs_payload(media=[ctx.media_ref(PHOTO)])
    r = ctx.post("W1", "/api/v1/observations", payload)
    assert r.status_code in (200, 201), r.text
    up = r.json()["uploads"][0]
    cu = up.get("clientUuid") or payload["media"][0]["clientUuid"]
    assert ctx.upload("W1", f"/api/v1/media/{cu}", PHOTO).status_code == 200
    for who in ("VER1", "SO1"):
        r = ctx.upload(who, f"/api/v1/media/{cu}", PHOTO2)
        assert r.status_code in (403, 404), f"{who}: {r.status_code} {r.text}"
    r = ctx.client.put(f"/api/v1/media/{cu}", content=PHOTO2, headers={"content-type": "image/jpeg", "authorization": f"Bearer {ctx.tokens['AUD-admin']}"})
    assert r.status_code in (403, 404), r.text
    assert run(lambda c: c.fetchval("select hash_match from media where client_uuid = $1", uuid.UUID(cu))) is not False


def test_c1_export_checks_both_site_parameters(ctx):
    """C1: ?siteIds=<my site>&siteId=<other site> passed the check on the first and exported the second."""
    run(lambda c: c.execute("insert into user_site_roles (user_id, site_id, role) values ($1, $2, 'verifier') on conflict do nothing", uuid.UUID(ctx.ids["so1"]), uuid.UUID(ctx.ids["siteB"])))
    try:
        ctx.tokens["SO1"] = ctx.login("SO1").json()["token"]
        ctx.create_obs("SOB", site="siteB", area="areaB1", description="Site B export check C1B")
        a, b = ctx.ids["siteA"], ctx.ids["siteB"]
        for path in (f"observations.csv?siteIds={a}&siteId={b}", f"actions.csv?siteIds={a}&siteId={b}", f"report.xlsx?siteIds={a}&siteId={b}"):
            r = ctx.get("SO1", f"/api/v1/exports/{path}")
            assert r.status_code == 404, f"{path}: {r.status_code}"
        r = ctx.get("SO1", f"/api/v1/exports/observations.csv?siteIds={a}")
        assert r.status_code == 200 and "C1B" not in r.text
    finally:
        run(lambda c: c.execute("delete from user_site_roles where user_id = $1 and site_id = $2 and role = 'verifier'", uuid.UUID(ctx.ids["so1"]), uuid.UUID(ctx.ids["siteB"])))
        ctx.tokens["SO1"] = ctx.login("SO1").json()["token"]


def _ist_today():
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    return now.date(), (now - timedelta(days=30)).date()


def test_c2_insights_reversed_dates_keep_whole_days(ctx):
    """C2: from/to entered the wrong way round dropped most of the first and last day from Charts."""
    ctx.create_obs("W1", description="C2 today report")
    today, before = _ist_today()
    right = ctx.get("SO1", f"/api/v1/insights?level=site&from={before}&to={today}").json()
    wrong = ctx.get("SO1", f"/api/v1/insights?level=site&from={today}&to={before}").json()
    assert right["reports"]["total"] >= 1
    assert wrong["reports"]["total"] == right["reports"]["total"]


def test_c3_report_xlsx_reversed_dates_fill_the_sheets(ctx):
    """C3: report.xlsx with reversed dates had a Summary with N reports but empty Reports and Actions sheets."""
    import io
    import re
    import zipfile
    ctx.create_obs("W1", description="C3 report row")
    today, before = _ist_today()
    a = ctx.ids["siteA"]

    def rows(frm, to):
        r = ctx.get("SH1", f"/api/v1/exports/report.xlsx?siteIds={a}&from={frm}&to={to}")
        assert r.status_code == 200, r.text
        z = zipfile.ZipFile(io.BytesIO(r.content))
        return len(re.findall(r"<row ", z.read("xl/worksheets/sheet2.xml").decode()))
    right = rows(before, today)
    assert right > 1
    assert rows(today, before) == right


# ---------------------------------------------------------------- review of 6 December 2026

def _about(row: dict) -> str | None:
    """The observation an audit row (as the API returns it) is about."""
    ch = row.get("changes") or {}
    if row["recordType"] == "observation":
        return row["recordId"]
    if row["recordType"] == "comment":
        return ch.get("observationId")
    if row["recordType"] == "media" and ch.get("ownerType") == "observation":
        return ch.get("ownerId")
    return None


async def _rows_as_before_the_fix(c, org, reporter, site, obs_id):
    """Audit rows as the server wrote them before the fix: with the reporter's account on them."""
    from safeworks.audit import audit
    await audit(c, org_id=org, actor_user_id=reporter, actor_role="reporter", action="create", record_type="observation", record_id=obs_id, site_id=site, device_id="dev-W1",
                changes={"caseNo": "written-before-the-fix", "anonymous": True})
    await audit(c, org_id=org, actor_user_id=reporter, actor_role="reporter", action="create", record_type="comment", record_id=str(uuid.uuid4()), site_id=site,
                changes={"observationId": obs_id, "body": "written before the fix"})
    await audit(c, org_id=org, actor_user_id=reporter, actor_role="reporter", action="update", record_type="media", record_id=str(uuid.uuid4()),
                changes={"ownerType": "observation", "ownerId": obs_id})


def test_anonymous_reporter_is_not_named_in_the_logs(ctx):
    """The audit log named the reporter of an anonymous report to the site's officers, the EHS Head and auditors; the notices
    log named them to the EHS Head and the main administrator. New rows carry no account, phone or address; rows written
    before are shown without the name; a search by person does not find them; everything else in the log stays named."""
    from conftest import now_iso, run_job
    ref = ctx.media_ref(PHOTO)
    obs = ctx.create_obs("W1", anonymous=True, description="Anonymous: guard missing on the bar cutter", media=[ref])
    oid = obs["id"]
    for u in obs.get("uploads", []):
        assert ctx.upload("W1", u["url"], PHOTO).status_code == 200
    r = ctx.post("W1", f"/api/v1/observations/{oid}/comments", {"clientUuid": str(uuid.uuid4()), "body": "It is the cutter near gate 2", "capturedAt": now_iso()})
    assert r.status_code == 201 and r.json()["userName"] is None, r.text

    # 1. what the server now writes: no account, no phone, no address on the reporter's three rows
    rows = run(lambda c: c.fetch("""select record_type, action, actor_user_id, actor_role, device_id, ip_hash from audit_log
                                     where record_id = $1 or changes->>'observationId' = $1 or changes->>'ownerId' = $1 order by id""", oid))
    kinds = [(x["record_type"], x["action"]) for x in rows]
    assert kinds == [("observation", "create"), ("media", "update"), ("comment", "create")], kinds
    for x in rows:
        assert x["actor_user_id"] is None and x["actor_role"] == "anonymous_reporter" and x["device_id"] == "" and x["ip_hash"] == "", dict(x)

    # 2. rows written before the fix still hold the account inside the database (the chain cannot be rewritten) ...
    run_job(ctx, _rows_as_before_the_fix, ctx.ids["org"], ctx.ids["w1"], ctx.ids["siteA"], oid)
    # ... and an officer's own work on the same report is logged with the officer's name, as before
    r = ctx.post("SO1", f"/api/v1/observations/{oid}/triage", {"clientUuid": str(uuid.uuid4()), "decision": "accept_fixed_on_spot", "capturedAt": now_iso()})
    assert r.status_code == 200 and r.json()["status"] == "closed", r.text

    def about_this(who: str, of: str = oid, **params) -> list[dict]:
        out = []
        for record_type in ("observation", "comment", "media"):
            r = ctx.get(who, "/api/v1/admin/audit-log", params={"recordType": record_type, "pageSize": 500, **params})
            assert r.status_code == 200, r.text
            out += [x for x in r.json()["items"] if _about(x) == of]
        return out

    for who in ("HSE-admin", "AUD-admin"):
        seen = about_this(who)
        by_reporter = [x for x in seen if (x["recordType"], x["action"]) in (("observation", "create"), ("comment", "create"), ("media", "update"))]
        assert len(by_reporter) == 6, (who, len(by_reporter))
        assert all(x["actorName"] is None and x["actorRole"] == "anonymous_reporter" for x in by_reporter), (who, by_reporter)
        assert any(x["actorName"] == "Officer One" for x in seen), who
        assert not any(x["actorName"] == "Worker One" for x in seen), who
    # a site officer sees the rows of the site: the same, without the name
    seen = about_this("SO1-admin")
    assert len(seen) >= 4 and not any(x["actorName"] == "Worker One" for x in seen), seen
    assert all(x["actorRole"] == "anonymous_reporter" for x in seen if x["action"] == "create")

    # 3. a search by the person finds their other rows and none of these
    for term in ("Worker One", "W1", ctx.ids["w1"]):
        r = ctx.get("HSE-admin", "/api/v1/admin/audit-log", params={"actor": term, "pageSize": 500})
        assert r.status_code == 200, r.text
        found = r.json()["items"]
        assert found and all(x["actorName"] == "Worker One" for x in found), term
        assert not any(_about(x) == oid for x in found), term
    assert ctx.post("HSE-admin", "/api/v1/admin/audit-log/verify").json()["ok"] is True

    # 4. the notices log: the closing notice went to the reporter and shows no recipient; a named report still shows one
    named = ctx.create_obs("W2", description="Named: loose cable across the walkway")
    r = ctx.post("SO1", f"/api/v1/observations/{named['id']}/triage", {"clientUuid": str(uuid.uuid4()), "decision": "accept_fixed_on_spot", "capturedAt": now_iso()})
    assert r.status_code == 200, r.text
    assert any(x["recordId"] == oid and x["eventType"] == "observation_closed" for x in ctx.get("W1", "/api/v1/me/notifications").json()["items"])
    for who in ("HSE-admin",):
        notices = ctx.get(who, "/api/v1/admin/notifications-log", params={"eventType": "observation_closed", "pageSize": 500}).json()["items"]
        mine = [x for x in notices if x["recordId"] == oid]
        assert mine and all(x["recipientName"] is None for x in mine), mine
        other = [x for x in notices if x["recordId"] == named["id"]]
        assert other and all(x["recipientName"] == "Worker Two" for x in other), other

    # 5. someone with another job at the site who reports anonymously: their comment on their own report shows no name
    staff = ctx.create_obs("OWN1", anonymous=True, description="Anonymous, by an action owner")
    r = ctx.post("OWN1", f"/api/v1/observations/{staff['id']}/comments", {"clientUuid": str(uuid.uuid4()), "body": "More detail from the reporter", "capturedAt": now_iso()})
    assert r.status_code == 201, r.text
    d = ctx.get("SO1", f"/api/v1/observations/{staff['id']}")
    assert [c["userName"] for c in d.json()["comments"] if c["kind"] == "comment"] == [None]
    assert "Owner One" not in d.text

    # 6. an officer who reports anonymously is told like every other officer, so nobody is missing from the list of people told
    quiet = ctx.create_obs("SO2", anonymous=True, description="Anonymous, by an officer")
    told = {x["recipientName"] for x in ctx.get("HSE-admin", "/api/v1/admin/notifications-log", params={"eventType": "new_report", "pageSize": 500}).json()["items"]
            if x["recordId"] == quiet["id"]}
    assert {"Officer One", "Officer Two", "Officer Three"} <= told, told

    # 7. the fourth thing a reporter does is to answer an officer's question. That step does not exist for an anonymous
    #    report (it cannot be returned to its reporter), so the log has no such row to name anybody on
    asked = ctx.create_obs("W1", anonymous=True, description="Anonymous: a report the officer would like to ask about")
    r = ctx.post("SO1", f"/api/v1/observations/{asked['id']}/triage", {"clientUuid": str(uuid.uuid4()), "decision": "return_to_reporter", "question": "Which machine?", "capturedAt": now_iso()})
    assert r.status_code == 400 and "cannot be returned" in r.json()["error"], r.text
    r = ctx.post("W1", f"/api/v1/observations/{asked['id']}/reply", {"clientUuid": str(uuid.uuid4()), "body": "The second one from the gate", "media": []})
    assert r.status_code == 409, r.text
    assert not any(x["action"] == "transition" for x in about_this("HSE-admin", of=asked["id"]))
