"""Main administrator and site administrators (owner request, 4 December 2026).

The cast, all synthetic:
  ADMIN   the main administrator: every site and plant
  Asha    site administrator of site A (TN1), named by the main administrator
  Bala    site administrator of site B (TN2)
  Manoj   a manager who works at both sites: Asha creates his account at A, Bala adds him at B by his employee code
  Kumar   a worker of site A only

What is checked: a site administrator adds and edits inside their own site and nowhere else; nobody at one site sees the
people or the roles of another; a person shared between sites keeps one account that neither site administrator can
reset; and the site administrator takes no safety decision.
"""
from __future__ import annotations

import uuid

import pyotp

from conftest import now_iso, run

NEW_PW = "Site-Admin-Pass-2026"


def _main_admin(ctx):
    if "ADMIN" not in ctx.tokens:
        from test_auth_scope import test_mfa_flow
        test_mfa_flow(ctx)


def _console_login(ctx, login: str, password: str) -> str:
    """Sign in to the console the way a new site administrator does: password, enrol the second step, set a password."""
    r = ctx.login(login, password, "admin")
    assert r.status_code == 200, r.text
    body = r.json()
    token = body["token"]
    if body.get("mfaRequired"):
        h = {"authorization": f"Bearer {token}"}
        secret = ctx.client.post("/api/v1/auth/mfa/enrol", headers=h).json()["secret"]
        r = ctx.client.post("/api/v1/auth/mfa/confirm", json={"code": pyotp.TOTP(secret).now()}, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        token = body["token"]
    if body.get("mustChangePassword"):
        r = ctx.client.post("/api/v1/auth/password", json={"current": password, "new": NEW_PW}, headers={"authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
    return token


def _cast(ctx) -> dict:
    """Creates the cast once per test session and returns their ids."""
    if "cast" in ctx.ids:
        return ctx.ids["cast"]
    _main_admin(ctx)
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    cast: dict = {}
    for who, code, name, site in (("ASHA", "SADM-A", "Asha Site Admin A", a), ("BALA", "SADM-B", "Bala Site Admin B", b)):
        r = ctx.post("ADMIN", "/api/v1/admin/users", {"name": name, "employeeCode": code, "roles": [{"siteId": site, "role": "site_admin"}]})
        assert r.status_code == 201, r.text
        cast[who] = r.json()["id"]
        first = ctx.login(code, r.json()["tempPassword"], "admin").json()
        assert first["mfaRequired"] is True  # a site administrator signs in with a second step, like the main administrator
        ctx.tokens[who] = _console_login(ctx, code, r.json()["tempPassword"])
    r = ctx.post("ASHA", "/api/v1/admin/users", {"name": "Manoj Manager", "employeeCode": "MGR-77", "roles": [{"siteId": a, "role": "department_head"}]})
    assert r.status_code == 201, r.text
    assert r.json()["manageable"] is True and r.json()["worksElsewhere"] is False and r.json()["tempPassword"]
    cast["MANOJ"] = r.json()["id"]
    r = ctx.post("ASHA", "/api/v1/admin/users", {"name": "Kumar Worker", "employeeCode": "WKR-88", "roles": [{"siteId": a, "role": "reporter"}]})
    assert r.status_code == 201, r.text
    cast["KUMAR"] = r.json()["id"]
    ctx.ids["cast"] = cast
    return cast


def _roles_in_db(user_id: str) -> set[tuple[str, str | None]]:
    rows = run(lambda c: c.fetch("select site_id::text as site_id, role::text as role from user_site_roles where user_id = $1", uuid.UUID(user_id)))
    return {(r["role"], r["site_id"]) for r in rows}


def test_main_admin_names_a_site_admin_who_sees_one_site(ctx):
    cast = _cast(ctx)
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    me = ctx.get("ASHA", "/api/v1/me").json()
    assert [s["id"] for s in me["sites"]] == [a]
    sites = ctx.get("ASHA", "/api/v1/admin/sites").json()
    assert [s["id"] for s in sites] == [a]
    assert any(x["id"] == cast["ASHA"] for x in sites[0]["admins"]) and sites[0]["peopleCount"] >= 3 and sites[0]["areaCount"] >= 2
    assert ctx.get("ASHA", f"/api/v1/admin/sites/{b}").status_code == 404
    # the main administrator sees every site, each with its own administrators and no one else's
    every = {s["id"]: s for s in ctx.get("ADMIN", "/api/v1/admin/sites").json()}
    assert a in every and b in every
    assert [x["id"] for x in every[b]["admins"]] == [cast["BALA"]] and cast["BALA"] not in [x["id"] for x in every[a]["admins"]]


def test_site_admin_adds_and_edits_only_inside_their_site(ctx):
    cast = _cast(ctx)
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    # not at another site, not a company-wide role, not another site administrator
    for roles in ([{"siteId": b, "role": "reporter"}], [{"siteId": None, "role": "hse_manager"}], [{"siteId": None, "role": "admin"}], [{"siteId": a, "role": "site_admin"}],
                  [{"siteId": a, "role": "reporter"}, {"siteId": b, "role": "reporter"}]):
        r = ctx.post("ASHA", "/api/v1/admin/users", {"name": "Not Allowed", "employeeCode": f"NO-{uuid.uuid4().hex[:6]}", "roles": roles})
        assert r.status_code == 403, (roles, r.text)
    assert ctx.post("ASHA", "/api/v1/admin/users", {"name": "No Site", "employeeCode": "NO-SITE", "roles": []}).status_code == 400
    # sites are created by the main administrator; the company's settings are not a site administrator's
    assert ctx.post("ASHA", "/api/v1/admin/sites", {"code": "ZZ1", "name": {"en": "Mine"}}).status_code == 403
    assert ctx.post("ASHA", f"/api/v1/admin/sites/{a}/setup", {"industryCode": "warehouse"}).status_code == 403
    assert ctx.put("ASHA", "/api/v1/admin/settings", {}).status_code == 403
    # locations: at their own site yes, at another site the site does not exist for them
    code = f"L{uuid.uuid4().hex[:5]}".upper()
    r = ctx.post("ASHA", f"/api/v1/admin/sites/{a}/areas", {"code": code, "name": {"en": "Loading bay"}, "areaType": "other"})
    assert r.status_code == 201, r.text
    assert ctx.post("ASHA", f"/api/v1/admin/sites/{b}/areas", {"code": code, "name": {"en": "Loading bay"}, "areaType": "other"}).status_code == 404
    # the site's own details yes; the planned number of employees and switching the site off stay with the main administrator
    site = ctx.get("ASHA", f"/api/v1/admin/sites/{a}").json()
    r = ctx.put("ASHA", f"/api/v1/admin/sites/{a}", {**site, "address": "Plot 7, SIPCOT", "workerCount": 9999, "active": False})
    assert r.status_code == 200, r.text
    assert r.json()["address"] == "Plot 7, SIPCOT" and r.json()["workerCount"] == site["workerCount"] and r.json()["active"] is True
    assert ctx.put("ASHA", f"/api/v1/admin/sites/{b}", {**site, "address": "x"}).status_code == 404
    r = ctx.put("ADMIN", f"/api/v1/admin/sites/{a}", {**r.json(), "workerCount": 150})
    assert r.status_code == 200 and r.json()["workerCount"] == 150
    shown = ctx.get("ASHA", f"/api/v1/admin/sites/{a}").json()
    assert shown["workerCount"] == 150 and shown["peopleCount"] >= 3  # "added of planned"
    # a worker of her own site is hers to edit and reset
    assert ctx.put("ASHA", f"/api/v1/admin/users/{cast['KUMAR']}", {"name": "Kumar R Worker"}).json()["name"] == "Kumar R Worker"
    assert ctx.post("ASHA", f"/api/v1/admin/users/{cast['KUMAR']}/reset-password").json()["tempPassword"]
    # the safety officer of the site still cannot create accounts (unchanged)
    assert ctx.post("SO1-admin", "/api/v1/admin/users", {"name": "X", "employeeCode": "X-1", "roles": [{"siteId": a, "role": "reporter"}]}).status_code == 403


def test_nobody_sees_another_sites_people(ctx):
    cast = _cast(ctx)
    asha = {u["id"]: u for u in ctx.get("ASHA", "/api/v1/admin/users?pageSize=500").json()["items"]}
    bala = {u["id"]: u for u in ctx.get("BALA", "/api/v1/admin/users?pageSize=500").json()["items"]}
    assert ctx.ids["w1"] in asha and ctx.ids["sob"] not in asha and cast["BALA"] not in asha
    assert ctx.ids["sob"] in bala and ctx.ids["w1"] not in bala and cast["MANOJ"] not in bala and cast["ASHA"] not in bala
    for u in asha.values():  # and of the people she does see, only the roles held at her site
        assert all(r["siteId"] == ctx.ids["siteA"] for r in u["roles"]), u
    # an account of another site, or a company-wide one, does not exist for her
    for other in (ctx.ids["sob"], ctx.ids["hse"], ctx.ids["ceo"], cast["BALA"]):
        assert ctx.get("ASHA", f"/api/v1/admin/users/{other}").status_code == 404
        assert ctx.post("ASHA", f"/api/v1/admin/users/{other}/reset-password").status_code == 404
        assert ctx.post("ASHA", f"/api/v1/admin/users/{other}/roles", {"roles": [{"siteId": ctx.ids["siteA"], "role": "reporter"}]}).status_code == 404
    # the EHS Head, the CEO and the main administrator see everyone
    for who in ("HSE-admin", "ADMIN"):
        everyone = {u["id"] for u in ctx.get(who, "/api/v1/admin/users?pageSize=500").json()["items"]}
        assert {ctx.ids["w1"], ctx.ids["sob"], cast["ASHA"], cast["BALA"]} <= everyone
    assert ctx.get("CEO", "/api/v1/me").json()["sites"].__len__() >= 2


def test_manager_of_two_sites_is_added_by_each_site(ctx):
    cast = _cast(ctx)
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    manoj = cast["MANOJ"]
    # Bala cannot make a second account for the same employee code, and is told what to do instead
    r = ctx.post("BALA", "/api/v1/admin/users", {"name": "Manoj Manager", "employeeCode": "MGR-77", "roles": [{"siteId": b, "role": "department_head"}]})
    assert r.status_code == 409 and "Add them to your site" in r.json()["error"]
    # a wrong code tells him nothing; the right one adds Manoj to site B
    assert ctx.post("BALA", f"/api/v1/admin/sites/{b}/members", {"login": "MGR-78", "role": "department_head"}).status_code == 404
    assert ctx.post("BALA", f"/api/v1/admin/sites/{a}/members", {"login": "MGR-77", "role": "department_head"}).status_code == 404  # not his site
    assert ctx.post("BALA", f"/api/v1/admin/sites/{b}/members", {"login": "MGR-77", "role": "site_admin"}).status_code == 403
    r = ctx.post("BALA", f"/api/v1/admin/sites/{b}/members", {"login": "mgr-77", "role": "department_head"})
    assert r.status_code == 201, r.text
    seen = r.json()
    assert [(x["role"], x["siteId"]) for x in seen["roles"]] == [("department_head", b)]  # Bala is not shown the role at site A
    assert seen["worksElsewhere"] is True and seen["manageable"] is False
    assert _roles_in_db(manoj) == {("department_head", a), ("department_head", b)}
    # Asha still sees only the role at A
    assert [(x["role"], x["siteId"]) for x in ctx.get("ASHA", f"/api/v1/admin/users/{manoj}").json()["roles"]] == [("department_head", a)]
    # one account now opens two sites: neither site administrator can reset it, rename it or switch it off
    for who in ("ASHA", "BALA"):
        for call in (lambda w: ctx.post(w, f"/api/v1/admin/users/{manoj}/reset-password"), lambda w: ctx.put(w, f"/api/v1/admin/users/{manoj}", {"name": "Renamed"}),
                     lambda w: ctx.post(w, f"/api/v1/admin/users/{manoj}/status", {"status": "suspended", "reason": "test"}), lambda w: ctx.post(w, f"/api/v1/admin/users/{manoj}/mfa/reset"),
                     lambda w: ctx.post(w, f"/api/v1/admin/users/{manoj}/unlock"), lambda w: ctx.post(w, f"/api/v1/admin/users/{manoj}/enrolment-code")):
            r = call(who)
            assert r.status_code == 403, (who, r.text)
    assert ctx.post("ADMIN", f"/api/v1/admin/users/{manoj}/unlock").status_code == 200  # the main administrator can
    # Manoj himself now has both sites
    assert _console_or_field_sites(ctx, "MGR-77") == {a, b}
    # Bala changes Manoj's role at B: the role at A is untouched
    r = ctx.post("BALA", f"/api/v1/admin/users/{manoj}/roles", {"roles": [{"siteId": b, "role": "site_incharge"}]})
    assert r.status_code == 200, r.text
    assert _roles_in_db(manoj) == {("department_head", a), ("site_incharge", b)}
    assert ctx.post("BALA", f"/api/v1/admin/users/{manoj}/roles", {"roles": [{"siteId": a, "role": "reporter"}]}).status_code == 403
    # Bala takes Manoj off site B: he is gone from B's list, and still at A
    assert ctx.post("BALA", f"/api/v1/admin/users/{manoj}/roles", {"roles": []}).status_code == 200
    assert _roles_in_db(manoj) == {("department_head", a)}
    assert ctx.get("BALA", f"/api/v1/admin/users/{manoj}").status_code == 404
    assert ctx.get("ASHA", f"/api/v1/admin/users/{manoj}").json()["manageable"] is True  # wholly Asha's again


def _console_or_field_sites(ctx, code: str) -> set[str]:
    """The sites the person themself has after the role changes (signs in on the phone with a fresh password)."""
    temp = ctx.post("ADMIN", f"/api/v1/admin/users/{ctx.ids['cast']['MANOJ']}/reset-password").json()["tempPassword"]
    r = ctx.login(code, temp)
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    ctx.client.post("/api/v1/auth/password", json={"current": temp, "new": NEW_PW}, headers={"authorization": f"Bearer {token}"})
    me = ctx.client.get("/api/v1/me", headers={"authorization": f"Bearer {token}"}).json()
    return {s["id"] for s in me["sites"]}


def test_site_admin_cannot_raise_themself_and_takes_no_safety_decision(ctx):
    cast = _cast(ctx)
    a = ctx.ids["siteA"]
    assert ctx.post("ASHA", f"/api/v1/admin/users/{cast['ASHA']}/roles", {"roles": [{"siteId": a, "role": "site_safety_officer"}]}).status_code == 403
    assert ctx.post("ASHA", f"/api/v1/admin/sites/{a}/members", {"login": "SADM-A", "role": "site_safety_officer"}).status_code == 403
    assert _roles_in_db(cast["ASHA"]) == {("site_admin", a)}
    # a second site administrator of the same site, named by the main administrator, is not removed by a role change of Asha's
    r = ctx.post("ADMIN", f"/api/v1/admin/sites/{a}/members", {"login": "WKR-88", "role": "site_admin"})
    assert r.status_code == 201, r.text
    assert ctx.post("ASHA", f"/api/v1/admin/users/{cast['KUMAR']}/roles", {"roles": [{"siteId": a, "role": "action_owner"}]}).status_code == 200
    assert _roles_in_db(cast["KUMAR"]) == {("site_admin", a), ("action_owner", a)}
    run(lambda c: c.execute("delete from user_site_roles where user_id = $1 and role::text = 'site_admin'", uuid.UUID(cast["KUMAR"])))
    # no triage, no closure, no safety settings
    obs = ctx.create_obs("W1")
    assert ctx.get("ASHA", f"/api/v1/observations/{obs['id']}").status_code == 200  # reads the site's records, like the main administrator
    triage = {"clientUuid": str(uuid.uuid4()), "decision": "accept_assign", "categoryCodes": ["HEIGHT"], "likelihood": 2, "severity": 3, "is3786Code": "B-2",
              "employerInvolvedId": ctx.ids["own"], "capturedAt": now_iso(),
              "actions": [{"clientUuid": str(uuid.uuid4()), "title": "Fit the mid-rail", "problem": "Missing mid-rail", "actionType": "corrective", "controlLevel": "engineering",
                           "ownerUserId": ctx.ids["own1"]}]}
    assert ctx.post("ASHA", f"/api/v1/observations/{obs['id']}/triage", triage).status_code == 403
    action = ctx.triage_assign(obs["id"])["actions"][0]["id"]
    assert ctx.complete(action).status_code == 200
    assert ctx.verify(action, who="ASHA").status_code == 403  # approving a closure stays with the safety officers
    assert ctx.verify(action).status_code == 200
    assert ctx.post("ASHA", "/api/v1/admin/rule-sets/OSH_CENTRAL/disable").status_code == 403
    # every change of hers is in the audit log of her site
    log = ctx.get("ASHA", "/api/v1/admin/audit-log?action=permission_change").json()
    assert log["total"] >= 1


def test_worker_directory_is_kept_per_site(ctx):
    _cast(ctx)
    a, b = ctx.ids["siteA"], ctx.ids["siteB"]
    name = f"Directory Helper {uuid.uuid4().hex[:6]}"
    assert ctx.post("ASHA", "/api/v1/admin/people", {"fullName": name, "workerType": "contractor"}).status_code == 400  # which site?
    assert ctx.post("ASHA", "/api/v1/admin/people", {"fullName": name, "workerType": "contractor", "siteIds": [b]}).status_code == 403
    r = ctx.post("ASHA", "/api/v1/admin/people", {"fullName": name, "workerType": "contractor", "siteIds": [a]})
    assert r.status_code == 201 and r.json()["siteIds"] == [a], r.text
    pid = r.json()["id"]

    def names(who):
        return {p["fullName"] for p in ctx.get(who, f"/api/v1/admin/people?q={name[-6:]}&pageSize=500").json()["items"]}

    assert name in names("ASHA") and name in names("SO1-admin") and name in names("HSE-admin") and name in names("ADMIN")
    assert name not in names("BALA")
    assert ctx.put("BALA", f"/api/v1/admin/people/{pid}", {"fullName": "Taken"}).status_code == 404
    assert ctx.get("BALA", f"/api/v1/admin/people?siteId={a}").status_code == 404
    # people with a login are listed under the sites where the login holds a role
    listed = {p["fullName"]: p["siteIds"] for p in ctx.get("BALA", "/api/v1/admin/people?pageSize=500").json()["items"]}
    assert "Officer B" in listed and listed["Officer B"] == [b] and "Worker One" not in listed
    # the main administrator lists the helper under site B as well: now neither site administrator edits them alone
    r = ctx.put("ADMIN", f"/api/v1/admin/people/{pid}", {"fullName": name, "workerType": "contractor", "siteIds": [a, b]})
    assert r.status_code == 200 and sorted(r.json()["siteIds"]) == sorted([a, b]), r.text
    assert name in names("BALA")
    assert ctx.put("ASHA", f"/api/v1/admin/people/{pid}", {"fullName": name + " x", "siteIds": [a]}).status_code == 403
    assert ctx.call("ADMIN", "DELETE", f"/api/v1/admin/people/{pid}", {"reason": "test"}).status_code == 200
