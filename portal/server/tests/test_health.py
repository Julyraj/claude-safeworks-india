"""Occupational-health records with restricted access: a named custodian records and reads the clinical detail, the
person concerned sees their own record, supervisors and officers see only fitness and work restrictions, and an
administrator sees nothing. Clinical content is stored encrypted and never reaches the audit trail or an export."""
import base64
import uuid
from datetime import timedelta

from conftest import PHOTO, run
from safeworks import db

H = "/api/v1/health-records"
DOC = {"name": "report.jpg", "content": base64.b64encode(PHOTO).decode()}
TODAY = db.to_date(db.local_date())
SECRET = "Synthetic clinical finding: threshold shift at 4 kHz"


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def cid():
    return str(uuid.uuid4())


def count(sql, *args):
    return run(lambda c: c.fetchval(sql, *args))


def test_health_records_stay_restricted(ctx):
    a, w1, w2, own2 = ctx.ids["siteA"], ctx.ids["w1"], ctx.ids["w2"], ctx.ids["own2"]

    # ---------------------------------------------------------------- the custodian is named by a site head, never by themselves
    appoint = {"siteId": a, "userId": own2, "reason": "Site nurse keeps the health register"}
    assert ctx.post("SO1", H + "/custodians", appoint).status_code == 403 and ctx.post("SOB", H + "/custodians", appoint).status_code == 404
    assert ctx.post("SH1", H + "/custodians", {**appoint, "userId": ctx.ids["sh1"]}).status_code == 403  # nobody gives themselves access
    kid = ok(ctx.post("SH1", H + "/custodians", appoint))["id"]
    assert ctx.post("SH1", H + "/custodians", appoint).status_code == 409
    assert count("select count(*) from audit_log where action='permission_change' and record_type='health_custodian'") == 1
    assert [k["name"] for k in ok(ctx.get("W1", H))["custodians"]] == ["Owner Two"]  # everyone can see whom to ask

    # ---------------------------------------------------------------- a programme with the site's own interval, approved by a second person
    prog = {"siteId": a, "code": "aud-1", "name": "Audiometry for noise-exposed work", "hazard": "Work in the compressor house", "intervalMonths": 12,
            "basis": "Site health procedure 3.1"}
    assert ctx.post("W1", H + "/programmes", prog).status_code == 403
    gid = ok(ctx.post("OWN2", H + "/programmes", prog))["id"]
    assert ctx.post("SO1", f"{H}/programmes/{gid}/enrolments", {"userId": w1}).status_code == 409  # not approved yet
    assert ctx.post("OWN2", f"{H}/programmes/{gid}/approve").status_code == 403
    ok(ctx.post("SH1", f"{H}/programmes/{gid}/approve"))
    ok(ctx.post("SO1", f"{H}/programmes/{gid}/enrolments", {"userId": w1, "reason": "Compressor operator"}))
    assert ctx.post("SO1", f"{H}/programmes/{gid}/enrolments", {"userId": w1}).status_code == 409
    assert ctx.post("W1", f"{H}/programmes/{gid}/enrolments", {"userId": w2}).status_code == 403
    ok(ctx.post("OWN2", f"{H}/programmes/{gid}/enrolments", {"userId": w2}))
    due = ok(ctx.get("OWN1", H))["register"]  # a supervisor sees who is due, before any examination
    assert [(r["name"], r["overdue"], r["outcome"]) for r in due] == [("Worker One", True, None), ("Worker Two", True, None)]
    assert ok(ctx.get("W1", H))["register"] == [] and ok(ctx.get("W1", H))["mine"][0]["code"] == "AUD-1"

    # ---------------------------------------------------------------- only the custodian records an examination
    exam = {"clientId": cid(), "programmeId": gid, "userId": w1, "examOn": (TODAY - timedelta(days=1)).isoformat(), "examiner": "Dr Synthetic", "examinerReg": "TEST-0000",
            "outcome": "fit_with_restrictions", "restrictions": "No work in the compressor house without double hearing protection",
            "nextDue": (TODAY + timedelta(days=180)).isoformat(), "findings": SECRET, "advice": "Repeat in six months", "document": DOC}
    assert ctx.post("SO1", H + "/exams", exam).status_code == 403 and ctx.post("SH1", H + "/exams", exam).status_code == 403
    assert ctx.post("OWN2", H + "/exams", {**exam, "outcome": "fit"}).status_code == 400  # fit has no restriction
    assert ctx.post("OWN2", H + "/exams", {**exam, "restrictions": ""}).status_code == 400  # any other result says what the person must not do
    assert ctx.post("OWN2", H + "/exams", {**exam, "nextDue": exam["examOn"]}).status_code == 400
    assert ctx.post("OWN2", H + "/exams", {**exam, "userId": ctx.ids["own1"]}).status_code == 409  # not enrolled
    eid = ok(ctx.post("OWN2", H + "/exams", exam))["id"]
    assert ok(ctx.post("OWN2", H + "/exams", exam))["id"] == eid

    # the findings and the report are encrypted at rest and stay out of the audit trail and the notifications
    stored = run(lambda c: c.fetchrow("select clinical_enc,document_enc from health_exams where id=$1", uuid.UUID(eid)))
    assert stored["clinical_enc"].startswith("v1:") and stored["document_enc"].startswith("v1:") and "threshold" not in stored["clinical_enc"]
    trail = count("select string_agg(changes::text,' ') from audit_log where record_type='health_exam'")
    assert "fit_with_restrictions" in trail and "threshold" not in trail
    notes = count("select string_agg(coalesce(title,'')||' '||coalesce(body,''),' ') from notifications where template_code in ('health_result','health_restriction')")
    assert "double hearing protection" in notes and "threshold" not in notes and "fit_with_restrictions" not in notes
    assert count("select count(*) from notifications where template_code='health_result' and channel='inapp' and recipient_user_id=$1", uuid.UUID(w1)) == 1

    # the register shows fitness and the restriction in work terms, nothing clinical
    seen = ctx.get("OWN1", H)
    row = next(r for r in seen.json()["register"] if r["user_id"] == w1)
    assert (row["outcome"], row["overdue"]) == ("fit_with_restrictions", False) and "double hearing protection" in row["restrictions"] and "threshold" not in seen.text

    # the examination itself: the custodian and the person concerned, and nobody else
    url = f"{H}/exams/{eid}"
    for who in ("OWN1", "SO1", "SH1", "HSE", "AUD-admin", "W2", "SOB"):
        assert ctx.get(who, url).status_code == 404, who
        assert ctx.get(who, url + "/document").status_code == 404, who
    own = ok(ctx.get("W1", url))
    assert own["clinical"] is None and own["outcome"] == "fit_with_restrictions" and ctx.get("W1", url + "/document").content == PHOTO
    views = lambda: count("select count(*) from audit_log where action='view_sensitive' and record_type='health_exam'")  # noqa: E731
    before = views()
    full = ok(ctx.get("OWN2", url))
    assert full["clinical"] == {"findings": SECRET, "advice": "Repeat in six months"} and ctx.get("OWN2", url + "/document").content == PHOTO
    assert views() == before + 2  # every read of the clinical part or the report leaves a trace
    mine = ctx.get("W1", H + "/mine")
    assert mine.json()["exams"][0]["restrictions"].startswith("No work in the compressor house") and "threshold" not in mine.text

    # ---------------------------------------------------------------- a correction keeps the earlier record
    fix = {**exam, "clientId": cid(), "outcome": "fit", "restrictions": "", "findings": "Repeat test normal", "correctsId": eid}
    assert ctx.post("OWN2", H + "/exams", fix).status_code == 400  # say why
    new = ok(ctx.post("OWN2", H + "/exams", {**fix, "correctionReason": "Repeat test after ear wax removal"}))["id"]
    assert ctx.post("OWN2", H + "/exams", {**fix, "clientId": cid(), "correctionReason": "again"}).status_code == 409  # only the current record
    assert ok(ctx.get("OWN2", url))["superseded_by"] == new and next(r for r in ok(ctx.get("OWN1", H))["register"] if r["user_id"] == w1)["outcome"] == "fit"

    # ---------------------------------------------------------------- personal exposure measurements
    dose = {"clientId": cid(), "siteId": a, "userId": w1, "agent": "Noise", "measuredOn": (TODAY - timedelta(days=2)).isoformat(), "value": 91.5, "unit": "dB(A)",
            "duration": "8 h shift", "method": "Personal dosimeter", "sampledBy": "Synthetic Hygiene Services", "referenceValue": "Site reference 85 dB(A) (unverified)",
            "note": "Compressor house", "document": DOC}
    assert ctx.post("SO1", H + "/exposures", dose).status_code == 403
    xid = ok(ctx.post("OWN2", H + "/exposures", dose))["id"]
    assert ok(ctx.post("OWN2", H + "/exposures", dose))["id"] == xid
    raw = count("select payload_enc from exposure_records where id=$1", uuid.UUID(xid))
    assert raw.startswith("v1:") and "91.5" not in raw
    file = ok(ctx.get("OWN2", f"{H}/people/{w1}?siteId={a}"))
    assert file["exposures"][0]["value"] == "91.5" and len(file["exams"]) == 2 and file["exams"][1]["superseded_by"] == new
    for who in ("SO1", "OWN1", "SH1", "AUD-admin", "W1"):
        assert ctx.get(who, f"{H}/people/{w1}?siteId={a}").status_code == 404, who
    assert ok(ctx.get("W1", H + "/mine"))["exposures"][0]["value"] == "91.5" and ok(ctx.get("W2", H + "/mine"))["exposures"] == []
    assert ctx.get("W1", f"{H}/exposures/{xid}/document").content == PHOTO and ctx.get("SO1", f"{H}/exposures/{xid}/document").status_code == 404
    assert ctx.post("W1", f"{H}/exposures/{xid}/void", {"reason": "x"}).status_code == 403
    ok(ctx.post("OWN2", f"{H}/exposures/{xid}/void", {"reason": "Dosimeter calibration found out of date"}))
    assert ok(ctx.get("W1", H + "/mine"))["exposures"] == []

    # ---------------------------------------------------------------- export, administrator, and the end of an appointment
    sheet = ctx.get("SO1", H + "?export=true")
    assert "Worker One" in sheet.text and "threshold" not in sheet.text and ctx.get("W1", H + "?export=true").status_code == 403
    if "ADMIN" not in ctx.tokens:
        from test_auth_scope import test_mfa_flow
        test_mfa_flow(ctx)
    admin = ok(ctx.get("ADMIN", H))  # an administrator role opens no health record
    assert admin["register"] == [] and admin["registerSites"] == [] and ctx.get("ADMIN", url).status_code == 404
    assert ctx.get("ADMIN", f"{H}/people/{w1}?siteId={a}").status_code == 404 and ctx.get("ADMIN", H + "?export=true").status_code == 403
    assert ctx.post("ADMIN", H + "/custodians", {**appoint, "userId": ctx.ids["own1"]}).status_code == 403  # and cannot hand out access

    assert ctx.post("SO1", f"{H}/custodians/{kid}/end", {"reason": "x"}).status_code == 403
    ok(ctx.post("SH1", f"{H}/custodians/{kid}/end", {"reason": "Nurse moved to another site"}))
    assert ctx.get("OWN2", f"{H}/exams/{new}").status_code == 404 and ctx.post("OWN2", H + "/exams", {**exam, "clientId": cid()}).status_code == 403
    assert ok(ctx.get("W1", f"{H}/exams/{new}"))["outcome"] == "fit"  # the person keeps access to their own record
