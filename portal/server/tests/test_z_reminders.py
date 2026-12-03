"""(Named to run last: it leaves a meter and a drill at the shared test site that would change other tests' totals.)

The due list is worked out from the registers, each person is reminded once per stage, health reminders keep
their privacy, and the HSE manager's rules change what counts as due."""
import base64
import uuid
from datetime import datetime, time, timedelta

from conftest import PHOTO, run, run_job
from safeworks import db, reminders

R = "/api/v1/reminders"
DOC = {"name": "doc.jpg", "content": base64.b64encode(PHOTO).decode()}
TODAY = db.to_date(db.local_date())


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def cid():
    return str(uuid.uuid4())


def sent(template, user_id, record_id=None):
    return run(lambda c: c.fetchval(
        "select count(*) from notifications where template_code=$1 and recipient_user_id=$2 and channel='inapp' and ($3::uuid is null or record_id=$3)",
        template, uuid.UUID(user_id), uuid.UUID(record_id) if record_id else None))


def test_due_list_and_reminders(ctx):
    a, ids = ctx.ids["siteA"], ctx.ids

    # ---------------------------------------------------------------- four things in four registers
    plan = ok(ctx.post("SO1", "/api/v1/emergency-plans", {"siteId": a, "code": "EP-REM", "title": "Reminder plan", "scenario": "fire", "summary": "Steps"}))["id"]
    ok(ctx.post("SH1", f"/api/v1/emergency-plans/{plan}/revisions/1/approve"))
    tomorrow = datetime.combine(TODAY + timedelta(days=1), time(12, 0), tzinfo=db.TZ)
    drill = ok(ctx.post("SO1", "/api/v1/drills", {"clientId": cid(), "siteId": a, "planId": plan, "kind": "evacuation", "scenario": "Reminder drill",
                                                  "plannedAt": tomorrow.isoformat(), "coordinatorUserId": ids["own1"]}))
    stream = ok(ctx.post("SO1", "/api/v1/waste/streams", {"siteId": a, "code": "REM-W", "name": "Reminder waste", "category": "other", "unit": "kg"}))["id"]
    ok(ctx.post("OWN1", f"/api/v1/waste/streams/{stream}/entries", {"clientId": cid(), "generatedOn": (TODAY - timedelta(days=25)).isoformat(), "quantity": 50}))
    load = ok(ctx.post("SO1", "/api/v1/waste/manifests", {"clientId": cid(), "streamId": stream, "dispatchedOn": (TODAY - timedelta(days=20)).isoformat(), "quantity": 10,
                                                          "transporter": "T", "facility": "Reminder Recyclers", "route": "recycling", "manifestNo": "M-REM", "document": DOC}))
    meter = ok(ctx.post("SO1", "/api/v1/water/meters", {"siteId": a, "code": "REM-M", "name": "Reminder meter", "role": "groundwater", "kind": "totaliser"}))["id"]
    ok(ctx.post("OWN1", f"/api/v1/water/meters/{meter}/readings", {"clientId": cid(), "readingOn": (TODAY - timedelta(days=10)).isoformat(), "kind": "baseline", "value": 1}))
    assert ctx.post("SH1", "/api/v1/health-records/custodians", {"siteId": a, "userId": ids["own2"], "reason": "Reminder test"}).status_code in (200, 409)
    prog = ok(ctx.post("OWN2", "/api/v1/health-records/programmes", {"siteId": a, "code": "REM-H", "name": "Reminder programme", "hazard": "Noise", "intervalMonths": 12}))["id"]
    ok(ctx.post("SH1", f"/api/v1/health-records/programmes/{prog}/approve"))
    ok(ctx.post("SO1", f"/api/v1/health-records/programmes/{prog}/enrolments", {"userId": ids["w2"]}))

    def due(who, kind, part):
        return [i for i in ok(ctx.get(who, f"{R}?siteId={a}"))["items"] if i["kind"] == kind and part in i["label"]]

    # ---------------------------------------------------------------- the due list: worked out from the registers, shaped by who is asking
    planned = due("SO1", "drill_planned", drill["case_no"])[0]
    assert (planned["stage"], planned["days"], planned["mine"]) == ("soon", 1, False) and planned["link"] == f"/drills/{drill['id']}"
    assert due("OWN1", "drill_planned", drill["case_no"])[0]["mine"] is True  # the coordinator's own reminder
    waiting = due("SO1", "waste_receipt", load["case_no"])[0]
    assert (waiting["stage"], waiting["days"]) == ("overdue", -5)  # dispatched 20 days ago, 15 days allowed by the rule
    assert due("SO1", "meter_reading", "REM-M")[0]["days"] == -3 and due("OWN1", "waste_receipt", load["case_no"]) == []  # not an officer, not a recipient
    assert due("AUD-admin", "waste_receipt", load["case_no"])[0]["mine"] is False  # an auditor reads the list
    # health: the custodian is told who, the person is told which programme, and nobody else is told anything
    assert due("OWN2", "health_exam", "Worker Two · REM-H")[0]["stage"] == "soon" and due("W2", "health_exam_self", "Reminder programme")[0]["mine"] is True
    for who in ("SO1", "SH1", "AUD-admin", "W1", "OWN1"):
        assert due(who, "health_exam", "REM-H") == [] and due(who, "health_exam_self", "Reminder programme") == [], who
    assert ctx.get("SOB", f"{R}?siteId={a}").status_code == 404 and not [i for i in ok(ctx.get("SOB", R))["items"] if "REM-" in i["label"]]

    # ---------------------------------------------------------------- reminders: once per stage
    assert ctx.post("SO1", R + "/run").status_code == 403
    assert ok(ctx.post("HSE", R + "/run"))["sent"] >= 5
    assert sent("rem_drill_planned_soon", ids["own1"], drill["id"]) == 1 and sent("rem_drill_planned_soon", ids["so1"], drill["id"]) == 0  # officers only once it is late
    assert sent("rem_waste_receipt_overdue", ids["so1"], load["id"]) == 1 and sent("rem_meter_reading_overdue", ids["so1"], meter) == 1
    assert sent("rem_health_exam_self_soon", ids["w2"]) >= 1 and sent("rem_health_exam_soon", ids["own2"]) >= 1  # other tests enrol Worker Two too
    leaked = run(lambda c: c.fetchval(
        "select count(*) from notifications where template_code like 'rem_health%' and recipient_user_id = any($1::uuid[])", [uuid.UUID(ids[k]) for k in ("so1", "sh1", "w1", "own1")]))
    assert leaked == 0
    body = run(lambda c: c.fetchval("select title||' '||body from notifications where template_code='rem_health_exam_self_soon' and recipient_user_id=$1 and body like '%Reminder programme%'", uuid.UUID(ids["w2"])))
    assert "Reminder programme" in body and "Worker" not in body
    ok(ctx.post("HSE", R + "/run"))  # a second run the same day tells nobody twice
    assert sent("rem_drill_planned_soon", ids["own1"], drill["id"]) == 1 and sent("rem_waste_receipt_overdue", ids["so1"], load["id"]) == 1

    # two days on, the drill has not been recorded: the coordinator and now the officers are told it is overdue
    run_job(ctx, reminders.send, ids["org"], TODAY + timedelta(days=2))
    assert sent("rem_drill_planned_overdue", ids["own1"], drill["id"]) == 1 and sent("rem_drill_planned_overdue", ids["so1"], drill["id"]) == 1
    assert sent("rem_waste_receipt_overdue", ids["so1"], load["id"]) == 1  # the rule repeats every 7 days, not every 2
    run_job(ctx, reminders.send, ids["org"], TODAY + timedelta(days=7))
    assert sent("rem_waste_receipt_overdue", ids["so1"], load["id"]) == 2

    # ---------------------------------------------------------------- acting on it clears it, and the rules belong to the HSE manager
    ok(ctx.post("SO1", f"/api/v1/waste/manifests/{load['id']}/receipt", {"revision": 1, "receivedOn": TODAY.isoformat(), "receivedQuantity": 10, "receipt": DOC}))
    assert due("SO1", "waste_receipt", load["case_no"]) == []  # nothing to dismiss: the receipt is the answer
    rule = {"leadDays": 30, "repeatDays": 7, "enabled": True}
    assert ctx.put("SO1", R + "/rules/meter_reading", rule).status_code == 403
    assert ok(ctx.put("HSE", R + "/rules/meter_reading", rule))["lead_days"] == 30
    assert due("SO1", "meter_reading", "REM-M") == []  # 10 days without a reading is inside the 30 the HSE manager now allows
    ok(ctx.put("HSE", R + "/rules/drill_planned", {"leadDays": 3, "repeatDays": 3, "enabled": False}))
    assert due("SO1", "drill_planned", drill["case_no"]) == []
    shown = {r["kind"]: r for r in ok(ctx.get("SO1", R))["rules"]}
    assert shown["meter_reading"]["lead_days"] == 30 and shown["meter_reading"]["default_lead_days"] == 7 and shown["drill_planned"]["enabled"] is False
    assert ok(ctx.get("W1", R))["rules"] == [] and ok(ctx.get("SO1", R))["canEdit"] is False and ok(ctx.get("HSE", R))["canEdit"] is True
    assert run(lambda c: c.fetchval("select count(*) from audit_log where record_type='reminder_rule' and action='config_change'")) == 2
    for kind, (lead, repeat, _) in reminders.DEFAULTS.items():  # leave the organisation's rules as other tests expect them
        if kind in ("meter_reading", "drill_planned"):
            ok(ctx.put("HSE", f"{R}/rules/{kind}", {"leadDays": lead, "repeatDays": repeat, "enabled": True}))
