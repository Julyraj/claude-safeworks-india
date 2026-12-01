"""Incident case continuity, restricted records, revision locking, and notification evidence."""

import base64
import uuid
from conftest import PHOTO, now_iso, run


def escalate(ctx, *, anonymous=False, event_type="near_miss"):
    obs = ctx.create_obs(anonymous=anonymous, type=event_type, media=[ctx.media_ref(PHOTO)])
    for upload in obs["uploads"]:
        assert ctx.upload("W1", upload["url"], PHOTO).status_code == 200
    response = ctx.post(
        "SO1",
        f"/api/v1/observations/{obs['id']}/triage",
        {
            "clientUuid": str(uuid.uuid4()),
            "decision": "escalate_incident",
            "learnedAt": now_iso(),
            "capturedAt": now_iso(),
        },
    )
    assert response.status_code == 200, response.text
    url = "/api/v1/incidents/" + response.json()["escalatedIncidentId"]
    assert ctx.get("SO1", url).json()["case_no"] == obs["caseNo"]
    return obs, url


def assess(ctx, url, event="near_miss"):
    response = ctx.put(
        "SO1",
        url + "/assessment",
        {
            "revision": ctx.get("SO1", url).json()["revision"],
            "eventClass": event,
            "investigatorId": ctx.ids["so1"],
            "actualConsequence": "No injury observed",
            "potentialSeverity": 5,
            "immediateMeasures": "Site work paused",
            "contributingCauses": "Missed inspection",
            "rootCauses": "Inspection ownership unclear",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_investigation_to_final_report(ctx):
    obs, url = escalate(ctx, anonymous=True)
    start = ctx.get("SO1", url).json()
    assert start["evidence"][0]["hash_match"] is True
    assert start["notices"][0]["state"] == "requires_review" and start["notices"][0]["due_at"] is None
    case = assess(ctx, url)
    stale = ctx.post("SO1", url + "/timeline", {"revision": 1, "body": "stale", "happenedAt": now_iso()})
    assert stale.status_code == 409
    case = ctx.post(
        "SO1",
        url + "/timeline",
        {"revision": case["revision"], "body": "Cable inspected", "happenedAt": now_iso()},
    ).json()
    case = ctx.post(
        "SO1",
        url + "/actions",
        {
            "revision": case["revision"],
            "action": {
                "clientUuid": str(uuid.uuid4()),
                "title": "Check guard",
                "ownerUserId": ctx.ids["own1"],
                "band": "moderate",
            },
        },
    ).json()
    action = case["actions"][0]["id"]
    decision = {"revision": case["revision"], "reason": "Independently verified at site"}
    assert ctx.post("SO1", url + "/close", decision).status_code == 409
    assert ctx.complete(action).status_code == 200
    assert ctx.verify(action, who="OWN1").status_code == 403
    assert ctx.verify(action).status_code == 200
    closed = ctx.post("SO1", url + "/close", decision)
    assert closed.status_code == 200, closed.text
    revision = closed.json()["revision"]
    report = url + "/reports/" + str(revision)
    assert ctx.get("AUD-admin", report).json()["actions"][0]["status"] == "verified"
    assert ctx.get("W1", "/api/v1/observations/" + obs["id"]).json()["status"] == "closed"
    assert (
        ctx.post("SO1", url + "/reopen", {"revision": revision, "reason": "New evidence"}).status_code == 200
    )
    assert ctx.get("AUD-admin", report).json()["status"] == "closed"


def test_restricted_case_edges(ctx):
    obs, url = escalate(ctx, anonymous=True, event_type="injury")
    case = assess(ctx, url, "injury")
    site = uuid.UUID(ctx.ids["siteA"])
    officer = uuid.UUID(ctx.ids["so1"])
    run(
        lambda c: c.execute(
            "update user_site_roles set medical_data=true where site_id=$1 and user_id=$2", site, officer
        )
    )
    secret = "Synthetic restricted statement 1279"
    body = {
        "revision": case["revision"],
        "kind": "medical",
        "body": secret,
        "attachment": {"name": "restricted.jpg", "content": base64.b64encode(PHOTO).decode()},
    }
    assert ctx.post("SO2", url + "/private", body).status_code == 404
    resp = ctx.post("SO1", url + "/private", body)
    assert resp.status_code == 200, resp.text
    saved = ctx.get("SO1", url + "/private/medical")
    assert secret in saved.text and "no-store" in saved.headers["cache-control"]
    path = url + "/private-files/" + saved.json()[0]["id"]
    assert ctx.get("SO1", path).content == PHOTO
    for who in ["W1", "SO2", "SOB", "AUD-admin", "HSE-admin"]:
        for route in [path, url + "/private/medical"]:
            assert ctx.get(who, route).status_code == 404
        assert secret not in ctx.get(who, url).text
        assert secret not in ctx.get(who, "/api/v1/incidents?export=true").text
        assert ctx.get(who, "/api/v1/incidents?q=" + secret).json() == []
    assert ctx.get("SOB", url).status_code == 404
    assert "reporter_user_id" not in ctx.get("AUD-admin", url).json()
    assert secret not in ctx.get("HSE-admin", "/api/v1/admin/audit-log").text
    assert secret not in ctx.get("SO1", "/api/v1/sync/pull").text
    assert ctx.get("W1", "/api/v1/observations/" + obs["id"]).json()["anonymous"]


def test_unconfirmed_karnataka_clock_stays_off(ctx):
    _, url = escalate(ctx, event_type="injury")
    case = assess(ctx, url, "injury")
    site = uuid.UUID(ctx.ids["siteA"])
    prior = run(
        lambda c: c.fetchrow("select state,establishment_type,rule_set_code from sites where id=$1", site)
    )
    try:
        run(
            lambda c: c.execute(
                "update sites set state='KA',establishment_type='factory',rule_set_code='KA_FACTORY_LEGACY' where id=$1",
                site,
            )
        )
        root = "/api/v1/incident-notices/" + case["id"]
        rules = ctx.get("SO1", root + "/rules").json()
        rule = next(x for x in rules if x["status"] != "verified_primary")
        draft = ctx.post(
            "SO1",
            root + "/draft",
            {
                "incidentRevision": case["revision"],
                "ruleId": rule["id"],
                "confirmedConditions": rule["trigger"]["conditions"],
                "conditionMetAt": now_iso(),
            },
        )
        assert draft.status_code == 200, draft.text
        n = draft.json()
        assert n["state"] == "requires_review" and n["due_at"] is None
        assert (
            ctx.post(
                "SH1", "/api/v1/incident-notices/" + n["id"] + "/state/authorize", {"revision": n["revision"]}
            ).status_code
            == 409
        )
    finally:
        run(
            lambda c: c.execute(
                "update sites set state=$2,establishment_type=$3,rule_set_code=$4 where id=$1", site, *prior
            )
        )
