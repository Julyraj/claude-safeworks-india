"""Scenario E: a chemical register whose stock is the sum of its movements, an SDS approved by a second person, the
site's storage rules, a new chemical that cannot arrive before its change request is reviewed and approved, and a
spill that ties the substance, the drain, the samples, the investigation, the waste and its receipt together."""
import base64
import uuid
from datetime import datetime, timedelta, timezone

from conftest import PHOTO, PHOTO2, now_iso, run
from safeworks import db
from test_investigations import escalate

CH = "/api/v1/chemicals"
SP = "/api/v1/spills"
MOC = "/api/v1/changes"
DOC = {"name": "sds.jpg", "content": base64.b64encode(PHOTO).decode()}
DOC2 = {"name": "receipt.jpg", "content": base64.b64encode(PHOTO2).decode()}
TODAY = db.to_date(db.local_date())


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def sds(ctx, cid, by="SO1", approve="SH1"):
    made = ok(ctx.post(by, f"{CH}/{cid}/sds", {"previousRevision": 0, "supplierRevision": "Rev 4, 2026", "issuedOn": (TODAY - timedelta(days=30)).isoformat(), "document": DOC}))
    assert ctx.post(by, f"{CH}/{cid}/sds/{made['revision']}/approve").status_code == 403  # never by the person who recorded it
    ok(ctx.post(approve, f"{CH}/{cid}/sds/{made['revision']}/approve"))


def move(ctx, who, cid, kind, area, qty, **over):
    return ctx.post(who, f"{CH}/{cid}/movements", {"clientId": str(uuid.uuid4()), "kind": kind, "areaId": area, "quantity": qty, **over})


def stock(ctx, cid):
    return {s["area_id"]: float(s["quantity"]) for s in ok(ctx.get("SO1", f"{CH}/{cid}"))["stock"]}


def test_register_change_control_and_spill(ctx):
    a, a1, a2 = ctx.ids["siteA"], ctx.ids["areaA1"], ctx.ids["areaA2"]
    a3 = next(x["id"] for x in ok(ctx.get("SO1", f"{CH}/setup/{a}"))["areas"] if x["id"] not in (a1, a2))

    # ---------------------------------------------------------------- an existing chemical: identity, approved SDS, stock from movements
    diesel = {"siteId": a, "code": "dsl-1", "name": "Diesel", "supplier": "Synthetic Fuels", "hazardClasses": ["flammable", "environmental"], "unit": "L"}
    assert ctx.post("W1", CH, diesel).status_code == 403 and ctx.post("SOB", CH, diesel).status_code == 404
    dsl = ok(ctx.post("SO1", CH, diesel))["id"]
    assert ctx.post("SO1", CH, diesel).status_code == 409
    assert move(ctx, "OWN1", dsl, "receipt", a1, 200).status_code == 409  # no approved SDS yet
    sds(ctx, dsl)
    seen = ok(ctx.get("W1", f"{CH}/{dsl}"))  # every worker can look the chemical up and open its current SDS
    assert seen["sds"]["revision"] == 1 and seen["movements"] == [] and seen["canMove"] is False
    assert ctx.get("W1", f"{CH}/{dsl}/sds/1/document").content == PHOTO and ctx.get("SOB", f"{CH}/{dsl}/sds/1/document").status_code == 404
    receipt = {"clientId": str(uuid.uuid4()), "kind": "receipt", "areaId": a1, "quantity": 200, "container": "200 L drum", "batchNo": "B-17",
               "expiryOn": (TODAY + timedelta(days=200)).isoformat(), "reference": "INV-1"}
    assert ctx.post("W1", f"{CH}/{dsl}/movements", receipt).status_code == 403
    first = ok(ctx.post("OWN1", f"{CH}/{dsl}/movements", receipt))["id"]  # a supervisor or storekeeper records receipts and issues
    assert ok(ctx.post("OWN1", f"{CH}/{dsl}/movements", receipt))["id"] == first  # a retry does not double the stock
    ok(move(ctx, "OWN1", dsl, "issue", a1, 50))
    assert move(ctx, "OWN1", dsl, "issue", a1, 500).status_code == 409  # more than is recorded there
    assert move(ctx, "OWN1", dsl, "transfer", a1, 100).status_code == 400  # a transfer names where it goes
    ok(move(ctx, "OWN1", dsl, "transfer", a1, 100, toAreaId=a2))
    assert move(ctx, "OWN1", dsl, "disposal", a1, 10, reference="M-1", document=DOC2).status_code == 403  # disposal is the officer's
    assert move(ctx, "SO1", dsl, "disposal", a1, 10).status_code == 400  # and needs the receipt
    gone = ok(move(ctx, "SO1", dsl, "disposal", a1, 10, reference="M-1", document=DOC2))["id"]
    assert move(ctx, "SO1", dsl, "adjustment", a2, 5, increase=False).status_code == 400  # a correction says why
    ok(move(ctx, "SO1", dsl, "adjustment", a2, 5, increase=False, note="Stock count on the first of the month"))
    assert stock(ctx, dsl) == {a1: 40.0, a2: 95.0}
    assert ctx.get("AUD-admin", f"{CH}/movements/{gone}/document").content == PHOTO2 and ctx.get("W1", f"{CH}/movements/{gone}/document").status_code == 404
    listed = next(c for c in ok(ctx.get("W1", CH))["chemicals"] if c["id"] == dsl)
    assert float(listed["stock"]) == 135.0 and listed["sds_revision"] == 1
    assert "Diesel" in ctx.get("AUD-admin", CH + "?export=true").text and ctx.get("W1", CH + "?export=true").status_code == 403
    assert ok(ctx.get("SOB", CH))["chemicals"] == []

    # ---------------------------------------------------------------- the site's own storage rule, approved by a second person
    rule = ok(ctx.post("SO1", CH + "/rules", {"siteId": a, "classA": "oxidiser", "classB": "flammable", "ruleRef": "Site storage procedure 4.2"}))["id"]
    assert ctx.post("SO1", CH + "/rules", {"siteId": a, "classA": "flammable", "classB": "oxidiser", "ruleRef": "again"}).status_code == 409
    assert ctx.post("SO1", f"{CH}/rules/{rule}/approve").status_code == 403
    ok(ctx.post("SH1", f"{CH}/rules/{rule}/approve"))

    # ---------------------------------------------------------------- a new chemical comes in only through a reviewed change request
    def proposal(**over):
        due = (TODAY + timedelta(days=5)).isoformat()
        body = {"clientId": str(uuid.uuid4()), "siteId": a, "kind": "chemical", "title": "Introduce sodium hypochlorite for ETP disinfection",
                "description": "Dosing at the treated-water tank", "targetOn": (TODAY + timedelta(days=10)).isoformat(),
                "chemical": {"code": "HYPO", "name": "Sodium hypochlorite 10%", "supplier": "Synthetic Chem", "hazardClasses": ["oxidiser", "corrosive", "environmental"],
                             "unit": "L", "plannedAreaId": a1},
                "reviews": [{"topic": "sds", "reviewerUserId": ctx.ids["so2"], "dueOn": due}, {"topic": "storage", "reviewerUserId": ctx.ids["own2"], "dueOn": due},
                            {"topic": "competence", "reviewerUserId": ctx.ids["so1"], "dueOn": due}, {"topic": "emergency_response", "reviewerUserId": ctx.ids["sh1"], "dueOn": due},
                            {"topic": "environmental_conditions", "reviewerUserId": ctx.ids["so2"], "dueOn": due}]}
        body.update(over)
        return body

    assert ctx.post("W1", MOC, proposal()).status_code == 403
    short = proposal()
    short["reviews"] = short["reviews"][:4]
    assert ctx.post("OWN1", MOC, short).status_code == 400  # a new chemical always gets all five reviews
    assert ctx.post("OWN1", MOC, proposal(targetOn=(TODAY - timedelta(days=1)).isoformat())).status_code == 400
    body = proposal()
    made = ok(ctx.post("OWN1", MOC, body))
    assert ok(ctx.post("OWN1", MOC, body))["id"] == made["id"] and made["case_no"].startswith("TN1-MOC-")
    hypo, url = made["chemicalId"], f"{MOC}/{made['id']}"
    assert ctx.get("W1", f"{CH}/{hypo}").status_code == 404 and all(c["id"] != hypo for c in ok(ctx.get("W1", CH))["chemicals"])  # not yet for the shop floor
    assert run(lambda c: c.fetchval("select count(*) from notifications where template_code='change_review' and channel='inapp' and record_id=$1",
                                    uuid.UUID(made["id"]))) == 4  # the four other reviewers (SO2 has two topics); not the proposer
    change = ok(ctx.get("OWN2", url))  # a reviewer reaches it without being an officer
    assert [r["topic"] for r in change["reviews"]] == ["sds", "storage", "competence", "emergency_response", "environmental_conditions"]
    assert change["storageConflicts"][0]["code"] == "DSL-1" and change["storageConflicts"][0]["rule_ref"] == "Site storage procedure 4.2"
    assert ctx.get("W1", url).status_code == 404 and ctx.get("SOB", url).status_code == 404
    review = {r["topic"]: r["id"] for r in change["reviews"]}
    rev = lambda: ok(ctx.get("SO1", url))["revision"]
    record = lambda who, topic, outcome, note="Checked": ctx.post(who, f"{url}/reviews/{review[topic]}", {"revision": rev(), "outcome": outcome, "note": note})
    assert record("SO2", "sds", "acceptable").status_code == 409  # there is no approved SDS for it yet
    sds(ctx, hypo)
    ok(record("SO2", "sds", "acceptable", "Supplier SDS rev 4 checked against the label"))
    assert record("SO1", "storage", "acceptable").status_code == 403  # only the named reviewer
    clash = record("OWN2", "storage", "acceptable")
    assert clash.status_code == 409 and "Site storage procedure 4.2" in clash.json()["error"] and "DSL-1" in clash.json()["error"]
    ok(record("OWN2", "storage", "conditions", "Not in the diesel store: keep in the bunded chemical store"))
    ok(record("SO1", "competence", "acceptable", "Two ETP operators trained on dosing and PPE"))
    assert ctx.post("SH1", url + "/approve", {"revision": rev(), "note": "ok"}).status_code == 409  # reviews are still pending
    ok(record("SH1", "emergency_response", "acceptable", "Spill kit and eyewash at the store; instructions updated"))
    assert ok(ctx.get("SO2", url))["context"]["conditions"] is not None
    ok(record("SO2", "environmental_conditions", "conditions", "Residual chlorine to be added to the monitoring plan"))
    assert move(ctx, "OWN1", hypo, "receipt", a3, 100).status_code == 409  # reviewed, but not yet approved
    assert ctx.post("OWN1", url + "/approve", {"revision": rev(), "note": "ok"}).status_code == 403  # not the proposer
    done = ok(ctx.post("SH1", url + "/approve", {"revision": rev(), "note": "Approved with the storage and monitoring conditions"}))
    assert done["status"] == "approved" and done["chemical"]["status"] == "approved"
    refused = move(ctx, "OWN1", hypo, "receipt", a1, 100)
    assert refused.status_code == 409 and "Site storage procedure 4.2" in refused.json()["error"]  # the storage rule holds at the gate too
    ok(move(ctx, "OWN1", hypo, "receipt", a3, 100, container="IBC"))
    assert ok(ctx.get("W1", f"{CH}/{hypo}"))["sds"]["revision"] == 1  # now visible to everyone, with its SDS

    # a rejected chemical never reaches the register; another kind of change uses the same review
    no = ok(ctx.post("OWN1", MOC, proposal(clientId=str(uuid.uuid4()), chemical={**proposal()["chemical"], "code": "ACID-9", "name": "Unvetted acid"})))
    assert ctx.post("HSE", f"{MOC}/{no['id']}/reject", {"revision": 1, "note": "No supplier SDS available"}).status_code == 200
    assert run(lambda c: c.fetchval("select status from chemicals where id=$1", uuid.UUID(no["chemicalId"]))) == "withdrawn"
    assert move(ctx, "OWN1", no["chemicalId"], "receipt", a3, 5).status_code in (404, 409)
    plant = ok(ctx.post("OWN1", MOC, {"clientId": str(uuid.uuid4()), "siteId": a, "kind": "plant_modification", "title": "Add a second dosing pump", "description": "Skid by the tank",
                                      "targetOn": (TODAY + timedelta(days=10)).isoformat(),
                                      "reviews": [{"topic": "permits", "reviewerUserId": ctx.ids["so1"], "dueOn": TODAY.isoformat()}]}))
    purl = f"{MOC}/{plant['id']}"
    rid = ok(ctx.get("SO1", purl))["reviews"][0]["id"]
    ok(ctx.post("SO1", f"{purl}/reviews/{rid}", {"revision": 1, "outcome": "not_acceptable", "note": "Electrical isolation procedure is missing"}))
    assert ctx.post("SH1", purl + "/approve", {"revision": 2, "note": "x"}).status_code == 409  # a review said no
    assert ok(ctx.post("SH1", purl + "/reject", {"revision": 2, "note": "Resubmit with the isolation procedure"}))["status"] == "rejected"
    assert made["case_no"] in ctx.get("AUD-admin", MOC + "?status=all&export=true").text

    # ---------------------------------------------------------------- a spill of an unknown substance that reaches a drain
    spill = {"clientId": str(uuid.uuid4()), "siteId": a, "areaId": a1, "substance": "Unknown oily liquid near the drum store", "reached": ["drain", "soil"],
             "occurredAt": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(), "immediateAction": "Drain covered; sand bund placed", "quantity": 20, "unit": "L"}
    assert ctx.post("W1", SP, spill).status_code == 400  # which drain?
    spill["drainRef"] = "Storm drain SD-3"
    assert ctx.post("SOB", SP, spill).status_code == 404
    s = ok(ctx.post("W1", SP, spill))  # any worker can report it at once, without knowing the chemical
    assert ok(ctx.post("W1", SP, spill))["id"] == s["id"] and s["case_no"].startswith("TN1-SPL-")
    surl = f"{SP}/{s['id']}"
    assert run(lambda c: c.fetchval("select count(*) from notifications where template_code='chemical_spill' and channel='inapp' and recipient_user_id=$1",
                                    uuid.UUID(ctx.ids["so1"]))) == 1
    mine = ok(ctx.get("W1", surl))
    assert mine["chemical_id"] is None and mine["canManage"] is False and ctx.get("W2", surl).status_code == 404 and ctx.get("SOB", surl).status_code == 404
    srev = lambda: ok(ctx.get("SO1", surl))["revision"]
    post = lambda who, path, **body: ctx.post(who, surl + path, {"revision": srev(), **body})
    assert post("W1", "/chemical", chemicalId=dsl).status_code == 403
    ok(post("SO1", "/chemical", chemicalId=dsl))  # identified later; what the reporter wrote stays
    _, incident_url = escalate(ctx, event_type="environmental_event")
    incident_case = ok(ctx.get("SO1", incident_url))["case_no"]
    assert post("SO1", "/incident", caseNo="TN1-OBS-0000-00000").status_code == 400
    ok(post("SO1", "/incident", caseNo=incident_case))
    taken = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    ok(post("SO1", "/samples", takenAt=taken, location="SD-3 outfall to the nallah", medium="water", parameter="Oil and grease"))
    ok(post("SO1", "/wastes", description="Oily sand and absorbent pads", quantity=35, unit="kg", storedAt="Hazardous waste shed"))
    assert post("VER1", "/close", note="x").status_code == 409  # not investigated
    ok(post("SO1", "/investigation", cause="Drum punctured by the forklift"))
    draft = {"clientUuid": str(uuid.uuid4()), "title": "Fit drum racks with forklift guards", "actionType": "corrective", "controlLevel": "engineering",
             "ownerUserId": ctx.ids["own1"], "band": "moderate"}
    assert ctx.post("SO1", "/api/v1/actions", {**draft, "siteId": a, "sourceType": "chemical_spill", "sourceId": s["id"]}).status_code == 400
    record = ok(post("SO1", "/actions", action=draft))
    action = record["actions"][0]
    assert ctx.get("OWN1", f"/api/v1/actions/{action['id']}").json()["sourceCaseNo"] == s["case_no"]
    assert post("VER1", "/close", note="x").status_code == 409  # the sample has no result yet
    sample, waste = record["samples"][0]["id"], record["wastes"][0]["id"]
    ok(post("SO1", f"/samples/{sample}/result", result="Below 10 mg/L at the outfall", report=DOC))
    assert post("SO1", f"/samples/{sample}/result", result="again").status_code == 409
    assert "disposal receipt" in post("VER1", "/close", note="x").json()["error"]  # the waste has not been disposed of with a receipt
    assert post("SO1", f"/wastes/{waste}/disposal", disposedOn=TODAY.isoformat(), facility="Synthetic TSDF", manifestRef="MAN-77").status_code == 400
    ok(post("SO1", f"/wastes/{waste}/disposal", disposedOn=TODAY.isoformat(), facility="Synthetic TSDF", manifestRef="MAN-77", receipt=DOC2))
    assert post("VER1", "/close", note="x").status_code == 409  # the action is not verified
    assert ctx.complete(action["id"], who="OWN1").status_code == 200 and ctx.verify(action["id"], "VER1").status_code == 200
    assert post("SO1", "/close", note="x").status_code == 403  # the investigator does not close their own record
    closed = ok(post("VER1", "/close", note="Racks seen; outfall result and manifest checked"))
    assert closed["status"] == "closed" and closed["substance"] == spill["substance"] and closed["chemical_code"] == "DSL-1"
    assert closed["incident_case"] == incident_case and closed["drain_ref"] == "Storm drain SD-3" and closed["wastes"][0]["manifest_ref"] == "MAN-77"
    assert [e["kind"] for e in closed["events"]] == ["reported", "identified", "incident_linked", "sample_taken", "waste_recorded", "investigated", "action_assigned",
                                                    "sample_result", "waste_disposed", "closed"]
    assert ctx.get("AUD-admin", f"{surl}/documents/waste/{waste}").content == PHOTO2 and ctx.get("AUD-admin", f"{surl}/documents/sample/{sample}").content == PHOTO
    assert ctx.get("W1", f"{surl}/documents/waste/{waste}").status_code == 404  # the reporter follows the case, not its documents
    assert s["case_no"] in ctx.get("AUD-admin", SP + "?status=all&export=true").text and s["case_no"] not in ctx.get("SOB", SP + "?status=all").text
    assert post("SO1", "/samples", takenAt=now_iso(), location="x", medium="soil", parameter="TPH").status_code == 409  # closed
    assert ok(post("SO1", "/reopen", note="Second sample requested by the board"))["reopen_count"] == 1
