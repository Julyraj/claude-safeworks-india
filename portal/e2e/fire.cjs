/* Scenario F (fire part) in a real browser: a fire-system impairment blocks a hot-work job under the site's approved
   permit rule until a site head authorises the return to service; a stale tab cannot restart the job.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/fire.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN1 demo users and only adds records. */
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("fire");
const tag = crypto.randomUUID().slice(0, 6);

(async () => {
  // ---------------------------------------------------------------- set-up through the API, each step by its proper role
  const so = await login("SO-TN1"), sh = await login("SH-TN1"), own = await login("OWN-TN1-1"), soAdmin = await login("SO-TN1", "admin");
  const site = so.me.sites.find((s) => s.code === "TN1").id;
  const setup = await call(so.token, "GET", "/permits/setup/" + site);
  const area = setup.areas[0];
  // An earlier run that stopped half way leaves its demo impairment open, and that would rightly block this run's job.
  // Finish those through the proper steps: the officer records the test, the site head returns the system to service.
  const evidence = { name: "test-record.jpg", content: fs.readFileSync(photo).toString("base64") };
  for (const left of (await call(so.token, "GET", "/fire/impairments?status=open&siteId=" + site)).impairments.filter((i) => i.system.includes("(demo "))) {
    const u = "/fire/impairments/" + left.id;
    let cur = await call(so.token, "GET", u);
    if (cur.status !== "tested") cur = await call(so.token, "POST", u + "/test", { revision: cur.revision, test: "Closed by the browser test set-up", evidence });
    await call(sh.token, "POST", u + "/return", { revision: cur.revision, note: "Closed by the browser test set-up" });
  }
  // the site's approved rule for this category: no authorisation or start while a fire system is impaired in the area
  const draft = await call(so.token, "POST", "/permits/templates", {
    siteId: site, category: "hot-work-" + tag, title: "Hot work (demo " + tag + ")", procedureRef: "Example hot-work procedure (demonstration)",
    config: { controls: ["Fire watch posted"], approvalRoles: ["site_safety_officer"], performerRoles: ["action_owner"], activationRoles: ["site_safety_officer"], blockedByFireImpairment: true },
  });
  await call(so.token, "POST", `/permits/templates/${draft.id}/approve`, {}, 403);
  await call(sh.token, "POST", `/permits/templates/${draft.id}/approve`, {});
  check("site head approved a hot-work permit rule that names fire impairments as a block");
  const hydrant = await call(soAdmin.token, "POST", "/admin/assets", { siteId: site, areaId: area.id, assetClass: "hydrant", tagNo: "HY-" + tag.toUpperCase() });
  const now = Date.now();
  const permit = await call(own.token, "POST", "/permits", {
    templateId: draft.id, clientId: crypto.randomUUID(),
    job: { scope: "Weld handrail bracket (demo " + tag + ")", areaId: area.id, contractorId: setup.contractors[0].id, crew: [own.id],
           validFrom: new Date(now - 3600e3).toISOString(), validUntil: new Date(now + 3 * 3600e3).toISOString(), riskAssessment: "Example JSA",
           controls: { "Fire watch posted": true }, publicConditions: "Fire watch stays 30 minutes after work" },
  });
  const purl = "/permits/" + permit.id;
  const move = async (who, op, expected, version) => call(who.token, "POST", `${purl}/transition/${op}`,
    { version: version ?? (await call(who.token, "GET", purl)).version, reason: "Demonstration" }, expected);
  await move(own, "submit");
  const permitCase = (await call(so.token, "GET", purl)).case_no;

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. the officer reports the impairment on a phone
    const officer = await open(browser, "SO-TN1");
    await officer.go("/fire");
    const form = officer.page.getByTestId("impairment-form");
    await form.locator('[name="site"]').selectOption(site);
    await form.locator(`[name="area"][value="${area.id}"]`).waitFor();
    let res = await save(officer.page, "impairment-form", {
      system: "Hydrant line, " + area.code + " (demo " + tag + ")", planned: "no", responsible: own.id, reason: "Valve found leaking during the weekly check",
      interim: "Two extra extinguishers and a fire watch at the stair", area: [area.id], asset: [hydrant.id],
    }, "/fire/impairments");
    check("officer reported the impairment", res.ok());
    const made = await res.json();
    await officer.page.getByRole("link", { name: made.case_no }).waitFor();
    check("the affected job was counted when the impairment was reported", made.affectedPermits >= 1);
    await officer.page.screenshot({ path: path.join(out, "fire-report-phone.png"), fullPage: true });
    const furl = "/fire/impairments/" + made.id;

    // ---------------------------------------------------------------- 2. it is visible where work is planned and to every worker
    const supervisor = await open(browser, "OWN-TN1-1");
    await supervisor.go("/permits");
    await supervisor.page.getByTestId("impairment-banner").waitFor();
    check("the shift supervisor sees the open impairment on the permits page", (await supervisor.page.getByTestId("impairment-banner").innerText()).includes(made.case_no));
    await supervisor.page.screenshot({ path: path.join(out, "fire-permit-banner.png") });
    const notes = await call(own.token, "GET", "/me/notifications");
    check("the supervisor of the affected job was notified", JSON.stringify(notes).includes(made.case_no));
    const worker = await open(browser, "WORKER-TN1-1");
    await worker.go("/fire");
    await worker.page.getByRole("link", { name: made.case_no }).waitFor();
    check("a worker sees what is out of service and the interim measures, with no report form",
      (await worker.page.locator("main.sw-register").innerText()).includes("fire watch at the stair") && (await worker.page.getByTestId("impairment-form").count()) === 0);
    check("a worker is not shown which jobs are affected", (await call((await login("WORKER-TN1-1")).token, "GET", furl)).permits.length === 0);

    // ---------------------------------------------------------------- 3. the block
    const refused = await move(so, "authorize", 409);
    check("hot work in the affected area cannot be authorised: " + refused.error.slice(0, 60), refused.error.includes(made.case_no));

    // ---------------------------------------------------------------- 4. site head authorises the interim measures in the console
    const head = await open(browser, "SH-TN1", "admin");
    await head.go("/fire/" + made.id);
    await head.page.getByTestId("authorise-form").waitFor();
    const page = await head.page.locator("main.sw-register").innerText();
    check("the site head sees the affected job marked as blocked", page.includes(permitCase) && page.includes("Blocked by this impairment"));
    await call(so.token, "POST", furl + "/authorise", { revision: (await call(so.token, "GET", furl)).revision, note: "x" }, 403);
    check("the reporting officer cannot authorise the interim measures");
    res = await save(head.page, "authorise-form", { note: "Fire watch roster and extinguishers checked on site" }, "/authorise");
    check("site head authorised the interim measures", res.ok());
    await head.page.screenshot({ path: path.join(out, "fire-impairment-console.png"), fullPage: true });
    await move(so, "authorize", 409);
    check("authorised interim measures do not lift the block");

    // ---------------------------------------------------------------- 5. restoration test, then authorised return to service
    await officer.go("/fire/" + made.id);
    res = await save(officer.page, "test-form", { test: "Valve replaced; hydrant flow test passed at 7 bar", evidence: photo }, "/test");
    check("officer recorded the restoration test with its record", res.ok());
    await call(so.token, "POST", furl + "/return", { revision: (await res.json()).revision, note: "x" }, 403);
    check("the tester cannot return the system to service");
    await move(so, "authorize", 409);
    check("a test alone does not lift the block");
    await head.go("/fire/" + made.id);
    res = await save(head.page, "return-form", { note: "Flow test record checked; valve tagged" }, "/return");
    check("site head authorised the return to service", res.ok() && (await res.json()).status === "closed");
    await head.page.getByText("Returned to service").first().waitFor();
    await head.page.screenshot({ path: path.join(out, "fire-returned.png"), fullPage: true });
    const assets = await call(so.token, "GET", "/fire/assets?siteId=" + site);
    check("the hydrant is back in service in the fire equipment register", assets.find((a) => a.id === hydrant.id).status === "in_service");

    // ---------------------------------------------------------------- 6. the job proceeds; a stale tab cannot restart it
    await move(so, "authorize");
    await move(own, "accept");
    await move(so, "activate");
    check("after the return to service the permit was authorised, accepted and started");
    await supervisor.go("/permits");
    await supervisor.page.getByRole("heading", { name: "Work permits" }).waitFor();
    check("the banner is gone once nothing is impaired", (await supervisor.page.getByTestId("impairment-banner").count()) === 0);
    const second = await call(so.token, "POST", "/fire/impairments", {
      clientId: crypto.randomUUID(), siteId: site, system: "Fire pump (demo " + tag + ")", wholeSite: true, areaIds: [], assetIds: [], reason: "Pump tripped",
      planned: false, startedAt: new Date().toISOString(), interimMeasures: "Stop hot work; water tanker on standby", responsibleUserId: own.id,
    });
    const stale = (await call(so.token, "GET", purl)).version;
    await move(so, "suspend");
    await move(so, "activate", 409, stale);
    check("a stale tab cannot restart the suspended job");
    await move(own, "revalidate");
    await move(own, "submit");
    await move(so, "authorize", 409);
    check("the restart needs a fresh authorisation, which the open impairment refuses");
    const furl2 = "/fire/impairments/" + second.id;
    const tested = await call(so.token, "POST", furl2 + "/test", { revision: (await call(so.token, "GET", furl2)).revision, test: "Pump run test passed", evidence });
    await call(sh.token, "POST", furl2 + "/return", { revision: tested.revision, note: "Pump test witnessed" });
    await move(so, "authorize");
    check("after the second return to service the job can be authorised again");

    // ---------------------------------------------------------------- 7. scope, auditor and translation
    const other = await login("SO-TN3");
    await call(other.token, "GET", furl, undefined, 404);
    check("another site's officer cannot open the impairment by direct link");
    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go("/fire/" + made.id);
    await auditor.page.getByRole("heading", { name: made.case_no }).waitFor();
    const seen = await auditor.page.locator("main.sw-register").innerText();
    check("the auditor retrieves the whole record and has no write forms",
      ["Hydrant line", "fire watch at the stair", "flow test passed", "Returned to service"].every((x) => seen.includes(x)) && (await auditor.page.locator("main.sw-register form").count()) === 0);
    await inLanguage("VER-TN1", "kn", async () => {
      const kn = await open(browser, "VER-TN1");
      await kn.go("/fire/" + made.id);
      await kn.page.getByRole("heading", { name: made.case_no }).waitFor();
      const text = await kn.page.locator("main.sw-register").innerText();
      check("the impairment page renders in Kannada with no untranslated keys", /[ಀ-೿]/.test(text) && !/\b(fire|env|reg|ptw|eq)\.[a-zA-Z_.]+/.test(text) && !/Returned to service|Restoration test/.test(text));
      await kn.page.screenshot({ path: path.join(out, "fire-impairment-kannada.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
