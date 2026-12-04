"""Scenario H: water meters and the balance, waste manifests to their receipt, a tree register whose replacements
do not raise the original batch's survival, and an ESG period that is traced to its readings, approved and restated."""
import base64
import uuid
from datetime import timedelta

from conftest import PHOTO, PHOTO2
from safeworks import db

WA = "/api/v1/water"
WS = "/api/v1/waste"
TR = "/api/v1/trees"
ESG = "/api/v1/esg"
DOC = {"name": "manifest.jpg", "content": base64.b64encode(PHOTO).decode()}
DOC2 = {"name": "receipt.jpg", "content": base64.b64encode(PHOTO2).decode()}
TODAY = db.to_date(db.local_date())
P_TO = TODAY.replace(day=1) - timedelta(days=1)   # last month
P_FROM = P_TO.replace(day=1)
MID = P_FROM + timedelta(days=14)
PERIOD = f"?start={P_FROM}&end={P_TO}"


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def cid():
    return str(uuid.uuid4())


def read(ctx, who, meter, on, kind, **body):
    return ctx.post(who, f"{WA}/meters/{meter}/readings", {"clientId": cid(), "readingOn": on.isoformat(), "kind": kind, **body})


def test_water_balance(ctx):
    a = ctx.ids["siteA"]
    bore = {"siteId": a, "code": "bw-1", "name": "Borewell 1", "role": "groundwater", "kind": "totaliser", "rolloverAt": 100000}
    assert ctx.post("W1", WA + "/meters", bore).status_code == 403 and ctx.post("SOB", WA + "/meters", bore).status_code == 404
    bw = ok(ctx.post("SO1", WA + "/meters", bore))["id"]
    assert ctx.post("SO1", WA + "/meters", bore).status_code == 409
    assert ctx.post("SO1", WA + "/meters", {**bore, "code": "X1", "role": "storage"}).status_code == 400  # a tank records a level
    tanker = ok(ctx.post("SO1", WA + "/meters", {"siteId": a, "code": "TNK-1", "name": "Tanker supply", "role": "purchased", "kind": "volume"}))["id"]
    canteen = ok(ctx.post("SO1", WA + "/meters", {"siteId": a, "code": "CANT-1", "name": "Canteen", "role": "consumption", "kind": "totaliser", "areaId": ctx.ids["areaA1"]}))["id"]
    recycled = ok(ctx.post("SO1", WA + "/meters", {"siteId": a, "code": "GRN-1", "name": "Gardening", "role": "consumption", "waterType": "recycled", "kind": "volume"}))["id"]

    assert read(ctx, "W1", bw, MID, "baseline", value=1).status_code == 404  # meters are not shown to workers
    assert read(ctx, "OWN1", bw, MID, "reading", value=99980).status_code == 409  # no starting reading yet
    assert read(ctx, "OWN1", bw, MID, "volume", volumeKl=5).status_code == 400  # a register meter takes readings
    assert read(ctx, "OWN1", bw, TODAY + timedelta(days=1), "baseline", value=1).status_code == 400
    ok(read(ctx, "OWN1", bw, P_FROM - timedelta(days=1), "baseline", value=99900))
    first = {"clientId": cid(), "readingOn": MID.isoformat(), "kind": "reading", "value": 99980}
    saved = ok(ctx.post("OWN1", f"{WA}/meters/{bw}/readings", first))["id"]
    assert ok(ctx.post("OWN1", f"{WA}/meters/{bw}/readings", first))["id"] == saved  # a repeated save is one reading
    ok(read(ctx, "OWN1", tanker, MID, "volume", volumeKl=12, reference="Challan 4411"))
    ok(read(ctx, "OWN1", canteen, P_FROM - timedelta(days=1), "baseline", value=500))
    assert read(ctx, "OWN1", canteen, MID, "reading", value=480).status_code == 409  # lower than before, and this meter has no rollover
    ok(read(ctx, "OWN1", canteen, P_TO, "reading", value=620))
    ok(read(ctx, "OWN1", recycled, MID, "volume", volumeKl=30))

    partial = ok(ctx.get("SO1", f"{WA}/balance/{a}{PERIOD}"))
    assert partial["complete"] is False and next(m for m in partial["meters"] if m["code"] == "BW-1")["gaps"] == ["no_closing_reading"]
    ok(read(ctx, "OWN1", bw, P_TO, "reading", value=150))  # the register passed 100000 and started again
    bal = ok(ctx.get("SO1", f"{WA}/balance/{a}{PERIOD}"))
    well = next(m for m in bal["meters"] if m["code"] == "BW-1")
    assert [(e["flag"], float(e["volume"])) for e in well["entries"]] == [("", 80.0), ("rollover", 170.0)]
    assert bal["complete"] is True and bal["estimated"] is False
    assert float(bal["withdrawal"]) == 262.0 and float(bal["bySource"]["groundwater"]) == 250.0 and float(bal["bySource"]["purchased"]) == 12.0
    # recycled water is used and reported, but it is not fresh withdrawal
    assert float(bal["recycledUse"]) == 30.0 and float(bal["freshUse"]) == 120.0 and float(bal["unexplainedFresh"]) == 142.0

    # an estimate carries its reason, and the meter starts again from a baseline after it
    assert read(ctx, "OWN1", canteen, TODAY, "estimate", volumeKl=40).status_code == 400
    ok(read(ctx, "OWN1", canteen, TODAY, "estimate", volumeKl=40, reason="Meter glass broken; average of the last three weeks"))
    assert read(ctx, "OWN1", canteen, TODAY, "reading", value=700).status_code == 409
    assert read(ctx, "OWN1", canteen, TODAY, "baseline", value=0).status_code == 400  # say why it starts again
    ok(read(ctx, "OWN1", canteen, TODAY, "baseline", value=0, reason="Meter replaced"))
    seen = ok(ctx.get("AUD-admin", f"{WA}/meters/{canteen}"))
    assert [e["flag"] for e in seen["entries"]][:2] == ["baseline", "estimate"] and seen["canEnter"] is False

    # a wrong entry is voided with a reason and stays on the record
    wrong = ok(read(ctx, "OWN1", tanker, MID, "volume", volumeKl=900, reference="typing error"))["id"]
    assert float(ok(ctx.get("SO1", f"{WA}/balance/{a}{PERIOD}"))["withdrawal"]) == 1162.0
    assert ctx.post("OWN1", f"{WA}/readings/{wrong}/void", {"reason": "x"}).status_code == 403
    after = ok(ctx.post("SO1", f"{WA}/readings/{wrong}/void", {"reason": "Entered 900 instead of 9; the challan is for the next month"}))
    assert after["voided"][0]["void_reason"].startswith("Entered 900") and float(ok(ctx.get("SO1", f"{WA}/balance/{a}{PERIOD}"))["withdrawal"]) == 262.0
    assert "BW-1" in ctx.get("AUD-admin", f"{WA}/balance/{a}{PERIOD}&export=true").text
    assert ctx.get("W1", f"{WA}/balance/{a}{PERIOD}").status_code == 403 and ctx.get("SOB", f"{WA}/meters/{bw}").status_code == 404


def test_waste_manifest_to_receipt(ctx):
    a = ctx.ids["siteA"]
    oil = {"siteId": a, "code": "uoil", "name": "Used oil", "category": "used_oil", "unit": "kg", "storageAreaId": ctx.ids["areaA2"], "authorisationRef": "EXAMPLE/HW/1"}
    assert ctx.post("OWN1", WS + "/streams", oil).status_code == 403
    sid = ok(ctx.post("SO1", WS + "/streams", oil))["id"]
    entry = {"clientId": cid(), "generatedOn": MID.isoformat(), "quantity": 120, "source": "DG set service"}
    assert ctx.post("W1", f"{WS}/streams/{sid}/entries", entry).status_code == 404
    first = ok(ctx.post("OWN1", f"{WS}/streams/{sid}/entries", entry))["id"]
    assert ok(ctx.post("OWN1", f"{WS}/streams/{sid}/entries", entry))["id"] == first
    load = {"clientId": cid(), "streamId": sid, "dispatchedOn": MID.isoformat(), "quantity": 200, "transporter": "Synthetic Hauliers", "vehicleNo": "TN 00 X 0000",
            "facility": "Synthetic Recyclers", "route": "recycling", "manifestNo": "M-501", "document": DOC}
    assert ctx.post("OWN1", WS + "/manifests", load).status_code == 403
    assert ctx.post("SO1", WS + "/manifests", load).status_code == 409  # more than is in storage
    load["quantity"] = 100
    made = ok(ctx.post("SO1", WS + "/manifests", load))
    assert made["case_no"].startswith("TN1-WST-") and ok(ctx.post("SO1", WS + "/manifests", load))["id"] == made["id"]
    listed = next(s for s in ok(ctx.get("OWN1", WS))["streams"] if s["id"] == sid)
    assert float(listed["stored"]) == 20.0 and listed["awaiting_receipt"] == 1
    assert ctx.post("SO1", f"{WS}/entries/{first}/void", {"reason": "x"}).status_code == 409  # already dispatched
    url = f"{WS}/manifests/{made['id']}"
    receipt = {"revision": 1, "receivedOn": TODAY.isoformat(), "receivedQuantity": 95, "receipt": DOC2}
    assert ctx.post("SO1", url + "/receipt", receipt).status_code == 400  # 5 kg short: say why
    got = ok(ctx.post("SO1", url + "/receipt", {**receipt, "differenceNote": "Weighbridge at the facility read 95 kg; drum residue"}))
    assert got["status"] == "received" and float(got["difference"]) == 5.0 and got["canReconcile"] is False
    assert ctx.post("SO1", url + "/reconcile", {"revision": 2, "note": "ok"}).status_code == 403  # the dispatcher does not accept their own difference
    assert ctx.post("SH1", url + "/reconcile", {"revision": 1, "note": "ok"}).status_code == 409  # stale tab
    assert ok(ctx.post("SH1", url + "/reconcile", {"revision": 2, "note": "Weighbridge slip seen"}))["status"] == "reconciled"
    second = ok(ctx.post("SO1", WS + "/manifests", {**load, "clientId": cid(), "quantity": 20, "manifestNo": "M-502"}))
    exact = ok(ctx.post("SO1", f"{WS}/manifests/{second['id']}/receipt", {**receipt, "receivedQuantity": 20}))
    assert exact["status"] == "reconciled"  # same quantity: nothing to explain
    assert ctx.get("AUD-admin", url + "/documents/receipt").content == PHOTO2 and ctx.get("AUD-admin", url + "/documents/manifest").content == PHOTO
    assert ctx.get("W1", url).status_code == 404 and ctx.get("SOB", url).status_code == 404
    assert made["case_no"] in ctx.get("AUD-admin", WS + "/manifests?status=all&export=true").text
    assert ok(ctx.get("SO1", WS + "/manifests"))["manifests"] == [] and "UOIL" in ctx.get("AUD-admin", WS + "?export=true").text


def plant_trees(ctx):
    a = ctx.ids["siteA"]
    area = next(x["code"] for x in ok(ctx.get("SO1", f"{TR}/setup/{a}"))["areas"] if x["id"] == ctx.ids["areaA1"])
    batch = {"siteId": a, "code": "mon-1", "name": "Monsoon planting", "kind": "planting", "plantedOn": (P_TO - timedelta(days=10)).isoformat()}
    assert ctx.post("OWN1", TR + "/cohorts", batch).status_code == 403
    cohort = ok(ctx.post("SO1", TR + "/cohorts", batch))["id"]
    rows = [{"tag": f"t-{n:03d}", "species": "Neem", "areaCode": area} for n in range(1, 11)]
    bad = ctx.post("SO1", TR + "/import", {"siteId": a, "cohortId": cohort, "registeredOn": batch["plantedOn"], "rows": rows + [{**rows[0]}, {"tag": "T-099", "species": "Neem", "areaCode": "NOPE"}]})
    assert bad.status_code == 400 and "Row 11" in bad.json()["error"] and "Row 12" in bad.json()["error"]
    assert ok(ctx.get("SO1", TR + f"?siteId={a}"))["trees"] == []  # all rows or none
    assert ok(ctx.post("SO1", TR + "/import", {"siteId": a, "cohortId": cohort, "registeredOn": batch["plantedOn"], "rows": rows}))["added"] == 10
    return {t["tag"]: t["id"] for t in ok(ctx.get("W1", TR + f"?siteId={a}"))["trees"]}  # every worker can see the register


def test_trees_reconcile_without_inflating_survival(ctx):
    a = ctx.ids["siteA"]
    tree = plant_trees(ctx)
    day = lambda n: (P_TO - timedelta(days=n)).isoformat()  # noqa: E731
    t = lambda tag: f"{TR}/{tree[tag]}"  # noqa: E731
    look = {"clientId": cid(), "kind": "inspection", "onDate": day(6), "condition": "fair", "note": "Leaf curl"}
    assert ctx.post("W1", t("T-001") + "/events", look).status_code == 403
    assert ok(ctx.post("OWN1", t("T-001") + "/events", look))["condition"] == "fair"
    assert len(ok(ctx.post("OWN1", t("T-001") + "/events", look))["events"]) == 2  # registered + one inspection
    assert ctx.post("OWN1", t("T-002") + "/death", {"clientId": cid(), "onDate": day(5), "note": "Dried"}).status_code == 403
    for tag in ("T-002", "T-003"):
        assert ok(ctx.post("SO1", t(tag) + "/death", {"clientId": cid(), "onDate": day(5), "note": "Dried out; no watering during the pump failure"}))["status"] == "dead"
    assert ctx.post("OWN1", t("T-002") + "/events", {**look, "clientId": cid()}).status_code == 409  # not in the stock any more

    sapling = {"clientId": cid(), "tag": "r-001", "species": "Neem", "areaId": ctx.ids["areaA1"], "registeredOn": day(3)}
    assert ctx.post("SO1", t("T-004") + "/replacement", sapling).status_code == 409  # T-004 is alive
    new = ok(ctx.post("SO1", t("T-002") + "/replacement", sapling))["id"]
    assert ctx.post("SO1", t("T-002") + "/replacement", {**sapling, "clientId": cid(), "tag": "R-002"}).status_code == 409  # one replacement per lost tree
    planted = ok(ctx.get("SO1", f"{TR}/{new}"))
    assert planted["cohort_code"] == f"REPL-{(P_TO - timedelta(days=3)).year}" and planted["cohort_kind"] == "replacement" and planted["replaces"]["tag"] == "T-002"
    assert ok(ctx.get("SO1", t("T-002")))["replacedBy"]["tag"] == "R-001"

    moved = ok(ctx.post("SO1", t("T-004") + "/relocate", {"clientId": cid(), "onDate": day(2), "toAreaId": ctx.ids["areaA2"], "note": "Moved for the new drain"}))
    assert moved["tag"] == "T-004" and moved["area_id"] == ctx.ids["areaA2"] and [e["kind"] for e in moved["events"]] == ["relocated", "registered"]

    assert ctx.post("SO1", t("T-005") + "/removed", {"clientId": cid(), "onDate": TODAY.isoformat(), "note": "Road widening"}).status_code == 409  # not approved
    ok(ctx.post("SO1", t("T-005") + "/removal", {"clientId": cid(), "reason": "In the line of the new internal road"}))
    decide = {"clientId": cid(), "approve": True, "note": "Road drawing checked; replacement to be planted"}
    assert ctx.post("SO1", t("T-005") + "/removal/decide", decide).status_code == 403  # not a site head, and they asked for it
    assert ok(ctx.post("SH1", t("T-005") + "/removal/decide", decide))["removal_state"] == "approved"
    assert ok(ctx.post("SO1", t("T-005") + "/removed", {"clientId": cid(), "onDate": TODAY.isoformat(), "note": "Removed by the contractor"}))["status"] == "removed"

    # up to the end of last month: 10 planted, 2 dead, 1 replacement. The replacement is stock, but not survival of the batch.
    rec = ok(ctx.get("SO1", f"{TR}/reconciliation/{a}?start={day(30)}&end={P_TO}"))
    assert rec["stock"] == {"opening": 0, "planted": 10, "replacements": 1, "registered": 0, "deaths": 2, "removals": 0, "transfers": 0, "closing": 9, "balanced": True}
    batch = next(k for k in rec["cohorts"] if k["code"] == "MON-1")
    assert (batch["planted"], batch["alive"], float(batch["survival"]), batch["replacements_planted"], batch["inspected"]) == (10, 8, 80.0, 1, 1)
    repl = next(k for k in rec["cohorts"] if k["kind"] == "replacement")
    assert (repl["planted"], repl["alive"]) == (1, 1)
    # and to today: the removal has left the stock too
    now = ok(ctx.get("AUD-admin", f"{TR}/reconciliation/{a}?start={P_TO + timedelta(days=1)}&end={TODAY}"))["stock"]
    assert (now["opening"], now["removals"], now["closing"], now["balanced"]) == (9, 1, 8, True)
    assert "MON-1" in ctx.get("AUD-admin", f"{TR}/reconciliation/{a}?start={day(30)}&end={P_TO}&export=true").text
    assert ctx.get("W1", f"{TR}/reconciliation/{a}?start={day(30)}&end={P_TO}").status_code == 403 and ctx.get("SOB", t("T-001")).status_code == 404
    assert "T-002" in ctx.get("AUD-admin", TR + "?status=all&export=true").text and ctx.get("W1", TR + "?export=true").status_code == 403


def test_esg_period_traced_approved_and_restated(ctx):
    a = ctx.ids["siteA"]
    base = float(ok(ctx.get("SO1", f"{WA}/balance/{a}{PERIOD}"))["withdrawal"])  # what other meters of the site already add up to
    mine = lambda f: [r for r in f["source"]["rows"] if r["meter"] in ("BW-9", "TNK-9")]  # noqa: E731
    bw = ok(ctx.post("SO1", WA + "/meters", {"siteId": a, "code": "BW-9", "name": "Borewell 9", "role": "groundwater", "kind": "totaliser"}))["id"]
    tanker = ok(ctx.post("SO1", WA + "/meters", {"siteId": a, "code": "TNK-9", "name": "Tanker", "role": "purchased", "kind": "volume"}))["id"]
    ok(read(ctx, "OWN1", bw, P_FROM - timedelta(days=1), "baseline", value=1000))
    ok(read(ctx, "OWN1", bw, MID, "reading", value=1100))

    def metric(code, owner, **more):
        return {"siteId": a, "code": code, "name": code.title(), "pillar": "environmental", "unit": "kL", "definition": "Fresh water drawn by the site",
                "boundary": "Site TN1, all meters at the fence", "method": "Sum of meter readings", "ownerUserId": ctx.ids[owner], **more}

    assert ctx.post("OWN1", ESG + "/metrics", metric("WATER", "own1", computedKey="water_withdrawal")).status_code == 403
    ok(ctx.post("SO1", ESG + "/metrics", metric("WATER", "own1", computedKey="water_withdrawal", frameworkRef="BRSR P6 (mapping not reviewed)")))
    ok(ctx.post("SO1", ESG + "/metrics", metric("EXCEED", "own1", computedKey="env_exceedances", unit="count", pillar="governance")))
    ok(ctx.post("SO1", ESG + "/metrics", metric("HOURS", "own2", unit="hours", pillar="social")))
    period = {"clientId": cid(), "siteId": a, "periodFrom": P_FROM.isoformat(), "periodTo": P_TO.isoformat(), "reviewerUserId": ctx.ids["ver1"]}
    assert ctx.post("SO1", ESG + "/periods", {**period, "periodTo": TODAY.isoformat()}).status_code == 400  # the period has not ended
    made = ok(ctx.post("SO1", ESG + "/periods", period))
    assert made["case_no"].startswith("TN1-ESG-") and ok(ctx.post("SO1", ESG + "/periods", period))["id"] == made["id"]
    assert ctx.post("SO1", ESG + "/periods", {**period, "clientId": cid()}).status_code == 409  # overlaps
    url = f"{ESG}/periods/{made['id']}"
    assert ctx.get("W1", url).status_code == 404 and ctx.get("SOB", url).status_code == 404
    get = lambda who="SO1": ok(ctx.get(who, url))  # noqa: E731
    fig = lambda code, who="SO1": next(f for f in get(who)["figures"] if f["code"] == code)  # noqa: E731
    act = lambda who, code, path="", **body: ctx.post(who, f"{url}/figures/{fig(code)['id']}{path}", {"revision": get()["revision"], **body})  # noqa: E731

    # the month has no closing reading yet: the figure stays missing and says which meter
    missing = next(f for f in ok(act("OWN1", "WATER", "/refresh"))["figures"] if f["code"] == "WATER")
    assert missing["value"] is None and missing["qualifier"] == "missing" and missing["source"]["gaps"] == [{"meter": "BW-9", "gap": "no_closing_reading"}]
    ok(read(ctx, "OWN1", bw, P_TO, "reading", value=1250))
    ok(read(ctx, "OWN1", tanker, MID, "volume", volumeKl=12, reference="Challan 1"))
    assert act("OWN2", "WATER", "/refresh").status_code == 403  # not this metric's owner
    water = next(f for f in ok(act("OWN1", "WATER", "/refresh"))["figures"] if f["code"] == "WATER")
    assert float(water["value"]) == base + 262.0 and water["qualifier"] == "measured"
    assert [(r["meter"], r["on"], float(r["volume"])) for r in mine(water)] == [("BW-9", MID.isoformat(), 100.0), ("BW-9", P_TO.isoformat(), 150.0),
                                                                                         ("TNK-9", MID.isoformat(), 12.0)]
    exceed = next(f for f in ok(act("OWN1", "EXCEED", "/refresh"))["figures"] if f["code"] == "EXCEED")  # other tests may have left exceedances in the month
    assert float(exceed["value"]) == len(exceed["source"]["rows"]) and exceed["qualifier"] == ("measured" if exceed["source"]["rows"] else "zero")
    assert act("OWN2", "HOURS", "/refresh").status_code == 400  # an entered figure
    assert act("OWN2", "HOURS", qualifier="measured", value=12500).status_code == 400  # no source given
    assert act("OWN2", "HOURS", qualifier="missing", value=12500, note="x").status_code == 400
    ok(act("OWN2", "HOURS", qualifier="measured", value=12500, reference="Attendance summary for the month", document=DOC))

    # review by the named reviewer, approval by a site head who did neither
    assert ctx.post("SH1", url + "/approve", {"revision": get()["revision"]}).status_code == 409  # nothing reviewed yet
    assert act("SO1", "WATER", "/review", outcome="verified").status_code == 403
    assert act("VER1", "HOURS", "/review", outcome="returned").status_code == 400  # say what to correct
    back = ok(act("VER1", "HOURS", "/review", outcome="returned", note="The summary is for the wrong month"))
    assert next(f for f in back["figures"] if f["code"] == "HOURS")["entered_by"] is None
    ok(act("OWN2", "HOURS", qualifier="measured", value=12480, reference="Attendance summary, corrected"))
    reviewer_view = ok(ctx.get("VER1", url))  # the reviewer is not an officer, and still reaches the period and its sources
    assert all(f["canReview"] for f in reviewer_view["figures"]) and reviewer_view["canApprove"] is False
    for code in ("WATER", "EXCEED", "HOURS"):
        ok(act("VER1", code, "/review", outcome="verified", note="Readings checked against the meter log"))
    assert ctx.post("SO1", url + "/approve", {"revision": get()["revision"]}).status_code == 403
    approved = ok(ctx.post("SH1", url + "/approve", {"revision": get()["revision"]}))
    assert approved["status"] == "approved" and approved["version"] == 1 and approved["versions"][0]["kind"] == "approval"
    assert act("OWN1", "WATER", "/refresh").status_code == 409  # locked

    # a delivery note for the month turns up later: the approved figure stays, and the page says the records have moved
    ok(read(ctx, "OWN1", tanker, P_TO, "volume", volumeKl=8, reference="Challan 2, found later"))
    drift = fig("WATER", "AUD-admin")
    assert float(drift["value"]) == base + 262.0 and drift["drift"] is True and float(drift["currentValue"]) == base + 270.0
    assert ctx.post("OWN1", url + "/restate", {"revision": get()["revision"], "reason": "x"}).status_code == 403
    assert ok(ctx.post("SO1", url + "/restate", {"revision": get()["revision"], "reason": "Tanker challan 2 for the month was entered late"}))["status"] == "restating"
    assert "nothing to restate" in ctx.post("SH1", url + "/approve", {"revision": get()["revision"]}).json()["error"]
    again = next(f for f in ok(act("OWN1", "WATER", "/refresh"))["figures"] if f["code"] == "WATER")
    assert float(again["value"]) == base + 270.0 and again["reviewed_by"] is None and float(again["approvedValue"]) == base + 262.0 and again["changedSinceApproval"] is True
    assert ctx.post("SH1", url + "/approve", {"revision": get()["revision"]}).status_code == 409  # the changed figure needs its review
    ok(act("VER1", "WATER", "/review", outcome="verified", note="Challan 2 seen"))
    restated = ok(ctx.post("SH1", url + "/approve", {"revision": get()["revision"]}))
    assert restated["version"] == 2 and [(v["version"], v["kind"]) for v in restated["versions"]] == [(2, "restatement"), (1, "approval")]

    # both versions stay retrievable, each with the readings it was added up from
    v1, v2 = ok(ctx.get("AUD-admin", url + "/versions/1")), ok(ctx.get("AUD-admin", url + "/versions/2"))
    w1 = next(f for f in v1["snapshot"]["figures"] if f["code"] == "WATER")
    w2 = next(f for f in v2["snapshot"]["figures"] if f["code"] == "WATER")
    assert float(w1["value"]) == base + 262.0 and float(w2["value"]) == base + 270.0 and len(mine(w1)) == 3 and len(mine(w2)) == 4
    assert v2["reason"].startswith("Tanker challan 2") and w1["reviewedBy"] == "Verifier One" and w1["frameworkRef"].endswith("(mapping not reviewed)")
    assert ctx.get("W1", url + "/versions/1").status_code == 404 and ctx.get("AUD-admin", url + "/versions/3").status_code == 404
    assert "WATER" in ctx.get("AUD-admin", url + "?export=true").text
    assert ctx.get("AUD-admin", f"{url}/figures/{fig('HOURS')['id']}/document").content == PHOTO
    listed = ok(ctx.get("VER1", ESG))["periods"]
    assert listed[0]["case_no"] == made["case_no"] and listed[0]["reviewer_is_me"] is True and ok(ctx.get("W1", ESG))["periods"] == []


def test_meter_and_metric_taken_out_of_use(ctx):
    b = ctx.ids["siteB"]
    old = ok(ctx.post("SOB", WA + "/meters", {"siteId": b, "code": "OLD-1", "name": "Old borewell", "role": "groundwater", "kind": "totaliser"}))["id"]
    ok(read(ctx, "SOB", old, P_FROM - timedelta(days=20), "baseline", value=10))
    ok(read(ctx, "SOB", old, P_FROM - timedelta(days=5), "reading", value=50))
    assert ok(ctx.get("SOB", f"{WA}/balance/{b}{PERIOD}"))["complete"] is False  # no reading in the month
    retire = lambda day, who="SOB": ctx.post(who, f"{WA}/meters/{old}/retire", {"on": day.isoformat(), "reason": "Borewell closed"})  # noqa: E731
    assert retire(P_FROM - timedelta(days=5), "SO1").status_code == 404
    assert retire(P_FROM - timedelta(days=2)).status_code == 409  # its final reading comes first
    assert ok(retire(P_FROM - timedelta(days=5)))["status"] == "retired" and retire(P_FROM - timedelta(days=5)).status_code == 409
    after = ok(ctx.get("SOB", f"{WA}/balance/{b}{PERIOD}"))
    assert after["complete"] is True and after["meters"] == []  # out of use before the month began
    assert read(ctx, "SOB", old, P_TO, "reading", value=60).status_code == 409
    before = ok(ctx.get("SOB", f"{WA}/balance/{b}?start={P_FROM - timedelta(days=20)}&end={P_FROM - timedelta(days=1)}"))
    assert float(before["withdrawal"]) == 40.0 and before["complete"] is True  # and its history still counts, up to its last day

    metric = {"siteId": b, "code": "OLD-M", "name": "Old metric", "pillar": "social", "unit": "count", "definition": "d", "boundary": "b", "method": "m", "ownerUserId": ctx.ids["sob"]}
    mid = ok(ctx.post("SOB", ESG + "/metrics", metric))["id"]
    assert ctx.post("SO1", f"{ESG}/metrics/{mid}/retire").status_code == 404
    assert ok(ctx.post("SOB", f"{ESG}/metrics/{mid}/retire"))["status"] == "retired" and ctx.post("SOB", f"{ESG}/metrics/{mid}/retire").status_code == 409
    period = {"clientId": cid(), "siteId": b, "periodFrom": P_FROM.isoformat(), "periodTo": P_TO.isoformat(), "reviewerUserId": ctx.ids["sob"]}
    assert ctx.post("SOB", ESG + "/periods", period).status_code == 409  # no active metric left
