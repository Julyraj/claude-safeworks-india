/* Stop-work alerts that still need an acknowledgement, in a real browser.
   One rule decides what counts: the report was raised as danger-now or rated Extreme at triage, it is still open, and
   nobody has acknowledged the alert. The console's "What needs attention" card, the list behind that card, the phone's
   home card and the list behind it must all show the same reports as the server. A count that could not be loaded must
   say so and never read "0 · All clear".

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/critical.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN2 demo users and only adds records: three reports,
   two of them with a stop-work alert, both acknowledged again before the run ends. */
const crypto = require("node:crypto");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, finish } = start("critical");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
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
  const worker = await login("WORKER-TN2-1"), so = await login("SO-TN2"), owner = await login("OWN-TN2-1");
  const site = so.me.sites.find((s) => s.code === "TN2").id;
  const setup = await call(so.token, "GET", "/permits/setup/" + site);
  const report = (description, extra = {}) => call(worker.token, "POST", "/observations", {
    clientUuid: id(), siteId: site, areaId: setup.areas[0].id, lat: null, lng: null, accuracyM: null, capturedAt: now(), channel: "app", reporterType: "employee",
    anonymous: false, type: "unsafe_condition", categoryCodes: ["HEIGHT"], description, descriptionLang: "en", fixedOnSpot: false, imminentDanger: false, media: [], ...extra });
  const triage = (obs, likelihood, severity, extra = {}) => call(so.token, "POST", `/observations/${obs.id}/triage`, {
    clientUuid: id(), decision: "accept_assign", categoryCodes: ["HEIGHT"], likelihood, severity, is3786Code: "B-2", employerInvolvedId: setup.contractors[0].id, capturedAt: now(),
    actions: [{ clientUuid: id(), title: "Make it safe " + tag, problem: "Found on the round", actionType: "corrective", controlLevel: "engineering", ownerUserId: owner.id }], ...extra });
  // what the server itself says is waiting: the reference every screen is compared with
  const waiting = async () => (await call(so.token, "GET", `/observations?critical=unacked&siteId=${site}&pageSize=1`)).total;

  const before = await waiting();
  const danger = await report("Crane hook latch broken with a load overhead (demo " + tag + ")", { imminentDanger: true });
  const rated = await triage(await report("Open floor edge on level 3 (demo " + tag + ")"), 5, 5, { interimControl: "Edge barricaded and work stopped" });
  const plain = await triage(await report("Loose cable across the walkway (demo " + tag + ")"), 1, 2);
  const expected = before + 2;
  check("the server counts both kinds and nothing else: danger-now before triage, and rated Extreme at triage",
    danger.status === "submitted" && !danger.riskBand && rated.riskBand === "extreme" && plain.riskBand !== "extreme" && (await waiting()) === expected);
  await call(so.token, "GET", "/observations?critical=yes", undefined, 400);
  check("an unknown value of the filter is refused instead of answered with every report");

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- the console: the card, then the list behind it
    const desk = await open(browser, "SO-TN2", "admin");
    await desk.go("/attention");
    const card = desk.page.locator('.attention [data-kind="critical_unacked"]');
    await card.waitFor();
    const shown = async () => (await card.locator(".big").innerText()).trim();
    const state = () => card.getAttribute("data-state");
    check("console: the attention card shows the server's count", (await shown()) === String(expected) && (await state()) === "open");
    await desk.page.screenshot({ path: path.join(out, "console-attention.png") });

    const register = async () => {
      await desk.page.getByTestId("critical-filter").waitFor();
      await until(async () => /^\d+ record/.test((await desk.page.locator(".count-line").innerText()).trim()), "the register count");
      const total = parseInt(await desk.page.locator(".count-line").innerText(), 10);
      const rows = desk.page.locator("table tbody tr");
      return { total, rows: await rows.count(), flagged: await rows.locator('.pill[title="Not acknowledged"]').count(), text: await desk.page.locator("table tbody").innerText() };
    };
    await card.click();
    let list = await register();
    check("console: the list behind the card holds exactly those reports, each marked not acknowledged",
      list.total === expected && list.rows === Math.min(expected, 25) && list.flagged === list.rows && list.text.includes(danger.caseNo) && list.text.includes(rated.caseNo) && !list.text.includes(plain.caseNo));
    await desk.page.screenshot({ path: path.join(out, "console-register.png") });

    // filters left on from an earlier visit are remembered: they must not turn "2 waiting" into an empty list
    await desk.page.evaluate(() => localStorage.setItem("sw.admin.f.observations", JSON.stringify({ status: "closed", type: "near_miss" })));
    await desk.go("/attention");
    await card.waitFor();
    await card.click();
    list = await register();
    check("console: filters left on from an earlier visit do not hide them", list.total === expected && list.text.includes(danger.caseNo));
    await desk.page.getByTestId("critical-filter").getByRole("button", { name: "Show all reports" }).click();
    await until(async () => !(await desk.page.getByTestId("critical-filter").count()) && parseInt(await desk.page.locator(".count-line").innerText(), 10) > expected, "the full register");
    check("console: the filter is shown while it is on and one click goes back to all reports");

    // ---------------------------------------------------------------- the phone: the same number, the same reports
    const phone = await open(browser, "SO-TN2");
    await phone.go("/");
    const need = phone.page.locator(".need-card.critical");
    const onPhone = async () => ((await need.count()) ? parseInt(await need.locator(".n").innerText(), 10) : 0);
    await until(async () => (await onPhone()) === expected, "the phone's home card to show " + expected);
    check("phone: the home card shows the same number as the console");
    await phone.page.screenshot({ path: path.join(out, "phone-home.png") });
    await need.click();
    await phone.page.getByTestId("critical-only").waitFor();
    const reports = phone.page.getByTestId("reports-list");
    const listed = await reports.innerText();
    check("phone: the list behind the card holds the same reports, the one rated Extreme included",
      (await reports.locator("a[data-row]").count()) === expected && listed.includes(danger.caseNo) && listed.includes(rated.caseNo) && !listed.includes(plain.caseNo));
    await phone.page.screenshot({ path: path.join(out, "phone-list.png") });

    // a report rated Extreme (not raised as danger-now) can be acknowledged on the phone too
    await reports.locator("a[data-row]").filter({ hasText: rated.caseNo }).click();
    const banner = phone.page.getByTestId("critical-banner");
    await banner.waitFor();
    check("phone: a report rated Extreme carries the stop-work banner and its Acknowledge button", (await banner.innerText()).includes("Rated Extreme") && (await phone.page.getByTestId("ack-critical").isVisible()));
    await phone.page.getByTestId("ack-critical").click();
    await until(async () => (await waiting()) === expected - 1, "the acknowledgement to reach the server");
    await phone.go("/");
    await until(async () => (await onPhone()) === expected - 1, "the phone's home card to drop to " + (expected - 1));
    await desk.go("/attention");
    await card.waitFor();
    check("acknowledging on the phone takes the report off the count on the phone and on the console", (await shown()) === String(expected - 1));

    // the danger-now report is acknowledged on the console, from the list behind the card
    await card.click();
    await register();
    await desk.page.locator("table tbody tr").filter({ hasText: danger.caseNo }).click();
    await desk.page.getByRole("button", { name: "Acknowledge alert" }).click();
    await until(async () => (await waiting()) === before, "the console acknowledgement to reach the server");
    await desk.go("/attention");
    await card.waitFor();
    await phone.go("/");
    await until(async () => (await onPhone()) === before, "the phone's home card to return to " + before);
    check("acknowledging on the console brings both screens back to where they started",
      (await shown()) === String(before) && (await state()) === (before ? "open" : "clear") && (before > 0 || (await card.innerText()).includes("All clear")));

    // ---------------------------------------------------------------- a count that cannot be loaded is not a zero
    const critical = (url) => url.pathname.endsWith("/api/v1/observations") && url.searchParams.get("critical") === "unacked";
    await desk.page.route(critical, (route) => route.abort());
    await desk.page.getByRole("button", { name: "Refresh" }).click();
    await until(async () => (await state()) === "failed", "the card to be marked as not loaded");
    const failed = await card.innerText();
    check("console: when the count cannot be loaded the card says so and never reads All clear",
      failed.includes("—") && failed.includes("Could not load") && !failed.includes("All clear") && (await desk.page.getByTestId("attention-not-loaded").isVisible())
      && (await desk.page.locator('.rail a[href$="/attention"] .cnt').innerText()).trim() === "!");
    await desk.page.screenshot({ path: path.join(out, "console-not-loaded.png") });
    await desk.page.unroute(critical);
    await desk.page.getByRole("button", { name: "Refresh" }).click();
    await until(async () => (await state()) !== "failed", "the card to load again");
    check("console: the next refresh shows the count again", (await shown()) === String(before) && !(await desk.page.getByTestId("attention-not-loaded").count()));
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => { console.error(e); process.exit(1); });
