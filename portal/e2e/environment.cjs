/* Scenario D in a real browser: an ETP result exceeds its consent condition and is traced to verified closure,
   and a missing meter reading is entered late.

   Runs against the local preview (docker compose up -d --wait at the repository root) with its synthetic demo users.
   It only adds records; it never resets the database, so it can be run again.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/environment.cjs

   See preview.cjs for the environment variables. */
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("environment");

// ---- time: everything is dated in the previous month so its report can be submitted
const today = new Date();
const prevEnd = new Date(today.getFullYear(), today.getMonth(), 0);
const period = prevEnd.getFullYear() + "-" + String(prevEnd.getMonth() + 1).padStart(2, "0");
const at = (day, hm = "09:30") => period + "-" + String(day).padStart(2, "0") + "T" + hm;

(async () => {
  // ---------------------------------------------------------------- set-up through the API (each step by its proper role)
  const so = await login("SO-TN3"), sh = await login("SH-TN3"), hse = await login("HSE01"), ver = await login("VER-TN3"), so2 = await login("SO2-TN3");
  const own1 = await login("OWN-TN3-1"), own2 = await login("OWN-TN3-2"), op = await login("WORKER-TN3-1");
  const site = so.me.sites.find((s) => s.code === "TN3").id;
  const plant = (await call(so.token, "GET", "/environment/plants")).plants.find((p) => p.code === "ETP-1" && p.site_code === "TN3");
  check("demo ETP-1 exists at TN3 with an approved plan", plant && plant.plan_revision >= 1);

  // a named reviewer verifies the ISO 14001 edition; only then can the site head adopt it
  const std = (await call(so.token, "GET", "/ims/standards")).standards.find((s) => s.code === "ISO 14001");
  const edition = std.editions.find((e) => e.edition === "2026");
  let system = await call(so.token, "GET", "/ims/sites/" + site);
  if (!system.adoptions.some((a) => a.edition_id === edition.id && a.state !== "retired")) {
    const adoption = { editionId: edition.id, state: "adopted", basis: "organisational", reason: "Synthetic certification scope for the demonstration", adoptedOn: new Date().toISOString().slice(0, 10) };
    if (edition.verification === "unverified") {
      await call(sh.token, "POST", "/ims/sites/" + site + "/adoptions", adoption, 409);
      check("an unverified edition cannot be adopted");
      await call(hse.token, "PUT", "/ims/editions/" + edition.id + "/verification", { publicationStatus: "published", officialRef: "https://www.iso.org/", verification: "verified_secondary", verificationNote: "Synthetic verification for the demonstration", reviewerName: "Synthetic reviewer (demo)", reviewedOn: new Date().toISOString().slice(0, 10) });
    }
    await call(sh.token, "POST", "/ims/sites/" + site + "/adoptions", adoption);
    system = await call(so.token, "GET", "/ims/sites/" + site);
  }
  check("site head adopted ISO 14001:2026 for TN3", system.adoptions.some((a) => a.reference === "ISO 14001:2026" && a.state === "adopted"));
  let control = system.controls.find((k) => k.clause_ref === "9.1.1");
  if (!control) {
    await call(so.token, "POST", "/ims/controls", { siteId: site, editionId: edition.id, clauseRef: "9.1.1", summary: "Monitor treated effluent against the consent", process: "ETP monitoring", control: "Sample the treated outlet under the approved monitoring plan and act on every exception", expectedEvidence: "Validated results, exceptions and their verified closure", ownerUserId: own1.id, reviewerUserId: ver.id });
    control = (await call(so.token, "GET", "/ims/sites/" + site)).controls.find((k) => k.clause_ref === "9.1.1");
  }
  let detail = await call(so.token, "GET", "/environment/plants/" + plant.id);
  if (!detail.plan.items.find((i) => i.key === "cod_out").controlId) {
    const items = detail.plan.items.map((i) => (i.key === "cod_out" ? { ...i, controlId: control.id } : i));
    const proposed = await call(so.token, "POST", "/environment/plants/" + plant.id + "/plan", { previousRevision: detail.planRevision, procedureRef: detail.plan.procedure_ref, items });
    await call(so.token, "POST", `/environment/plants/${plant.id}/plan/${proposed.revision}/approve`, undefined, 403);
    await call(sh.token, "POST", `/environment/plants/${plant.id}/plan/${proposed.revision}/approve`);
    detail = await call(so.token, "GET", "/environment/plants/" + plant.id);
  }
  check("the plan links COD at the outlet to the consent condition and the ISO 14001 control", !!detail.plan.items.find((i) => i.key === "cod_out" && i.controlId && i.conditionNo));

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. the operator, on a phone
    const worker = await open(browser, "WORKER-TN3-1");
    await worker.go("/environment");
    await worker.page.getByRole("link", { name: /TN3 · ETP-1/ }).click();
    await worker.page.getByTestId("result-form").waitFor();
    check("operator sees only the assigned plant and its entry forms", (await worker.page.getByTestId("plan-form").count()) === 0);
    const day = 5 + Math.floor(Math.random() * 15); // a day of last month, so a second run adds a new sample day
    await worker.page.getByTestId("result-form").locator('[name="item"]').selectOption("cod_out");
    let res = await save(worker.page, "result-form", { sampledAt: at(day), value: "310", sampleId: "S-" + day, collector: "Operator one", custody: "Sealed bottle to the courier", method: "Synthetic method", laboratory: "Synthetic Lab", report: photo }, "/results");
    check("laboratory result recorded with its report", res.ok());
    const firstId = (await res.json()).id;
    // daily volumes for the same day: outlet meter could not be read
    const flow = async (stream, qualifier, volume, note) => {
      const form = worker.page.getByTestId("flow-form");
      await form.locator('[name="qualifier"]').selectOption(qualifier);
      const values = { date: at(day).slice(0, 10), stream, note };
      if (volume !== null) values.volume = volume;
      return save(worker.page, "flow-form", values, "/flows");
    };
    check("inlet volume saved", (await flow("inlet", "measured", "100", "")).ok());
    check("zero reuse is accepted as a reading", (await flow("reuse", "measured", "0", "")).ok());
    check("discharge volume saved", (await flow("discharge", "measured", "85", "")).ok());
    check("outlet recorded as missing with its reason", (await flow("outlet", "missing", null, "Outlet meter display failed")).ok());
    await worker.page.screenshot({ path: path.join(out, "env-operator-phone.png"), fullPage: true });

    // ---------------------------------------------------------------- 2. the officer reviews the result
    const officer = await open(browser, "SO-TN3");
    await officer.go("/environment/results/" + firstId);
    await officer.page.getByTestId("validate-form").waitFor();
    const before = await officer.page.locator("main.sw-register").innerText();
    check("reviewer sees the source limit before deciding", before.includes("EXAMPLE/CTO/TN3/001") && before.includes("250"));
    check("reviewer sees the ISO 14001 control the monitoring serves", before.includes("ISO 14001:2026") && before.includes("9.1.1"));
    check("the operator cannot review a result", (await call(op.token, "POST", `/environment/results/${firstId}/validate`, { decision: "validated" }, 403)).code === "forbidden");
    res = await save(officer.page, "validate-form", { decision: "validated" }, "/validate");
    const judged = await res.json();
    check("validated result is judged as exceeding the consent condition", judged.evaluation === "exceeded" && judged.exceptionId);
    await officer.page.getByText("Limit exceeded").first().waitFor();
    await officer.page.screenshot({ path: path.join(out, "env-result-exceeded.png"), fullPage: true });
    const eid = judged.exceptionId;

    // ---------------------------------------------------------------- 3. the named owner investigates
    const owner = await open(browser, "OWN-TN3-1");
    await owner.go("/environment");
    const caseNo = (await call(own1.token, "GET", "/environment/exceptions/" + eid)).case_no;
    await owner.page.getByRole("link", { name: caseNo }).click();
    await owner.page.getByTestId("investigation-form").waitFor();
    check("the exception reached the plant's named owner", (await owner.page.locator("main.sw-register").innerText()).includes("EXAMPLE/CTO/TN3/001"));
    res = await save(owner.page, "investigation-form", { cause: "Aeration blower tripped overnight", containment: "Outlet diverted to the holding tank" }, "/investigation");
    check("owner recorded the investigation", res.ok());
    check("the owner has no closure form", (await owner.page.getByTestId("decision-form").count()) === 0);

    // ---------------------------------------------------------------- 4. corrective action in the shared register
    await officer.go("/environment/exceptions/" + eid);
    res = await save(officer.page, "action-form", { title: "Repair the blower trip interlock", owner: own2.id, band: "moderate" }, "/actions");
    check("officer assigned a corrective action", res.ok());
    const action = (await res.json()).actions[0];
    const ref = { clientUuid: crypto.randomUUID(), kind: "photo", purpose: "after", sha256: crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"), bytes: fs.statSync(photo).size, mime: "image/jpeg", capturedAt: new Date().toISOString() };
    const done = await call(own2.token, "POST", `/actions/${action.id}/complete`, { clientUuid: crypto.randomUUID(), completionNote: "Interlock repaired and tested", causeAddressed: "Trip relay was bypassed", media: [ref], capturedAt: new Date().toISOString() });
    for (const u of done.uploads || []) assert((await fetch(base + u.url, { method: "PUT", headers: { Authorization: "Bearer " + own2.token, "Content-Type": "image/jpeg" }, body: fs.readFileSync(photo) })).ok);
    const closing = async (token, expected) => call(token, "POST", `/environment/exceptions/${eid}/close`, { revision: (await call(so.token, "GET", "/environment/exceptions/" + eid)).revision, note: "Checked" }, expected);
    await closing(so2.token, 409);
    check("closure is refused while the action is unverified");
    await call(so2.token, "POST", `/actions/${action.id}/verify`, { clientUuid: crypto.randomUUID(), result: "effective", method: "re_inspection", reason: "", capturedAt: new Date().toISOString() });
    await closing(so2.token, 409);
    check("closure is refused until a resample is within the limit");

    // ---------------------------------------------------------------- 5. the resample is a second result
    await worker.go("/environment/exceptions/" + eid);
    await worker.page.getByRole("link", { name: "Record the resample" }).click();
    await worker.page.getByTestId("result-form").waitFor();
    res = await save(worker.page, "result-form", { sampledAt: at(day + 2), value: "180", sampleId: "S-" + day + "-R", method: "Synthetic method", laboratory: "Synthetic Lab", report: photo }, "/results");
    const again = (await res.json()).id;
    check("operator recorded the resample from the exception", res.ok() && again !== firstId);
    await officer.go("/environment/results/" + again);
    res = await save(officer.page, "validate-form", { decision: "validated" }, "/validate");
    check("the resample is within the limit", (await res.json()).evaluation === "within");

    // ---------------------------------------------------------------- 6. independent closure
    await closing(own1.token, 403);
    check("the owner cannot close their own exception");
    const verifier = await open(browser, "SO2-TN3");
    await verifier.go("/environment/exceptions/" + eid);
    res = await save(verifier.page, "decision-form", { note: "Interlock test witnessed; resample report checked" }, "/close");
    check("an independent safety officer closed the exception", res.ok());
    await verifier.page.getByText("Closed").first().waitFor();
    await verifier.page.screenshot({ path: path.join(out, "env-exception-closed.png"), fullPage: true });
    const original = await call(so.token, "GET", "/environment/results/" + firstId);
    check("the original exceedance is unchanged after closure", original.evaluation === "exceeded" && Number(original.value) === 310 && original.resamples.length === 1);

    // ---------------------------------------------------------------- 7. the missing reading stays missing until entered
    await officer.go("/environment/plants/" + plant.id);
    const report = officer.page.locator("section", { has: officer.page.getByRole("heading", { name: "Monthly plant report" }) });
    await report.locator('input[type="month"]').fill(period);
    await report.getByRole("button", { name: "Show report" }).click();
    await report.getByText(caseNo).waitFor();
    let live = await call(so.token, "GET", `/environment/plants/${plant.id}/monthly?period=${period}`);
    const dayIso = at(day).slice(0, 10);
    check("the monthly report lists the day's outlet reading as missing", live.streams.outlet.missingDays.includes(dayIso));
    check("the closed exceedance is still in the monthly report", (await report.innerText()).includes(caseNo) && live.parameters.find((p) => p.parameter === "COD").exceeded >= 1);
    await worker.go("/environment/plants/" + plant.id);
    check("a changed reading needs a reason", (await flow("outlet", "measured", "90", "")).status() === 400);
    res = await flow("outlet", "measured", "90", "Read from the totaliser after the display was repaired");
    check("late outlet reading saved as a new revision", res.ok() && (await res.json()).revision >= 2);
    live = await call(so.token, "GET", `/environment/plants/${plant.id}/monthly?period=${period}`);
    check("the water balance now includes that day", !live.streams.outlet.missingDays.includes(dayIso) && live.streams.outlet.lateEntries >= 1 && live.balance.treatment.days >= 1);

    // ---------------------------------------------------------------- 8. submit the month; the copy is frozen
    await report.getByRole("button", { name: "Show report" }).click();
    const [submitted] = await Promise.all([
      officer.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/monthly")),
      report.getByRole("button", { name: "Submit this month's report" }).click(),
    ]);
    check("officer submitted the monthly report", submitted.ok());
    const copy = await submitted.json();
    await officer.go("/environment/reports/" + copy.id);
    await officer.page.getByText(caseNo).waitFor();
    check("the submitted copy shows the exceedance and its closure", (await officer.page.locator("main.sw-register").innerText()).includes("Limit exceeded"));
    await officer.page.screenshot({ path: path.join(out, "env-monthly-report.png"), fullPage: true });

    // ---------------------------------------------------------------- 9. the auditor traces control -> evidence -> record
    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go("/standards");
    await auditor.page.getByTestId("ims-metric").waitFor();
    await auditor.page.locator("main.sw-register select").first().selectOption(site);
    await auditor.page.getByRole("link", { name: /ISO 14001:2026 · 9\.1\.1/ }).click();
    await auditor.page.getByRole("link", { name: caseNo }).waitFor();
    check("auditor finds the result and the exception under the ISO 14001 control", (await auditor.page.locator("main.sw-register").innerText()).includes("linked automatically"));
    await auditor.page.screenshot({ path: path.join(out, "env-control-evidence.png"), fullPage: true });
    await auditor.page.getByRole("link", { name: caseNo }).click();
    await auditor.page.getByRole("heading", { name: caseNo }).waitFor();
    const seen = await auditor.page.locator("main.sw-register").innerText();
    check("auditor opens the exception from the control and sees source limit, original, resample and closure", ["EXAMPLE/CTO/TN3/001", "310", "180", "Closed"].every((x) => seen.includes(x)));
    const asAuditor = await call(auditor.token, "GET", "/environment/exceptions/" + eid);
    check("the auditor is offered no write on the exception", (await auditor.page.locator("main.sw-register form").count()) === 0
      && !asAuditor.canInvestigate && !asAuditor.canAssign && !asAuditor.canClose && !asAuditor.canReopen);
    await call(auditor.token, "POST", `/environment/exceptions/${eid}/reopen`, { revision: asAuditor.revision, note: "x" }, 403);
    check("the server refuses an auditor's write");

    // ---------------------------------------------------------------- 10. scope, review and translation
    const other = await login("SO-TN1");
    await call(other.token, "GET", "/environment/exceptions/" + eid, undefined, 404);
    await call(other.token, "GET", "/environment/results/" + firstId, undefined, 404);
    check("another site's officer cannot open the exception or the result by direct link");
    if (!control.current) {
      await call(own1.token, "POST", `/ims/controls/${control.id}/reviews`, { conclusion: "current", note: "x", reviewedOn: new Date().toISOString().slice(0, 10), nextReview: "2099-01-01" }, 403);
      await call(ver.token, "POST", `/ims/controls/${control.id}/reviews`, { conclusion: "current", note: "Sampled the exceedance, its resample and closure", reviewedOn: new Date().toISOString().slice(0, 10), nextReview: new Date(Date.now() + 90 * 864e5).toISOString().slice(0, 10) });
    }
    const metric = (await call(so.token, "GET", "/ims/sites/" + site)).metric;
    check("the dashboard metric counts the reviewed control: " + metric.current + " of " + metric.applicable, metric.current >= 1 && metric.applicable >= metric.current);
    await inLanguage("VER-TN3", "ta", async () => {
      const tamil = await open(browser, "VER-TN3");
      await tamil.go("/environment/exceptions/" + eid);
      await tamil.page.getByRole("heading", { name: caseNo }).waitFor();
      await tamil.page.getByText("மூடப்பட்டது").first().waitFor();
      const ta = await tamil.page.locator("main.sw-register").innerText();
      check("the exception page renders in Tamil with no untranslated keys", !/\b(env|ims|cns|reg|action)\.[a-zA-Z_.]+/.test(ta) && !/Investigation|Closed|Limit exceeded/.test(ta));
      await tamil.page.screenshot({ path: path.join(out, "env-exception-tamil.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
