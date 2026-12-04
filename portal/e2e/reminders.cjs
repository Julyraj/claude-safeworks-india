/* The due list and reminders in a real browser.
   A drill planned for tomorrow, a waste dispatch 20 days old without its receipt, a water meter not read for 10 days
   and a health examination that is due all appear on "What is due", each to the right people. The HSE manager sends
   today's reminders; sending again tells nobody twice. Recording the receipt clears the waste item, and changing a
   rule changes what counts as due. A health reminder goes to the person and the custodian, not to the officer.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/reminders.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN3 demo users and only adds records; it puts the
   two rules it changes back to their defaults when it ends. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, save, inLanguage, languages, finish, photo } = start("reminders");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const two = (n) => String(n).padStart(2, "0");
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
};
const text = (page) => page.locator("main.sw-register").innerText();
const doc = { name: "doc.jpg", content: fs.readFileSync(photo).toString("base64") };
const id = () => crypto.randomUUID();

(async () => {
  const so = await login("SO-TN3"), sh = await login("SH-TN3"), lead = await login("OWN-TN3-1"), nurse = await login("OWN-TN3-2");
  const worker = await login("WORKER-TN3-1"), worker2 = await login("WORKER-TN3-2"), hse = await login("HSE01"), aud = await login("AUD01", "admin");
  const site = so.me.sites.find((s) => s.code === "TN3").id;
  const defaults = (kind, body) => call(hse.token, "PUT", "/reminders/rules/" + kind, body);
  await defaults("meter_reading", { leadDays: 7, repeatDays: 7, enabled: true });
  await defaults("drill_planned", { leadDays: 3, repeatDays: 3, enabled: true });

  // ---------------------------------------------------------------- four things in four registers
  const plan = (await call(so.token, "POST", "/emergency-plans", { siteId: site, code: "EP-R" + tag, title: "Reminder plan " + tag, scenario: "fire", summary: "Steps" })).id;
  await call(sh.token, "POST", `/emergency-plans/${plan}/revisions/1/approve`);
  const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(12, 0, 0, 0);
  const drill = await call(so.token, "POST", "/drills", { clientId: id(), siteId: site, planId: plan, kind: "evacuation", scenario: "Reminder drill " + tag, plannedAt: tomorrow.toISOString(), coordinatorUserId: lead.id });
  const stream = (await call(so.token, "POST", "/waste/streams", { siteId: site, code: "RW-" + tag, name: "Reminder waste " + tag, category: "other", unit: "kg" })).id;
  await call(lead.token, "POST", `/waste/streams/${stream}/entries`, { clientId: id(), generatedOn: iso(-25), quantity: 50 });
  const load = await call(so.token, "POST", "/waste/manifests", { clientId: id(), streamId: stream, dispatchedOn: iso(-20), quantity: 10, transporter: "T", facility: "Reminder Recyclers " + tag, route: "recycling", manifestNo: "M-" + tag, document: doc });
  const meter = (await call(so.token, "POST", "/water/meters", { siteId: site, code: "RM-" + tag, name: "Reminder meter " + tag, role: "groundwater", kind: "totaliser" })).id;
  await call(lead.token, "POST", `/water/meters/${meter}/readings`, { clientId: id(), readingOn: iso(-10), kind: "baseline", value: 1 });
  for (const k of (await call(sh.token, "GET", "/health-records?siteId=" + site)).custodians) await call(sh.token, "POST", `/health-records/custodians/${k.id}/end`, { reason: "Earlier demonstration run" });
  await call(sh.token, "POST", "/health-records/custodians", { siteId: site, userId: nurse.id, reason: "Reminder demonstration" });
  const programme = (await call(nurse.token, "POST", "/health-records/programmes", { siteId: site, code: "RH-" + tag, name: "Reminder programme " + tag, hazard: "Noise", intervalMonths: 12 })).id;
  await call(sh.token, "POST", `/health-records/programmes/${programme}/approve`);
  await call(so.token, "POST", `/health-records/programmes/${programme}/enrolments`, { userId: worker2.id });
  const items = async (who) => (await call(who.token, "GET", "/reminders?siteId=" + site)).items;
  const has = async (who, kind, part) => (await items(who)).filter((i) => i.kind === kind && i.label.includes(part));

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- the due list, shaped by who is asking
    const officer = await open(browser, "SO-TN3", "admin");
    await officer.go("/due");
    await officer.page.getByTestId("due-sites").getByText(drill.case_no).waitFor();
    const row = (part) => officer.page.locator("main.sw-register li").filter({ hasText: part }).first().innerText(); // the officer's own items are under For you
    check("the officer sees the planned drill, due tomorrow", (await row(drill.case_no)).includes("due tomorrow") && (await row(drill.case_no)).includes("Planned drill"));
    check("a waste dispatch 20 days old without its receipt is 5 days overdue under the 15-day rule", (await row(load.case_no)).includes("overdue by 5 days"));
    check("a meter not read for 10 days is 3 days overdue under the 7-day rule", (await row("RM-" + tag)).includes("overdue by 3 days"));
    check("the officer reads the rules but cannot change them or send reminders",
      (await officer.page.getByTestId("rule-row-waste_receipt").innerText()).includes("due after 15 days") && (await officer.page.locator('[data-testid^="rule-"] form').count()) === 0 && (await officer.page.getByTestId("send-now").count()) === 0);
    await officer.page.screenshot({ path: path.join(out, "due-officer.png"), fullPage: true });

    const coord = await open(browser, "OWN-TN3-1");
    await coord.go("/due");
    await coord.page.getByTestId("due-mine").getByText(drill.case_no).waitFor();
    check("the coordinator sees their own drill under 'For you' on a phone, and not the officer's items",
      !(await text(coord.page)).includes(load.case_no) && (await coord.page.getByTestId("due-sites").count()) === 0);
    await coord.page.screenshot({ path: path.join(out, "due-coordinator-phone.png"), fullPage: true });
    await coord.page.getByTestId("due-mine").getByRole("link", { name: drill.case_no }).click();
    await coord.page.getByTestId("drill-status").waitFor();
    check("the item opens the drill itself");

    const hand = await open(browser, "WORKER-TN3-1");
    await hand.go("/due");
    await hand.page.getByText("Nothing is due for you.").waitFor();
    check("a worker with nothing due sees an empty list, no site list and no rules", !(await text(hand.page)).includes("Reminder rules") && (await items(worker)).length === 0);

    // health: the person and the custodian, nobody else
    check("the worker in the programme sees 'Your health examination' with the programme name", (await has(worker2, "health_exam_self", "Reminder programme " + tag)).length === 1);
    check("the custodian sees whose examination is due", (await has(nurse, "health_exam", "RH-" + tag)).length === 1 && (await has(nurse, "health_exam", worker2.me.name)).length >= 1);
    check("the officer, the site head and the auditor see no health item on the due list",
      [...(await items(so)), ...(await items(sh)), ...(await items(aud))].every((i) => !i.kind.startsWith("health")));

    // ---------------------------------------------------------------- reminders are sent once per stage
    await call(so.token, "POST", "/reminders/run", undefined, 403);
    const manager = await open(browser, "HSE01", "admin");
    await manager.go("/due");
    // the reminders are sent while the worker's account is in Kannada, when the server offers it; in English otherwise
    const kannada = (await languages()).includes("kn");
    const send = async () => {
      await Promise.all([manager.page.waitForResponse((r) => r.url().endsWith("/reminders/run")), manager.page.getByTestId("send-now").click()]);
      await manager.page.getByTestId("sent-count").waitFor();
    };
    if (kannada) await inLanguage("WORKER-TN3-2", "kn", send);
    else await send();
    const first = parseInt((await manager.page.getByTestId("sent-count").innerText()).trim(), 10);
    check("the HSE manager sent today's reminders", first >= 4);
    const told = async (who) => JSON.stringify((await call(who.token, "GET", "/me/notifications")));
    check("the coordinator was reminded of the drill", (await told(lead)).includes(drill.case_no));
    check("the officer was reminded of the waste receipt and the meter, not of the drill that is not late yet",
      (await told(so)).includes(load.case_no) && (await told(so)).includes("RM-" + tag) && !(await told(so)).includes("Drill planned for"));
    const own = await told(worker2);
    check(kannada ? "the worker's health reminder arrived in their own language and names only the programme" : "the worker's health reminder arrived in English and names only the programme", /[ಀ-೿]/.test(own) === kannada && own.includes("Reminder programme " + tag));
    check("no health reminder reached the officer", !(await told(so)).includes("Reminder programme " + tag));
    await Promise.all([manager.page.waitForResponse((r) => r.url().endsWith("/reminders/run")), manager.page.getByTestId("send-now").click()]);
    await manager.page.getByTestId("sent-count").filter({ hasText: /^\s*0 / }).waitFor();
    check("sending again the same day tells nobody twice");

    // ---------------------------------------------------------------- doing the work clears the item; the rules decide what is due
    await call(so.token, "POST", `/waste/manifests/${load.id}/receipt`, { revision: 1, receivedOn: iso(0), receivedQuantity: 10, receipt: doc });
    check("recording the receipt removes the waste item: nothing is ticked off by hand", (await has(so, "waste_receipt", load.case_no)).length === 0);
    await call(so.token, "PUT", "/reminders/rules/meter_reading", { leadDays: 30, repeatDays: 7, enabled: true }, 403);
    await manager.go("/due");
    let res = await save(manager.page, "rule-meter_reading", { lead: 30 }, "/reminders/rules/");
    await manager.page.getByTestId("rule-row-meter_reading").getByText("due after 30 days").waitFor();
    check("the HSE manager allowed 30 days between meter readings; the row shows the default beside it",
      res.ok() && (await manager.page.getByTestId("rule-row-meter_reading").innerText()).includes("default 7 and 7") && (await has(so, "meter_reading", "RM-" + tag)).length === 0);
    await manager.page.screenshot({ path: path.join(out, "due-rules-hse.png"), fullPage: true });
    res = await save(manager.page, "rule-drill_planned", { enabled: "off" }, "/reminders/rules/");
    check("with the drill reminder switched off, the drill leaves the due list", res.ok() && (await has(lead, "drill_planned", drill.case_no)).length === 0);
    await defaults("drill_planned", { leadDays: 3, repeatDays: 3, enabled: true });

    await inLanguage("OWN-TN3-1", "ta", async () => {
      const ta = await open(browser, "OWN-TN3-1");
      await ta.go("/due");
      await ta.page.getByTestId("due-mine").getByText(drill.case_no).waitFor();
      const page = await text(ta.page);
      check("the due list renders in Tamil with no untranslated keys", /[஀-௿]/.test(page) && !/\b(due|nav|env|reg)\.[a-zA-Z_.]+/.test(page) && !/For you|due tomorrow|Planned drill/.test(page));
      await ta.page.screenshot({ path: path.join(out, "due-tamil.png"), fullPage: true });
    });
  } finally {
    await defaults("meter_reading", { leadDays: 7, repeatDays: 7, enabled: true });
    await defaults("drill_planned", { leadDays: 3, repeatDays: 3, enabled: true });
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
