"""Fire-system impairment: reported, authorised, tested and returned by different people; while it is open, a permit
whose approved rule says so cannot be authorised, started or restarted in the affected area."""
import base64
import uuid
from datetime import datetime, timedelta, timezone

from conftest import PHOTO, run
from test_permits import job, move, new, ok, template

FIRE = "/api/v1/fire"
DOC = {"name": "pump-test.jpg", "content": base64.b64encode(PHOTO).decode()}


def impairment(ctx, **over):
    body = {
        "clientId": str(uuid.uuid4()), "siteId": ctx.ids["siteA"], "system": "Hydrant ring main, east leg", "areaIds": [ctx.ids["areaA1"]],
        "reason": "Leaking valve to be replaced", "planned": False, "startedAt": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
        "interimMeasures": "Two extra extinguishers and a fire watch at the east stair", "responsibleUserId": ctx.ids["own1"],
    }
    body.update(over)
    return body


def close(ctx, url, tester="SO1", returner="SH1"):
    rev = lambda: ok(ctx.get("SO1", url))["revision"]
    ok(ctx.post(tester, url + "/test", {"revision": rev(), "test": "Valve replaced; hydrant flow test passed", "evidence": DOC}))
    return ok(ctx.post(returner, url + "/return", {"revision": rev(), "note": "Flow test record checked; system returned to service"}))


def test_impairment_blocks_hot_work_until_returned_to_service(ctx):
    a, a1, a2 = ctx.ids["siteA"], ctx.ids["areaA1"], ctx.ids["areaA2"]
    hydrant = str(run(lambda c: c.fetchval(
        "insert into assets(org_id,site_id,area_id,asset_class,tag_no) values($1,$2,$3,'hydrant','HY-EAST-1') returning id",
        uuid.UUID(ctx.ids["org"]), uuid.UUID(a), uuid.UUID(a1))))
    crane = str(run(lambda c: c.fetchval(
        "insert into assets(org_id,site_id,asset_class,tag_no) values($1,$2,'machine','NOT-FIRE-1') returning id", uuid.UUID(ctx.ids["org"]), uuid.UUID(a))))
    hot, _ = template(ctx, blockedByFireImpairment=True)  # the site's approved rule for this category
    cold, _ = template(ctx)
    p_hot, p_cold, p_far = new(ctx, hot, job(ctx)), new(ctx, cold, job(ctx)), new(ctx, hot, job(ctx, areaId=a2))
    for p in (p_hot, p_cold, p_far):
        move(ctx, p, "submit", "OWN1")

    # --- report: officers only, scoped, areas required, fire assets only, one case per client id
    assert ctx.post("W1", FIRE + "/impairments", impairment(ctx)).status_code == 403
    assert ctx.post("SOB", FIRE + "/impairments", impairment(ctx)).status_code == 404
    assert ctx.post("SO1", FIRE + "/impairments", impairment(ctx, areaIds=[])).status_code == 400
    assert ctx.post("SO1", FIRE + "/impairments", impairment(ctx, areaIds=[ctx.ids["areaB1"]])).status_code == 400
    assert ctx.post("SO1", FIRE + "/impairments", impairment(ctx, assetIds=[crane])).status_code == 400
    body = impairment(ctx, assetIds=[hydrant])
    made = ok(ctx.post("SO1", FIRE + "/impairments", body))
    assert ok(ctx.post("SO1", FIRE + "/impairments", body))["id"] == made["id"]  # a retry keeps the one case
    assert made["case_no"].startswith("TN1-FIR-") and made["affectedPermits"] == 2
    url = f"{FIRE}/impairments/{made['id']}"
    assert run(lambda c: c.fetchval("select status from assets where id=$1", uuid.UUID(hydrant))) == "do_not_use"
    assert run(lambda c: c.fetchval("select count(*) from notifications where recipient_user_id=$1 and template_code='fire_impairment' and channel='inapp'",
                                    uuid.UUID(ctx.ids["own1"]))) == 1  # the supervisor of the affected jobs is told once

    # --- who sees what
    seen = ok(ctx.get("SO1", url))
    affected = {p["case_no"]: p["blocked"] for p in seen["permits"]}
    assert affected == {ok(ctx.get("SO1", p_hot))["case_no"]: True, ok(ctx.get("SO1", p_cold))["case_no"]: False}
    assert [x["case_no"] for x in ok(ctx.get("W1", FIRE + "/impairments"))["impairments"]] == [made["case_no"]]  # every worker sees what is impaired
    assert ok(ctx.get("W1", url))["permits"] == []  # but not which jobs it touches
    assert ctx.get("SOB", url).status_code == 404 and ok(ctx.get("SOB", FIRE + "/impairments"))["impairments"] == []
    assert "HY-EAST-1" in ctx.get("AUD-admin", FIRE + "/assets?export=true").text and "NOT-FIRE-1" not in ctx.get("AUD-admin", FIRE + "/assets?export=true").text
    assert ctx.get("W1", FIRE + "/impairments?export=true").status_code == 403

    # --- the block: only the category whose approved rule says so, only in the affected area
    refused = ctx.post("SO1", p_hot + "/transition/authorize", {"version": ok(ctx.get("SO1", p_hot))["version"], "reason": ""})
    assert refused.status_code == 409 and made["case_no"] in refused.json()["error"]
    from safeworks.i18n import t

    for lang, word in (("hi", "अग्नि"), ("ta", "தீ"), ("kn", "ಅಗ್ನಿ")):  # the refusal is written in every language, with the case number
        said = t("pilot.fire_impairment", lang, caseNo=made["case_no"])
        assert word in said and made["case_no"] in said
    move(ctx, p_cold, "authorize", "SO1")
    move(ctx, p_far, "authorize", "SO1")

    # --- separation of duties and stale tabs
    rev = seen["revision"]
    assert ctx.post("SO1", url + "/authorise", {"revision": rev, "note": "ok"}).status_code == 403  # not a site head, and the reporter
    assert ctx.post("SH1", url + "/return", {"revision": rev, "note": "too early"}).status_code == 409
    assert ok(ctx.post("SH1", url + "/authorise", {"revision": rev, "note": "Fire watch roster checked"}))["status"] == "authorised"
    assert ctx.post("SH1", url + "/authorise", {"revision": rev, "note": "again"}).status_code == 409  # stale revision
    move(ctx, p_hot, "authorize", "SO1", 409)  # authorised interim measures do not lift the block
    assert ctx.post("AUD-admin", url + "/test", {"revision": rev + 1, "test": "x", "evidence": DOC}).status_code == 403
    tested = ok(ctx.post("SO1", url + "/test", {"revision": rev + 1, "test": "Valve replaced; flow test passed", "evidence": DOC}))
    assert tested["status"] == "tested" and tested["evidence_name"] == "pump-test.jpg"
    move(ctx, p_hot, "authorize", "SO1", 409)  # a test alone does not lift it either
    assert ctx.post("SO1", url + "/return", {"revision": tested["revision"], "note": "x"}).status_code == 403
    done = ok(ctx.post("SH1", url + "/return", {"revision": tested["revision"], "note": "Flow test record checked"}))
    assert done["status"] == "closed" and [e["kind"] for e in done["events"]] == ["reported", "authorised", "tested", "returned"]
    assert ctx.get("AUD-admin", url + "/evidence").content == PHOTO and ctx.get("W1", url + "/evidence").status_code == 404
    assert run(lambda c: c.fetchval("select status from assets where id=$1", uuid.UUID(hydrant))) == "in_service"
    assert ok(ctx.get("SO1", FIRE + "/impairments"))["impairments"] == []
    assert made["case_no"] in ctx.get("AUD-admin", FIRE + "/impairments?status=all&export=true").text

    # --- after the authorised return the job proceeds; a new site-wide impairment then stops the start and the restart
    move(ctx, p_hot, "authorize", "SO1")
    move(ctx, p_hot, "accept", "OWN1")
    second = ok(ctx.post("SO1", FIRE + "/impairments", impairment(ctx, areaIds=[], wholeSite=True, system="Fire pump house", planned=True)))
    move(ctx, p_hot, "activate", "SO1", 409)
    url2 = f"{FIRE}/impairments/{second['id']}"
    rev2 = ok(ctx.get("SO1", url2))["revision"]
    ok(ctx.post("SH1", url2 + "/test", {"revision": rev2, "test": "Pump run test passed", "evidence": DOC}))  # a site head may test…
    assert ctx.post("SH1", url2 + "/return", {"revision": rev2 + 1, "note": "x"}).status_code == 403  # …but then cannot authorise the return
    ok(ctx.post("HSE", url2 + "/return", {"revision": rev2 + 1, "note": "Pump test witnessed"}))
    move(ctx, p_hot, "activate", "SO1")
    third = ok(ctx.post("SO1", FIRE + "/impairments", impairment(ctx)))
    assert ok(ctx.get("SO1", f"{FIRE}/impairments/{third['id']}"))["permits"][0]["state"] == "active"  # the running job is listed for the supervisor
    stale = ok(ctx.get("SO1", p_hot))["version"]
    move(ctx, p_hot, "suspend", "SO1")
    assert ctx.post("SO1", p_hot + "/transition/activate", {"version": stale, "reason": "restart"}).status_code == 409  # a stale tab cannot restart it
    move(ctx, p_hot, "revalidate", "OWN1")
    move(ctx, p_hot, "submit", "OWN1")
    move(ctx, p_hot, "authorize", "SO1", 409)  # the restart needs a fresh authorisation, which the open impairment refuses
    close(ctx, f"{FIRE}/impairments/{third['id']}")
    move(ctx, p_hot, "authorize", "SO1")
