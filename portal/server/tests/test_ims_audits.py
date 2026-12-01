"""Scenarios I and J: a worker's concern traced from an ISO control to its verified closure; an internal audit with a
finding closed by someone other than its owner; a management review whose decisions carry forward; a new edition of
a standard that opens a gap review while earlier audits keep their edition; and the site evidence pack."""
import uuid
from datetime import timedelta

from conftest import run
from safeworks import db

IMS = "/api/v1/ims"
AUD = "/api/v1/audits"
MRV = "/api/v1/management-reviews"
TODAY = db.to_date(db.local_date())  # the app's calendar (India time)


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def edition(ctx, standard, name):
    return ok(ctx.post("HSE", f"{IMS}/standards/{standard}/editions", {
        "edition": name, "publicationStatus": "published", "verification": "verified_secondary", "officialRef": "https://example.invalid/catalogue",
        "reviewerName": "Synthetic reviewer", "reviewedOn": TODAY.isoformat()}))["id"]


def control(ctx, edition_id, clause, process, owner, reviewer=None):
    return ok(ctx.post("SO1", IMS + "/controls", {
        "siteId": ctx.ids["siteA"], "editionId": edition_id, "clauseRef": clause, "summary": process + " is controlled", "process": process,
        "control": "Synthetic control for " + process, "expectedEvidence": "Records", "ownerUserId": ctx.ids[owner],
        "reviewerUserId": ctx.ids[reviewer] if reviewer else None}))["id"]


def test_concern_audit_review_transition_and_evidence_pack(ctx):
    a = ctx.ids["siteA"]
    std = ok(ctx.post("HSE", IMS + "/standards", {"code": "SYN-OHS", "title": "Synthetic OH&S management standard", "category": "standard"}))["id"]
    ed1 = edition(ctx, std, "1")
    adopt = lambda ed, **o: {"editionId": ed, "state": "adopted", "basis": "organisational", "reason": "Synthetic scope", "adoptedOn": TODAY.isoformat(), **o}
    first = ok(ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", adopt(ed1)))
    assert "gapReview" not in first  # nothing to carry over yet
    k1 = control(ctx, ed1, "8.1.2", "Machine safeguarding", "own1", "ver1")
    k2 = control(ctx, ed1, "9.2", "Internal audit", "own2")

    # ---------------------------------------------------------------- I. a worker's concern, traced from the control
    obs = ctx.create_obs("W1", description="Guard missing on the bar-bending machine")
    act = ctx.triage_assign(obs["id"], owner="own2")["actions"][0]["id"]
    assert ctx.complete(act, who="OWN2").status_code == 200 and ctx.verify(act, "VER1").status_code == 200
    assert ok(ctx.post("SO1", f"{IMS}/controls/{k1}/evidence", {"recordType": "observation", "caseNo": obs["caseNo"], "note": "Guarding concern"}))["linked"] is True
    seen = ok(ctx.get("AUD-admin", f"{IMS}/controls/{k1}"))
    link = seen["links"][0]
    assert (link["record_type"], link["label"], link["origin"]) == ("observation", obs["caseNo"], "manual")
    report = ok(ctx.get("AUD-admin", "/api/v1/observations/" + link["record_id"]))  # the record opens under its own rules
    assert report["status"] == "closed" and "Mid-rail fitted" in report["closureSummary"]
    assert ok(ctx.get("SO1", f"{IMS}/evidence?recordType=observation&recordId={obs['id']}"))[0]["id"] == k1  # and back from the record to the control

    # ---------------------------------------------------------------- the audit: independence, sampling, finding, report
    plan = {"clientId": str(uuid.uuid4()), "siteId": a, "title": "Synthetic internal audit", "scope": "Machine safeguarding and the audit process",
            "criteria": "SYN-OHS and site procedures", "plannedOn": TODAY.isoformat(), "leadAuditorId": ctx.ids["own1"], "controlIds": [k1, k2]}
    assert ctx.post("SO1", AUD, plan).status_code == 409  # OWN1 owns a control in scope
    assert ctx.post("SO1", AUD, {**plan, "leadAuditorId": ctx.ids["ver1"]}).status_code == 409  # so does its reviewer
    plan["leadAuditorId"] = ctx.ids["so2"]
    assert ctx.post("W1", AUD, plan).status_code == 403 and ctx.post("SOB", AUD, plan).status_code == 404
    made = ok(ctx.post("SO1", AUD, plan))
    assert ok(ctx.post("SO1", AUD, plan))["id"] == made["id"] and made["case_no"].startswith("TN1-AUD-")
    url = f"{AUD}/{made['id']}"
    rev = lambda: ok(ctx.get("SO2", url))["revision"]
    finding = {"clientId": str(uuid.uuid4()), "kind": "minor_nonconformity", "controlId": k2, "requirement": "Audits follow the yearly programme",
               "objectiveEvidence": "No programme for the current year was available", "ownerUserId": ctx.ids["own2"]}
    assert ctx.post("SO2", url + "/findings", {**finding, "revision": rev()}).status_code == 409  # not started
    assert ctx.post("SO1", url + "/start", {"revision": rev()}).status_code == 403  # only the lead auditor
    ok(ctx.post("SO2", url + "/start", {"revision": rev()}))
    ok(ctx.post("SO2", url + "/samples", {"revision": rev(), "controlId": k1, "sampled": "Guard checks for three machines and " + obs["caseNo"]}))
    meeting = lambda: {"revision": rev(), "meetingOn": TODAY.isoformat(), "attendees": "Site head, officers", "summary": "One minor nonconformity"}
    assert ctx.post("SO2", url + "/meeting", meeting()).status_code == 409  # a control is still unsampled
    ok(ctx.post("SO2", url + "/samples", {"revision": rev(), "controlId": k2, "sampled": "Audit programme folder"}))
    assert ctx.post("SO2", url + "/findings", {**finding, "revision": rev(), "ownerUserId": ctx.ids["so2"]}).status_code == 400
    assert ctx.post("SO2", url + "/findings", {**finding, "revision": 1}).status_code == 409  # stale tab
    audit = ok(ctx.post("SO2", url + "/findings", {**finding, "revision": rev()}))
    assert len(ok(ctx.post("SO2", url + "/findings", {**finding, "revision": rev()}))["findings"]) == 1  # a retry keeps the one finding
    fid = audit["findings"][0]["id"]
    furl = f"{AUD}/findings/{fid}"
    f = ok(ctx.get("OWN2", furl))  # the owner reaches it without being an officer
    assert f["reference"] == "SYN-OHS:1" and f["clause_ref"] == "9.2" and ctx.get("W1", furl).status_code == 404 and ctx.get("SOB", furl).status_code == 404
    assert ctx.post("OWN2", furl + "/answer", {"revision": f["revision"], "correction": "Programme issued"}).status_code == 400  # a nonconformity needs its cause
    f = ok(ctx.post("OWN2", furl + "/answer", {"revision": f["revision"], "correction": "Programme issued", "cause": "No one was assigned to plan audits"}))
    draft = {"clientUuid": str(uuid.uuid4()), "title": "Assign an audit programme owner", "actionType": "corrective", "controlLevel": "administrative",
             "ownerUserId": ctx.ids["own1"], "band": "moderate"}
    assert ctx.post("SO1", "/api/v1/actions", {**draft, "siteId": a, "sourceType": "audit_finding", "sourceId": fid}).status_code == 400
    f = ok(ctx.post("SO1", furl + "/actions", {"revision": f["revision"], "action": draft}))
    action = f["actions"][0]
    assert ctx.get("OWN1", f"/api/v1/actions/{action['id']}").json()["sourceCaseNo"] == f"{made['case_no']} / 1"
    closing = lambda: {"revision": ok(ctx.get("SO2", furl))["revision"], "note": "Programme and owner seen"}
    assert ctx.post("SO2", furl + "/close", closing()).status_code == 409  # the action is not verified
    assert ctx.complete(action["id"], who="OWN1").status_code == 200 and ctx.verify(action["id"], "VER1").status_code == 200
    assert ctx.post("OWN2", furl + "/close", closing()).status_code == 403  # never its owner
    assert ok(ctx.post("SO2", furl + "/close", closing()))["status"] == "closed"
    assert ok(ctx.post("SO2", furl + "/reopen", closing()))["reopen_count"] == 1
    assert ok(ctx.post("SH1", furl + "/close", closing()))["status"] == "closed"
    ok(ctx.post("SO2", url + "/meeting", meeting()))
    assert ctx.post("SO2", url + "/report", {"revision": rev()}).status_code == 403  # the lead auditor does not approve their own report
    reported = ok(ctx.post("SH1", url + "/report", {"revision": rev()}))
    assert reported["status"] == "reported" and [e["reference"] for e in reported["editions"]] == ["SYN-OHS:1"]
    assert made["case_no"] in ctx.get("AUD-admin", AUD + "?export=true").text and made["case_no"] not in ctx.get("SOB", AUD + "?export=true").text
    assert "No programme for the current year" in ctx.get("AUD-admin", AUD + "/findings?status=all&export=true").text

    # ---------------------------------------------------------------- management review: figures from the records, decisions with owners
    async def closed_exceedance(c):  # an exceedance found 40 days ago and since closed, at this site
        org, site, owner = uuid.UUID(ctx.ids["org"]), uuid.UUID(a), uuid.UUID(ctx.ids["own1"])
        plant = await c.fetchval("""insert into treatment_plants(org_id,site_id,kind,code,name,design_capacity_kld,owner_user_id,created_by)
                                    values($1,$2,'etp','MRV-ETP','Synthetic plant for the review',10,$3,$3) returning id""", org, site, owner)
        await c.execute("""insert into env_exceptions(org_id,site_id,plant_id,case_no,kind,detected_at,summary,owner_user_id,status,closed_at)
                           values($1,$2,$3,'TN1-ENV-MRV-00001','exceedance',now()-interval '40 days','Synthetic exceedance',$4,'closed',now()-interval '30 days')""",
                        org, site, plant, owner)

    run(closed_exceedance)
    review = {"clientId": str(uuid.uuid4()), "siteId": a, "periodFrom": (TODAY - timedelta(days=62)).isoformat(), "periodTo": TODAY.isoformat(),
              "heldOn": TODAY.isoformat(), "chairId": ctx.ids["own1"], "attendees": "Site head, HSE manager, officers, worker representative"}
    assert ctx.post("SO1", MRV, review).status_code == 400  # the chair is a site head or the HSE manager
    review["chairId"] = ctx.ids["sh1"]
    assert ctx.post("SO1", MRV, {**review, "heldOn": (TODAY + timedelta(days=1)).isoformat()}).status_code == 400
    mid = ok(ctx.post("SO1", MRV, review))["id"]
    murl = f"{MRV}/{mid}"
    m = ok(ctx.get("SO1", murl))
    assert [x["ref"] for x in m["inputs"]["audits"]["findings"]] == [f"{made['case_no']} / 1"] and m["inputs"]["audits"]["held"][0]["case_no"] == made["case_no"]
    old = next(x for x in m["inputs"]["environment"]["exceptions"] if x["case_no"] == "TN1-ENV-MRV-00001")
    assert old["kind"] == "exceedance" and old["status"] == "closed"  # an exceedance closed weeks ago is still an input to the review
    assert m["inputs"]["workerFeedback"]["reportsByType"]["unsafe_condition"] >= 1 and m["inputs"]["actions"]["verified_in_period"] >= 2
    assert ctx.post("SH1", murl + "/approve", {"revision": m["revision"]}).status_code == 409  # no decision yet
    decide = lambda text, owner, days: ctx.post("SO1", murl + "/decisions", {"revision": ok(ctx.get("SO1", murl))["revision"], "decision": text,
                                                                         "ownerUserId": ctx.ids[owner], "dueOn": (TODAY + timedelta(days=days)).isoformat()})
    assert decide("Too early", "own1", -1).status_code == 400
    ok(decide("Fund two machine guards for the bar-bending yard", "own1", 30))
    m = ok(decide("Train a second internal auditor", "own2", 60))
    assert ctx.post("SO1", murl + "/approve", {"revision": m["revision"]}).status_code == 403  # the chair approves
    m = ok(ctx.post("SH1", murl + "/approve", {"revision": m["revision"]}))
    assert m["status"] == "approved" and decide("Late", "own1", 10).status_code == 409
    one, two = m["decisions"]
    assert ctx.post("W1", f"{MRV}/decisions/{one['id']}/done", {"followUp": "x"}).status_code == 404
    ok(ctx.post("OWN1", f"{MRV}/decisions/{one['id']}/done", {"followUp": "Guards bought and fitted"}))
    nxt = ok(ctx.post("SO1", MRV, {**review, "clientId": str(uuid.uuid4())}))["id"]
    carried = ok(ctx.get("SO1", f"{MRV}/{nxt}"))["inputs"]["earlierDecisions"]
    assert [d["decision"] for d in carried] == ["Train a second internal auditor"]  # the open one comes back; the done one does not

    # ---------------------------------------------------------------- J. a revised standard: gap review; the audit keeps its edition
    ed2 = edition(ctx, std, "2")
    assert ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", adopt(ed2)).status_code == 400  # controls exist under edition 1: a date is needed
    second = ok(ctx.post("SH1", f"{IMS}/sites/{a}/adoptions", adopt(ed2, gapDueOn=(TODAY + timedelta(days=45)).isoformat())))
    gid = second["gapReview"]["id"]
    gap = ok(ctx.get("SO1", f"{IMS}/gap-reviews/{gid}"))
    assert (gap["from_reference"], gap["to_reference"]) == ("SYN-OHS:1", "SYN-OHS:2")
    assert [(i["clause_ref"], i["owner_user_id"], i["due_on"], i["outcome"]) for i in gap["items"]] == [
        ("8.1.2", ctx.ids["own1"], (TODAY + timedelta(days=45)).isoformat(), "pending"), ("9.2", ctx.ids["own2"], (TODAY + timedelta(days=45)).isoformat(), "pending")]
    kept = ok(ctx.get("AUD-admin", url))
    assert [e["reference"] for e in kept["editions"]] == ["SYN-OHS:1"] and kept["findings"][0]["reference"] == "SYN-OHS:1"
    assert ok(ctx.get("AUD-admin", url + "/report/1"))["snapshot"]["editions"][0]["reference"] == "SYN-OHS:1"
    line1, line2 = gap["items"]
    res = lambda who, item, **body: ctx.post(who, f"{IMS}/gap-reviews/items/{item}/resolve", body)
    assert res("W1", line1["id"], outcome="carried_over", note="x").status_code == 404
    assert res("OWN2", line1["id"], outcome="carried_over", note="x").status_code == 403  # OWN2 owns another line, not this one
    assert res("OWN1", line1["id"], outcome="revised", note="x").status_code == 400  # a revision needs its wording
    gap = ok(res("OWN1", line1["id"], outcome="carried_over", note="Requirement unchanged; clause renumbered", clauseRef="8.1.3"))  # the line's owner
    assert gap["items"][0]["canResolve"] is False and ctx.get("W1", f"{IMS}/gap-reviews/{gid}").status_code == 404
    assert ctx.post("SH1", f"{IMS}/gap-reviews/{gid}/close").status_code == 409  # a line is still pending
    gap = ok(res("SO1", line2["id"], outcome="not_applicable", note="Audit programme is run at company level from this edition"))
    gap = ok(ctx.post("SO1", f"{IMS}/gap-reviews/{gid}/items", {"clauseRef": "6.1.5", "summary": "Psychosocial risk is assessed", "ownerUserId": ctx.ids["own2"],
                                                                "dueOn": (TODAY + timedelta(days=45)).isoformat()}))
    new_line = next(i for i in gap["items"] if i["clause_ref"] == "6.1.5")
    assert res("SO1", new_line["id"], outcome="carried_over", note="x").status_code == 400  # a new requirement needs its control written
    gap = ok(res("SO1", new_line["id"], outcome="revised", note="New in this edition", control="Assess psychosocial risk in each job safety analysis"))
    assert sorted(i["outcome"] for i in gap["items"]) == ["carried_over", "new_control", "not_applicable"]
    assert ctx.post("SO1", f"{IMS}/gap-reviews/{gid}/close").status_code == 403
    assert ok(ctx.post("SH1", f"{IMS}/gap-reviews/{gid}/close"))["status"] == "closed"
    system = ok(ctx.get("AUD-admin", f"{IMS}/sites/{a}"))
    under2 = sorted(k["clause_ref"] for k in system["controls"] if k["reference"] == "SYN-OHS:2")
    assert under2 == ["6.1.5", "8.1.3"] and sum(1 for k in system["controls"] if k["reference"] == "SYN-OHS:1") == 2  # the earlier controls stay
    ok(ctx.post("SH1", f"{IMS}/adoptions/{first['id']}/retire", {"retiredOn": TODAY.isoformat(), "reason": "Moved to edition 2"}))
    assert [e["reference"] for e in ok(ctx.get("AUD-admin", url))["editions"]] == ["SYN-OHS:1"]  # retiring the edition changes nothing in the audit

    # ---------------------------------------------------------------- the evidence pack: one site, numbers and dates, nothing restricted
    other = ctx.create_obs("SOB", site="siteB", area="areaB1", description="Other site's record")
    pack = ctx.get("AUD-admin", f"{IMS}/sites/{a}/evidence-pack")
    assert pack.status_code == 200 and pack.headers["content-type"].startswith("text/html") and "evidence-pack-TN1" in pack.headers["content-disposition"]
    text = pack.text
    for expected in ("SYN-OHS:1", "SYN-OHS:2", made["case_no"], obs["caseNo"], "No programme for the current year", action["case_no"],
                     "Fund two machine guards", second["gapReview"]["case_no"], "Synthetic internal audit"):
        assert expected in text, expected
    assert other["caseNo"] not in text and "TN2-" not in text  # nothing from another site
    assert "Worker One" not in text and "Guard missing on the bar-bending machine" not in text  # a record is named by number, not by reporter or content
    assert ctx.get("SOB", f"{IMS}/sites/{a}/evidence-pack").status_code == 404 and ctx.get("W1", f"{IMS}/sites/{a}/evidence-pack").status_code == 404
    assert run(lambda c: c.fetchval("select count(*) from audit_log where record_type='evidence_pack' and action='export'")) == 1
