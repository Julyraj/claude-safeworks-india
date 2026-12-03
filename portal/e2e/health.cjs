/* Occupational-health records with restricted access, in a real browser.
   A site head names the health custodian (nobody names themselves). The custodian proposes a programme, the site head
   approves it, people are enrolled. The custodian records an examination on a phone: the supervisor then sees "fit
   with restrictions" and the restriction in work terms, and nothing medical; the worker sees their own result and
   report; the custodian alone sees the findings. An exposure measurement and a correction follow the same rule. When
   the appointment ends, the former custodian's access ends with it and the worker keeps theirs.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/health.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN1 demo users and only adds records; it ends any
   custodian appointment an earlier run left at TN1, as the site head would. That an administrator account opens no
   health record is covered by the backend test (the demo administrator signs in with its own password and MFA). */
const crypto = require("node:crypto");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("health");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const two = (n) => String(n).padStart(2, "0");
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
};
const text = (page) => page.locator("main.sw-register").innerText();
const H = "/health-records";
const SECRET = "Synthetic finding " + tag + ": threshold shift at 4 kHz";
const RESTRICTION = "No work in the compressor house without double hearing protection (demo " + tag + ")";

(async () => {
  const so = await login("SO-TN1"), sh = await login("SH-TN1"), boss = await login("OWN-TN1-1"), nurse = await login("OWN-TN1-2");
  const worker = await login("WORKER-TN1-1"), worker2 = await login("WORKER-TN1-2"), aud = await login("AUD01", "admin"), outsider = await login("SO-TN2");
  const site = so.me.sites.find((s) => s.code === "TN1").id;
  for (const k of (await call(sh.token, "GET", H + "?siteId=" + site)).custodians) await call(sh.token, "POST", `${H}/custodians/${k.id}/end`, { reason: "Appointment of an earlier demonstration run" });
  const code = "AUD-" + tag;
  const register = async (who) => (await call(who.token, "GET", H + "?siteId=" + site)).register.filter((r) => r.code === code);

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- the custodian is named by the site head
    await call(so.token, "POST", H + "/custodians", { siteId: site, userId: nurse.id, reason: "x" }, 403);
    await call(sh.token, "POST", H + "/custodians", { siteId: site, userId: sh.id, reason: "x" }, 403);
    check("an officer cannot name a custodian, and the site head cannot name themselves");
    const head = await open(browser, "SH-TN1", "admin");
    await head.go(H);
    let res = await save(head.page, "custodian-form", { user: nurse.id, reason: "Site nurse keeps the health register" }, "/custodians");
    await head.page.getByTestId("custodians").getByText(nurse.me.name).waitFor();
    check("the site head named the site nurse as health custodian", res.ok());

    const keeper = await open(browser, "OWN-TN1-2"); // the custodian works on a phone
    await keeper.go(H);
    res = await save(keeper.page, "programme-form", { code, name: "Audiometry for noise-exposed work (demo " + tag + ")", months: 12, basis: "Site health procedure 3.1", hazard: "Work in the compressor house" }, "/programmes");
    const programme = (await res.json()).id;
    check("the custodian proposed a health programme with the site's own interval", res.ok());
    await call(nurse.token, "POST", `${H}/programmes/${programme}/approve`, undefined, 403);
    await head.go(H);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/approve")), head.page.getByTestId("approve-programme-" + code).click()]);
    await head.page.getByTestId("approve-programme-" + code).waitFor({ state: "detached" });
    check("the site head approved it; the custodian who wrote it could not");

    const officer = await open(browser, "SO-TN1", "admin");
    await officer.go(H);
    res = await save(officer.page, "enrol-form", { programme, user: worker.id, reason: "Compressor operator" }, "/enrolments");
    await call(so.token, "POST", `${H}/programmes/${programme}/enrolments`, { userId: worker2.id, reason: "Compressor helper" });
    check("the officer enrolled two workers in the programme", res.ok() && (await register(so)).length === 2);

    const supervisor = await open(browser, "OWN-TN1-1");
    await supervisor.go(H);
    const row = supervisor.page.getByTestId(`row-${code}-${worker.id}`);
    await row.waitFor();
    check("the supervisor sees who is due for an examination, with no link into anyone's file", (await row.innerText()).includes("No examination recorded") && (await row.locator("a").count()) === 0);

    // ---------------------------------------------------------------- the examination: recorded by the custodian only
    const exam = { clientId: crypto.randomUUID(), programmeId: programme, userId: worker.id, examOn: iso(-1), examiner: "Dr Synthetic", outcome: "fit", restrictions: "", nextDue: iso(180) };
    await call(so.token, "POST", H + "/exams", exam, 403);
    await call(sh.token, "POST", H + "/exams", exam, 403);
    check("the officer and the site head cannot record an examination");
    await keeper.go(H);
    await keeper.page.getByTestId(`row-${code}-${worker.id}`).getByRole("link").click();
    await keeper.page.getByTestId("exam-form").waitFor();
    const entry = { programme, on: iso(-1), examiner: "Dr Synthetic", reg: "TEST-0000", outcome: "fit", due: iso(180), document: photo, restrictions: RESTRICTION, findings: SECRET, advice: "Repeat in six months" };
    res = await save(keeper.page, "exam-form", entry, "/exams");
    check("'fit' together with a restriction is refused: the result and the restriction must agree", res.status() === 400);
    res = await save(keeper.page, "exam-form", { outcome: "fit_with_restrictions" }, "/exams");
    const examId = (await res.json()).id;
    await keeper.page.getByTestId("exams").getByRole("link").first().waitFor();
    check("the custodian recorded the examination on a phone, with the report and the private findings", res.ok());

    await supervisor.go(H);
    await row.waitFor();
    const shown = await text(supervisor.page);
    check("the supervisor now sees 'fit with restrictions' and the restriction in work terms, and nothing medical",
      (await row.innerText()).includes("Fit with restrictions") && (await row.innerText()).includes(RESTRICTION) && !shown.includes("threshold") && !shown.includes("Dr Synthetic"));
    await supervisor.page.screenshot({ path: path.join(out, "health-register-supervisor-phone.png"), fullPage: true });
    for (const who of [boss, so, sh, aud, worker2, outsider]) {
      await call(who.token, "GET", `${H}/exams/${examId}`, undefined, 404);
      await call(who.token, "GET", `${H}/exams/${examId}/document`, undefined, 404);
      await call(who.token, "GET", `${H}/people/${worker.id}?siteId=${site}`, undefined, 404);
    }
    check("the supervisor, officer, site head, auditor, another worker and another site's officer cannot open the examination, its report or the person's file");
    const notes = JSON.stringify(await call(so.token, "GET", "/me/notifications"));
    check("the officer was told about the work restriction, not about the findings", notes.includes(RESTRICTION) && !notes.includes("threshold"));

    const hand = await open(browser, "WORKER-TN1-1");
    await hand.go(H);
    await hand.page.getByTestId("my-programmes").getByText("Fit with restrictions").first().waitFor(); // an interrupted earlier run may have left one too
    check("the worker sees their own result and no register of other people", (await hand.page.getByTestId("register").count()) === 0 && (await text(hand.page)).includes(nurse.me.name));
    await hand.page.getByRole("link", { name: "Open my results and reports" }).click();
    await hand.page.getByTestId("exams").getByText(RESTRICTION).waitFor();
    const [report] = await Promise.all([hand.page.waitForResponse((r) => r.url().endsWith("/document")), hand.page.getByTestId("open-report").first().click()]);
    check("the worker opens their own medical report; the doctor's notes are not on the page", report.ok() && !(await text(hand.page)).includes("threshold"));
    await hand.page.screenshot({ path: path.join(out, "health-my-record-phone.png"), fullPage: true });

    await keeper.go(`${H}/exam/${examId}`);
    await keeper.page.getByTestId("clinical").waitFor();
    check("the custodian alone reads the findings, under a notice that the read is recorded", (await keeper.page.getByTestId("clinical").innerText()).includes(SECRET) && (await text(keeper.page)).includes("who opened it is recorded"));
    await keeper.page.screenshot({ path: path.join(out, "health-exam-custodian-phone.png"), fullPage: true });

    // ---------------------------------------------------------------- a personal exposure measurement
    await keeper.go(`${H}/person/${worker.id}/${site}`);
    res = await save(keeper.page, "exposure-form", { agent: "Noise", on: iso(-2), value: 91.5, unit: "dB(A)", duration: "8 h shift", method: "Personal dosimeter", sampler: "Synthetic Hygiene Services",
      reference: "Site reference 85 dB(A) (unverified)", document: photo }, "/exposures");
    check("the custodian recorded a personal noise measurement", res.ok());
    await call(so.token, "POST", H + "/exposures", { clientId: crypto.randomUUID(), siteId: site, userId: worker.id, agent: "Noise", measuredOn: iso(-2), value: 1, unit: "dB(A)", sampledBy: "x" }, 403);
    await hand.go(H + "/mine");
    await hand.page.getByTestId("exposures").getByText("91.5 dB(A)").first().waitFor(); // an earlier run may have left one too
    check("the worker sees their own measurement; the officer cannot record or read one",
      (await call(worker2.token, "GET", H + "/mine")).exposures.length === 0 && !JSON.stringify(await call(so.token, "GET", H + "?siteId=" + site)).includes("91.5"));

    // ---------------------------------------------------------------- a correction keeps the earlier record
    await keeper.go(`${H}/exam/${examId}`);
    await keeper.page.getByTestId("correction-form").waitFor();
    res = await save(keeper.page, "correction-form", { outcome: "fit", restrictions: "", findings: "Repeat test normal", reason: "Repeat test after ear wax removal" }, "/exams");
    const fixed = (await res.json()).id;
    await keeper.page.getByTestId("exam-outcome").filter({ hasText: "Fit for the work" }).waitFor();
    const file = await call(nurse.token, "GET", `${H}/people/${worker.id}?siteId=${site}`);
    check("a correction is a new record; the first one stays, marked as corrected",
      res.ok() && file.exams.filter((e) => e.code === code).length === 2 && file.exams.find((e) => e.id === examId).superseded_by === fixed);
    check("the supervisor's register now says fit for the work", (await register(boss)).find((r) => r.user_id === worker.id).outcome === "fit");

    // ---------------------------------------------------------------- export, scope, and the end of the appointment
    const csv = await (await fetch(base + "/api/v1" + H + "?export=true", { headers: { Authorization: "Bearer " + so.token } })).text();
    check("the fitness register exports for the officer without anything medical", csv.includes(worker.me.name) && csv.includes(code) && !csv.includes("threshold") && !csv.includes("91.5"));
    await call(worker.token, "GET", H + "?export=true", undefined, 403);
    await call(outsider.token, "GET", H + "?siteId=" + site, undefined, 404);
    check("a worker cannot export the register and another site's officer cannot open it");
    await auditor(browser);
    await head.go(H);
    res = await save(head.page, "end-custodian-form", { reason: "Nurse moved to another site" }, "/end");
    check("the site head ended the appointment", res.ok());
    await call(nurse.token, "GET", `${H}/exams/${fixed}`, undefined, 404);
    await call(nurse.token, "POST", H + "/exams", { ...exam, clientId: crypto.randomUUID(), userId: worker2.id }, 403);
    check("the former custodian can no longer read or record; the worker still opens their own record", (await call(worker.token, "GET", `${H}/exams/${fixed}`)).outcome === "fit");

    await inLanguage("WORKER-TN1-1", "kn", async () => {
      const kn = await open(browser, "WORKER-TN1-1");
      await kn.go(H);
      await kn.page.getByTestId("my-programmes").waitFor();
      const page = await text(kn.page);
      check("the worker's page renders in Kannada with no untranslated keys", /[ಀ-೿]/.test(page) && !/\b(hlt|nav|env|reg|sus)\.[a-zA-Z_.]+/.test(page) && !/Health records are private|Fit for the work/.test(page));
      await kn.page.screenshot({ path: path.join(out, "health-worker-kannada.png"), fullPage: true });
    });
    await inLanguage("OWN-TN1-1", "hi", async () => {
      const hi = await open(browser, "OWN-TN1-1");
      await hi.go(H);
      await hi.page.getByTestId("register").waitFor();
      const page = await text(hi.page);
      check("the fitness register renders in Hindi with no untranslated keys", /[ऀ-ॿ]/.test(page) && !/\b(hlt|nav|env|reg|sus)\.[a-zA-Z_.]+/.test(page) && !/Fitness register|Next due/.test(page));
      await hi.page.screenshot({ path: path.join(out, "health-register-hindi.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }

  async function auditor(b) {
    const page = await open(b, "AUD01", "admin");
    await page.go(H);
    await page.page.getByTestId("register").waitFor();
    const seen = await text(page.page);
    check("the auditor sees the fitness register read-only: no forms, no file links, nothing medical",
      seen.includes(code) && (await page.page.locator("main.sw-register form").count()) === 0 && (await page.page.getByTestId("register").locator("a").count()) === 0 && !seen.includes("threshold"));
    await page.page.screenshot({ path: path.join(out, "health-register-auditor.png"), fullPage: true });
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
