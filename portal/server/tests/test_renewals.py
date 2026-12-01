"""Scenario G: a renewal stays pending until a confirmed new revision of the approval, recorded from the authority's
document, exists; the earlier approval and its conditions stay retrievable. Also what was sent under a condition."""
import base64
import uuid
from datetime import timedelta

from conftest import PHOTO, PHOTO2, run
from safeworks import db

REG = "/api/v1/regulatory"
DOC = {"name": "consent.jpg", "content": base64.b64encode(PHOTO).decode()}
DOC2 = {"name": "receipt.jpg", "content": base64.b64encode(PHOTO2).decode()}
TODAY = db.to_date(db.local_date())  # the calendar the app uses (India time), not the test machine's


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def approval(ctx, effective, expires, series=None, previous=0, cod=250):
    body = {
        "siteId": ctx.ids["siteA"], "kind": "consent_to_operate", "authority": "Synthetic State Pollution Control Board", "jurisdiction": "TN",
        "referenceNo": "SYN/CTO/G-0001", "effectiveFrom": effective.isoformat(), "expiresOn": expires.isoformat(), "previousRevision": previous, "document": DOC,
        "conditions": [
            {"conditionNo": "C-1", "summary": "Send the annual environmental statement", "monitoringFrequency": "yearly", "evidenceRequired": "Acknowledged statement"},
            {"conditionNo": "C-2", "summary": "Treated effluent COD", "parameter": "COD", "unit": "mg/L", "limitMax": cod},
        ],
    }
    if series:
        body["seriesId"] = series
    return body


def test_renewal_is_pending_until_the_granted_approval_is_confirmed(ctx):
    rev1 = ok(ctx.post("SO1", REG + "/instruments", approval(ctx, TODAY - timedelta(days=325), TODAY + timedelta(days=40))))
    series, old = rev1["series_id"], f"{REG}/instruments/{rev1['id']}"
    start = {"clientId": str(uuid.uuid4()), "responsibleUserId": ctx.ids["own1"], "submitBy": (TODAY + timedelta(days=10)).isoformat(), "notes": "Renewal for the next term",
             "milestones": [{"title": "Collect twelve monthly plant reports", "dueOn": (TODAY + timedelta(days=3)).isoformat()},
                            {"title": "Pay the consent fee", "dueOn": (TODAY + timedelta(days=7)).isoformat()}]}
    assert ctx.post("SO1", old + "/renewals", start).status_code == 409  # the approval itself is not confirmed yet
    ok(ctx.post("SH1", old + "/confirm"))
    assert ok(ctx.get("SO1", old))["canRenew"] is True and ok(ctx.get("SO1", old))["daysToExpiry"] in (39, 40, 41)
    assert ctx.post("W1", old + "/renewals", start).status_code == 404  # a worker cannot see the register at all
    assert ctx.post("SOB", old + "/renewals", start).status_code == 404
    assert ctx.post("AUD-admin", old + "/renewals", start).status_code == 403
    made = ok(ctx.post("SO1", old + "/renewals", start))
    assert ok(ctx.post("SO1", old + "/renewals", start))["id"] == made["id"]  # a retry keeps the one renewal
    assert ctx.post("SO1", old + "/renewals", {**start, "clientId": str(uuid.uuid4())}).status_code == 409  # one renewal at a time
    assert made["case_no"].startswith("TN1-REN-")
    url = f"{REG}/renewals/{made['id']}"
    assert run(lambda c: c.fetchval("select count(*) from notifications where recipient_user_id=$1 and template_code='renewal_assigned' and channel='inapp'",
                                    uuid.UUID(ctx.ids["own1"]))) == 1
    listed = next(i for i in ok(ctx.get("SO1", REG + "/instruments")) if i["id"] == rev1["id"])
    assert listed["renewal"] == "preparing"

    # --- preparation: every step is done before the submission can be recorded
    r = ok(ctx.get("SO1", url))
    proof = lambda on, **o: {"revision": ok(ctx.get("SO1", url))["revision"], "on": on.isoformat(), "reference": "ACK/2026/771", "document": DOC2, **o}
    assert ctx.post("SO1", url + "/submit", proof(TODAY)).status_code == 409  # steps still open
    first, second = r["milestones"]
    assert ctx.post("W1", f"{url}/milestones/{first['id']}/done", {"revision": r["revision"]}).status_code == 404
    r = ok(ctx.post("OWN1", f"{url}/milestones/{first['id']}/done", {"revision": r["revision"], "note": "Reports attached to the file"}))  # the responsible person
    assert ctx.post("SO1", f"{url}/milestones/{second['id']}/done", {"revision": 1}).status_code == 409  # stale tab
    r = ok(ctx.post("SO1", f"{url}/milestones/{second['id']}/done", {"revision": r["revision"], "note": "Fee receipt 4471"}))
    assert ctx.post("SO1", url + "/submit", proof(TODAY + timedelta(days=1))).status_code == 400  # not in the future
    assert ctx.post("SO1", url + "/submit", {**proof(TODAY), "document": None}).status_code == 400  # the proof is required
    assert ctx.post("AUD-admin", url + "/submit", proof(TODAY)).status_code == 403
    r = ok(ctx.post("SO1", url + "/submit", proof(TODAY - timedelta(days=2), reference="SUB/2026/0042")))
    assert r["status"] == "submitted" and r["submission_ref"] == "SUB/2026/0042"

    # --- no grant without the authority's document: recorded as a new revision and confirmed by a second person
    grant = lambda iid: {"revision": ok(ctx.get("SO1", url))["revision"], "instrumentId": iid}
    assert ctx.post("SO1", url + "/grant", grant(rev1["id"])).status_code == 400  # the approval being renewed is not its own grant
    assert ctx.post("SO1", url + "/grant", grant(str(uuid.uuid4()))).status_code == 400
    rev2 = ok(ctx.post("SO1", REG + "/instruments", approval(ctx, TODAY + timedelta(days=41), TODAY + timedelta(days=41 + 365), series, 1, cod=200)))
    pending = ctx.post("SO1", url + "/grant", grant(rev2["id"]))
    assert pending.status_code == 409 and "pending" in pending.json()["error"]  # recorded but unconfirmed: still pending
    assert ok(ctx.get("AUD-admin", url))["status"] == "submitted"
    assert ctx.post("SO1", url + "/acknowledge", proof(TODAY - timedelta(days=3))).status_code == 400  # before the submission
    r = ok(ctx.post("SO1", url + "/acknowledge", proof(TODAY - timedelta(days=1))))
    assert r["status"] == "acknowledged" and ctx.post("SO1", url + "/acknowledge", proof(TODAY)).status_code == 409
    assert ctx.post("SO1", f"{REG}/instruments/{rev2['id']}/confirm").status_code == 403  # the recorder cannot confirm their own transcription
    ok(ctx.post("SH1", f"{REG}/instruments/{rev2['id']}/confirm"))
    r = ok(ctx.post("SO1", url + "/grant", grant(rev2["id"])))
    assert r["status"] == "granted" and r["granted"]["revision"] == 2
    assert [e["kind"] for e in r["events"]] == ["started", "milestone_done", "milestone_done", "submitted", "acknowledged", "granted"]
    assert ctx.post("SO1", url + "/withdraw", {"revision": r["revision"], "note": "x"}).status_code == 409  # decided

    # --- the earlier approval, its conditions, its document and the renewal file stay retrievable
    kept = ok(ctx.get("AUD-admin", old))
    assert kept["revision"] == 1 and [c["condition_no"] for c in kept["conditions"]] == ["C-1", "C-2"] and float(kept["conditions"][1]["limit_max"]) == 250
    assert [v["revision"] for v in kept["revisions"]] == [2, 1] and kept["renewals"][0]["status"] == "granted" and kept["canRenew"] is False
    assert ctx.get("AUD-admin", old + "/document").content == PHOTO
    assert ctx.get("AUD-admin", url + "/documents/submission").content == PHOTO2 and ctx.get("AUD-admin", url + "/documents/decision").status_code == 404
    assert ctx.get("SOB", url).status_code == 404 and ctx.get("SOB", url + "/documents/submission").status_code == 404
    assert made["case_no"] in ctx.get("AUD-admin", REG + "/renewals?status=all&export=true").text
    assert made["case_no"] not in ctx.get("SOB", REG + "/renewals?status=all&export=true").text
    assert ok(ctx.get("SO1", REG + "/renewals")) == []  # nothing open

    # --- only the revision in force is renewed; a withdrawal and a refusal are recorded with their reasons
    assert ctx.post("SO1", old + "/renewals", {**start, "clientId": str(uuid.uuid4())}).status_code == 409
    new = f"{REG}/instruments/{rev2['id']}"
    again = ok(ctx.post("SO1", new + "/renewals", {**start, "clientId": str(uuid.uuid4()), "milestones": []}))
    url2 = f"{REG}/renewals/{again['id']}"
    assert ok(ctx.post("SO1", url2 + "/withdraw", {"revision": 1, "note": "Started too early"}))["status"] == "withdrawn"
    third = ok(ctx.post("SO1", new + "/renewals", {**start, "clientId": str(uuid.uuid4()), "milestones": []}))
    url3 = f"{REG}/renewals/{third['id']}"
    rev = ok(ctx.post("SO1", url3 + "/submit", {"revision": 1, "on": TODAY.isoformat(), "reference": "SUB/2", "document": DOC2}))["revision"]
    refused = ok(ctx.post("SO1", url3 + "/refuse", {"revision": rev, "on": TODAY.isoformat(), "note": "Authority asked for a fresh application", "document": DOC}))
    assert refused["status"] == "refused" and ctx.get("AUD-admin", url3 + "/documents/decision").content == PHOTO
    assert ok(ctx.get("SO1", new))["canRenew"] is True  # the approval itself is unchanged by a refusal

    # --- what was sent under a condition follows the approval across its revisions
    sub = {"clientId": str(uuid.uuid4()), "period": "2025-26", "submittedOn": TODAY.isoformat(), "reference": "ES/2026/118", "document": DOC2}
    assert ctx.post("W1", new + "/conditions/C-1/submissions", sub).status_code == 404
    assert ctx.post("SO1", new + "/conditions/C-9/submissions", sub).status_code == 400
    sid = ok(ctx.post("SO1", new + "/conditions/C-1/submissions", sub))["id"]
    assert ok(ctx.post("SO1", new + "/conditions/C-1/submissions", sub))["id"] == sid
    history = ok(ctx.get("AUD-admin", old + "/submissions"))  # asked through the earlier revision
    assert [(h["condition_no"], h["period"], h["under_revision"]) for h in history] == [("C-1", "2025-26", 2)]
    assert ctx.get("AUD-admin", f"{REG}/submissions/{sid}/document").content == PHOTO2
    assert ctx.get("SOB", f"{REG}/submissions/{sid}/document").status_code == 404
