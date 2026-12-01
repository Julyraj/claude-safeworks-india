"""STP/ETP pilot: a result judged by the consent condition in force on its sampling date, the exception it opens,
independent closure, missing volumes, the frozen monthly report and the clause-to-evidence register."""
import base64
import uuid
from datetime import date, datetime, timedelta, timezone

from conftest import PHOTO, run, run_job

DOC = {"name": "consent.jpg", "content": base64.b64encode(PHOTO).decode()}
ENV = "/api/v1/environment"
IMS = "/api/v1/ims"
REG = "/api/v1/regulatory"

# Everything dated in the previous calendar month, so the month is over and its report can be submitted.
FIRST = date.today().replace(day=1)
PREV_END = FIRST - timedelta(days=1)
PERIOD = PREV_END.isoformat()[:7]


def prev(day: int, hour: int = 4) -> str:
    return datetime(PREV_END.year, PREV_END.month, day, hour, tzinfo=timezone.utc).isoformat()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json() if code == 200 else r


def instrument(ctx, cod_max, effective_from, series=None, previous=0):
    body = {
        "siteId": ctx.ids["siteA"], "kind": "consent_to_operate", "authority": "Synthetic State Pollution Control Board",
        "jurisdiction": "TN", "referenceNo": "SYN/CTO/0001", "scope": "Synthetic consent for tests", "effectiveFrom": effective_from.isoformat(),
        "previousRevision": previous, "document": DOC,
        "conditions": [
            {"conditionNo": "C-7", "summary": "Treated effluent pH range", "parameter": "pH", "unit": "pH", "limitMin": 6.5, "limitMax": 8.5},
            {"conditionNo": "C-8", "summary": "Treated effluent COD", "parameter": "COD", "unit": "mg/L", "limitMax": cod_max},
        ],
    }
    if series:
        body["seriesId"] = series
    return body


def lab(item="cod_out", value=310, day=12, **over):
    body = {"clientId": str(uuid.uuid4()), "itemKey": item, "sampledAt": prev(day), "qualifier": "measured", "value": value,
            "sampleId": "S-" + str(day), "collector": "W1", "custody": "Sealed bottle, handed to the courier", "method": "Synthetic method",
            "laboratory": "Synthetic Lab", "report": DOC}
    body.update(over)
    return body


def test_etp_exceedance_to_verified_closure_and_monthly_report(ctx):
    a = ctx.ids["siteA"]
    # --- the consent: recorded by an officer, confirmed by a different site head
    rev1 = ok(ctx.post("SO1", REG + "/instruments", instrument(ctx, 250, date.today() - timedelta(days=400))))
    series = rev1["series_id"]
    assert ctx.post("SO1", f"{REG}/instruments/{rev1['id']}/confirm").status_code == 403
    assert ctx.post("W1", REG + "/instruments", instrument(ctx, 250, date.today())).status_code == 403
    assert ctx.get("SOB", f"{REG}/instruments/{rev1['id']}").status_code == 404

    # --- standards register: an unverified edition cannot be adopted; a verified one can
    catalogue = ok(ctx.get("SO1", IMS + "/standards"))["standards"]
    assert {e["verification"] for s in catalogue for e in s["editions"]} == {"unverified"}  # the seed asserts nothing on its own
    iso14001 = next(s for s in catalogue if s["code"] == "ISO 14001")
    ed = next(e for e in iso14001["editions"] if e["edition"] == "2026")
    withdrawn = next(e for e in iso14001["editions"] if e["edition"] == "2015")
    assert ctx.post("HSE", IMS + "/standards", {"code": "iso 14001", "title": "Duplicate", "category": "standard"}).status_code == 409
    assert ctx.post("SO1", IMS + "/standards", {"code": "X 1", "title": "Not allowed", "category": "standard"}).status_code == 403
    own_std = ok(ctx.post("HSE", IMS + "/standards", {"code": "SYN-EHS-01", "title": "Synthetic corporate EHS standard", "category": "organisational"}))
    assert ctx.post("HSE", f"{IMS}/standards/{own_std['id']}/editions",
                    {"edition": "1", "publicationStatus": "published", "verification": "verified_official"}).status_code == 400
    ok(ctx.post("HSE", f"{IMS}/standards/{own_std['id']}/editions", {"edition": "1", "publicationStatus": "draft"}))
    adopt = {"editionId": ed["id"], "state": "adopted", "basis": "organisational", "reason": "Synthetic certification scope", "adoptedOn": date.today().isoformat()}
    assert ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", adopt).status_code == 409  # nobody has verified the edition yet
    verified = {"publicationStatus": "published", "officialRef": "https://example.invalid/catalogue", "verification": "verified_secondary",
                "reviewerName": "Synthetic reviewer", "reviewedOn": date.today().isoformat()}
    assert ctx.put("SO1", f"{IMS}/editions/{ed['id']}/verification", verified).status_code == 403
    ok(ctx.put("HSE", f"{IMS}/editions/{ed['id']}/verification", verified))
    ok(ctx.put("HSE", f"{IMS}/editions/{withdrawn['id']}/verification", {**verified, "publicationStatus": "withdrawn"}))
    assert ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", {**adopt, "editionId": withdrawn["id"]}).status_code == 409  # withdrawn
    assert ctx.post("SO1", f"{IMS}/sites/{a}/adoptions", adopt).status_code == 403
    control_body = {"siteId": a, "editionId": ed["id"], "clauseRef": "9.1.1", "summary": "Monitor treated effluent against the consent",
                    "process": "ETP monitoring", "control": "Sample the outlet under the approved plan", "expectedEvidence": "Validated results and exceptions",
                    "ownerUserId": ctx.ids["own1"], "reviewerUserId": ctx.ids["ver1"]}
    assert ctx.post("SO1", IMS + "/controls", control_body).status_code == 409  # not adopted yet
    adoption = ok(ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", adopt))
    control = ok(ctx.post("SO1", IMS + "/controls", control_body))["id"]

    # --- the plant, its operators and the plan
    plant_body = {"siteId": a, "kind": "etp", "code": "ETP-1", "name": "Synthetic ETP", "designCapacityKld": 120, "ownerUserId": ctx.ids["own1"],
                  "points": [{"code": "IN", "name": "Raw effluent", "stage": "inlet"}, {"code": "OUT", "name": "Treated outlet", "stage": "outlet"}]}
    assert ctx.post("W1", ENV + "/plants", plant_body).status_code == 403
    pid = ok(ctx.post("SO1", ENV + "/plants", plant_body))["id"]
    purl = f"{ENV}/plants/{pid}"
    assert ctx.get("W1", purl).status_code == 404  # a worker sees a plant only once assigned to operate it
    ok(ctx.post("SO1", purl + "/operators", {"userIds": [ctx.ids["w1"]]}))
    assert ctx.get("W1", purl).json()["canOperate"] is True
    assert ctx.get("SOB", purl).status_code == 404
    plan = {"previousRevision": 0, "procedureRef": "Synthetic ETP monitoring procedure rev 1", "items": [
        {"key": "cod_out", "pointCode": "OUT", "parameter": "COD", "unit": "mg/L", "source": "laboratory", "frequency": "weekly",
         "conditionSeriesId": series, "conditionNo": "C-8", "controlId": control},
        {"key": "ph_out", "pointCode": "OUT", "parameter": "pH", "unit": "pH", "source": "operator", "frequency": "daily",
         "conditionSeriesId": series, "conditionNo": "C-7"}]}
    assert ctx.post("SO1", purl + "/plan", plan).status_code == 400  # the consent is not confirmed yet
    ok(ctx.post("SH1", f"{REG}/instruments/{rev1['id']}/confirm"))
    assert ctx.post("SO1", purl + "/results", lab()).status_code == 409  # no approved plan
    ok(ctx.post("SO1", purl + "/plan", plan))
    assert ctx.post("SO1", purl + "/plan/1/approve").status_code == 403
    ok(ctx.post("SH1", purl + "/plan/1/approve"))

    # --- an operator records a laboratory result; a different officer validates it
    assert ctx.post("W1", purl + "/results", lab(report=None)).status_code == 400
    assert ctx.post("W1", purl + "/results", lab(qualifier="missing")).status_code == 400  # a missing result has no value
    first_body = lab()
    first = ok(ctx.post("W1", purl + "/results", first_body))["id"]
    assert ok(ctx.post("W1", purl + "/results", first_body))["id"] == first  # a retry keeps the one result
    shown = ok(ctx.get("SO1", f"{ENV}/results/{first}"))
    assert shown["limit"]["condition"]["referenceNo"] == "SYN/CTO/0001" and shown["limit"]["control"]["clause_ref"] == "9.1.1"
    assert ctx.post("W1", f"{ENV}/results/{first}/validate", {"decision": "validated"}).status_code == 403
    mine = ok(ctx.post("SO1", purl + "/results", lab(value=200, day=13)))["id"]
    assert ctx.post("SO1", f"{ENV}/results/{mine}/validate", {"decision": "validated"}).status_code == 403  # own result
    assert ok(ctx.post("SO2", f"{ENV}/results/{mine}/validate", {"decision": "validated"}))["evaluation"] == "within"
    judged = ok(ctx.post("SO1", f"{ENV}/results/{first}/validate", {"decision": "validated"}))
    assert judged["evaluation"] == "exceeded" and judged["exceptionId"]
    assert ctx.post("SO1", f"{ENV}/results/{first}/validate", {"decision": "validated"}).status_code == 409
    eid = judged["exceptionId"]
    eurl = f"{ENV}/exceptions/{eid}"

    # --- the exception reaches the plant's named owner
    assert run(lambda c: c.fetchval("select count(*) from notifications where recipient_user_id=$1 and template_code='env_exception'",
                                    uuid.UUID(ctx.ids["own1"]))) >= 1
    case = ok(ctx.get("OWN1", eurl))
    assert case["kind"] == "exceedance" and case["status"] == "open" and "SYN/CTO/0001" in case["limitText"]
    assert case["controls"][0]["standard"] == "ISO 14001" and case["controls"][0]["edition"] == "2026"
    assert ctx.get("SOB", eurl).status_code == 404 and ctx.get("W2", eurl).status_code == 404
    assert ctx.post("VER1", eurl + "/close", {"revision": case["revision"], "note": "Too early"}).status_code == 409
    case = ok(ctx.post("OWN1", eurl + "/investigation", {"revision": case["revision"], "cause": "Aeration blower tripped", "containment": "Outlet diverted to the holding tank"}))
    assert ctx.post("OWN1", eurl + "/investigation", {"revision": 1, "cause": "x", "containment": "y"}).status_code == 409  # stale tab
    draft_action = {"clientUuid": str(uuid.uuid4()), "title": "Repair the blower interlock", "problem": "Blower trip went unnoticed",
                    "actionType": "corrective", "controlLevel": "engineering", "ownerUserId": ctx.ids["own2"], "band": "moderate"}
    assert ctx.post("OWN1", eurl + "/actions", {"revision": case["revision"], "action": draft_action}).status_code == 403
    assert ctx.post("SO1", "/api/v1/actions", {**draft_action, "siteId": a, "sourceType": "environmental_exception", "sourceId": eid}).status_code == 400
    case = ok(ctx.post("SO1", eurl + "/actions", {"revision": case["revision"], "action": draft_action}))
    action = case["actions"][0]["id"]
    assigned = ctx.get("OWN2", f"/api/v1/actions/{action}").json()
    assert assigned["sourceType"] == "environmental_exception" and assigned["sourceCaseNo"] == case["case_no"]
    closing = {"revision": case["revision"], "note": "Blower interlock tested; resample within the limit"}
    assert ctx.post("VER1", eurl + "/close", closing).status_code == 409  # the action is not verified
    assert ctx.complete(action, who="OWN2").status_code == 200
    assert ctx.verify(action, who="VER1").status_code == 200
    assert ctx.post("VER1", eurl + "/close", closing).status_code == 409  # no passing resample yet

    # --- the resample is a second result; the first one is untouched
    assert ctx.post("W1", purl + "/results", lab(item="ph_out", value=7, day=14, resampleOf=first, report=None, laboratory="")).status_code == 400
    again = ok(ctx.post("W1", purl + "/results", lab(value=180, day=14, resampleOf=first)))["id"]
    assert ok(ctx.post("SO1", f"{ENV}/results/{again}/validate", {"decision": "validated"}))["evaluation"] == "within"
    case = ok(ctx.get("SO1", eurl))
    assert case["resample"]["id"] == again and [e["kind"] for e in case["events"]][-1] == "resample_passed"
    closing["revision"] = case["revision"]
    assert ctx.post("OWN1", eurl + "/close", closing).status_code == 403  # the owner cannot close their own exception
    assert ctx.post("AUD-admin", eurl + "/close", closing).status_code == 403
    case = ok(ctx.post("VER1", eurl + "/close", closing))
    assert case["status"] == "closed"
    original = ok(ctx.get("AUD-admin", f"{ENV}/results/{first}"))
    assert original["evaluation"] == "exceeded" and float(original["value"]) == 310 and original["exception_case"] == case["case_no"]
    assert original["resamples"][0]["id"] == again
    assert ctx.get("AUD-admin", f"{ENV}/results/{first}/report").content == PHOTO
    assert ctx.get("SOB", f"{ENV}/results/{first}/report").status_code == 404

    # --- a later revision of the consent applies only from its own effective date
    rev2 = ok(ctx.post("SO1", REG + "/instruments", instrument(ctx, 100, date.today(), series, 1)))
    assert ctx.post("SO1", REG + "/instruments", instrument(ctx, 100, date.today(), series, 1)).status_code == 409
    ok(ctx.post("SH1", f"{REG}/instruments/{rev2['id']}/confirm"))
    old_day = ok(ctx.post("W1", purl + "/results", lab(value=180, day=15)))["id"]
    assert ok(ctx.post("SO1", f"{ENV}/results/{old_day}/validate", {"decision": "validated"}))["evaluation"] == "within"
    now = ok(ctx.post("W1", purl + "/results", lab(value=180, sampledAt=datetime.now(timezone.utc).isoformat())))["id"]
    assert ok(ctx.post("SO1", f"{ENV}/results/{now}/validate", {"decision": "validated"}))["evaluation"] == "exceeded"
    assert ok(ctx.get("SO1", f"{ENV}/results/{old_day}"))["limit"]["condition"]["revision"] == 1
    assert ok(ctx.get("SO1", f"{ENV}/results/{now}"))["limit"]["condition"]["revision"] == 2
    assert len(ok(ctx.get("AUD-admin", f"{REG}/instruments/{rev2['id']}"))["revisions"]) == 2
    assert len(ok(ctx.get("AUD-admin", f"{REG}/instruments/{rev1['id']}"))["conditions"]) == 2  # the earlier revision stays retrievable

    # --- daily volumes: zero is a reading, missing stays missing, a late entry is a new revision with an audit record
    day = PREV_END.replace(day=10).isoformat()
    flow = lambda stream, qualifier, volume=None, note="": ctx.post("W1", purl + "/flows", {"flowDate": day, "stream": stream, "qualifier": qualifier, "volumeKl": volume, "note": note})
    ok(flow("inlet", "measured", 100))
    ok(flow("reuse", "measured", 0))
    ok(flow("discharge", "measured", 85))
    assert flow("outlet", "missing", 90, "meter failed").status_code == 400
    assert flow("outlet", "missing").status_code == 400  # needs the reason
    ok(flow("outlet", "missing", None, "Outlet meter display failed"))
    report = ok(ctx.get("SO1", f"{purl}/monthly?period={PERIOD}"))
    assert day in report["streams"]["outlet"]["missingDays"] and report["balance"]["treatment"]["days"] == 0
    assert report["streams"]["reuse"]["totalKl"] == 0 and report["streams"]["reuse"]["daysWithVolume"] == 1
    assert flow("outlet", "measured", 90).status_code == 400  # a change needs its reason
    late = ok(flow("outlet", "measured", 90, "Read from the totaliser after the display was repaired"))
    assert late["revision"] == 2
    report = ok(ctx.get("SO1", f"{purl}/monthly?period={PERIOD}"))
    assert day not in report["streams"]["outlet"]["missingDays"] and report["streams"]["outlet"]["lateEntries"] == 1
    assert report["balance"]["treatment"] == {"days": 1, "inletKl": 100.0, "outletKl": 90.0, "differenceKl": 10.0}
    assert report["balance"]["disposition"]["unexplainedKl"] == 5.0
    kept = run(lambda c: c.fetch("select qualifier,superseded_at is not null as old from plant_flows where plant_id=$1 and stream='outlet' order by revision", uuid.UUID(pid)))
    assert [(r["qualifier"], r["old"]) for r in kept] == [("missing", True), ("measured", False)]
    assert run(lambda c: c.fetchval("select changes->'from'->>'qualifier' from audit_log where record_type='plant_flow' and record_id=$1", late["id"])) == "missing"

    # --- the monthly report keeps the closed exceedance; a submitted copy is frozen
    assert case["case_no"] in [x["case_no"] for x in report["exceptions"]]
    cod = next(p for p in report["parameters"] if p["parameter"] == "COD")
    assert cod["exceeded"] == 1 and cod["max"] == 310.0 and "SYN/CTO/0001" in cod["limit"]
    assert ctx.post("SO1", purl + "/monthly", {"period": date.today().isoformat()[:7], "previousRevision": 0}).status_code == 409
    assert ctx.post("W1", purl + "/monthly", {"period": PERIOD, "previousRevision": 0}).status_code == 403
    frozen = ok(ctx.post("SO1", purl + "/monthly", {"period": PERIOD, "previousRevision": 0}))
    ok(flow("inlet", "measured", 104, "Corrected after meter calibration"))
    copy = ok(ctx.get("AUD-admin", f"{ENV}/reports/{frozen['id']}"))
    assert copy["snapshot"]["streams"]["inlet"]["totalKl"] == 100.0  # the submitted copy does not move
    assert ok(ctx.get("SO1", f"{purl}/monthly?period={PERIOD}"))["streams"]["inlet"]["totalKl"] == 104.0
    assert ok(ctx.post("SO1", purl + "/monthly", {"period": PERIOD, "previousRevision": 1}))["revision"] == 2
    assert ctx.get("SOB", f"{ENV}/reports/{frozen['id']}").status_code == 404
    csv = ctx.get("AUD-admin", f"{purl}/monthly?period={PERIOD}&export=true").text
    assert "exceeded" in csv and case["case_no"] in csv
    assert case["case_no"] in ctx.get("SO1", f"{ENV}/exceptions?export=true").text
    assert case["case_no"] not in ctx.get("SOB", f"{ENV}/exceptions?export=true").text

    # --- shift log and handover: the incoming person accepts, not the one who wrote it
    log = {"clientId": str(uuid.uuid4()), "logDate": PREV_END.replace(day=10).isoformat(), "shift": "A", "operatingHours": 7.5, "downtimeMinutes": 30,
           "downtimeReason": "Blower trip", "handoverNotes": "Blower running on standby unit", "unresolvedIssues": "Interlock to be repaired"}
    lid = ok(ctx.post("W1", purl + "/logs", log))["id"]
    assert ok(ctx.post("W1", purl + "/logs", log))["id"] == lid
    assert ctx.post("W1", purl + "/logs", {**log, "clientId": str(uuid.uuid4())}).status_code == 409
    assert ctx.post("W1", f"{ENV}/logs/{lid}/accept").status_code == 403
    ok(ctx.post("SO1", f"{ENV}/logs/{lid}/accept"))
    assert ok(ctx.get("AUD-admin", f"{purl}/logs?period={PERIOD}"))[0]["accepted_at"]

    # --- clause-to-evidence: the validated results and the exception arrived on their own; a different person reviews
    k = ok(ctx.get("AUD-admin", f"{IMS}/controls/{control}"))
    kinds = {(l["record_type"], l["origin"]) for l in k["links"]}
    assert ("env_result", "automatic") in kinds and ("env_exception", "automatic") in kinds
    assert ok(ctx.get("SO1", f"{IMS}/evidence?recordType=env_result&recordId={first}"))[0]["id"] == control
    assert ctx.get("SOB", f"{IMS}/evidence?recordType=env_result&recordId={first}").json() == []
    by_case = {"recordType": "action", "caseNo": assigned["caseNo"].lower(), "note": "Interlock repair"}  # people link by the printed number
    assert ok(ctx.post("SO1", f"{IMS}/controls/{control}/evidence", by_case))["linked"] is True
    assert ok(ctx.post("SO1", f"{IMS}/controls/{control}/evidence", {"recordType": "action", "recordId": action}))["linked"] is False  # already linked
    assert ctx.post("SO1", f"{IMS}/controls/{control}/evidence", {"recordType": "action", "recordId": str(uuid.uuid4())}).status_code == 400
    assert ctx.post("SO1", f"{IMS}/controls/{control}/evidence", {"recordType": "action", "caseNo": "TN2-ACT-2026-00001"}).status_code == 400
    assert ctx.post("AUD-admin", f"{IMS}/controls/{control}/evidence", by_case).status_code == 403
    system = ok(ctx.get("AUD-admin", f"{IMS}/sites/{a}"))
    assert system["metric"] == {"applicable": 1, "current": 0}
    review = {"conclusion": "current", "note": "Sampled three results and the exception file", "reviewedOn": date.today().isoformat(),
              "nextReview": (date.today() + timedelta(days=90)).isoformat()}
    assert ctx.post("OWN1", f"{IMS}/controls/{control}/reviews", review).status_code == 403
    ok(ctx.post("VER1", f"{IMS}/controls/{control}/reviews", review))
    assert ok(ctx.get("AUD-admin", f"{IMS}/sites/{a}"))["metric"] == {"applicable": 1, "current": 1}
    assert ctx.get("SOB", f"{IMS}/sites/{a}").status_code == 404 and ctx.get("SOB", f"{IMS}/controls/{control}").status_code == 404
    assert "9.1.1" in ctx.get("AUD-admin", f"{IMS}/sites/{a}?export=true").text
    # retiring the adoption keeps the control and its evidence under the edition it was written for
    ok(ctx.post("SH1", f"{IMS}/adoptions/{adoption['id']}/retire", {"retiredOn": date.today().isoformat(), "reason": "Synthetic transition"}))
    after = ok(ctx.get("AUD-admin", f"{IMS}/sites/{a}"))
    assert after["metric"]["applicable"] == 0 and after["controls"][0]["reference"] == "ISO 14001:2026" and after["controls"][0]["evidence"] >= 3

    # --- missed samples: one exception per planned period that passed with no usable result, opened once
    from safeworks import db
    from safeworks.routes import environment

    async def missed(c):
        row = await db.one("select t.*,s.code as site_code from treatment_plants t join sites s on s.id=t.site_id where t.id=$1", [pid], c)
        today = db.to_date(db.local_date())  # the plan was approved today, on the calendar of the app's time zone
        future = today + timedelta(days=16)
        daily = environment.complete_periods("daily", today, future)
        # the COD sample taken "now" covers the week it falls in
        weekly = [p for p in environment.complete_periods("weekly", today, future) if not p[1] <= today < p[2]]
        first, second = await environment.detect_missed(c, row, None, future), await environment.detect_missed(c, row, None, future)
        return first, second, len(daily) + len(weekly)

    opened, repeat, expected = run_job(ctx, missed)
    assert repeat == [] and len(opened) == expected and expected >= 17
    listed = ok(ctx.get("SO1", f"{ENV}/exceptions?status=open"))
    assert sum(1 for x in listed if x["kind"] == "missed_sample") == len(opened)


def test_periods_and_evaluation():
    from safeworks.routes.environment import complete_periods, evaluate

    monday = date(2026, 11, 2)
    assert [k for k, _, _ in complete_periods("weekly", monday, monday + timedelta(days=15))] == ["W:2026-W45", "W:2026-W46"]
    assert [k for k, _, _ in complete_periods("weekly", monday + timedelta(days=1), monday + timedelta(days=15))] == ["W:2026-W46"]
    assert [k for k, _, _ in complete_periods("monthly", date(2026, 10, 15), date(2026, 12, 20))] == ["M:2026-11"]
    assert complete_periods("shift", monday, monday + timedelta(days=5)) == []
    limit = lambda lo, hi, reason="": {"condition": {"limitMin": lo, "limitMax": hi}, "reason": reason}
    r = lambda q, v=None, dl=None: {"qualifier": q, "value": v, "detection_limit": dl}
    assert evaluate(r("measured", 0), limit(None, 10)) == "within"  # zero is a value
    assert evaluate(r("measured", 6.4), limit(6.5, 8.5)) == "exceeded"
    assert evaluate(r("below_detection", dl=5), limit(None, 10)) == "within"
    assert evaluate(r("below_detection", dl=20), limit(None, 10)) == "not_evaluated"  # the method cannot show compliance
    assert evaluate(r("missing"), limit(None, 10)) == "not_evaluated"
    assert evaluate(r("measured", 5), limit(None, 10, "unit_mismatch")) == "not_evaluated"
    assert evaluate(r("measured", 5), {"condition": None, "reason": "no_effective_condition"}) == "not_evaluated"
