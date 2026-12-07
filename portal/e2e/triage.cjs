/* The time an incident was learned of, in a real browser.

   A safety officer raises an incident from a report on the phone. The sheet suggests "now" as the time the site learned
   of it, and most officers leave it. The time the server keeps must be that moment, whatever time zone the phone is set
   to: checked on a phone set to India time and on one set to a zone behind UTC. A time the officer types is kept as
   typed.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/triage.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN2 demo users and only adds records: three reports,
   each raised to an incident. */
const crypto = require("node:crypto");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, finish } = start("triage");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const now = () => new Date().toISOString();
const MINUTE = 60_000;
const until = async (fn, label, ms = 30000) => {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e; }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw Error("Timed out waiting for: " + label + (last instanceof Error ? " (" + last.message + ")" : ""));
};
const hm = (ms) => { const m = Math.round(ms / MINUTE); return (m < 0 ? "-" : "+") + Math.floor(Math.abs(m) / 60) + " h " + (Math.abs(m) % 60) + " min"; };

(async () => {
  const worker = await login("WORKER-TN2-1"), so = await login("SO-TN2");
  const site = so.me.sites.find((s) => s.code === "TN2").id;
  const setup = await call(so.token, "GET", "/permits/setup/" + site);
  const report = (description) => call(worker.token, "POST", "/observations", {
    clientUuid: crypto.randomUUID(), siteId: site, areaId: setup.areas[0].id, lat: null, lng: null, accuracyM: null, capturedAt: now(), channel: "app", reporterType: "employee",
    anonymous: false, type: "near_miss", categoryCodes: ["HEIGHT"], description, descriptionLang: "en", fixedOnSpot: false, imminentDanger: false, media: [] });

  const browser = await launchBrowser();
  try {
    /** The officer opens the report on a phone set to `zone`, chooses "raise an incident" and, when `hoursAgo` is given,
        types that time. Returns what the sheet showed and what the server kept, as moments in time. */
    const raise = async (zone, description, hoursAgo = null) => {
      const obs = await report(description + " (demo " + tag + ")");
      const phone = await open(browser, "SO-TN2", "field", { timezoneId: zone });
      try {
        const { page } = phone;
        await phone.go("/o/" + obs.id);
        await page.getByTestId("triage-open").click();
        await page.getByTestId("decision-escalate_incident").click();
        await page.locator(".matrix button.cell", { hasText: /^4$/ }).first().click();
        const box = page.locator('input[type="datetime-local"]');
        await box.waitFor();
        const offsetMinutes = await page.evaluate(() => -new Date().getTimezoneOffset());
        let typed = null;
        if (hoursAgo !== null) {
          // the text a person would type: the phone's own clock time, to the minute
          typed = await page.evaluate((h) => {
            const d = new Date(Date.now() - h * 3_600_000);
            const two = (n) => String(n).padStart(2, "0");
            const text = d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + "T" + two(d.getHours()) + ":" + two(d.getMinutes());
            return { text, at: new Date(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes()).getTime() };
          }, hoursAgo);
          await box.fill(typed.text);
        }
        // the moment the box shows, read the way the browser reads such a box: as the phone's local time
        const shown = await page.evaluate((v) => new Date(v).getTime(), await box.inputValue());
        await page.screenshot({ path: path.join(out, "learned-at-" + zone.replace(/\W+/g, "-") + (typed ? "-typed" : "") + ".png"), fullPage: true });
        const asked = Date.now();
        await page.getByTestId("triage-submit").click();
        const saved = await until(async () => { const o = await call(so.token, "GET", "/observations/" + obs.id); return o.status === "escalated" ? o : null; }, "the incident is on the server");
        const incident = await call(so.token, "GET", "/incidents/" + saved.escalatedIncidentId);
        return { offsetMinutes, shown, asked, typed, kept: new Date(saved.learnedAt).getTime(), incidentKept: new Date(incident.learned_at ?? incident.learnedAt).getTime(), caseNo: incident.case_no ?? incident.caseNo };
      } finally {
        await phone.ctx.close();
      }
    };

    // ---------------------------------------------------------------- 1. a phone set to India time, the suggested time left as it is
    const india = await raise("Asia/Kolkata", "Scaffold board slipped; nobody hurt");
    check("the phone in this check is set to India time (5 h 30 min ahead of UTC)", india.offsetMinutes === 330);
    console.log("     shown " + hm(india.shown - india.asked) + " from now; kept " + hm(india.kept - india.asked) + " from now (" + india.caseNo + ")");
    check("the sheet suggests the present moment, not a time hours away", Math.abs(india.shown - india.asked) < 2 * MINUTE);
    check("the server keeps the moment the officer raised the incident (India time)", Math.abs(india.kept - india.asked) < 2 * MINUTE);
    check("the incident record carries the same time as the report", india.incidentKept === india.kept);

    // ---------------------------------------------------------------- 2. a phone set to a zone behind UTC
    const west = await raise("America/New_York", "Unsecured ladder moved under a worker; nobody hurt");
    check("the phone in this check is set to a zone behind UTC", west.offsetMinutes < 0);
    console.log("     shown " + hm(west.shown - west.asked) + " from now; kept " + hm(west.kept - west.asked) + " from now (" + west.caseNo + ")");
    check("the suggested time is the present moment there too, and not in the future", Math.abs(west.shown - west.asked) < 2 * MINUTE && Math.abs(west.kept - west.asked) < 2 * MINUTE);

    // ---------------------------------------------------------------- 3. a time the officer types
    const typed = await raise("Asia/Kolkata", "Load swung close to the walkway; nobody hurt", 3);
    console.log("     typed " + typed.typed.text + " on the phone; kept " + new Date(typed.kept).toISOString() + " (" + typed.caseNo + ")");
    check("a time the officer types is kept as typed, to the minute", typed.kept === typed.typed.at && typed.shown === typed.typed.at);
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => { console.error(e); process.exit(1); });
