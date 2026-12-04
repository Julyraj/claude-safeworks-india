/* The company hierarchy in a real browser.
   A worker's report reaches the site group only after the safety officer of the same location approves it and names
   the responsible person, the department and the due date; the responsible person closes it and a safety officer
   approves the closure. A permit goes first to the approver named when the location was set up, then to the safety
   officer, and the head of the location can stop the work with a reason. Checklists are filled by safety officers
   only. The EHS Head assigns a safety audit; the auditor's points go to the EHS Head, who shares them with the site.
   The site dashboard and the EHS Head dashboard show it all, with the day's report as a file. The CEO and the
   head-office safety officer see everything and change nothing.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/hierarchy.cjs

   See preview.cjs for the environment variables. Uses the synthetic KA1 (construction site) and KA2 (factory) demo
   users and only adds records. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("hierarchy");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const id = () => crypto.randomUUID();
const now = () => new Date().toISOString();
const two = (n) => String(n).padStart(2, "0");
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
};
const text = (page) => page.locator("main.sw-register").innerText();
const shot = (s, name) => s.page.screenshot({ path: path.join(out, name + ".png"), fullPage: true });

(async () => {
  const so1 = await login("SO-KA1"), sh1 = await login("SH-KA1"), si1 = await login("SI-KA1"), own1 = await login("OWN-KA1-1"), w1 = await login("WORKER-KA1-1");
  const so2 = await login("SO-KA2"), dh2 = await login("DH-KA2"), own2 = await login("OWN-KA2-3"), w2 = await login("WORKER-KA2-1");
  const hse = await login("HSE01"), ceo = await login("CEO01", "admin"), hoso = await login("HOSO01", "admin"), ver2 = await login("VER-KA2");
  const ka1 = so1.me.sites.find((s) => s.code === "KA1").id, ka2 = so2.me.sites.find((s) => s.code === "KA2").id;
  const setup1 = await call(so1.token, "GET", "/permits/setup/" + ka1), setup2 = await call(so2.token, "GET", "/permits/setup/" + ka2);
  const report = (who, site, setup, description, extra = {}, expected) => call(who.token, "POST", "/observations", {
    clientUuid: id(), siteId: site, areaId: setup.areas[0].id, lat: null, lng: null, accuracyM: null, capturedAt: now(), channel: "app", reporterType: "employee",
    anonymous: false, type: "unsafe_condition", categoryCodes: ["HEIGHT"], description, descriptionLang: "en", fixedOnSpot: false, imminentDanger: false, media: [], ...extra }, expected);
  const complete = async (who, actionId, note) => {
    const ref = { clientUuid: id(), kind: "photo", purpose: "after", sha256: crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"), bytes: fs.statSync(photo).size, mime: "image/jpeg", capturedAt: now() };
    const done = await call(who.token, "POST", `/actions/${actionId}/complete`, { clientUuid: id(), completionNote: note, causeAddressed: "Found during the round", media: [ref], capturedAt: now() });
    for (const u of done.uploads || []) await fetch(base + u.url, { method: "PUT", headers: { Authorization: "Bearer " + who.token, "Content-Type": "image/jpeg" }, body: fs.readFileSync(photo) });
  };
  const approveClosure = (who, actionId, expected) => call(who.token, "POST", `/actions/${actionId}/verify`, { clientUuid: id(), result: "effective", method: "re_inspection", reason: "", capturedAt: now() }, expected);

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. a worker's report, the safety officer, the site group
    const leak = "Oil leak under the hydraulic press (demo " + tag + ")";
    const obs = await report(w2, ka2, setup2, leak);
    const head = await open(browser, "DH-KA2");
    await head.go("/site-group");
    await head.page.getByTestId("grp-open").waitFor();
    check("before the safety officer approves it, a worker's report is not in the site group", !(await text(head.page)).includes(obs.caseNo));
    await call(dh2.token, "GET", "/observations/" + obs.id, undefined, 404);
    const maint = (await call(dh2.token, "GET", "/site-group")).departments.find((d) => d.code === "MAINT");
    const elec = (await call(dh2.token, "GET", "/site-group")).departments.find((d) => d.code === "ELEC");
    const due = new Date(Date.now() + 5 * 864e5).toISOString();
    const triaged = await call(so2.token, "POST", `/observations/${obs.id}/triage`, {
      clientUuid: id(), decision: "accept_assign", categoryCodes: ["HEIGHT"], likelihood: 2, severity: 3, is3786Code: "B-2", employerInvolvedId: setup2.contractors[0].id, capturedAt: now(),
      actions: [{ clientUuid: id(), title: "Replace the hose and clean the floor " + tag, problem: "Hose worn", actionType: "corrective", controlLevel: "engineering", ownerUserId: own2.id, departmentId: maint.id, dueAt: due }] });
    const action = triaged.actions[0];
    check("the safety officer approved it, naming the responsible person, the department and the due date", triaged.status === "action_assigned" && !!triaged.sharedAt && action.departmentId === maint.id);
    await head.go("/site-group");
    const post = head.page.getByTestId("grp-posts").locator("li").filter({ hasText: obs.caseNo });
    await post.waitFor();
    const line = await post.innerText();
    check("the department head sees it in the site group with the person, the department and the due date",
      line.includes(leak) && line.includes("Responsible") && line.includes("MAINT") && line.includes(iso(5)) && line.includes("Not done yet"));
    await shot(head, "site-group-phone");
    await head.page.getByTestId("grp-department").selectOption(elec.id);
    await head.page.waitForResponse((r) => r.url().includes("departmentId=" + elec.id)).catch(() => {});
    await head.page.waitForTimeout(400);
    check("narrowed to another department the post is not listed", !(await text(head.page)).includes(obs.caseNo));
    await head.page.getByTestId("grp-department").selectOption(maint.id);
    await post.waitFor();
    check("narrowed to its own department it is listed", true);
    check("a worker outside the group cannot open the site group", (await call(w2.token, "GET", "/site-group")).sites.length === 0);
    await call(w2.token, "GET", "/site-group?siteId=" + ka2, undefined, 404);
    await approveClosure(dh2, action.id, 403);
    await complete(own2, action.id, "Hose replaced, floor cleaned");
    await head.go("/site-group");
    await head.page.getByTestId("grp-awaiting").click();
    await post.waitFor();
    check("after the responsible person closes it, the group sees it waiting for the safety officer", (await post.innerText()).includes("waiting for the safety officer"));
    await approveClosure(own2, action.id, 403);
    await approveClosure(ver2, action.id, 403);
    check("the old Verifier role cannot approve a closure");
    await approveClosure(so2, action.id);
    await head.go("/site-group");
    await head.page.getByTestId("grp-closed").click();
    await post.waitFor();
    check("the safety officer approved the closure and the post is closed", (await post.innerText()).includes("Closure approved by"));
    check("the observation itself is closed", (await call(so2.token, "GET", "/observations/" + obs.id)).status === "closed");

    // ---------------------------------------------------------------- 2. where a point came from; checklists are for safety officers
    await report(w1, ka1, setup1, "Worker tries to tag a safety walk " + tag, { origin: "safety_walk" }, 403);
    const walk = await report(so1, ka1, setup1, "Edge protection missing at the east stair (demo " + tag + ")", { origin: "safety_walk", originNote: "Morning safety walk" });
    check("a safety officer's point is marked as coming from a safety walk; a worker cannot mark one", walk.origin === "safety_walk");
    const officer = await open(browser, "SO-KA1");
    await officer.go("/report");
    await officer.page.getByTestId("origin-box").waitFor();
    check("the safety officer's report form asks where the point is from", (await officer.page.getByTestId("origin").locator("option").count()) === 3);
    const worker = await open(browser, "WORKER-KA1-1");
    await worker.go("/report");
    await worker.page.getByTestId("description").waitFor();
    check("a worker's report form does not", (await worker.page.getByTestId("origin-box").count()) === 0);
    await worker.go("/inspections");
    await worker.page.getByTestId("officer-only").waitFor();
    check("a worker sees no button to start a checklist", (await worker.page.getByTestId("start-inspection").count()) === 0);
    const versions = await call(so1.token, "GET", "/inspections/templates?siteId=" + ka1);
    const run = { clientUuid: id(), templateVersionId: (versions.items || versions)[0].id, siteId: ka1, areaId: setup1.areas[0].id, trigger: "spot", startedAt: now() };
    await call(w1.token, "POST", "/inspections/runs", run, 403);
    await call(own1.token, "POST", "/inspections/runs", { ...run, clientUuid: id() }, 403);
    check("the server refuses a checklist started by a worker or a supervisor", true);
    await officer.go("/inspections");
    await officer.page.getByTestId("start-inspection").waitFor();
    check("the safety officer has the button", true);

    // ---------------------------------------------------------------- 3. a permit: the named approver first, then the safety officer
    const listed = await call(own1.token, "GET", "/permits/approvers/" + ka1);
    check("the construction site has its in-charge named as the permit approver", listed.approvers.some((a) => a.user_id === si1.id && !a.department_id) && listed.canAssign === false);
    const console1 = await open(browser, "SH-KA1", "admin");
    await console1.go("/sites/" + ka1 + "/approvers");
    await console1.page.getByTestId("approver-list").waitFor();
    check("site set-up in the console has a Permit approvers tab that lists the in-charge", (await console1.page.getByTestId("permit-approvers").innerText()).includes("In-charge KA1")
      && (await console1.page.getByTestId("approver-form").count()) === 1);
    await shot(console1, "permit-approvers-console");
    const draft = await call(so1.token, "POST", "/permits/templates", {
      siteId: ka1, category: "height-" + tag.toLowerCase(), title: "Work at height (demo " + tag + ")", procedureRef: "Example work-at-height procedure (demonstration)",
      config: { controls: ["Harness anchored"], approvalRoles: ["site_safety_officer"], performerRoles: ["action_owner"], activationRoles: ["site_safety_officer"] } });
    await call(sh1.token, "POST", `/permits/templates/${draft.id}/approve`, {});
    const t0 = Date.now();
    const permit = await call(own1.token, "POST", "/permits", {
      templateId: draft.id, clientId: id(),
      job: { scope: "Fix cladding at level 4 (demo " + tag + ")", areaId: setup1.areas[0].id, contractorId: setup1.contractors[0].id, crew: [own1.id],
             validFrom: new Date(t0 - 3600e3).toISOString(), validUntil: new Date(t0 + 3 * 3600e3).toISOString(), riskAssessment: "Example JSA",
             controls: { "Harness anchored": true }, publicConditions: "Area below barricaded" } });
    const purl = "/permits/" + permit.id;
    const move = async (who, op, expected, reason = "Demonstration") => call(who.token, "POST", `${purl}/transition/${op}`, { version: (await call(who.token, "GET", purl)).version, reason }, expected);
    await move(own1, "submit");
    let p = await call(so1.token, "GET", purl);
    check("a submitted permit waits for the head of the location first, then the safety officer",
      p.approvalChain.join(">") === "line_approver>site_safety_officer" && p.nextApproval === "line_approver" && !p.allowedOperations.includes("authorize"));
    await move(so1, "authorize", 403);
    const incharge = await open(browser, "SI-KA1");
    await incharge.go(purl);
    await incharge.page.getByTestId("approval-chain").waitFor();
    check("the in-charge sees the approval order on the permit", (await incharge.page.getByTestId("approval-chain").innerText()).includes("Waiting for"));
    await Promise.all([
      incharge.page.waitForResponse((r) => r.url().includes("/transition/authorize")),
      incharge.page.getByRole("button", { name: "Authorize this revision" }).click(),
    ]);
    p = await call(so1.token, "GET", purl);
    check("after the in-charge approves, the permit reaches the safety officer", p.state === "submitted" && p.nextApproval === "site_safety_officer" && p.allowedOperations.includes("authorize"));
    await move(so1, "authorize");
    await move(own1, "accept");
    await move(so1, "activate");
    check("after the safety officer's approval the work can start", (await call(own1.token, "GET", purl)).state === "active");
    await call(w1.token, "POST", `${purl}/transition/suspend`, { version: (await call(so1.token, "GET", purl)).version, reason: "Not mine to stop" }, 403);
    await incharge.go(purl);
    await incharge.page.getByRole("button", { name: "Suspend work" }).waitFor();
    await incharge.page.locator("main.sw-register section label input").first().fill("Working without a harness " + tag);
    await Promise.all([
      incharge.page.waitForResponse((r) => r.url().includes("/transition/suspend")),
      incharge.page.getByRole("button", { name: "Suspend work" }).click(),
    ]);
    p = await call(so1.token, "GET", purl);
    const stop = p.events[p.events.length - 1];
    check("the head of the location stopped the work; the reason and the person are on the record",
      p.state === "suspended" && stop.detail.reason === "Working without a harness " + tag && stop.detail.by.includes("In-charge KA1"));
    await incharge.go(purl);
    await incharge.page.getByText("Working without a harness " + tag).first().waitFor();
    check("the reason shows in the permit's timeline", true);
    await shot(incharge, "permit-stopped-phone");

    // ---------------------------------------------------------------- 4. a safety audit, from assignment to closure
    const manager = await open(browser, "HSE01", "admin");
    await manager.go("/safety-audits");
    const title = "Quarterly safety audit " + tag;
    let res = await save(manager.page, "saudit-form", { site: ka1, on: iso(0), auditor: so2.id, title, scope: "Work at height and housekeeping" }, "/safety-audits");
    const audit = await res.json();
    check("the EHS Head assigned a safety audit of a site to a safety officer for a date", res.status() === 201 && audit.status === "assigned" && audit.case_no.includes("KA1"));
    const aurl = "/safety-audits/" + audit.id;
    await call(so1.token, "POST", aurl + "/points", { clientId: id(), description: "Not my audit", band: "low" }, 403);
    const auditor = await open(browser, "SO-KA2");
    await auditor.go(aurl);
    res = await save(auditor.page, "saudit-point-form", { description: "Scaffold tags out of date at block B " + tag, recommendation: "Re-inspect and re-tag", location: "Block B", band: "high", photo }, "/points");
    check("the auditor recorded a point of this audit with a photo", res.status() === 201);
    res = await save(auditor.page, "saudit-point-form", { description: "Loose material on the level 3 edge " + tag, band: "moderate" }, "/points");
    check("and a second point", res.status() === 201);
    const general = await call(so1.token, "GET", "/observations?siteId=" + ka1 + "&q=" + encodeURIComponent("Scaffold tags out of date"));
    check("audit points are kept apart from the common observations", (general.items || []).length === 0);
    const before = await call(sh1.token, "GET", aurl);
    check("the site knows the audit is planned but does not see the points yet", before.pointsHidden === true && before.points.length === 0);
    res = await save(auditor.page, "saudit-submit-form", { summary: "Two points, one high" }, "/submit");
    check("the auditor sent the audit to the EHS Head", (await res.json()).status === "submitted");
    await manager.go(aurl);
    await manager.page.getByTestId("saudit-share-form").waitFor();
    const drafts = (await call(hse.token, "GET", aurl)).points;
    const values = { note: "Close both before the next pour" };
    for (const pt of drafts) Object.assign(values, { ["owner_" + pt.id]: own1.id, ["due_" + pt.id]: iso(7) });
    res = await save(manager.page, "saudit-share-form", values, "/share");
    const shared = await res.json();
    check("the EHS Head reviewed it once and shared it with the site, with a responsible person and a due date for each point",
      shared.status === "shared" && shared.points.every((x) => x.status === "open" && x.action_case_no && x.due_at));
    await shot(manager, "safety-audit-shared-console");
    const group = await open(browser, "SI-KA1");
    await group.go(aurl);
    await group.page.getByTestId("saudit-points").waitFor();
    const seen = await group.page.getByTestId("saudit-report").innerText();
    check("the site's people see the shared audit with its points, the responsible person and the due dates", seen.includes("Scaffold tags out of date") && seen.includes(iso(7)) && seen.includes("Shared with the site"));
    await shot(group, "safety-audit-site-phone");
    const csv = await call(si1.token, "GET", aurl + "/report.csv");
    check("the audit report downloads as a CSV file", typeof csv === "string" && csv.includes("Scaffold tags out of date"));
    for (const pt of shared.points) {
      await complete(own1, pt.action_id, "Done " + tag);
      await approveClosure(sh1, pt.action_id, 403);
      await approveClosure(so1, pt.action_id);
    }
    check("the project head cannot approve a closure");
    check("when the safety officer approves the last closure the audit closes", (await call(hse.token, "GET", aurl)).status === "closed");

    // ---------------------------------------------------------------- 5. the site dashboard and the EHS Head dashboard
    const site = await open(browser, "SH-KA1", "admin");
    await site.go("/overview");
    await site.page.getByTestId("ov-observations").waitFor();
    const mine = await call(sh1.token, "GET", `/overview?from=${iso(0)}&to=${iso(0)}`);
    check("the site dashboard counts today's observation, safety walk point, permit and audit",
      mine.wide === false && mine.totals.observations.raised >= 1 && mine.totals.safetyWalks.points >= 1 && mine.totals.permits.stopped >= 1 && mine.totals.audits.held >= 1);
    check("and shows them on the page", (await site.page.getByTestId("ov-report").innerText()).includes("Edge protection missing")
      && (await site.page.getByTestId("ov-permit-table").innerText()).includes("Working without a harness " + tag)
      && (await site.page.getByTestId("ov-audit-table").innerText()).includes(title));
    // each list has a chart over it: one bar split into the same counts the tiles and the table give
    const legend = (h, id) => h.page.getByTestId(id).locator(".chart-legend span[data-part]")
      .evaluateAll((els) => Object.fromEntries(els.map((e) => [e.dataset.part, Number(e.querySelector("b").textContent)])));
    const obsChart = await legend(site, "ov-chart-obs"), permitChart = await legend(site, "ov-chart-permits");
    const mo = mine.totals.observations;
    check("a chart over the observation list splits it into new, open, overdue, waiting and closed",
      obsChart.new === mo.new && obsChart.open === mo.open - mo.overdue && obsChart.overdue === mo.overdue && obsChart.awaiting === mo.awaiting && obsChart.closed === mo.closed
      && obsChart.new + obsChart.open + obsChart.overdue + obsChart.awaiting + obsChart.closed === mo.raised);
    check("and a chart over the permit list shows the stopped permit", permitChart.stopped === mine.totals.permits.stopped && permitChart.stopped >= 1
      && (await site.page.getByTestId("ov-chart-permits").locator('.tc-seg[data-part="stopped"]').count()) === 1);
    await site.page.getByTestId("ov-chart-permits").locator('.tc-seg[data-part="stopped"]').focus();
    check("a part of a chart says what it is on keyboard focus", (await site.page.locator(".chart-tip").innerText()).includes("Stopped"));
    await site.page.getByTestId("ov-mode").selectOption("week");
    await site.page.getByTestId("ov-observations").waitFor();
    await site.page.getByTestId("ov-mode").selectOption("custom");
    await site.page.getByTestId("ov-from").waitFor();
    check("the period can be a day, a week, a month or chosen dates", (await site.page.getByTestId("ov-mode").locator("option").count()) === 4);
    await shot(site, "site-dashboard-console");
    const file = await call(sh1.token, "GET", `/overview/report.csv?what=observations&from=${iso(0)}&to=${iso(0)}`);
    check("the day's observation report downloads as a CSV file", typeof file === "string" && file.startsWith("case_no") && file.includes("safety_walk"));
    const points = await call(sh1.token, "GET", `/overview/report.csv?what=audit_points&from=${iso(0)}&to=${iso(0)}`);
    check("and the day's audit report", typeof points === "string" && points.includes("Scaffold tags out of date"));
    await site.page.emulateMedia({ media: "print" });
    check("the printed page (Save as PDF) keeps the report and drops the buttons", (await site.page.getByTestId("ov-report").isVisible()) && !(await site.page.getByTestId("ov-print").isVisible()));
    check("with its charts", await site.page.getByTestId("ov-chart-obs").isVisible());
    await shot(site, "site-dashboard-print");
    await site.page.pdf({ path: path.join(out, "site-dashboard.pdf"), format: "A4" }).catch(() => {});
    await site.page.emulateMedia({ media: "screen" });

    await manager.go("/overview");
    await manager.page.getByTestId("ov-by-site").waitFor();
    const all = await call(hse.token, "GET", `/overview?from=${iso(0)}&to=${iso(0)}`);
    check("the EHS Head dashboard covers every site and plant", all.wide === true && all.bySite.length >= 5 && (await manager.page.locator("main.sw-register h1").innerText()) === "EHS Head dashboard");
    check("with one bar a site over the table of sites", (await manager.page.getByTestId("ov-chart-sites").locator(".tc-row").count()) === all.bySite.length);
    const byOfficer = await call(hse.token, "GET", `/overview?from=${iso(0)}&to=${iso(0)}&officerId=${so1.id}`);
    check("it narrows by safety officer", byOfficer.observations.length >= 1 && byOfficer.observations.every((o) => o.site_code === "KA1"));
    const closed = await call(hse.token, "GET", `/overview?from=${iso(0)}&to=${iso(0)}&state=closed&siteId=${ka2}`);
    check("and by site with open or closed", closed.observations.some((o) => o.id === obs.id) && closed.observations.every((o) => o.state === "closed"));
    await manager.page.getByTestId("ov-site").selectOption(ka2);
    await manager.page.getByTestId("ov-area").waitFor();
    check("choosing one site offers its locations", (await manager.page.getByTestId("ov-area").locator("option").count()) > 1);
    await shot(manager, "ehs-head-dashboard-console");
    // the console's Dashboard: a chart over each of its tables (departments; days to close and repeat findings when they have rows)
    const ymd = (d) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
    const ins = await call(hse.token, "GET", `/insights?level=site&from=${ymd(new Date(Date.now() - 89 * 86400000))}&to=${ymd(new Date())}`);
    await manager.go("/dashboard");
    await manager.page.getByTestId("dash-departments").waitFor();
    const rows = (id) => manager.page.getByTestId(id).locator(".tc-row").count();
    check("the console Dashboard draws the departments' reports and open actions as bars over the table",
      (await rows("chart-dept-reports")) === Math.min(10, ins.byDepartment.filter((r) => r.reports > 0).length)
      && (await rows("chart-dept-open")) === Math.min(10, ins.byDepartment.filter((r) => r.open > 0).length)
      && ins.byDepartment.some((r) => r.reports > 0 || r.open > 0));
    await shot(manager, "console-dashboard-charts");
    await call(w1.token, "GET", "/overview", undefined, 404);
    check("a worker has no dashboard", true);

    // ---------------------------------------------------------------- 6. above the sites: see everything, change nothing
    for (const top of [ceo, hoso]) {
      const o = await call(top.token, "GET", `/overview?from=${iso(0)}&to=${iso(0)}`);
      if (!(o.wide && o.bySite.length >= 5)) check("an account above the sites sees every site", false);
      await report(top, ka1, setup1, "Should not be saved", {}, 403);
      await call(top.token, "POST", `/observations/${walk.id}/triage`, { clientUuid: id(), decision: "discard", reasonCode: "x", reasonText: "x", capturedAt: now() }, 403);
      await call(top.token, "POST", "/safety-audits", { clientId: id(), siteId: ka1, title: "Not allowed", auditOn: iso(0), auditorId: so2.id }, 403);
    }
    check("the CEO and the head-office safety officer see every site and can change nothing", true);
    const chief = await open(browser, "CEO01", "admin");
    await chief.go("/overview");
    await chief.page.getByTestId("ov-by-site").waitFor();
    await chief.go(aurl);
    await chief.page.getByTestId("saudit-points").waitFor();
    check("the CEO reads the audit and has no buttons that change it", (await chief.page.locator("main.sw-register form").count()) === 0);
    await shot(chief, "ceo-dashboard-console");

    // ---------------------------------------------------------------- 7. in Tamil
    await inLanguage("DH-KA2", "ta", async () => {
      const ta = await open(browser, "DH-KA2");
      await ta.go("/site-group");
      await ta.page.getByTestId("grp-open").waitFor();
      const pack = JSON.parse(fs.readFileSync(path.join(__dirname, "../web/src/shared/i18n/hier.ta.json"), "utf8"));
      const en = JSON.parse(fs.readFileSync(path.join(__dirname, "../web/src/shared/i18n/hier.en.json"), "utf8"));
      check("the site group is shown in Tamil", pack["nav.siteGroup"] !== en["nav.siteGroup"] && (await ta.page.locator("main.sw-register h1").innerText()) === pack["nav.siteGroup"]);
      await shot(ta, "site-group-tamil");
      await ta.ctx.close();
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
