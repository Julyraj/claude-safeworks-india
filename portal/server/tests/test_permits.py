"""Synthetic procedure rules only. No operational categories or thresholds are enabled by migration."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
from conftest import run

BASE = "/api/v1/permits"


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def template(ctx, **options):
    site = ctx.ids["siteA"]
    rules = {
        "controls": ["Area checked"],
        "approvalRoles": ["site_safety_officer"],
        "performerRoles": ["action_owner"],
        "activationRoles": ["site_safety_officer"],
        **options,
    }
    category = "test-" + str(uuid4())[:8]
    draft = ok(
        ctx.post(
            "SO1",
            BASE + "/templates",
            {
                "siteId": site,
                "category": category,
                "title": "Synthetic " + category,
                "procedureRef": "Pilot example rev 1",
                "config": rules,
            },
        )
    )
    assert ctx.post("SO1", BASE + "/templates/" + draft["id"] + "/approve", {}).status_code == 403
    ok(ctx.post("SH1", BASE + "/templates/" + draft["id"] + "/approve", {}))
    return draft["id"], category


def job(ctx, **options):
    now = datetime.now(timezone.utc)
    return {
        "scope": "Isolated pilot job",
        "areaId": ctx.ids["areaA1"],
        "contractorId": ctx.ids["own"],
        "crew": [ctx.ids["own1"], ctx.ids["own2"]],
        "validFrom": (now - timedelta(hours=1)).isoformat(),
        "validUntil": (now + timedelta(hours=3)).isoformat(),
        "riskAssessment": "JSA example 1",
        "controls": {"Area checked": True},
        "publicConditions": "Follow the posted site instruction",
        **options,
    }


def new(ctx, tid, payload):
    b = {"templateId": tid, "clientId": str(uuid4()), "job": payload}
    p = ok(ctx.post("OWN1", BASE, b))["id"]
    assert ok(ctx.post("OWN1", BASE, b))["id"] == p
    return BASE + "/" + p


def move(ctx, p, op, who, code=200, **extra):
    version = ok(ctx.get(who, p))["version"]
    r = ctx.post(who, p + "/transition/" + op, {"version": version, "reason": "Synthetic record", **extra})
    assert r.status_code == code, (op, r.text)
    return r.json()


def test_permit_revision_stale_handover_and_public_scope(ctx):
    tid, _ = template(ctx)
    payload = job(ctx, controls={})
    p = new(ctx, tid, payload)
    assert ctx.get("SOB", p).status_code == 404
    move(ctx, p, "submit", "OWN1")
    move(ctx, p, "authorize", "SO1", 409)
    version = ok(ctx.get("SO1", p))["version"]
    previous = ok(ctx.get("SO1", "/api/v1/me"))
    try:
        for lang, word in [("hi", "नियंत्रण"), ("ta", "கட்டுப்பாடு"), ("kn", "ನಿಯಂತ್ರಣ")]:
            ok(ctx.put("SO1", "/api/v1/me/preferences", {**previous["preferences"], "language": lang}))
            response = ctx.post("SO1", p + "/transition/authorize", {"version": version})
            assert response.status_code == 409 and word in response.json()["error"]
    finally:
        ok(
            ctx.put(
                "SO1", "/api/v1/me/preferences", {**previous["preferences"], "language": previous["language"]}
            )
        )
    move(ctx, p, "return", "SO1")
    payload["controls"] = {"Area checked": True}
    rev = ok(ctx.put("OWN1", p + "/job", {"version": ok(ctx.get("OWN1", p))["version"], "job": payload}))[
        "revision"
    ]
    move(ctx, p, "submit", "OWN1")
    move(ctx, p, "authorize", "SO1")
    edited = {**payload, "scope": "New scope"}
    ok(ctx.put("OWN1", p + "/job", {"version": ok(ctx.get("OWN1", p))["version"], "job": edited}))
    move(ctx, p, "accept", "OWN1", 409)
    for op, who in [
        ("submit", "OWN1"),
        ("authorize", "SO1"),
        ("accept", "OWN1"),
        ("activate", "SO1"),
        ("handover", "OWN1"),
    ]:
        move(ctx, p, op, who, **({"incomingId": ctx.ids["own2"]} if op == "handover" else {}))
    move(ctx, p, "accept_handover", "OWN2")
    active = ok(ctx.get("SO1", p))
    assert active["responsible_id"] == ctx.ids["own2"]
    pub = "/api/v1/public/permit-status/" + active["public_token"]
    public = ctx.client.get(pub)
    assert public.headers["cache-control"] == "no-store" and public.json()["state"] == "active"
    assert set(public.json()) == {
        "case_no",
        "revision",
        "state",
        "valid_from",
        "valid_until",
        "conditions",
        "location",
        "checkedAt",
    }
    move(ctx, p, "suspend", "SO1")
    assert ctx.post("SO1", p + "/transition/activate", {"version": active["version"]}).status_code == 409
    move(ctx, p, "activate", "SO1", 409)
    move(ctx, p, "revalidate", "OWN2")
    assert ok(ctx.get("SO1", p))["state"] == "draft"
    copy = ok(ctx.get("AUD-admin", p + "/revisions/" + str(rev)))
    assert (
        copy["payload"]["scope"] == payload["scope"] and len(copy["approvals"]) == 1 and copy["generatedAt"]
    )


def test_shared_isolation_conflict_expiry(ctx):
    tid, category = template(ctx, isolationRequired=True)
    other, _ = template(ctx, incompatibleCategories=[category])
    iso = ok(
        ctx.post(
            "SO1",
            BASE + "/isolations",
            {"siteId": ctx.ids["siteA"], "tag": str(uuid4()), "record": "Synthetic isolation"},
        )
    )["id"]
    a, b = [new(ctx, tid, job(ctx, isolationIds=[iso])) for _ in range(2)]
    blocked = new(ctx, other, job(ctx))
    for p in [a, b, blocked]:
        for op, who in [("submit", "OWN1"), ("authorize", "SO1"), ("accept", "OWN1")]:
            move(ctx, p, op, who)
    move(ctx, a, "activate", "SO1")
    move(ctx, b, "activate", "SO1")
    move(ctx, blocked, "activate", "SO1", 409)

    def release():
        return ctx.post(
            "SH1", BASE + "/isolations/" + iso + "/release", {"record": "Synthetic handback confirmed"}
        )

    move(ctx, a, "hand_back", "OWN1")
    move(ctx, a, "close", "SO1")
    holds = ok(ctx.get("AUD-admin", BASE + "/site-registry/" + ctx.ids["siteA"] + "/isolations"))
    assert any("PTW" in (r["dependent_permits"] or "") for r in holds["rows"])
    assert (
        ctx.get("W1", BASE + "/site-registry/" + ctx.ids["siteA"] + "/isolations?export=true").status_code
        == 403
    )
    assert release().status_code == 409

    async def age(c):
        await c.execute(
            "update work_permits set valid_from=now()-interval '2 hours',valid_until=now()-interval '1 hour' where id=$1",
            b.split("/")[-1],
        )

    run(age)
    assert ok(ctx.get("SO1", b))["state"] == "expired"
    move(ctx, b, "activate", "SO1", 409)
    assert release().status_code == 409
    move(ctx, b, "hand_back", "OWN1")
    move(ctx, b, "close", "SO1")
    ok(release())
    move(ctx, blocked, "activate", "SO1")
    move(ctx, blocked, "hand_back", "OWN1")
    move(ctx, blocked, "close", "SO1")


def test_gas_evidence_and_competency_rechecked_on_activation(ctx):
    tid, _ = template(
        ctx,
        requiredSkills=["Demo crew"],
        gasTests=[
            {
                "name": "Synthetic signal",
                "unit": "test units",
                "minimum": 4,
                "maximum": 8,
                "intervalMinutes": 10,
                "testerSkill": "Demo tester",
            }
        ],
    )

    def grant(who, skill):
        ok(
            ctx.post(
                "SH1",
                BASE + "/competencies",
                {
                    "siteId": ctx.ids["siteA"],
                    "personId": ctx.ids[who],
                    "skill": skill,
                    "evidenceRef": "Controlled synthetic training record",
                    "validUntil": (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat(),
                },
            )
        )

    grant("own1", "Demo crew")
    grant("so2", "Demo tester")
    roster = ctx.get("AUD-admin", BASE + "/site-registry/" + ctx.ids["siteA"] + "/competencies?export=true")
    assert roster.status_code == 200 and "Demo tester" in roster.text
    reading = {
        "name": "Synthetic signal",
        "unit": "test units",
        "value": 6,
        "takenAt": datetime.now(timezone.utc).isoformat(),
        "testerId": ctx.ids["so2"],
        "instrument": "Training instrument 1",
    }
    p = new(ctx, tid, job(ctx, gas=[reading]))
    move(ctx, p, "submit", "OWN1")
    move(ctx, p, "authorize", "SO1", 409)
    grant("own2", "Demo crew")
    move(ctx, p, "authorize", "SO1")
    move(ctx, p, "accept", "OWN1")

    async def expire_skill(c):
        await c.execute(
            "update site_competencies set valid_until=current_date-1 where person_id=$1 and skill='Demo tester'",
            ctx.ids["so2"],
        )

    run(expire_skill)
    move(ctx, p, "activate", "SO1", 409)


def test_simultaneous_starts_and_immutable_evidence(ctx):
    import base64
    from concurrent.futures import ThreadPoolExecutor
    from conftest import PHOTO
    from safeworks.jobs import expire_permits
    from conftest import run_job

    tid, cat = template(ctx, evidenceControls=["Area checked"])
    other, _ = template(ctx, incompatibleCategories=[cat])
    proof = ok(
        ctx.post(
            "OWN1",
            BASE + "/evidence",
            {
                "siteId": ctx.ids["siteA"],
                "file": {"name": "test.jpg", "content": base64.b64encode(PHOTO).decode()},
            },
        )
    )
    a = new(ctx, tid, job(ctx, evidenceRefs={"Area checked": proof["id"]}))
    b = new(ctx, other, job(ctx))
    for p in [a, b]:
        for op, who in [("submit", "OWN1"), ("authorize", "SO1"), ("accept", "OWN1")]:
            move(ctx, p, op, who)

    def start(p):
        return ctx.post(
            "SO1", p + "/transition/activate", {"version": ok(ctx.get("SO1", p))["version"]}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(start, [a, b])) == [200, 409]
    assert ctx.get("AUD-admin", a + "/evidence/" + proof["id"]).content == PHOTO
    assert ctx.get("W1", a + "/evidence/" + proof["id"]).status_code == 403
    assert ok(ctx.get("W1", a))["publicOnly"] is True
    run(
        lambda c: c.execute(
            "update work_permits set valid_from=now()-interval '3 hours',valid_until=now()-interval '2 hours' where id=any($1::uuid[])",
            [a.split("/")[-1], b.split("/")[-1]],
        )
    )
    run_job(ctx, expire_permits)
    assert ok(ctx.get("SO1", a))["events"][-1]["operation"] == "expire"
    assert ok(ctx.get("SO1", b))["state"] == "expired"
