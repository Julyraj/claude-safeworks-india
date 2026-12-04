import base64
import uuid
from datetime import datetime, timedelta, timezone
from conftest import PHOTO, run
from test_investigations import escalate
from test_permits import ok


def test_site_form_and_signed_report(ctx):
    site = ctx.ids["siteA"]
    form = {
        "siteId": site,
        "kind": "jsa",
        "title": "Synthetic JSA",
        "procedureRef": "Pilot JSA rev 1",
        "fields": [
            {"label": "Task", "kind": "text", "required": True},
            {"label": "Persons", "kind": "number", "required": True},
        ],
        "signers": ["verifier", "site_head"],
    }
    tid = ok(ctx.post("SO1", "/api/v1/site-forms/templates", form))["id"]
    assert ctx.post("SO1", "/api/v1/site-forms/templates/" + tid + "/approve", {}).status_code == 403
    entry = {
        "clientId": str(uuid.uuid4()),
        "templateId": tid,
        "answers": {"Task": "Synthetic task", "Persons": "2"},
        "evidence": {"name": "synthetic.jpg", "content": base64.b64encode(PHOTO).decode()},
    }
    assert ctx.post("W1", "/api/v1/site-forms", entry).status_code == 409
    ok(ctx.post("SH1", "/api/v1/site-forms/templates/" + tid + "/approve", {}))
    assert (
        ctx.post("W1", "/api/v1/site-forms", {**entry, "answers": {"Task": "Synthetic task"}}).status_code
        == 400
    )
    r = ok(ctx.post("W1", "/api/v1/site-forms", entry))
    p = "/api/v1/site-forms/" + r["id"]
    assert ok(ctx.post("W1", "/api/v1/site-forms", entry))["id"] == r["id"]
    for who in ["SOB", "W2"]:
        assert ctx.get(who, p + "/attachment").status_code == 404
    assert ctx.post("SH1", p + "/sign", {}).status_code == 403
    ok(ctx.post("VER1", p + "/sign", {}))
    ok(ctx.post("SH1", p + "/sign", {}))
    detail = ok(ctx.get("AUD-admin", p))
    assert (
        detail["state"] == "approved"
        and len(detail["signatures"]) == 2
        and ctx.get("AUD-admin", p + "/attachment").content == PHOTO
    )
    assert r["case_no"] in ctx.get("AUD-admin", "/api/v1/site-forms?siteId=" + site + "&export=true").text


def test_report_drilldown_and_frozen_revision(ctx):
    obs = ctx.create_obs()
    now = datetime.now(timezone.utc)
    filters = {
        "siteId": ctx.ids["siteA"],
        "start": (now - timedelta(days=1)).isoformat(),
        "end": (now + timedelta(days=1)).isoformat(),
    }
    route = "/api/v1/shift-reports"
    assert ctx.post("W1", route + "/preview", filters).status_code == 403
    assert ctx.post("SOB", route + "/preview", filters).status_code == 404
    assert ctx.post("AUD-admin", route, filters).status_code == 403
    saved = ok(ctx.post("SO1", route, filters))
    rid = route + "/" + saved["id"]
    old = ok(ctx.get("AUD-admin", rid))
    assert any(i["id"] == obs["id"] and i["metric"] == "triage" for i in old["snapshot"]["items"])
    ctx.triage_assign(obs["id"])
    assert not any(
        i["id"] == obs["id"] and i["metric"] == "triage"
        for i in ok(ctx.post("SO1", route + "/preview", filters))["items"]
    )
    new = ok(ctx.post("SO1", route, {**filters, "seriesId": saved["series_id"], "previousRevision": 1}))
    assert (
        new["revision"] == 2
        and ctx.post(
            "SO1", route, {**filters, "seriesId": saved["series_id"], "previousRevision": 1}
        ).status_code
        == 409
    )
    assert (
        ok(ctx.get("AUD-admin", rid)) == old
        and obs["caseNo"] in ctx.get("AUD-admin", rid + "?export=true").text
    )
    assert ctx.get("SOB", rid + "?export=true").status_code == 404
    ok(ctx.get("SO1", route + "/options/" + filters["siteId"]))


def test_toolbox_emergency_and_duplicate_correction(ctx):
    site = ctx.ids["siteA"]
    instruction = {
        "siteId": site,
        "procedureRef": "Synthetic emergency procedure 7",
        "instructions": {"en": "Pilot only: contact the designated site desk.", "ta": "சோதனைக்கான தள வழிமுறை."},
    }
    r = ok(ctx.post("SO1", "/api/v1/emergency", instruction))
    public = "/api/v1/public/qr/" + ctx.ids["qrTokenA1"]
    assert ctx.client.get(public).json()["emergency"] is None
    assert ctx.post("SO1", "/api/v1/emergency/" + r["id"] + "/approve", {}).status_code == 403
    ok(ctx.post("SH1", "/api/v1/emergency/" + r["id"] + "/approve", {}))
    assert ctx.client.get(public).json()["emergency"]["revision"] == r["revision"]
    profile = ok(ctx.get("W1", "/api/v1/me"))
    assert profile["approvedEmergencyInstructions"][site]["revision"] == r["revision"]
    assert all("emergency" not in editable for editable in profile["sites"])

    t = "/api/v1/toolbox"
    now = datetime.now(timezone.utc)
    session = ok(
        ctx.post(
            "SO1",
            t,
            {
                "siteId": site,
                "talk": ok(ctx.get("W1", t + "/topics"))[0],
                "location": "Pilot area",
                "startsAt": (now - timedelta(minutes=10)).isoformat(),
                "endsAt": (now + timedelta(minutes=10)).isoformat(),
            },
        )
    )
    q = t + "/attend/" + session["token"]
    p = t + "/" + session["id"]
    assert not ok(ctx.post("W1", q))["alreadyRecorded"] and ok(ctx.post("W1", q))["alreadyRecorded"]
    assert ctx.post("SOB", q).status_code == 404
    correction = {"personId": ctx.ids["w1"], "present": False, "reason": "Synthetic correction"}
    assert ctx.post("SO1", p + "/correct", correction).status_code == 403
    ok(ctx.post("SH1", p + "/correct", correction))
    assert not ok(ctx.post("W1", q))["present"]
    assert "token" not in ok(ctx.get("W2", p)) and ok(ctx.get("W2", p))["attendees"] == []
    assert (
        len(ok(ctx.get("AUD-admin", p))["attendees"]) == 1
        and "W1" in ctx.get("AUD-admin", p + "?export=true").text
    )


def test_recorded_submission_requires_receipt(ctx):
    _, url = escalate(ctx, event_type="injury")
    iid = url.split("/")[-1]

    async def fixture(c):
        return str(
            await c.fetchval(
                "update incident_notices set state='draft',rule_snapshot=$2::jsonb,drafted_by=$3 where incident_id=$1 and timer_rule_id is null returning id",
                iid,
                '{"fixture":"approved synthetic rule"}',
                ctx.ids["so1"],
            )
        )

    nid = run(fixture)
    p = "/api/v1/incident-notices/" + nid
    assert ctx.post("SO1", p + "/state/authorize", {"revision": 1}).status_code == 403
    ok(ctx.post("SH1", p + "/state/authorize", {"revision": 1}))
    assert (
        ctx.post("SO1", p + "/state/submit", {"revision": 2, "evidence": "Synthetic receipt"}).status_code
        == 400
    )
    proof = {"name": "authority-receipt.jpg", "content": base64.b64encode(PHOTO).decode()}
    ok(
        ctx.post(
            "SO1", p + "/state/submit", {"revision": 2, "evidence": "Pilot receipt 471", "document": proof}
        )
    )
    assert ctx.get("SO1", p + "/receipt/submit").content == PHOTO
    assert ctx.get("W1", p + "/receipt/submit").status_code in (403, 404)
    ok(
        ctx.post(
            "SH1",
            p + "/state/acknowledge",
            {"revision": 3, "evidence": "Pilot acknowledgement", "document": proof},
        )
    )


def test_controlled_documents_and_signed_jsa_pin(ctx):
    from test_permits import template, job, new

    sid = ctx.ids["siteA"]
    forms = "/api/v1/site-forms"

    def approve_template(kind):
        payload = {
            "siteId": sid,
            "kind": kind,
            "title": "Pilot " + kind,
            "procedureRef": "Local example",
            "libraryProcedureId": "ptw",
            "fields": [{"label": "Description", "kind": "text"}],
            "signers": ["site_head"],
        }
        tid = ok(ctx.post("SO1", forms + "/templates", payload))["id"]
        ok(ctx.post("SH1", forms + "/templates/" + tid + "/approve", {}))
        return tid

    tid = approve_template("sop")
    entries = []
    for doc in [1, 2]:
        data = {
            "templateId": tid,
            "clientId": str(uuid.uuid4()),
            "answers": {"Description": "Synthetic document " + str(doc)},
            "documentKey": "Pilot-SOP",
            "evidence": {
                "name": "pilot.pdf",
                "content": base64.b64encode(b"%PDF-1.4 pilot " + str(doc).encode()).decode(),
            },
        }
        entry = ok(ctx.post("SO1", forms, data))["id"]
        ok(ctx.post("SH1", forms + "/" + entry + "/sign", {}))
        entries.append(entry)
    first = ok(ctx.get("W2", forms + "/" + entries[0]))
    assert first["document_revision"] == 1 and first["currentDocumentRevision"] == 2
    assert first["library_snapshot"]["id"] == "ptw" and len(first["library_snapshot"]["sha256"]) == 64
    assert ctx.get("W2", forms + "/" + entries[0] + "/attachment").content.endswith(b"1")
    jsa = approve_template("jsa")
    record = ok(
        ctx.post(
            "SO1",
            forms,
            {"templateId": jsa, "clientId": str(uuid.uuid4()), "answers": {"Description": "Pilot JSA"}},
        )
    )["id"]
    permit, _ = template(ctx)
    payload = job(ctx, riskFormId=record, riskAssessment="Controlled JSA")
    assert (
        ctx.post(
            "OWN1", "/api/v1/permits", {"templateId": permit, "clientId": str(uuid.uuid4()), "job": payload}
        ).status_code
        == 400
    )
    ok(ctx.post("SH1", forms + "/" + record + "/sign", {}))
    p = new(ctx, permit, payload)
    assert (
        ok(ctx.get("OWN1", p))["payload"]["riskFormId"] == record
        and ok(ctx.get("OWN1", forms + "/" + record))["state"] == "approved"
    )
