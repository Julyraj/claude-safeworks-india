/* Scenarios I and J in a real browser.
   I: a worker's machine-guarding concern is traced by an auditor from the management-system control to the report,
      the interim control, the fix and its independent verification.
   J: an internal audit with a finding, a management review, then a revised standard: the earlier audit keeps its
      edition, the new edition opens a gap review with owners and dates, and the site evidence pack holds the
      references, evidence index, findings, actions and decisions without another site's records or restricted content.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/audits.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN2 demo users and only adds records. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("audits");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
};
const now = () => new Date().toISOString();

(async () => {
  const so = await login("SO-TN2"), sh = await login("SH-TN2"), hse = await login("HSE01"), ver = await login("VER-TN2"), so2 = await login("SO2-TN2"), worker = await login("WORKER-TN2-1");
  const own1 = await login("OWN-TN2-1"), own2 = await login("OWN-TN2-2"), lead = await login("OWN-TN2-3"), aud = await login("AUD01", "admin");
  const site = so.me.sites.find((s) => s.code === "TN2").id;
  const setup = await call(so.token, "GET", "/permits/setup/" + site);

  // ---------------------------------------------------------------- a demonstration standard with one verified edition, adopted by the site
  const code = "DEMO-OHS-" + tag;
  const std = await call(hse.token, "POST", "/ims/standards", { code, title: "Demonstration OH&S management standard", category: "organisational", publisher: "Synthetic" });
  const edition = async (name) => (await call(hse.token, "POST", `/ims/standards/${std.id}/editions`, {
    edition: name, publicationStatus: "published", verification: "verified_secondary", officialRef: "https://example.invalid/catalogue", reviewerName: "Synthetic reviewer (demo)", reviewedOn: iso(0) })).id;
  const ed1 = await edition("1");
  const adoption = { state: "adopted", basis: "organisational", reason: "Demonstration scope", adoptedOn: iso(0) };
  await call(sh.token, "POST", `/ims/sites/${site}/adoptions`, { ...adoption, editionId: ed1 });
  const control = async (clause, process, owner, reviewer) => (await call(so.token, "POST", "/ims/controls", {
    siteId: site, editionId: ed1, clauseRef: clause, summary: process + " is controlled", process, control: "Demonstration control for " + process.toLowerCase(),
    expectedEvidence: "Reports, actions and their verification", ownerUserId: owner.id, reviewerUserId: reviewer ? reviewer.id : null })).id;
  const k1 = await control("8.1.2", "Machine safeguarding", own1, ver);
  const k2 = await control("9.2", "Internal audit programme", own2, null);

  // ---------------------------------------------------------------- I. the worker's concern through to verified closure (existing workflow, by API)
  const description = "Guard missing on the bar-bending machine (demo " + tag + ")";
  const obs = await call(worker.token, "POST", "/observations", {
    clientUuid: crypto.randomUUID(), siteId: site, areaId: setup.areas[0].id, lat: null, lng: null, accuracyM: null, capturedAt: now(), channel: "app", reporterType: "employee",
    anonymous: false, type: "unsafe_condition", categoryCodes: ["HEIGHT"], description, descriptionLang: "en", fixedOnSpot: false, imminentDanger: false, media: [] });
  const triaged = await call(so.token, "POST", `/observations/${obs.id}/triage`, {
    clientUuid: crypto.randomUUID(), decision: "accept_assign", categoryCodes: ["HEIGHT"], likelihood: 3, severity: 4, is3786Code: "B-2",
    employerInvolvedId: setup.contractors[0].id, capturedAt: now(), interimControl: "Machine locked off and tagged until the guard is refitted",
    actions: [{ clientUuid: crypto.randomUUID(), title: "Refit the guard on the bar-bending machine", problem: "Guard removed", actionType: "corrective", controlLevel: "engineering", ownerUserId: own2.id }] });
  const fix = triaged.actions[0];
  const complete = async (who, actionId, note) => {
    const ref = { clientUuid: crypto.randomUUID(), kind: "photo", purpose: "after", sha256: crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"), bytes: fs.statSync(photo).size, mime: "image/jpeg", capturedAt: now() };
    const done = await call(who.token, "POST", `/actions/${actionId}/complete`, { clientUuid: crypto.randomUUID(), completionNote: note, causeAddressed: "Guard removed for cleaning and not refitted", media: [ref], capturedAt: now() });
    for (const u of done.uploads || []) await fetch(base + u.url, { method: "PUT", headers: { Authorization: "Bearer " + who.token, "Content-Type": "image/jpeg" }, body: fs.readFileSync(photo) });
  };
  const verify = (actionId) => call(so2.token, "POST", `/actions/${actionId}/verify`, { clientUuid: crypto.randomUUID(), result: "effective", method: "re_inspection", reason: "", capturedAt: now() });
  await complete(own2, fix.id, "Guard refitted and interlock tested");
  await verify(fix.id);
  check("the worker's concern was fixed and independently verified", (await call(so.token, "GET", "/observations/" + obs.id)).status === "closed");

  const browser = await launchBrowser();
  try {
    // the officer links the report to the control by its case number
    const officer = await open(browser, "SO-TN2", "admin");
    await officer.go("/standards/controls/" + k1);
    let res = await save(officer.page, "link-form", { type: "observation", caseNo: obs.caseNo, note: "Machine-guarding concern raised by a worker" }, "/evidence");
    check("officer linked the worker's report to the machine-safeguarding control", res.ok() && (await res.json()).linked === true);
    // the auditor goes from the control to the record
    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go("/standards/controls/" + k1);
    await auditor.page.getByRole("link", { name: obs.caseNo }).click();
    await auditor.page.getByText(obs.caseNo).first().waitFor();
    await auditor.page.getByText("Guard refitted and interlock tested").first().waitFor();
    const seen = await auditor.page.locator("body").innerText();
    check("auditor opens the report from the control and retrieves the concern, the fix and the verified closure",
      [description, "Refit the guard", "Guard refitted and interlock tested"].every((x) => seen.includes(x)) && /Verified|Closed/.test(seen));
    await auditor.page.screenshot({ path: path.join(out, "iso-control-to-report.png"), fullPage: true });
    const record = await call(aud.token, "GET", "/observations/" + obs.id);
    const fixed = await call(aud.token, "GET", "/actions/" + fix.id);
    check("the auditor retrieves the interim control, the completion evidence and the verification on the action",
      JSON.stringify(fixed).includes("locked off and tagged") && fixed.status === "verified" && record.status === "closed");

    // ---------------------------------------------------------------- the audit: programme, independence, sampling, finding, report
    await officer.go("/audits");
    const form = officer.page.getByTestId("audit-form");
    await form.locator('[name="site"]').selectOption(site);
    await form.locator(`[name="control"][value="${k1}"]`).waitFor();
    const planned = { title: "Internal audit (demo " + tag + ")", on: iso(0), scope: "Machine safeguarding and the audit programme", criteria: code + " edition 1 and the site procedures", control: [k1, k2] };
    res = await save(officer.page, "audit-form", { ...planned, lead: own1.id }, "/audits");
    check("an owner of a control in scope cannot be the lead auditor", res.status() === 409);
    await officer.page.getByRole("alert").first().waitFor();
    res = await save(officer.page, "audit-form", { lead: lead.id }, "/audits"); // the form kept everything else that was typed
    check("the audit is planned with an independent lead auditor; the form kept the typed values after the refusal", res.ok());
    const audit = await res.json();
    const aurl = "/audits/" + audit.id;

    const leader = await open(browser, "OWN-TN2-3"); // the lead auditor works on a phone
    await leader.go(aurl);
    await Promise.all([leader.page.waitForResponse((r) => r.url().endsWith("/start")), leader.page.getByTestId("start-audit").click()]);
    await leader.page.getByTestId("sample-8.1.2").waitFor();
    check("lead auditor started the audit", (await leader.page.getByTestId("audit-status").innerText()) === "In progress");
    res = await save(leader.page, "sample-8.1.2", { sampled: "Guard checks on three machines and report " + obs.caseNo }, "/samples");
    res = await save(leader.page, "sample-9.2", { sampled: "Audit programme folder for the year" }, "/samples");
    check("lead auditor recorded what was sampled for both controls", res.ok());
    res = await save(leader.page, "finding-form", { kind: "minor_nonconformity", control: k2, owner: own2.id, requirement: "Audits follow a yearly programme",
      evidence: "No programme for the current year was available (demo " + tag + ")" }, "/findings");
    check("lead auditor raised a minor nonconformity with its objective evidence", res.ok());
    const finding = (await res.json()).findings[0];
    res = await save(leader.page, "meeting-form", { on: iso(0), attendees: "Site head, safety officer, plant supervisor", summary: "One minor nonconformity; owner agreed" }, "/meeting");
    check("lead auditor recorded the close-out meeting", res.ok());
    await leader.page.screenshot({ path: path.join(out, "audit-lead-phone.png"), fullPage: true });

    const owner = await open(browser, "OWN-TN2-2");
    await owner.go("/audits");
    await owner.page.getByRole("link", { name: audit.case_no + " / 1" }).click();
    await owner.page.getByTestId("answer-form").waitFor();
    res = await save(owner.page, "answer-form", { correction: "Programme for the year issued" }, "/answer");
    check("a nonconformity cannot be answered without its cause", res.status() === 400);
    res = await save(owner.page, "answer-form", { cause: "Nobody was assigned to plan audits" }, "/answer");
    check("the finding owner recorded the correction and the cause", res.ok());
    check("the finding owner has no closure form", (await owner.page.getByTestId("finding-decision-form").count()) === 0);

    await officer.go("/audits/findings/" + finding.id);
    res = await save(officer.page, "finding-action-form", { title: "Name an owner for the audit programme", owner: own1.id, band: "moderate" }, "/actions");
    const action = (await res.json()).actions[0];
    check("officer assigned a corrective action in the shared action register", res.ok() && (await call(own1.token, "GET", "/actions/" + action.id)).sourceCaseNo === audit.case_no + " / 1");
    const furl = "/audits/findings/" + finding.id;
    const closing = async (who, expected) => call(who.token, "POST", furl + "/close", { revision: (await call(so.token, "GET", furl)).revision, note: "Checked" }, expected);
    await closing(lead, 409);
    check("the finding cannot be closed while its action is unverified");
    await complete(own1, action.id, "Programme owner named in the site organisation chart");
    await verify(action.id);
    await closing(own2, 403);
    check("the finding's owner cannot close it");
    await leader.go(furl);
    res = await save(leader.page, "finding-decision-form", { note: "Programme and its owner seen" }, "/close");
    check("the lead auditor closed the finding after the verified action", res.ok() && (await res.json()).status === "closed");

    await call(lead.token, "POST", aurl + "/report", { revision: (await call(so.token, "GET", aurl)).revision }, 403);
    check("the lead auditor cannot approve their own report");
    const head = await open(browser, "SH-TN2", "admin");
    await head.go(aurl);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/report") && r.request().method() === "POST"), head.page.getByTestId("approve-report").click()]);
    await head.page.getByRole("link", { name: "Revision 1" }).click();
    await head.page.getByText("Approved copy, revision 1").waitFor();
    const report = await head.page.locator("main.sw-register").innerText();
    check("the site head approved the report; the approved copy names the edition audited against", report.includes(code + ":1") && report.includes("Minor nonconformity"));
    await head.page.screenshot({ path: path.join(out, "audit-report.png"), fullPage: true });

    // ---------------------------------------------------------------- management review
    await officer.go("/management-reviews");
    const rform = officer.page.getByTestId("review-form");
    await rform.locator('[name="site"]').selectOption(site);
    await rform.locator(`[name="chair"] option[value="${sh.id}"]`).waitFor({ state: "attached" });
    res = await save(officer.page, "review-form", { from: iso(-45), to: iso(0), held: iso(0), chair: sh.id, attendees: "Site head, HSE manager, officers, worker representative" }, "/management-reviews");
    check("officer created the management review", res.ok());
    const review = await res.json();
    const murl = "/management-reviews/" + review.id;
    await officer.go(murl);
    await officer.page.getByTestId("decision-form").waitFor();
    const inputs = await officer.page.locator("main.sw-register").innerText();
    check("the review's inputs come from the records: this audit and its finding are listed", inputs.includes(audit.case_no) && inputs.includes(audit.case_no + " / 1"));
    await call(sh.token, "POST", murl + "/approve", { revision: (await call(so.token, "GET", murl)).revision }, 409);
    check("the minutes cannot be approved without a decision");
    res = await save(officer.page, "decision-form", { decision: "Fund guards for two more machines (demo " + tag + ")", owner: own1.id, due: iso(30) }, "/decisions");
    check("officer recorded a leadership decision with an owner and a date", res.ok());
    await call(so.token, "POST", murl + "/approve", { revision: (await call(so.token, "GET", murl)).revision }, 403);
    check("only the chair approves the minutes");
    await head.go(murl);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/approve")), head.page.getByTestId("approve-review").click()]);
    await head.page.getByText("Minutes approved").first().waitFor();
    check("the chair approved the minutes", (await call(so.token, "GET", murl)).status === "approved");
    await head.page.screenshot({ path: path.join(out, "management-review.png"), fullPage: true });
    const next = await call(so.token, "POST", "/management-reviews", { clientId: crypto.randomUUID(), siteId: site, periodFrom: iso(-45), periodTo: iso(0), heldOn: iso(0), chairId: sh.id, attendees: "Follow-up check" });
    check("the open decision returns as an input to the next review", (await call(so.token, "GET", "/management-reviews/" + next.id)).inputs.earlierDecisions.some((d) => d.decision.includes(tag)));

    // ---------------------------------------------------------------- J. the site adopts a revised standard
    const ed2 = await edition("2");
    await head.go("/standards");
    await head.page.locator("main.sw-register select").first().selectOption(site);
    await head.page.getByTestId("adopt-form").waitFor();
    res = await save(head.page, "adopt-form", { edition: ed2, basis: "organisational", reason: "Moving to the revised edition" }, "/adoptions");
    check("adopting a revised standard is refused until a date is given for the gap review", res.status() === 400);
    res = await save(head.page, "adopt-form", { gapDue: iso(45) }, "/adoptions");
    const gap = (await res.json()).gapReview;
    check("adopting the revised edition opened a gap review", res.ok() && !!gap);
    await head.page.getByRole("link", { name: gap.case_no }).click();
    await head.page.getByTestId("gap-status").waitFor();
    const lines = (await call(so.token, "GET", "/ims/gap-reviews/" + gap.id)).items;
    check("the gap review has one line per existing control, each with its owner and a date",
      lines.length === 2 && lines.every((l) => l.due_on === iso(45) && l.outcome === "pending") && lines[0].owner_user_id === own1.id && lines[1].owner_user_id === own2.id);
    await head.page.screenshot({ path: path.join(out, "gap-review.png"), fullPage: true });

    const lineOwner = await open(browser, "OWN-TN2-1");
    await lineOwner.go("/standards/gap-reviews/" + gap.id);
    res = await save(lineOwner.page, "gap-8.1.2", { outcome: "carried_over", clause: "8.1.3", note: "Requirement unchanged; clause renumbered" }, "/resolve");
    check("the line's owner carried the control over to the new edition on a phone", res.ok());
    await call(sh.token, "POST", `/ims/gap-reviews/${gap.id}/close`, undefined, 409);
    check("the gap review cannot be closed while a line is undecided");
    await officer.go("/standards/gap-reviews/" + gap.id);
    res = await save(officer.page, "gap-9.2", { outcome: "not_applicable", note: "The audit programme is run at company level under this edition" }, "/resolve");
    res = await save(officer.page, "gap-add-form", { clause: "6.1.5", summary: "Psychosocial risk is assessed", owner: own2.id, due: iso(45) }, "/items");
    res = await save(officer.page, "gap-6.1.5", { outcome: "revised", control: "Assess psychosocial risk in each job safety analysis", note: "New in this edition" }, "/resolve");
    check("officer decided the remaining line and wrote the control for a requirement new in this edition", res.ok());
    await head.go("/standards/gap-reviews/" + gap.id);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/close")), head.page.getByTestId("close-gap").click()]);
    await head.page.getByText("Closed").first().waitFor();
    const system = await call(aud.token, "GET", "/ims/sites/" + site);
    check("the site now has controls under the new edition and still holds those of the earlier one",
      system.controls.filter((k) => k.reference === code + ":2").length === 2 && system.controls.filter((k) => k.reference === code + ":1").length === 2);

    await auditor.go(aurl);
    await auditor.page.getByTestId("audit-editions").waitFor();
    check("the earlier audit still shows the edition it was carried out against", (await auditor.page.getByTestId("audit-editions").innerText()) === code + ":1");
    const frozen = await call(aud.token, "GET", aurl + "/report/1");
    check("and so do its approved report and its finding", frozen.snapshot.editions[0].reference === code + ":1" && frozen.snapshot.findings[0].reference === code + ":1");

    // ---------------------------------------------------------------- the evidence pack
    const packRes = await fetch(base + "/api/v1/ims/sites/" + site + "/evidence-pack", { headers: { Authorization: "Bearer " + aud.token } });
    const pack = await packRes.text();
    fs.writeFileSync(path.join(out, "evidence-pack-TN2.html"), pack);
    check("the evidence pack downloads as one page for the site", packRes.ok && (packRes.headers.get("content-type") || "").startsWith("text/html"));
    check("it lists the references, the evidence index, the audit, the finding, the actions, the decision and the gap review",
      [code + ":1", code + ":2", obs.caseNo, audit.case_no, "No programme for the current year", action.case_no, fix.caseNo, "Fund guards for two more machines", gap.case_no].every((x) => pack.includes(x)));
    check("it holds nothing from another site", !/\b(TN1|TN3|KA1|KA2)-[A-Z]{3}-/.test(pack));
    check("it names records by number: no reporter's name and no report text", !pack.includes(worker.me.name) && !pack.includes(description));
    const other = await login("SO-TN1");
    await call(other.token, "GET", "/ims/sites/" + site + "/evidence-pack", undefined, 404);
    await call(other.token, "GET", aurl, undefined, 404);
    await call(other.token, "GET", furl, undefined, 404);
    await call(worker.token, "GET", "/ims/sites/" + site + "/evidence-pack", undefined, 404);
    check("another site's officer and a worker cannot fetch the pack, the audit or the finding");
    const packPage = await auditor.ctx.newPage();
    await packPage.setContent(pack);
    await packPage.screenshot({ path: path.join(out, "evidence-pack.png"), fullPage: true });
    await packPage.close();

    await inLanguage("OWN-TN2-2", "ta", async () => {
      const ta = await open(browser, "OWN-TN2-2");
      await ta.go(furl);
      await ta.page.getByRole("heading", { name: audit.case_no + " / 1" }).waitFor();
      const text = await ta.page.locator("main.sw-register").innerText();
      check("the finding page renders in Tamil with no untranslated keys", /[஀-௿]/.test(text) && !/\b(aud|mrv|gap|ims|env|reg)\.[a-zA-Z_.]+/.test(text) && !/Minor nonconformity|Owner's answer/.test(text));
      await ta.page.screenshot({ path: path.join(out, "audit-finding-tamil.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
