/* Scenario E in a real browser.
   A register of what is kept where, with an SDS approved by a second person and the site's own storage rule. A new
   chemical comes in only through a change request whose five reviews are recorded and which a site head approves; the
   storage rule still stops it at the store door. A worker reports a spill of an unknown liquid that reached a drain; the
   record ties the chemical, the area, the investigation, the sample, the clean-up waste and its disposal receipt
   together and is closed by someone who neither reported nor investigated it.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/chemicals.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN3 demo users and only adds records. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("chemicals");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const two = (n) => String(n).padStart(2, "0");
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
};
const localMinute = (hoursAgo) => {
  const d = new Date(Date.now() - hoursAgo * 36e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + "T" + two(d.getHours()) + ":" + two(d.getMinutes());
};
const now = () => new Date().toISOString();
const text = (page) => page.locator("main.sw-register").innerText();

(async () => {
  const so = await login("SO-TN3"), sh = await login("SH-TN3"), ver = await login("SO2-TN3") /* a second safety officer: closes and verifies */, worker = await login("WORKER-TN3-1"), other = await login("WORKER-TN3-2");
  const store = await login("OWN-TN3-1"), own2 = await login("OWN-TN3-2"), own3 = await login("OWN-TN3-3"), aud = await login("AUD01", "admin");
  const site = so.me.sites.find((s) => s.code === "TN3").id;
  const setup = await call(so.token, "GET", "/chemicals/setup/" + site);
  const [a1, a2, a3] = setup.areas;
  if (!a3) throw Error("The demo site needs three areas.");

  // the site's storage rule for this run: a pair of hazard classes that has no rule yet (earlier runs leave theirs)
  const taken = new Set(setup.rules.map((r) => r.class_a + "+" + r.class_b));
  const pair = [["oxidiser", "flammable"], ["corrosive", "flammable"], ["toxic", "flammable"], ["irritant", "flammable"], ["explosive", "flammable"], ["gas_under_pressure", "flammable"]]
    .find((p) => !taken.has([...p].sort().join("+")));
  if (!pair) throw Error("Every storage rule this test can propose already exists. Recreate the preview (docker compose down -v).");
  const ruleId = "approve-rule-" + [...pair].sort().join("-");
  const ruleRef = "Site storage procedure 4.2 (demo " + tag + ")";
  const dslCode = "DSL-" + tag, hypoCode = "HYPO-" + tag;
  const hypoHazards = [...new Set([pair[0], "oxidiser", "corrosive", "environmental"])];

  const complete = async (who, actionId, note) => {
    const ref = { clientUuid: crypto.randomUUID(), kind: "photo", purpose: "after", sha256: crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"), bytes: fs.statSync(photo).size, mime: "image/jpeg", capturedAt: now() };
    const done = await call(who.token, "POST", `/actions/${actionId}/complete`, { clientUuid: crypto.randomUUID(), completionNote: note, causeAddressed: "Drums stored where the forklift turns", media: [ref], capturedAt: now() });
    for (const u of done.uploads || []) await fetch(base + u.url, { method: "PUT", headers: { Authorization: "Bearer " + who.token, "Content-Type": "image/jpeg" }, body: fs.readFileSync(photo) });
  };
  const move = (who, cid, body, expected) => call(who.token, "POST", `/chemicals/${cid}/movements`, { clientId: crypto.randomUUID(), ...body }, expected);

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. the register: an existing chemical, its SDS, stock from movements
    const officer = await open(browser, "SO-TN3", "admin");
    await officer.go("/chemicals");
    let res = await save(officer.page, "chemical-form", { site, code: dslCode, name: "Diesel (demo " + tag + ")", supplier: "Synthetic Fuels", unit: "L", hazard: ["flammable", "environmental"] }, "/chemicals");
    check("officer added a chemical already on site to the register", res.ok());
    const dsl = (await res.json()).id;
    await move(store, dsl, { kind: "receipt", areaId: a1.id, quantity: 200 }, 409);
    check("stock cannot be received while the chemical has no approved safety data sheet");

    res = await save(officer.page, "rule-form", { a: pair[0], b: pair[1], ref: ruleRef }, "/chemicals/rules");
    check("officer proposed the site's storage rule: " + pair.join(" not with "), res.ok());
    check("the officer who wrote the rule has no approve button", (await officer.page.getByTestId(ruleId).count()) === 0);

    await officer.go("/chemicals/" + dsl);
    res = await save(officer.page, "sds-form", { supplierRevision: "Rev 4, 2026", issued: iso(-30), review: iso(700), document: photo }, "/sds");
    check("officer recorded the supplier's safety data sheet", res.ok());
    await call(so.token, "POST", `/chemicals/${dsl}/sds/1/approve`, undefined, 403);
    check("the person who recorded the SDS cannot approve it");
    check("until it is approved a worker is shown no SDS", (await call(worker.token, "GET", "/chemicals/" + dsl)).sds === null);

    const head = await open(browser, "SH-TN3", "admin");
    await head.go("/chemicals/" + dsl);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/sds/1/approve")), head.page.getByTestId("approve-sds").click()]);
    await head.page.getByTestId("open-sds").waitFor();
    check("the site head approved the SDS");
    await head.go("/chemicals");
    await head.page.locator('main.sw-register select[name="site"]').selectOption(site);
    await Promise.all([head.page.waitForResponse((r) => r.url().includes("/chemicals/rules/") && r.url().endsWith("/approve")), head.page.getByTestId(ruleId).click()]);
    check("the site head approved the storage rule", (await call(so.token, "GET", "/chemicals/setup/" + site)).rules.some((r) => r.rule_ref === ruleRef && r.approved_at));

    const keeper = await open(browser, "OWN-TN3-1"); // the store supervisor works on a phone
    await keeper.go("/chemicals/" + dsl);
    res = await save(keeper.page, "movement-form", { kind: "receipt", area: a1.id, quantity: 200, container: "200 L drum", batch: "B-17", expiry: iso(200), reference: "INV-" + tag }, "/movements");
    check("the store supervisor recorded a receipt on a phone", res.ok());
    res = await save(keeper.page, "movement-form", { kind: "issue", area: a1.id, quantity: 50 }, "/movements");
    res = await save(keeper.page, "movement-form", { kind: "issue", area: a1.id, quantity: 500 }, "/movements");
    check("more than is recorded in the area cannot be issued", res.status() === 409);
    res = await save(keeper.page, "movement-form", { kind: "transfer", area: a1.id, to: a2.id, quantity: 100 }, "/movements");
    await keeper.page.getByTestId("stock-" + a2.code).waitFor();
    check("stock per area is the sum of the movements: 50 L left, 100 L moved",
      res.ok() && (await keeper.page.getByTestId("stock-" + a1.code).innerText()) === "50 L" && (await keeper.page.getByTestId("stock-" + a2.code).innerText()) === "100 L");
    check("the store supervisor is not offered disposal or stock corrections", (await keeper.page.locator('[data-testid="movement-form"] select[name="kind"] option').count()) === 3);
    await keeper.page.screenshot({ path: path.join(out, "chemical-stock-phone.png"), fullPage: true });
    await officer.go("/chemicals/" + dsl);
    res = await save(officer.page, "movement-form", { kind: "disposal", area: a1.id, quantity: 10, reference: "MAN-" + tag, document: photo }, "/movements");
    await officer.page.getByTestId("stock-" + a1.code).filter({ hasText: "40 L" }).waitFor(); // the page reloads after the save
    check("officer recorded a disposal with its manifest number and receipt", res.ok() && (await officer.page.getByTestId("stock-" + a1.code).innerText()) === "40 L");
    await officer.page.screenshot({ path: path.join(out, "chemical-register.png"), fullPage: true });

    const hand = await open(browser, "WORKER-TN3-1");
    await hand.go("/chemicals");
    await hand.page.getByRole("link", { name: "Diesel (demo " + tag + ")" }).click();
    const [file] = await Promise.all([hand.page.waitForResponse((r) => r.url().endsWith("/sds/1/document")), hand.page.getByTestId("open-sds").click()]);
    check("a worker finds the chemical on a phone and opens its current approved SDS", file.ok());
    check("a worker sees hazards and stock, but no movement form and no movement history",
      (await text(hand.page)).includes("Flammable") && (await hand.page.getByTestId("movement-form").count()) === 0 && (await call(worker.token, "GET", "/chemicals/" + dsl)).movements.length === 0);

    // ---------------------------------------------------------------- 2. a new chemical comes in through a change request
    await keeper.go("/changes");
    res = await save(keeper.page, "change-form", {
      site, title: "Introduce sodium hypochlorite for ETP disinfection (demo " + tag + ")", target: iso(10), due: iso(5), description: "Dosing at the treated-water tank",
      code: hypoCode, name: "Sodium hypochlorite 10% (demo " + tag + ")", supplier: "Synthetic Chem", unit: "L", area: a1.id, hazard: hypoHazards,
      "reviewer-sds": so.id, "reviewer-storage": own2.id, "reviewer-competence": own3.id, "reviewer-emergency_response": sh.id, "reviewer-environmental_conditions": so.id,
    }, "/changes");
    check("the store supervisor proposed a new chemical with a named reviewer for each of the five topics", res.ok());
    const change = await res.json();
    const hypo = change.chemicalId, curl = "/changes/" + change.id;
    await call(worker.token, "GET", "/chemicals/" + hypo, undefined, 404);
    check("the proposed chemical is not in the workers' register", !(await call(worker.token, "GET", "/chemicals")).chemicals.some((c) => c.id === hypo));
    check("the reviewers were notified", JSON.stringify(await call(own2.token, "GET", "/me/notifications")).includes(change.case_no));

    await officer.go(curl);
    res = await save(officer.page, "review-sds", { outcome: "acceptable", note: "Supplier SDS checked against the label" }, "/reviews/");
    check("the SDS review is refused while the chemical has no approved SDS", res.status() === 409);
    await officer.go("/chemicals/" + hypo);
    res = await save(officer.page, "sds-form", { supplierRevision: "Rev 2, 2026", issued: iso(-10), document: photo }, "/sds");
    await head.go("/chemicals/" + hypo);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/sds/1/approve")), head.page.getByTestId("approve-sds").click()]);
    await head.page.getByTestId("open-sds").waitFor();
    await officer.go(curl);
    res = await save(officer.page, "review-sds", { outcome: "acceptable", note: "Supplier SDS rev 2 checked against the label" }, "/reviews/");
    check("with the SDS recorded and approved, the officer recorded the SDS review", res.ok());
    res = await save(officer.page, "review-environmental_conditions", { outcome: "conditions", note: "Residual chlorine to be added to the monitoring plan" }, "/reviews/");
    check("the officer recorded the environmental review with a condition", res.ok());
    const context = await text(officer.page);
    check("the request shows what reviewers check against: consent conditions, permit procedures, competencies, emergency instructions",
      ["Consent conditions", "Approved permit procedures", "Competencies the site records", "Approved emergency instructions"].every((x) => context.includes(x)));

    const reviewer = await open(browser, "OWN-TN3-2");
    await reviewer.go("/changes");
    await reviewer.page.getByRole("link", { name: change.case_no }).click();
    await reviewer.page.getByTestId("storage-conflict").waitFor();
    check("the storage reviewer sees that the planned area already holds a chemical the rule keeps apart",
      (await reviewer.page.getByTestId("storage-conflict").innerText()).includes(dslCode) && (await reviewer.page.getByTestId("storage-conflict").innerText()).includes(ruleRef));
    res = await save(reviewer.page, "review-storage", { outcome: "acceptable", note: "Fits in the store" }, "/reviews/");
    check("'acceptable' for storage is refused against the site's rule", res.status() === 409);
    await reviewer.page.screenshot({ path: path.join(out, "change-storage-review-phone.png"), fullPage: true });
    res = await save(reviewer.page, "review-storage", { outcome: "conditions", note: "Not with the diesel: keep it in " + a3.code }, "/reviews/");
    check("the storage reviewer recorded a condition instead, on a phone", res.ok());
    await reviewer.page.getByTestId("review-storage").waitFor({ state: "detached" }); // the page reloads after the save
    check("a reviewer has only their own review form",(await reviewer.page.locator('[data-testid^="review-"]').count()) === 0 && (await reviewer.page.getByTestId("change-decision-form").count()) === 0);

    const rev = async () => (await call(so.token, "GET", curl)).revision;
    const reviewId = async (topic) => (await call(so.token, "GET", curl)).reviews.find((r) => r.topic === topic).id;
    await call(so.token, "POST", `${curl}/reviews/${await reviewId("competence")}`, { revision: await rev(), outcome: "acceptable", note: "x" }, 403);
    check("only the named reviewer records a review");
    await call(own3.token, "POST", `${curl}/reviews/${await reviewId("competence")}`, { revision: await rev(), outcome: "acceptable", note: "Two ETP operators trained on dosing and PPE" });
    await call(sh.token, "POST", curl + "/approve", { revision: await rev(), note: "ok" }, 409);
    check("the change cannot be approved while a review is pending");
    await head.go(curl);
    res = await save(head.page, "review-emergency_response", { outcome: "acceptable", note: "Spill kit and eyewash at the store; instructions updated" }, "/reviews/");
    check("the site head recorded the emergency-response review", res.ok());
    await move(store, hypo, { kind: "receipt", areaId: a3.id, quantity: 100 }, 409);
    check("reviewed but not yet approved: a receipt is still refused");
    await call(store.token, "POST", curl + "/approve", { revision: await rev(), note: "ok" }, 403);
    check("the proposer cannot approve their own change");
    await head.page.getByTestId("change-decision-form").waitFor();
    res = await save(head.page, "change-decision-form", { decision: "approve", note: "Approved with the storage and monitoring conditions" }, "/approve");
    await head.page.getByText("Approved with the storage and monitoring conditions").waitFor();
    check("the site head approved the change", res.ok() && (await head.page.getByTestId("change-status").innerText()) === "Approved");
    await head.page.screenshot({ path: path.join(out, "change-request.png"), fullPage: true });

    await keeper.go("/chemicals/" + hypo);
    res = await save(keeper.page, "movement-form", { kind: "receipt", area: a1.id, quantity: 100, container: "IBC" }, "/movements");
    await keeper.page.getByRole("alert").first().waitFor();
    check("the storage rule still stops the receipt into the diesel store, naming the rule", res.status() === 409 && (await keeper.page.getByRole("alert").first().innerText()).includes("Site storage procedure 4.2")); // an earlier run's rule may be named first
    res = await save(keeper.page, "movement-form", { area: a3.id }, "/movements"); // the form kept what was typed
    await keeper.page.getByTestId("stock-" + a3.code).waitFor();
    check("the receipt into the other store is accepted", res.ok() && (await keeper.page.getByTestId("stock-" + a3.code).innerText()) === "100 L");
    check("the new chemical is now in every worker's register with its SDS", (await call(worker.token, "GET", "/chemicals/" + hypo)).sds.revision === 1);

    // ---------------------------------------------------------------- 3. a spill of an unknown liquid that reaches a drain
    const report = { clientId: crypto.randomUUID(), siteId: site, areaId: a1.id, substance: "x", reached: ["drain"], occurredAt: now(), immediateAction: "x" };
    await call(worker.token, "POST", "/spills", report, 400);
    check("a spill that reached a drain cannot be reported without saying which drain");
    await hand.go("/spills");
    check("the report form says it is not an emergency call", (await hand.page.getByRole("note").innerText()).includes("not an emergency call"));
    const substance = "Unknown oily liquid near the drum store (demo " + tag + ")";
    res = await save(hand.page, "spill-form", { area: a1.id, substance, at: localMinute(2), quantity: 20, unit: "L", reached: ["drain", "soil"], drain: "Storm drain SD-3", action: "Drain covered; sand bund placed" }, "/spills");
    check("a worker reported the spill on a phone without knowing the chemical", res.ok());
    const spill = await res.json();
    const surl = "/spills/" + spill.id;
    await hand.page.getByRole("link", { name: spill.case_no }).waitFor();
    await hand.page.screenshot({ path: path.join(out, "spill-report-phone.png"), fullPage: true });
    check("the site's officer was notified", JSON.stringify(await call(so.token, "GET", "/me/notifications")).includes(spill.case_no));
    await call(other.token, "GET", surl, undefined, 404);
    check("the reporter can follow the record; another worker cannot open it", (await call(worker.token, "GET", surl)).canManage === false);

    // an investigation of the same event, opened from a report in the usual way
    const obs = await call(worker.token, "POST", "/observations", {
      clientUuid: crypto.randomUUID(), siteId: site, areaId: a1.id, lat: null, lng: null, accuracyM: null, capturedAt: now(), channel: "app", reporterType: "employee",
      anonymous: false, type: "environmental_event", categoryCodes: ["HEIGHT"], description: "Oily liquid ran to the storm drain (demo " + tag + ")", descriptionLang: "en", fixedOnSpot: false, imminentDanger: false, media: [] });
    const triaged = await call(so.token, "POST", `/observations/${obs.id}/triage`, { clientUuid: crypto.randomUUID(), decision: "escalate_incident", learnedAt: now(), capturedAt: now() });
    const incidentCase = (await call(so.token, "GET", "/incidents/" + triaged.escalatedIncidentId)).case_no;

    await officer.go(surl);
    res = await save(officer.page, "identify-form", { chemical: dsl }, "/chemical");
    check("the officer identified the chemical from the register", res.ok());
    res = await save(officer.page, "incident-form", { caseNo: "TN3-OBS-0000-00000" }, "/incident");
    check("a case number that is not an investigation at this site is refused", res.status() === 400);
    res = await save(officer.page, "incident-form", { caseNo: incidentCase }, "/incident");
    check("the officer linked the investigation", res.ok());
    res = await save(officer.page, "sample-form", { location: "SD-3 outfall to the nallah", medium: "water", parameter: "Oil and grease" }, "/samples");
    res = await save(officer.page, "waste-form", { description: "Oily sand and absorbent pads", quantity: 35, unit: "kg", stored: "Hazardous waste shed" }, "/wastes");
    check("the officer recorded the sample taken and the clean-up waste", res.ok());
    const close = async (who, expected) => call(who.token, "POST", surl + "/close", { revision: (await call(so.token, "GET", surl)).revision, note: "Checked" }, expected);
    await close(ver, 409);
    check("the record cannot be closed before it is investigated");
    res = await save(officer.page, "spill-investigation-form", { cause: "Drum punctured by the forklift" }, "/investigation");
    res = await save(officer.page, "spill-action-form", { title: "Fit drum racks with forklift guards (demo " + tag + ")", owner: store.id, band: "moderate" }, "/actions");
    const action = (await res.json()).actions[0];
    check("the officer recorded the cause and assigned a corrective action in the shared action register",
      res.ok() && (await call(store.token, "GET", "/actions/" + action.id)).sourceCaseNo === spill.case_no);
    check("closure is refused while the sample has no result", (await close(ver, 409)).error.includes("sample"));
    res = await save(officer.page, "result-form", { result: "Below 10 mg/L at the outfall", report: photo }, "/result");
    check("the officer recorded the sample result with the laboratory report", res.ok());
    check("closure is refused while the clean-up waste has no disposal receipt", (await close(ver, 409)).error.includes("disposal receipt"));
    await hand.go("/spills");
    check("the open list shows clean-up waste still waiting for its receipt", (await text(hand.page)).includes("Clean-up waste without a disposal receipt: 1"));
    res = await save(officer.page, "disposal-form", { facility: "Synthetic TSDF", ref: "MAN-77-" + tag, receipt: photo }, "/disposal");
    check("the officer recorded the disposal with the facility, manifest number and receipt", res.ok());
    check("closure is refused while the action is unverified", (await close(ver, 409)).error.includes("verified"));
    await complete(store, action.id, "Racks with guards fitted in the drum store");
    await call(ver.token, "POST", `/actions/${action.id}/verify`, { clientUuid: crypto.randomUUID(), result: "effective", method: "re_inspection", reason: "", capturedAt: now() });
    await close(so, 403);
    check("the officer who investigated cannot close the record");
    check("the officer's page has no closure form", (await officer.go(surl), await officer.page.getByTestId("spill-status").waitFor(), await officer.page.getByTestId("spill-decision-form").count()) === 0);

    const verifier = await open(browser, "SO2-TN3");
    await verifier.go(surl);
    res = await save(verifier.page, "spill-decision-form", { note: "Racks seen; outfall result and manifest checked" }, "/close");
    await verifier.page.getByText("Racks seen; outfall result and manifest checked").first().waitFor();
    check("a second safety officer closed the record on a phone", res.ok() && (await verifier.page.getByTestId("spill-status").innerText()) === "Closed");
    await verifier.page.screenshot({ path: path.join(out, "spill-closed-phone.png"), fullPage: true });

    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go(surl);
    await auditor.page.getByTestId("spill-status").waitFor();
    const record = await text(auditor.page);
    check("the auditor retrieves one record with the reporter's words, the chemical, the drain, the investigation, the sample, the waste and its manifest",
      [substance, dslCode, "Storm drain SD-3", incidentCase, "Oil and grease", "Below 10 mg/L at the outfall", "Oily sand and absorbent pads", "MAN-77-" + tag, action.case_no, "Drum punctured by the forklift"].every((x) => record.includes(x)));
    check("the auditor has no forms on it", (await auditor.page.locator("main.sw-register form").count()) === 0);
    await auditor.page.screenshot({ path: path.join(out, "spill-record.png"), fullPage: true });
    const closed = await call(aud.token, "GET", surl);
    check("the timeline holds every step in order", closed.events.map((e) => e.kind).join(",") ===
      "reported,identified,incident_linked,sample_taken,waste_recorded,investigated,action_assigned,sample_result,waste_disposed,closed");
    const receipt = await fetch(base + "/api/v1" + surl + "/documents/waste/" + closed.wastes[0].id, { headers: { Authorization: "Bearer " + aud.token } });
    check("the auditor can fetch the disposal receipt; the reporter cannot", receipt.ok && Buffer.from(await receipt.arrayBuffer()).equals(fs.readFileSync(photo)));
    await call(worker.token, "GET", surl + "/documents/waste/" + closed.wastes[0].id, undefined, 404);

    const outsider = await login("SO-TN1");
    for (const u of [surl, curl, "/chemicals/" + dsl]) await call(outsider.token, "GET", u, undefined, 404);
    check("another site's officer cannot open the spill, the change request or the chemical");
    const csv = async (u) => (await fetch(base + "/api/v1" + u, { headers: { Authorization: "Bearer " + aud.token } })).text();
    check("the three registers export for the auditor",
      (await csv("/chemicals?export=true")).includes(dslCode) && (await csv("/spills?status=all&export=true")).includes(spill.case_no) && (await csv("/changes?status=all&export=true")).includes(change.case_no));
    await call(worker.token, "GET", "/chemicals?export=true", undefined, 403);

    await inLanguage("WORKER-TN3-1", "ta", async () => {
      const ta = await open(browser, "WORKER-TN3-1");
      await ta.go("/spills");
      await ta.page.getByTestId("spill-form").waitFor();
      const seen = await text(ta.page);
      check("the spill report page renders in Tamil with no untranslated keys", /[஀-௿]/.test(seen) && !/\b(chem|spill|moc|nav|env|reg)\.[a-zA-Z_.]+/.test(seen) && !/Report a spill|not an emergency call/.test(seen));
      await ta.page.screenshot({ path: path.join(out, "spill-report-tamil.png"), fullPage: true });
    });
    await inLanguage("OWN-TN3-2", "hi", async () => {
      const hi = await open(browser, "OWN-TN3-2");
      await hi.go(curl);
      await hi.page.getByTestId("change-status").waitFor();
      const seen = await text(hi.page);
      check("the change request renders in Hindi with no untranslated keys", /[ऀ-ॿ]/.test(seen) && !/\b(chem|spill|moc|nav|env|reg|rnw|fire)\.[a-zA-Z_.]+/.test(seen) && !/Storage and compatibility|Acceptable with conditions/.test(seen));
      await hi.page.screenshot({ path: path.join(out, "change-request-hindi.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
