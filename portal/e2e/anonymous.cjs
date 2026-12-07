/* An anonymous report stays anonymous in the logs, in a real browser.

   The cast, all synthetic (site TN2):
     a worker       WORKER-TN2-5 reports anonymously from the phone, with a photo, and adds a comment
     the officer    SO-TN2 reads the report and closes it with a reason, under his own name
     HSE01, AUD01   the EHS Head and the auditor, who read the logs of the whole company

   The report form promises: "Nobody, not even the admin, can see who sent it." The audit log keeps that promise: what
   the worker did on the report (the report itself, its photo, the comment) is shown as "Anonymous reporter" with no
   name, while the officer's decision keeps the officer's name. Searching the log for the worker by name, employee code
   or id does not find those rows. The notices log does not name the worker as the one who was told the result. The
   worker still finds the report under My reports.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/anonymous.cjs

   See preview.cjs for the environment variables. It only adds records: one report with a photo and a comment. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, finish, photo } = start("anonymous");
const tag = crypto.randomUUID().slice(0, 6).toUpperCase();
const id = () => crypto.randomUUID();
const now = () => new Date().toISOString();
const until = async (fn, label, ms = 30000) => {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e; }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw Error("Timed out waiting for: " + label + (last instanceof Error ? " (" + last.message + ")" : ""));
};

(async () => {
  const worker = await login("WORKER-TN2-5"), so = await login("SO-TN2"), hse = await login("HSE01", "admin"), aud = await login("AUD01", "admin"), soDesk = await login("SO-TN2", "admin");
  const name = worker.me.name, text = "Open electrical panel behind the canteen, reported without a name (" + tag + ")";
  check("the cast is in place: a named worker and a named officer", !!name && !!so.me.name && name !== so.me.name);

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. the worker reports anonymously from the phone
    const phone = await open(browser, "WORKER-TN2-5");
    const p = phone.page;
    await phone.go("/report");
    await p.locator('[data-testid="loc-chip"]').waitFor();
    await p.locator('[data-testid="type-unsafe_condition"]').click();
    await p.locator('[data-testid="photo-input"]').first().setInputFiles({ name: "panel.jpg", mimeType: "image/jpeg", buffer: fs.readFileSync(photo) });
    await p.locator(".thumb img").first().waitFor();
    await p.locator('[data-testid="description"]').fill(text);
    await p.getByRole("switch", { name: /Report anonymously/ }).click();
    await until(() => p.getByTestId("submit").isEnabled(), "the report ready to send");
    await p.getByTestId("submit").click();
    await p.locator('[data-testid="submitted"]').waitFor();
    const obs = await until(async () => {
      const hit = (await call(so.token, "GET", "/observations?q=" + encodeURIComponent(text) + "&pageSize=5")).items[0];
      const o = hit && (await call(so.token, "GET", "/observations/" + hit.id));
      return o && o.media.length === 1 && o.media[0].hashMatch === true && o;
    }, "the report on the server with its photo", 60000);
    await call(worker.token, "POST", `/observations/${obs.id}/comments`, { clientUuid: id(), body: "The panel door is missing its lock (" + tag + ")", capturedAt: now() }, 201);
    await phone.ctx.close();

    // ---------------------------------------------------------------- 2. the officer decides, under his own name
    await call(so.token, "POST", `/observations/${obs.id}/triage`, { clientUuid: id(), decision: "reviewed_no_action", reasonCode: "controlled", reasonText: "Panel locked and tagged the same hour", capturedAt: now() });
    const seen = await call(so.token, "GET", "/observations/" + obs.id);
    check("the officer's own screen shows no reporter and no name on the reporter's comment", seen.anonymous === true && seen.reporterName === null && seen.mine === false
      && seen.comments.some((c) => c.body.includes(tag) && c.userName === null) && !JSON.stringify(seen).includes(name));
    const own = await call(worker.token, "GET", "/observations/" + obs.id);
    check("the worker still finds the report as their own", own.mine === true && own.status === "closed");

    // ---------------------------------------------------------------- 3. the audit log, as the people who can read it
    const about = (r) => r.recordId === obs.id || (r.changes || {}).observationId === obs.id || (r.changes || {}).ownerId === obs.id;
    const log = async (who, query = "") => (await call(who.token, "GET", "/admin/audit-log?pageSize=500" + query)).items.filter(about);
    const kind = (r) => r.recordType + "." + r.action;
    for (const [who, label, kinds] of [[hse, "the EHS Head", ["observation.create", "comment.create", "media.update"]], [aud, "the auditor", ["observation.create", "comment.create", "media.update"]],
      [soDesk, "the site's safety officer", ["observation.create", "comment.create"]]]) {
      const lines = await log(who);
      const reporters = lines.filter((r) => kinds.includes(kind(r)));
      check(`${label} reads the report, ${kinds.length === 3 ? "its photo and the comment" : "and the comment"} in the audit log with no name: "anonymous reporter"`,
        kinds.every((k) => reporters.some((r) => kind(r) === k)) && reporters.every((r) => r.actorName === null && r.actorRole === "anonymous_reporter") && !JSON.stringify(lines).includes(name));
      check(`${label} still reads the officer's decision under the officer's name`, lines.some((r) => kind(r) === "observation.transition" && r.actorName === so.me.name));
      for (const term of [name, "WORKER-TN2-5", worker.id]) {
        const hits = await log(who, "&actor=" + encodeURIComponent(term));
        check(`searching the log for the worker (${term === name ? "name" : term === worker.id ? "id" : "employee code"}) does not find those rows for ${label}`, hits.length === 0);
      }
    }
    check("the log's chain of hashes is intact", (await call(hse.token, "POST", "/admin/audit-log/verify")).ok === true);

    const told = (await call(hse.token, "GET", "/admin/notifications-log?eventType=observation_closed&pageSize=200")).items.filter((n) => n.recordId === obs.id);
    check("the worker was told the result, and the notices log does not say who was told", told.length >= 1 && told.every((n) => n.recipientName === null));

    // ---------------------------------------------------------------- 4. the same on the EHS Head's screen
    const desk = await open(browser, "HSE01", "admin");
    await desk.go("/audit-log");
    await desk.page.locator(".filters input.mono-sm").fill(obs.id);
    const table = desk.page.locator("main table tbody");
    await until(async () => (await table.innerText()).includes("Anonymous reporter") && (await table.locator("tr").count()) <= 5, "the rows of this report in the audit log");
    const shown = await table.innerText();
    check('the audit log screen shows "Anonymous reporter" for the report and the officer by name, and the worker nowhere', shown.includes("Anonymous reporter") && shown.includes(so.me.name) && !shown.includes(name));
    await desk.page.screenshot({ path: path.join(out, "audit-log-anonymous-report.png") });
    await table.locator("tr", { hasText: "Anonymous reporter" }).first().click();
    const drawer = desk.page.locator(".drawer");
    await drawer.waitFor();
    check("the detail of that row names nobody either", (await drawer.innerText()).includes("Anonymous reporter") && !(await drawer.innerText()).includes(name));
    await desk.page.waitForTimeout(700); // the panel slides in
    await desk.page.screenshot({ path: path.join(out, "audit-log-anonymous-row.png") });
    await desk.page.keyboard.press("Escape");
    await desk.go("/notifications-log");
    await desk.page.locator("main table tbody tr").first().waitFor();
    await desk.page.screenshot({ path: path.join(out, "notices-log.png") });
  } finally {
    await browser.close();
  }
  finish();
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
