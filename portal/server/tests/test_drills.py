"""Emergency plans and contacts approved by a second person, and a drill followed from planning to an independent
closure: attendance, headcount against the number expected, findings, corrective actions and their verification."""
import base64
import uuid
from datetime import datetime, timedelta, timezone

from conftest import PHOTO, run

EP = "/api/v1/emergency-plans"
DR = "/api/v1/drills"
DOC = {"name": "plan.jpg", "content": base64.b64encode(PHOTO).decode()}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def cid():
    return str(uuid.uuid4())


def ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def test_plan_contacts_and_drill(ctx):
    a = ctx.ids["siteA"]
    plan = {"siteId": a, "code": "ep-fire", "title": "Fire and evacuation", "scenario": "fire", "summary": "Raise the alarm. Leave by the nearest exit. Go to the assembly point.",
            "roles": "Shift supervisor: sweep the floor. Gate: stop entry.", "assemblyPoint": "Gate 2 car park", "procedureRef": "ERP-01"}
    assert ctx.post("W1", EP, plan).status_code == 403 and ctx.post("SOB", EP, plan).status_code == 404
    pid = ok(ctx.post("SO1", EP, plan))["id"]
    assert ctx.post("SO1", EP, plan).status_code == 409
    purl = f"{EP}/{pid}"
    mine = lambda who: [p for p in ok(ctx.get(who, EP))["plans"] if p["id"] == pid]  # noqa: E731
    assert mine("W1") == [] and ctx.get("W1", purl).status_code == 404  # nobody has approved it yet
    assert mine("SO1")[0]["waiting"] is True and mine("SO1")[0]["revision"] is None
    assert ctx.post("SO1", purl + "/revisions/1/approve").status_code == 403  # the author, and not a site head
    ok(ctx.post("SH1", purl + "/revisions/1/approve"))
    assert ctx.post("SH1", purl + "/revisions/1/approve").status_code == 409
    seen = mine("W1")[0]
    assert seen["revision"] == 1 and seen["assembly_point"] == "Gate 2 car park" and ok(ctx.get("W1", purl))["revisions"] == []

    # a new revision replaces the approved one only when it is approved in turn
    change = {"summary": "Raise the alarm. Leave by the nearest exit. Go to the new assembly point.", "assemblyPoint": "North gate lawn", "document": DOC}
    assert ctx.post("SO1", purl + "/revisions", {**change, "previousRevision": 0}).status_code == 409
    assert ok(ctx.post("SO1", purl + "/revisions", {**change, "previousRevision": 1}))["revision"] == 2
    assert mine("W1")[0]["assembly_point"] == "Gate 2 car park" and ctx.get("W1", purl + "/revisions/2/document").status_code == 404
    assert ctx.get("AUD-admin", purl + "/revisions/2/document").content == PHOTO

    # the contact list is approved as a whole
    people = [{"role": "Site emergency controller", "name": "Synthetic Controller", "phone": "+91 00000 00000", "kind": "internal"},
              {"role": "Ambulance", "name": "Synthetic Hospital", "phone": "000", "kind": "external"}]
    assert ctx.post("OWN1", EP + "/contacts", {"siteId": a, "previousRevision": 0, "contacts": people}).status_code == 403
    listed = ok(ctx.post("SO1", EP + "/contacts", {"siteId": a, "previousRevision": 0, "contacts": people}))
    assert ctx.post("SO1", EP + "/contacts", {"siteId": a, "previousRevision": 0, "contacts": people}).status_code == 409
    assert ok(ctx.get("W1", EP))["contacts"] == [] and ok(ctx.get("W1", EP))["waitingContacts"] == []
    assert ok(ctx.get("SO1", EP))["waitingContacts"][0]["canApprove"] is False and ok(ctx.get("SH1", EP))["waitingContacts"][0]["canApprove"] is True
    assert ctx.post("SO1", f"{EP}/contacts/{listed['id']}/approve").status_code == 403
    ok(ctx.post("SH1", f"{EP}/contacts/{listed['id']}/approve"))
    assert ok(ctx.get("W1", EP))["contacts"][0]["contacts"][1]["role"] == "Ambulance" and ok(ctx.get("SOB", EP))["contacts"] == []

    # ---------------------------------------------------------------- a drill exercises an approved plan
    draft = ok(ctx.post("SO1", EP, {**plan, "code": "EP-GAS", "title": "Gas release", "scenario": "gas_release"}))["id"]
    drill = {"clientId": cid(), "siteId": a, "planId": pid, "kind": "evacuation", "scenario": "Fire in the paint store during the day shift",
             "plannedAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "areaIds": [ctx.ids["areaA1"]], "coordinatorUserId": ctx.ids["own1"]}
    assert ctx.post("OWN1", DR, drill).status_code == 403
    assert ctx.post("SO1", DR, {**drill, "clientId": cid(), "planId": draft}).status_code == 409  # that plan is not approved
    made = ok(ctx.post("SO1", DR, drill))
    assert made["case_no"].startswith("TN1-DRL-") and ok(ctx.post("SO1", DR, drill))["id"] == made["id"]
    assert run(lambda c: c.fetchval("select count(*) from notifications where template_code='drill_planned' and channel='inapp' and recipient_user_id=$1",
                                    uuid.UUID(ctx.ids["own1"]))) == 1
    url = f"{DR}/{made['id']}"
    get = lambda who="SO1": ok(ctx.get(who, url))  # noqa: E731
    post = lambda who, path, **body: ctx.post(who, url + path, {"revision": get()["revision"], **body})  # noqa: E731
    assert get()["plan_revision"] == 1  # the approved revision, not the one still waiting
    assert get("W1")["full"] is False and ctx.get("SOB", url).status_code == 404

    held = {"startedAt": ago(2), "endedAt": ago(1), "expectedCount": 42, "accountedCount": 40, "minutesToAccount": 9.5,
            "headcountSource": "Gate register and contractor muster sheets", "summary": "Alarm raised at the paint store; evacuation by stairs B and C",
            "attendees": [{"userId": ctx.ids["w1"]}, {"userId": ctx.ids["own2"]}, {"name": "Visitor One", "employer": "Synthetic Supplies"}]}
    assert post("W1", "/held", **held).status_code == 403
    assert post("OWN1", "/held", **held).status_code == 400  # two people not accounted for: say who and how they were found
    assert post("OWN1", "/held", **{**held, "accountedCount": 43, "unaccountedNote": "x"}).status_code == 400
    assert post("OWN1", "/held", **{**held, "endedAt": ago(3), "unaccountedNote": "x"}).status_code == 400
    done = ok(post("OWN1", "/held", **held, unaccountedNote="Two contract workers in the pump house did not hear the alarm; found by the sweep at 11 minutes"))
    assert done["status"] == "held" and done["attended"] == 3 and [p["name"] for p in done["attendance"]] == ["Owner Two", "Visitor One", "Worker One"]
    assert post("OWN1", "/held", **held, unaccountedNote="x").status_code == 409
    worker = get("W1")  # a worker sees the drill and their own attendance, not the list of names or the findings
    assert worker["iAttended"] is True and worker["attendance"] == [] and worker["unaccounted_note"] == "" and get("W2")["iAttended"] is False

    assert post("OWN1", "/review", note="x").status_code == 409  # nothing recorded yet about what worked and what did not
    assert post("W1", "/findings", kind="gap", description="x").status_code == 403
    ok(post("OWN1", "/findings", kind="gap", description="The alarm cannot be heard in the pump house"))
    record = ok(post("OWN1", "/findings", kind="worked_well", description="Stair wardens swept both floors within four minutes"))
    gap, good = record["findings"]
    action = {"clientUuid": cid(), "title": "Fit a sounder and beacon in the pump house", "actionType": "corrective", "controlLevel": "engineering",
              "ownerUserId": ctx.ids["own2"], "band": "moderate"}
    assert ctx.post("SO1", "/api/v1/actions", {**action, "siteId": a, "sourceType": "drill_finding", "sourceId": gap["id"]}).status_code == 400
    assign = lambda who, f: ctx.post(who, f"{DR}/findings/{f['id']}/actions", {"revision": get()["revision"], "action": action})  # noqa: E731
    assert assign("OWN1", gap).status_code == 403 and assign("SO1", good).status_code == 400
    linked = ok(assign("SO1", gap))["findings"][0]["actions"][0]
    assert ok(assign("SO1", gap))["findings"][0]["actions"] == [linked]  # a repeated save is one action
    assert ctx.get("OWN2", f"/api/v1/actions/{linked['id']}").json()["sourceCaseNo"] == made["case_no"] + " / 1"

    more = held["attendees"] + [{"userId": ctx.ids["w2"]}]
    fixed = ok(post("SO1", "/attendance", attendees=more, reason="Worker Two signed the muster sheet at the gate"))
    assert fixed["attended"] == 4 and get("W2")["iAttended"] is True

    assert post("SO1", "/close", note="x").status_code == 409  # the review comes first
    assert ok(post("OWN1", "/review", note="Sounder coverage is the main lesson; repeat the drill on the night shift"))["status"] == "reviewed"
    assert post("OWN1", "/findings", kind="gap", description="late").status_code == 409
    assert "verified" in post("VER1", "/close", note="x").json()["error"]
    assert ctx.complete(linked["id"], who="OWN2").status_code == 200 and ctx.verify(linked["id"], "VER1").status_code == 200
    assert post("OWN1", "/close", note="x").status_code == 403  # the coordinator does not close their own drill
    closed = ok(post("VER1", "/close", note="Sounder heard in the pump house; muster sheets checked"))
    assert closed["status"] == "closed" and [e["kind"] for e in closed["events"]] == [
        "planned", "held", "finding_gap", "finding_worked_well", "action_assigned", "attendance_corrected", "reviewed", "closed"]

    assert made["case_no"] in ctx.get("AUD-admin", DR + "?status=all&export=true").text and ctx.get("W1", DR + "?export=true").status_code == 403
    assert ok(ctx.get("SOB", DR + "?status=all"))["drills"] == [] and ok(ctx.get("W1", DR + "?status=all"))["drills"][0]["i_attended"] is True
    assert ok(ctx.get("SO1", purl))["drills"][0]["case_no"] == made["case_no"] and mine("W1")[0]["last_drill_at"] is not None

    # a planned drill can be cancelled with a reason, and then cannot be recorded
    other = ok(ctx.post("SO1", DR, {**drill, "clientId": cid(), "kind": "tabletop"}))
    ourl = f"{DR}/{other['id']}"
    assert ctx.post("OWN1", ourl + "/cancel", {"revision": 1, "note": "x"}).status_code == 403
    assert ok(ctx.post("SO1", ourl + "/cancel", {"revision": 1, "note": "Plant shutdown moved; to be planned again"}))["status"] == "cancelled"
    assert ctx.post("OWN1", ourl + "/held", {"revision": 2, **held, "unaccountedNote": "x"}).status_code == 409
