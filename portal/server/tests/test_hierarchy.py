"""The company hierarchy: read-only accounts above the sites, the site group, and the permit approvers named at setup."""
from uuid import uuid4

from conftest import now_iso
from test_permits import BASE, job, move, new, ok, template


def _notes(ctx, who, key):
    rows = ctx.get(who, "/api/v1/me/notifications?size=100").json()["items"]
    return [n for n in rows if n["eventType"] == key]


def test_ceo_and_head_office_officer_see_everything_and_change_nothing(ctx):
    obs = ctx.create_obs("W1", description="Loose cable across the walkway")
    other = ctx.create_obs("SOB", site="siteB", area="areaB1", description="Guard missing on the bench grinder")
    for who in ("CEO", "HOSO"):
        assert ctx.get(who, f"/api/v1/observations/{obs['id']}").status_code == 200
        assert ctx.get(who, f"/api/v1/observations/{other['id']}").status_code == 200  # every site
        r = ctx.post(who, "/api/v1/observations", ctx.obs_payload())
        assert r.status_code == 403 and r.json()["code"] == "forbidden", r.text
        body = {"clientUuid": str(uuid4()), "decision": "discard", "reasonCode": "x", "reasonText": "x", "capturedAt": now_iso()}
        assert ctx.post(who, f"/api/v1/observations/{obs['id']}/triage", body).status_code == 403
        assert ctx.post(who, f"/api/v1/observations/{obs['id']}/comments", {"clientUuid": str(uuid4()), "body": "note"}).status_code == 403
        # their own housekeeping still works
        me = ok(ctx.get(who, "/api/v1/me"))
        assert me["roles"][0]["siteId"] is None
        assert ctx.put(who, "/api/v1/me/preferences", {**me["preferences"], "language": "en"}).status_code == 200
    # the head-office safety officer sees who reported, like the EHS Head; the CEO sees the report without the name
    assert ctx.get("HOSO", f"/api/v1/observations/{obs['id']}").json()["reporterName"] == "Worker One"
    assert ctx.get("CEO", f"/api/v1/observations/{obs['id']}").json()["reporterName"] is None
    # the existing auditor account is still read-only
    ctx.tokens.setdefault("AUD", ctx.login("AUD").json()["token"])
    assert ctx.post("AUD", "/api/v1/observations", ctx.obs_payload()).status_code == 403


def test_report_reaches_the_site_group_only_after_the_safety_officer_approves(ctx):
    a, mech = ctx.ids["siteA"], ctx.ids["deptMech"]
    obs = ctx.create_obs("W1", description="Oil leak under the hydraulic press")
    oid = obs["id"]
    assert obs["origin"] == "general" and obs["sharedAt"] is None
    # before approval: the reporter and the safety team only
    for who in ("DH1", "SI1"):
        assert ctx.get(who, f"/api/v1/observations/{oid}").status_code == 404
        posts = ctx.get(who, f"/api/v1/site-group?siteId={a}").json()["posts"]
        assert oid not in [p["id"] for p in posts]
    # the group cannot approve; a safety officer of the same location does, naming the person, the department and the date
    body = {"clientUuid": str(uuid4()), "decision": "discard", "reasonCode": "x", "reasonText": "x", "capturedAt": now_iso()}
    assert ctx.post("DH1", f"/api/v1/observations/{oid}/triage", body).status_code in (403, 404)
    assert ctx.post("SOB", f"/api/v1/observations/{oid}/triage", body).status_code == 404  # another location's officer
    due = "2027-01-15T12:00:00+05:30"
    action = {"clientUuid": str(uuid4()), "title": "Replace the hose and clean the floor", "ownerUserId": ctx.ids["own1"], "departmentId": mech, "dueAt": due}
    out = ctx.triage_assign(oid, "SO1", actions=[action])
    assert out["status"] == "action_assigned" and out["sharedAt"]
    aid = out["actions"][0]["id"]
    assert out["actions"][0]["departmentId"] == mech  # the department the officer named, not the owner's own (he has none)
    # now it is in the site group: whole plant for both, with the department filter
    for who in ("DH1", "SI1", "SH1", "SO2", "HSE", "CEO", "HOSO"):
        g = ctx.get(who, f"/api/v1/site-group?siteId={a}").json()
        post = next(p for p in g["posts"] if p["id"] == oid)
        assert post["state"] == "open" and post["approvedBy"] == "Officer One"
        assert post["actions"][0]["ownerName"] == "Owner One" and post["actions"][0]["dueAt"].startswith("2027-01-15")
    assert ctx.get("DH1", "/api/v1/site-group").json()["myDepartmentId"] == mech
    assert oid in [p["id"] for p in ctx.get("DH1", f"/api/v1/site-group?siteId={a}&departmentId={mech}").json()["posts"]]
    assert ctx.get("DH1", f"/api/v1/observations/{oid}").status_code == 200
    assert ctx.get("DH1", f"/api/v1/observations/{oid}").json()["reporterName"] is None  # the group does not need the reporter's name
    assert ctx.get("DH1", f"/api/v1/actions/{aid}").status_code == 200
    # people outside the group, and other sites, do not see it
    assert ctx.get("W2", f"/api/v1/observations/{oid}").status_code == 404
    assert ctx.get("W2", f"/api/v1/site-group?siteId={a}").status_code == 404
    assert ctx.get("SOB", f"/api/v1/site-group?siteId={a}").status_code == 404
    # the department head (Mechanical) and the site in-charge (no department) were told; the owner got the assignment itself
    assert any(n["recordId"] == oid for n in _notes(ctx, "DH1", "group_post"))
    assert any(n["recordId"] == oid for n in _notes(ctx, "SI1", "group_post"))
    assert any(n["recordId"] == oid for n in _notes(ctx, "SH1", "group_post"))
    # the responsible person closes it; the group sees it waiting for the safety officer
    assert ctx.complete(aid, who="DH1").status_code == 403  # only the responsible person
    assert ctx.complete(aid, who="OWN1").status_code == 200
    assert next(p for p in ctx.get("SI1", f"/api/v1/site-group?siteId={a}&state=awaiting").json()["posts"] if p["id"] == oid)
    assert ctx.verify(aid, "DH1").status_code == 403  # a department head does not approve the closure
    assert ctx.verify(aid, "OWN1").status_code == 403
    assert ctx.verify(aid, "SO2").status_code == 200  # a safety officer of the location does
    g = ctx.get("DH1", f"/api/v1/site-group?siteId={a}&state=closed").json()
    post = next(p for p in g["posts"] if p["id"] == oid)
    assert post["actions"][0]["closureApprovedBy"] == "Officer Two" and g["counts"]["closed"] >= 1
    assert ctx.get("DH1", f"/api/v1/observations/{oid}").json()["status"] == "closed"
    assert any(n["recordId"] == oid for n in _notes(ctx, "DH1", "group_closed"))
    # a wrong department is refused
    obs2 = ctx.create_obs("W1")
    bad = {"clientUuid": str(uuid4()), "title": "x", "ownerUserId": ctx.ids["own1"], "departmentId": str(uuid4())}
    body = {"clientUuid": str(uuid4()), "decision": "accept_assign", "categoryCodes": ["HEIGHT"], "likelihood": 2, "severity": 3, "is3786Code": "B-2",
            "employerInvolvedId": ctx.ids["own"], "capturedAt": now_iso(), "actions": [bad]}
    assert ctx.post("SO1", f"/api/v1/observations/{obs2['id']}/triage", body).status_code == 400
    # without a named department the action follows the responsible person's own department
    out = ctx.triage_assign(obs2["id"], "SO1", owner="own3")
    assert out["actions"][0]["departmentId"] == mech


def test_only_a_safety_officer_marks_a_point_as_safety_walk_or_checklist(ctx):
    r = ctx.post("W1", "/api/v1/observations", ctx.obs_payload(origin="safety_walk"))
    assert r.status_code == 403
    r = ctx.post("DH1", "/api/v1/observations", ctx.obs_payload(origin="checklist"))
    assert r.status_code == 403
    walk = ctx.create_obs("SO1", origin="safety_walk", originNote="Weekly walk, press shop", description="Blocked fire exit at bay 4")
    assert walk["origin"] == "safety_walk" and walk["originNote"] == "Weekly walk, press shop"
    assert ctx.post("SO1", "/api/v1/observations", ctx.obs_payload(origin="checklist", originRunId=str(uuid4()))).status_code == 400
    assert ctx.post("SO1", "/api/v1/observations", ctx.obs_payload(origin="general", originRunId=str(uuid4()))).status_code == 400
    ctx.triage_assign(walk["id"], "SO2")
    g = ctx.get("SI1", f"/api/v1/site-group?siteId={ctx.ids['siteA']}&origin=safety_walk").json()
    assert walk["id"] in [p["id"] for p in g["posts"]] and all(p["origin"] == "safety_walk" for p in g["posts"])


def test_permit_goes_to_the_named_approver_then_the_safety_officer(ctx):
    a, mech = ctx.ids["siteA"], ctx.ids["deptMech"]
    tid, _ = template(ctx)
    # naming approvers is part of setting the site up: the plant or project head (or the EHS Head, or an administrator)
    assert ctx.post("SO1", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["si1"]}).status_code == 403
    assert ctx.post("SH1", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["own1"]}).status_code == 400  # not an in-charge or head
    assert ctx.post("CEO", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["si1"]}).status_code == 403
    site_wide = ok(ctx.post("SH1", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["si1"]}))["id"]
    dept = ok(ctx.post("HSE", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["dh1"], "departmentId": mech}))["id"]
    assert ctx.post("SH1", BASE + "/approvers", {"siteId": a, "userId": ctx.ids["si1"]}).status_code == 409
    try:
        listed = ok(ctx.get("OWN1", BASE + f"/approvers/{a}"))
        assert {(x["name"], x["department_code"]) for x in listed["approvers"]} == {("Site Incharge One", None), ("Department Head One", "MECH")}
        assert listed["canAssign"] is False and ok(ctx.get("SH1", BASE + f"/approvers/{a}"))["canAssign"] is True
        # OWN1 has no department: the site-wide approver (or the plant head) approves first, not the Mechanical head
        p = new(ctx, tid, job(ctx))
        pid = p.rsplit("/", 1)[1]
        move(ctx, p, "submit", "OWN1")
        d = ok(ctx.get("SO1", p))
        assert d["approvalChain"] == ["line_approver", "site_safety_officer"] and d["nextApproval"] == "line_approver"
        assert "authorize" not in d["allowedOperations"]
        move(ctx, p, "authorize", "SO1", 403)  # the safety officer comes second
        move(ctx, p, "authorize", "DH1", 403)  # another department's head
        assert "authorize" in ok(ctx.get("SI1", p))["allowedOperations"]
        assert any(n["recordId"] == pid for n in _notes(ctx, "SI1", "permit_approval_needed"))
        move(ctx, p, "authorize", "SI1")
        d = ok(ctx.get("SO1", p))
        assert d["state"] == "submitted" and d["nextApproval"] == "site_safety_officer" and "authorize" in d["allowedOperations"]
        assert any(n["recordId"] == pid for n in _notes(ctx, "SO1", "permit_approval_needed"))
        move(ctx, p, "authorize", "SI1", 403)  # one person, one approval
        move(ctx, p, "authorize", "SO1")
        assert ok(ctx.get("OWN1", p))["state"] == "authorized"
        assert any(n["recordId"] == pid for n in _notes(ctx, "OWN1", "permit_approved"))
        move(ctx, p, "accept", "OWN1")
        move(ctx, p, "activate", "SO1")
        # an unsafe act: the head of the location stops the work; the reason and the person are on the record
        assert ctx.post("W1", p + "/transition/suspend", {"version": ok(ctx.get("SO1", p))["version"], "reason": "x"}).status_code == 403
        move(ctx, p, "suspend", "SI1", 400, reason=" ")
        move(ctx, p, "suspend", "SI1", reason="Welding without a fire watch")
        d = ok(ctx.get("SO1", p))
        stop = d["events"][-1]
        assert d["state"] == "suspended" and stop["operation"] == "suspend" and stop["detail"]["reason"] == "Welding without a fire watch"
        assert stop["detail"]["by"] == "Site Incharge One" and d["names"][stop["actor_id"]] == "Site Incharge One"
        assert any(n["recordId"] == pid for n in _notes(ctx, "OWN1", "permit_suspend"))
        assert any(n["recordId"] == pid for n in _notes(ctx, "OWN2", "permit_suspend"))  # the crew is told too
        # a permit from the Mechanical department goes to its own head, or the plant head; cancelled before start with a reason
        b = {"templateId": tid, "clientId": str(uuid4()), "job": job(ctx, crew=[ctx.ids["own3"], ctx.ids["own2"]], areaId=ctx.ids["areaA2"])}
        p2 = BASE + "/" + ok(ctx.post("OWN3", BASE, b))["id"]
        move(ctx, p2, "submit", "OWN3")
        assert "authorize" in ok(ctx.get("DH1", p2))["allowedOperations"]
        assert "authorize" in ok(ctx.get("SH1", p2))["allowedOperations"]  # the plant head may always give it
        move(ctx, p2, "authorize", "DH1")
        move(ctx, p2, "cancel", "DH1", 400, reason="")
        move(ctx, p2, "cancel", "DH1", reason="Job postponed, crane not available")
        d2 = ok(ctx.get("OWN3", p2))
        assert d2["state"] == "cancelled" and d2["events"][-1]["detail"]["by"] == "Department Head One"
        assert d2["events"][-1]["detail"]["reason"] == "Job postponed, crane not available"
    finally:
        # other tests use this site without named approvers
        for x in (site_wide, dept):
            ok(ctx.post("SH1", f"{BASE}/approvers/{x}/end", {}))
    assert ok(ctx.get("SH1", BASE + f"/approvers/{a}"))["approvers"] == []
    # with nobody named, a new permit goes straight to the safety officer as before
    p3 = new(ctx, tid, job(ctx, areaId=ctx.ids["areaA2"]))
    move(ctx, p3, "submit", "OWN1")
    assert ok(ctx.get("SO1", p3))["approvalChain"] == ["site_safety_officer"]
    move(ctx, p3, "cancel", "SO1", reason="Test clean-up")


def test_checklists_are_filled_in_by_safety_officers_and_their_points_are_tagged(ctx):
    a = ctx.ids["siteA"]
    start = {"templateVersionId": ctx.ids["t1Version"], "siteId": a, "areaId": ctx.ids["areaA1"], "header": {}, "startedAt": now_iso()}
    for who in ("W1", "OWN1", "DH1", "SI1", "VER1"):
        r = ctx.post(who, "/api/v1/inspections/runs", {**start, "clientUuid": str(uuid4())})
        assert r.status_code == 403, (who, r.text)
    r = ctx.post("SO1", "/api/v1/inspections/runs", {**start, "clientUuid": str(uuid4())})
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    # the officer posts a point found during that checklist; the tag and the checklist number travel with it
    point = ctx.create_obs("SO1", origin="checklist", originRunId=run_id, description="Guard missing on conveyor tail drum")
    assert point["origin"] == "checklist"
    d = ctx.get("SO1", f"/api/v1/observations/{point['id']}").json()
    assert d["originRunId"] == run_id and d["originRunCaseNo"] == r.json()["caseNo"]


def made(r):
    assert r.status_code == 201, r.text[:400]
    return r.json()


def _audit(ctx, who, aid):
    return ok(ctx.get(who, f"/api/v1/safety-audits/{aid}"))


def test_safety_audit_from_assignment_to_closure(ctx):
    import base64
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from conftest import PHOTO
    a, mech = ctx.ids["siteA"], ctx.ids["deptMech"]
    base = "/api/v1/safety-audits"
    india = datetime.now(ZoneInfo("Asia/Kolkata")).date()  # the server's day is India's day
    today, later = india.isoformat(), (india + timedelta(days=7)).isoformat()
    new = {"clientId": str(uuid4()), "siteId": a, "title": "Quarterly safety audit, press shop", "scope": "Press shop and stores", "auditOn": today, "auditorId": ctx.ids["sob"]}
    # only the EHS Head assigns; the auditor is a safety officer, here from another site
    for who in ("SO1", "SH1", "CEO", "HOSO"):
        assert ctx.post(who, base, new).status_code == 403
    assert ctx.post("HSE", base, {**new, "clientId": str(uuid4()), "auditorId": ctx.ids["own1"]}).status_code == 400
    assert ctx.post("HSE", base, {**new, "clientId": str(uuid4()), "auditOn": "2020-01-01"}).status_code == 400
    setup = ok(ctx.get("HSE", base + "/setup"))
    assert setup["canAssign"] and "Officer B" in [x["name"] for x in setup["auditors"]] and ok(ctx.get("SO1", base + "/setup"))["canAssign"] is False
    r = ctx.post("HSE", base, new)
    assert r.status_code == 201, r.text
    aid, case = r.json()["id"], r.json()["case_no"]
    assert ctx.post("HSE", base, new).json()["id"] == aid  # the same request twice makes one audit
    assert any(n["recordId"] == aid for n in _notes(ctx, "SOB", "saudit_assigned"))
    assert any(n["recordId"] == aid for n in _notes(ctx, "SO1", "saudit_planned"))
    # an audit for a later date: no points before the day
    future = ctx.post("HSE", base, {**new, "clientId": str(uuid4()), "auditOn": later}).json()
    point = {"clientId": str(uuid4()), "description": "Emergency stop on press 3 does not latch", "recommendation": "Replace the switch and test weekly",
             "band": "high", "areaId": ctx.ids["areaA1"], "location": "Press 3"}
    assert ctx.post("SOB", f"{base}/{future['id']}/points", point).status_code == 409
    assert _audit(ctx, "SOB", future["id"])["recordFrom"] == later
    ok(ctx.post("HSE", f"{base}/{future['id']}/cancel", {"revision": _audit(ctx, "HSE", future["id"])["revision"], "reason": "Shutdown moved"}))
    # the auditor records the points of this audit; nobody else can
    assert ctx.post("SO1", f"{base}/{aid}/points", point).status_code == 403
    assert ctx.post("HSE", f"{base}/{aid}/points", point).status_code == 403
    assert ctx.post("SOB", f"{base}/{aid}/points", {**point, "areaId": ctx.ids["areaB1"]}).status_code == 400  # an area of another site
    photo = {"name": "press3.jpg", "content": base64.b64encode(PHOTO).decode()}
    d = ctx.post("SOB", f"{base}/{aid}/points", {**point, "photo": photo})
    assert d.status_code == 201 and d.json()["status"] == "in_progress"
    p1 = d.json()["points"][0]
    assert p1["number"] == 1 and p1["photo_name"] == "press3.jpg"
    assert ctx.get("SOB", f"{base}/{aid}/points/{p1['id']}/photo").content == PHOTO
    d = made(ctx.post("SOB", f"{base}/{aid}/points", {"clientId": str(uuid4()), "description": "Housekeeping poor near stores rack B", "band": "low"}))
    p2 = d["points"][1]
    d = made(ctx.post("SOB", f"{base}/{aid}/points", {"clientId": str(uuid4()), "description": "Fire extinguisher blocked at gate 2", "band": "moderate"}))
    p3 = d["points"][2]
    d = ok(ctx.put("SOB", f"{base}/{aid}/points/{p3['id']}", {"description": "Fire extinguisher blocked by pallets at gate 2", "band": "moderate", "location": "Gate 2"}))
    assert d["points"][2]["description"].endswith("pallets at gate 2")
    # the site knows an audit is planned and sees no points; it is not among the common observations
    site_view = _audit(ctx, "SO1", aid)
    assert site_view["pointsHidden"] is True and site_view["points"] == [] and site_view["events"] == []
    assert ctx.get("SO1", f"{base}/{aid}/points/{p1['id']}/photo").status_code == 404
    listed = next(x for x in ok(ctx.get("DH1", base))["audits"] if x["id"] == aid)
    assert listed["points"] is None and listed["status"] == "in_progress"
    assert ctx.get("W1", f"{base}/{aid}").status_code == 404
    assert not [p for p in ctx.get("DH1", f"/api/v1/site-group?siteId={a}").json()["posts"] if "press 3" in p["description"]]
    # sent to the EHS Head; closed for further points
    assert ctx.post("SO1", f"{base}/{aid}/submit", {"revision": d["revision"]}).status_code == 403
    d = ok(ctx.post("SOB", f"{base}/{aid}/submit", {"revision": d["revision"], "summary": "Three points, one high."}))
    assert d["status"] == "submitted" and d["canRecord"] is False
    assert ctx.post("SOB", f"{base}/{aid}/points", {**point, "clientId": str(uuid4())}).status_code == 409
    assert any(n["recordId"] == aid for n in _notes(ctx, "HSE", "saudit_submitted"))
    # the review: return once for a missing detail, then drop one point with a reason and share the rest
    h = _audit(ctx, "HSE", aid)
    assert h["canReview"] and {x["name"] for x in h["people"]} >= {"Owner One", "Owner Three", "Department Head One"} and "Officer B" not in {x["name"] for x in h["people"]}
    assert ctx.post("SO1", f"{base}/{aid}/return", {"revision": h["revision"], "reason": "x y z"}).status_code == 403
    h = ok(ctx.post("HSE", f"{base}/{aid}/return", {"revision": h["revision"], "reason": "Add the rack number to point 2"}))
    assert h["status"] == "returned" and any(n["recordId"] == aid for n in _notes(ctx, "SOB", "saudit_returned"))
    d = ok(ctx.put("SOB", f"{base}/{aid}/points/{p2['id']}", {"description": "Housekeeping poor near stores rack B-14", "band": "low"}))
    d = ok(ctx.post("SOB", f"{base}/{aid}/submit", {"revision": d["revision"], "summary": "Three points, one high."}))
    h = ok(ctx.post("HSE", f"{base}/{aid}/points/{p2['id']}/drop", {"revision": d["revision"], "reason": "Already covered by the 5S plan"}))
    give = lambda p, owner, **kw: {"id": p["id"], "ownerUserId": ctx.ids[owner], "dueOn": later, **kw}
    assert ctx.post("HSE", f"{base}/{aid}/share", {"revision": h["revision"], "points": [give(p1, "own1")]}).status_code == 400  # point 3 has nobody
    assert ctx.post("HSE", f"{base}/{aid}/share", {"revision": h["revision"], "points": [give(p1, "sob"), give(p3, "own3")]}).status_code == 400
    assert ctx.post("HSE", f"{base}/{aid}/share", {"revision": h["revision"], "points": [give(p1, "own1", dueOn="2020-01-01"), give(p3, "own3")]}).status_code == 400
    assert ctx.post("SO1", f"{base}/{aid}/share", {"revision": h["revision"], "points": [give(p1, "own1"), give(p3, "own3")]}).status_code == 403
    h = ok(ctx.post("HSE", f"{base}/{aid}/share", {"revision": h["revision"], "reviewNote": "Close point 1 first.", "points": [give(p1, "own1", departmentId=mech), give(p3, "own3")]}))
    assert h["status"] == "shared" and h["counts"] == {"points": 2, "open": 2, "closed": 0}
    # now the site's audit group reads it, with who is responsible and by when; the dropped point stays with the EHS Head
    for who in ("SO1", "SH1", "DH1", "SI1", "OWN1", "CEO", "HOSO"):
        v = _audit(ctx, who, aid)
        assert v["pointsHidden"] is False and [p["number"] for p in v["points"] if p["status"] != "dropped"] == [1, 3], who
    v = _audit(ctx, "DH1", aid)
    assert [p["number"] for p in v["points"]] == [1, 3] and v["points"][0]["owner_name"] == "Owner One" and v["points"][0]["department_id"] == mech
    assert len(_audit(ctx, "HSE", aid)["points"]) == 3
    assert any(n["recordId"] == aid for n in _notes(ctx, "SO1", "saudit_shared")) and any(n["recordId"] == aid for n in _notes(ctx, "DH1", "saudit_shared"))
    act1, act3 = v["points"][0]["action_id"], v["points"][1]["action_id"]
    one = ctx.get("OWN1", f"/api/v1/actions/{act1}").json()
    assert one["sourceType"] == "safety_audit_point" and one["sourceCaseNo"] == f"{case} / 1" and one["safetyAuditId"] == aid and one["dueAt"].startswith(later)
    # points are closed like any action: the responsible person, then a safety officer of the site
    assert ctx.complete(act1, who="OWN1").status_code == 200 and ctx.verify(act1, "DH1").status_code == 403
    assert ctx.verify(act1, "SO1").status_code == 200
    v = _audit(ctx, "SH1", aid)
    assert v["status"] == "shared" and v["counts"] == {"points": 2, "open": 1, "closed": 1} and v["points"][0]["closure_approved_by"] == "Officer One"
    assert ctx.complete(act3, who="OWN3").status_code == 200 and ctx.verify(act3, "SO2").status_code == 200
    v = _audit(ctx, "SH1", aid)
    assert v["status"] == "closed" and v["closed_at"] and any(n["recordId"] == aid for n in _notes(ctx, "HSE", "saudit_closed"))
    # reports
    r = ctx.get("DH1", f"{base}/{aid}/report.csv")
    assert r.status_code == 200 and "Emergency stop on press 3" in r.text and "Housekeeping" not in r.text and "Officer One" in r.text
    r = ctx.get("HSE", f"{base}?export=csv&siteId={a}")
    assert r.status_code == 200 and case in r.text
    # the generic action form cannot be used to attach work to an audit point
    body = {"clientUuid": str(uuid4()), "siteId": a, "title": "x", "ownerUserId": ctx.ids["own1"], "band": "low", "sourceType": "safety_audit_point",
            "sourceId": p1["id"], "capturedAt": now_iso()}
    assert ctx.post("SO1", "/api/v1/actions", body).status_code in (400, 422)


def test_site_dashboard_and_ehs_head_dashboard(ctx):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    today, week_ago = day.isoformat(), (day - timedelta(days=6)).isoformat()
    base = "/api/v1/overview"
    # something fresh in today's figures: a general report waiting for the officer, and a safety-walk point approved by SO2
    waiting = ctx.create_obs("W2", description="Dashboard check: spill kit empty", area="areaA2")
    walk = ctx.create_obs("SO2", origin="safety_walk", description="Dashboard check: ladder not tied", area="areaA2")
    ctx.triage_assign(walk["id"], "SO2", owner="own3")
    # the site dashboard, for one day
    d = ok(ctx.get("SO1", f"{base}?siteId={a}&from={today}&to={today}"))
    t = d["totals"]
    assert d["wide"] is False and [s["code"] for s in d["sites"]] == ["TN1"] and len(d["bySite"]) == 1
    cases = {o["case_no"]: o for o in d["observations"]}
    assert cases[waiting["caseNo"]]["state"] == "new" and cases[walk["caseNo"]]["state"] == "open"
    assert cases[walk["caseNo"]]["owner_name"] == "Owner Three" and cases[walk["caseNo"]]["officer"] == "Officer Two"
    assert t["observations"]["raised"] == len(d["observations"]) >= 2 and t["observations"]["closed"] >= 1 and t["safetyWalks"]["points"] >= 2
    assert t["permits"]["requested"] >= 3 and t["permits"]["stopped"] >= 2  # the permits of the approver test: one suspended, cancelled ones
    stopped = next(p for p in d["permits"] if p["state"] == "suspended")
    assert stopped["stopped_by"] == "Site Incharge One" and stopped["stop_reason"] == "Welding without a fire watch" and "Site Incharge One" in stopped["approved_by"]
    assert t["inspections"]["inProgress"] >= 1 and any(r["points"] == 1 for r in d["inspections"])
    assert t["audits"]["held"] >= 1 and t["audits"]["closedPoints"] >= 2
    assert "reporterName" not in str(d) and "Worker Two" not in str(d)
    # filters: location, safety officer, open or closed
    by_area = ok(ctx.get("SO1", f"{base}?siteId={a}&from={today}&to={today}&areaId={ctx.ids['areaA2']}"))["observations"]
    assert {waiting["caseNo"], walk["caseNo"]} <= {o["case_no"] for o in by_area} and all(o["area_id"] == ctx.ids["areaA2"] for o in by_area)
    by_officer = ok(ctx.get("HSE", f"{base}?from={today}&to={today}&officerId={ctx.ids['so2']}"))["observations"]
    assert walk["caseNo"] in [o["case_no"] for o in by_officer] and waiting["caseNo"] not in [o["case_no"] for o in by_officer]
    closed = ok(ctx.get("HSE", f"{base}?from={week_ago}&to={today}&state=closed"))["observations"]
    assert closed and all(o["state"] == "closed" for o in closed)
    opened = ok(ctx.get("HSE", f"{base}?from={week_ago}&to={today}&state=open"))["observations"]
    assert opened and all(o["state"] != "closed" for o in opened)
    assert ok(ctx.get("SO1", f"{base}?siteId={a}&from=2020-01-01&to=2020-01-07"))["totals"]["observations"]["raised"] == 0
    assert ctx.get("SO1", f"{base}?siteId={a}&from=2020-01-01&to={today}").status_code == 400  # more than 13 months
    # the EHS Head sees every site side by side; so do the CEO and the head-office safety officer
    for who in ("HSE", "CEO", "HOSO"):
        w = ok(ctx.get(who, f"{base}?from={week_ago}&to={today}"))
        assert w["wide"] is True and {"TN1", "TN2"} <= {s["code"] for s in w["bySite"]} and "Officer B" in [o["name"] for o in w["officers"]]
        assert sum(s["observations"]["raised"] for s in w["bySite"]) == w["totals"]["observations"]["raised"]
    # a site officer cannot ask for another site; a worker has no dashboard
    assert ctx.get("SO1", f"{base}?siteId={b}&from={today}&to={today}").status_code == 404
    assert ctx.get("W1", f"{base}?from={today}&to={today}").status_code == 404
    # the site group sees its site's dashboard, with only the points the safety officer has posted
    g = ok(ctx.get("DH1", f"{base}?siteId={a}&from={today}&to={today}"))
    seen = [o["case_no"] for o in g["observations"]]
    assert walk["caseNo"] in seen and waiting["caseNo"] not in seen
    # the day's reports as files
    for what, needle in (("observations", walk["caseNo"]), ("permits", "Welding without a fire watch"), ("inspections", "TN1-INS"), ("audits", "TN1-SAU"),
                         ("audit_points", "Emergency stop on press 3")):
        r = ctx.get("SO1", f"{base}/report.csv?what={what}&siteId={a}&from={today}&to={today}")
        assert r.status_code == 200 and needle in r.text, (what, r.text[:300])
    assert "Worker" not in ctx.get("SO1", f"{base}/report.csv?what=observations&siteId={a}&from={today}&to={today}").text
    assert ctx.get("SO1", f"{base}/report.csv?what=observations&siteId={b}&from={today}&to={today}").status_code == 404
    assert ctx.get("CEO", f"{base}/report.csv?what=observations&from={today}&to={today}").status_code == 200  # reading is not changing
