import base64
import uuid
from datetime import date, timedelta
from conftest import PHOTO, PHOTO2, run


def test_certificate_history_and_site_scope(ctx):
    aid = run(
        lambda c: c.fetchval(
            """insert into assets(org_id,site_id,asset_class,tag_no) values($1,$2,'machine','EX-PILOT') returning id""",
            uuid.UUID(ctx.ids["org"]),
            uuid.UUID(ctx.ids["siteA"]),
        )
    )
    url = "/api/v1/equipment/" + str(aid)
    rule = {"previousRevision": 0, "intervalDays": 28, "procedureRef": "Synthetic site procedure EQ-R3"}
    assert ctx.post("SO1", url + "/policy", rule).status_code == 403
    approved = ctx.post("SH1", url + "/policy", rule)
    assert approved.status_code == 200, approved.text
    assert ctx.post("SH1", url + "/policy", rule).status_code == 409
    certs = []
    for n, photo in enumerate([PHOTO, PHOTO2]):
        day = date.today() - timedelta(days=2 - n)
        record = ctx.get("SO1", url).json()
        form = {
            "assetVersion": record["version"],
            "policyId": approved.json()["id"],
            "clientId": str(uuid.uuid4()),
            "examinedOn": day.isoformat(),
            "condition": "out_of_service" if n == 0 else "serviceable",
            "finding": "Synthetic result",
            "examiner": "Test examiner",
            "certificateReference": "EQ-" + str(n),
            "certificate": {"name": "cert.jpg", "content": base64.b64encode(photo).decode()},
        }
        received = ctx.post("SO1", url + "/examinations", form)
        assert received.status_code == 200, received.text
        assert received.json()["next_due"] == (day + timedelta(days=28)).isoformat()
        assert ctx.post("SO1", url + "/examinations", form).json()["id"] == received.json()["id"]
        certs.append(url + "/examinations/" + received.json()["id"] + "/certificate")
    assert len(ctx.get("AUD-admin", url).json()["history"]) == 2
    assert (
        ctx.get("AUD-admin", certs[0]).content == PHOTO and ctx.get("AUD-admin", certs[1]).content == PHOTO2
    )
    assert ctx.get("SOB", certs[0]).status_code == 404
    assert "EX-PILOT" in ctx.get("SO1", "/api/v1/equipment?export=true").text
    assert "EX-PILOT" not in ctx.get("SOB", "/api/v1/equipment?export=true").text
