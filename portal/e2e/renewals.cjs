/* Scenario G in a real browser: a renewal submission stays pending until the authority's grant is recorded as a new,
   confirmed revision of the approval; the earlier approval and its conditions stay retrievable.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/renewals.cjs

   See preview.cjs for the environment variables. Uses the synthetic KA2 demo users and only adds records. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, save, inLanguage, finish, photo } = start("renewals");
const tag = crypto.randomUUID().slice(0, 6).toUpperCase();
const iso = (days) => {
  const d = new Date(Date.now() + days * 864e5);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
};

(async () => {
  // ---------------------------------------------------------------- the approval in force (set up through the API)
  const so = await login("SO-KA2"), sh = await login("SH-KA2"), own = await login("OWN-KA2-1");
  const site = so.me.sites.find((s) => s.code === "KA2").id;
  const reference = "EXAMPLE/CTO/KA2/" + tag;
  const document = { name: "example-consent.jpg", content: fs.readFileSync(photo).toString("base64") };
  const conditions = [
    { conditionNo: "C-1", summary: "Send the yearly environmental statement (example)", monitoringFrequency: "yearly", evidenceRequired: "Acknowledged statement" },
    { conditionNo: "C-2", summary: "Example limit for COD at the treated outlet", parameter: "COD", unit: "mg/L", limitMax: 250 },
  ];
  const rev1 = await call(so.token, "POST", "/regulatory/instruments", {
    siteId: site, kind: "consent_to_operate", authority: "Example pollution control board (synthetic)", jurisdiction: "KA", referenceNo: reference,
    scope: "Example consent for the demonstration", effectiveFrom: iso(-330), expiresOn: iso(35), previousRevision: 0, document, conditions,
  });
  await call(sh.token, "POST", `/regulatory/instruments/${rev1.id}/confirm`);

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- 1. the officer starts the renewal (console)
    const officer = await open(browser, "SO-KA2", "admin");
    await officer.go("/environment/consents/" + rev1.id);
    await officer.page.getByTestId("renewal-form").waitFor();
    check("the approval page shows the days left before expiry", /Expires in 3[456] days/.test(await officer.page.locator("main.sw-register").innerText()));
    const form = officer.page.getByTestId("renewal-form");
    await form.getByTestId("step-title-0").fill("Collect twelve monthly plant reports");
    await form.getByTestId("step-due-0").fill(iso(5));
    let res = await save(officer.page, "renewal-form", { responsible: own.id, submitBy: iso(15), notes: "Renewal for the next term" }, "/renewals");
    check("officer started the renewal with a named person and a preparation step", res.ok());
    const made = await res.json();
    const url = "/regulatory/renewals/" + made.id;
    await officer.page.getByRole("link", { name: made.case_no }).click();
    await officer.page.getByTestId("renewal-status").waitFor();
    check("the renewal opens as being prepared", (await officer.page.getByTestId("renewal-status").innerText()) === "Being prepared");

    // ---------------------------------------------------------------- 2. the responsible person does the step (phone)
    const person = await open(browser, "OWN-KA2-1");
    check("the responsible person was notified", JSON.stringify(await call(own.token, "GET", "/me/notifications")).includes(made.case_no));
    await person.go("/environment/renewals/" + made.id);
    await call(so.token, "POST", url + "/submit", { revision: (await call(so.token, "GET", url)).revision, on: iso(0), reference: "X", document }, 409);
    check("the submission cannot be recorded while a preparation step is open");
    const [done] = await Promise.all([
      person.page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/done")),
      person.page.getByTestId("done-Collect twelve monthly plant reports").click(),
    ]);
    check("the responsible person marked the step done", done.ok());
    await person.page.screenshot({ path: path.join(out, "renewal-step-phone.png"), fullPage: true });
    check("the responsible person is not offered the submission form", (await person.page.getByTestId("submit-form").count()) === 0);

    // ---------------------------------------------------------------- 3. submission with its proof
    await officer.go("/environment/renewals/" + made.id);
    res = await save(officer.page, "submit-form", { on: iso(-1), reference: "SUB/2026/" + tag, document: photo }, "/submit");
    check("officer recorded the submission with the receipt", res.ok() && (await res.json()).status === "submitted");
    await officer.page.getByText("Submitted, waiting for the authority").first().waitFor();

    // ---------------------------------------------------------------- 4. the grant needs the authority's document, confirmed
    const later = async () => (await call(so.token, "GET", url)).laterRevisions;
    check("with no granted approval recorded there is nothing to choose as the grant", (await later()).length === 0);
    // the officer records the granted approval as a new revision, from the approval's own page
    await officer.go("/environment/consents/" + rev1.id);
    res = await save(officer.page, "consent-form", { from: iso(36), to: iso(36 + 365), document: photo }, "/regulatory/instruments");
    check("officer recorded the granted approval as revision 2", res.ok() && (await res.json()).revision === 2);
    const rev2 = (await later())[0];
    await officer.go("/environment/renewals/" + made.id);
    await officer.page.getByTestId("grant-2").waitFor();
    check("the grant button is disabled while the new approval is unconfirmed", await officer.page.getByTestId("grant-2").isDisabled());
    const early = await call(so.token, "POST", url + "/grant", { revision: (await call(so.token, "GET", url)).revision, instrumentId: rev2.id }, 409);
    check("the server also refuses the grant, saying the renewal stays pending", /pending/.test(early.error));
    check("the renewal is still pending", (await call(so.token, "GET", url)).status === "submitted");
    await officer.page.screenshot({ path: path.join(out, "renewal-pending.png"), fullPage: true });
    res = await save(officer.page, "acknowledge-form", { on: iso(0), reference: "ACK/2026/" + tag, document: photo }, "/acknowledge");
    check("officer recorded the authority's acknowledgement", res.ok() && (await res.json()).status === "acknowledged");
    await call(so.token, "POST", `/regulatory/instruments/${rev2.id}/confirm`, undefined, 403);
    check("the officer who recorded the granted approval cannot confirm it");

    // ---------------------------------------------------------------- 5. a second person confirms, then the grant counts
    const head = await open(browser, "SH-KA2", "admin");
    await head.go("/environment/consents/" + rev2.id);
    const [confirmed] = await Promise.all([
      head.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/confirm")),
      head.page.getByRole("button", { name: "Confirm transcription" }).click(),
    ]);
    check("site head confirmed the granted approval against the authority's document", confirmed.ok());
    await officer.go("/environment/renewals/" + made.id);
    const [granted] = await Promise.all([
      officer.page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/grant")),
      officer.page.getByTestId("grant-2").click(),
    ]);
    check("the grant is recorded once the approval is confirmed", granted.ok() && (await granted.json()).status === "granted");
    await officer.page.getByText("Granted").first().waitFor();
    await officer.page.screenshot({ path: path.join(out, "renewal-granted.png"), fullPage: true });

    // ---------------------------------------------------------------- 6. the auditor retrieves the earlier approval and the file
    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go("/environment/consents/" + rev1.id);
    await auditor.page.getByRole("link", { name: made.case_no }).waitFor();
    const old = await auditor.page.locator("main.sw-register").innerText();
    check("the earlier approval, both its conditions and both revisions are still on record",
      ["Revision 1", "Revision 2", "C-1", "C-2", "≤ 250 mg/L", made.case_no].every((x) => old.includes(x)));
    check("the auditor has no write forms on it", (await auditor.page.locator("main.sw-register form").count()) === 0);
    const aud = await login("AUD01", "admin");
    const kept = await call(aud.token, "GET", "/regulatory/instruments/" + rev1.id);
    check("the earlier approval's document is unchanged", kept.document_sha256 === crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"));
    await auditor.page.getByRole("link", { name: made.case_no }).click();
    await auditor.page.getByTestId("renewal-status").waitFor();
    const file = await auditor.page.locator("main.sw-register").innerText();
    check("the renewal file shows submission, acknowledgement and grant with their references",
      ["SUB/2026/" + tag, "ACK/2026/" + tag, "Granted", "Revision 2"].every((x) => file.includes(x)));
    await auditor.page.screenshot({ path: path.join(out, "renewal-auditor.png"), fullPage: true });

    // ---------------------------------------------------------------- 7. what was sent under a condition, scope, translation
    await officer.go("/environment/consents/" + rev2.id);
    res = await save(officer.page, "sent-form", { condition: "C-1", period: "2025-26", reference: "ES/2026/" + tag, document: photo }, "/submissions");
    check("officer recorded the yearly statement sent under condition C-1", res.ok());
    const history = await call(aud.token, "GET", `/regulatory/instruments/${rev1.id}/submissions`);
    check("the submission history is reachable from the earlier revision too", history.some((h) => h.reference === "ES/2026/" + tag && h.under_revision === 2));
    const other = await login("SO-TN1");
    await call(other.token, "GET", url, undefined, 404);
    await call(other.token, "GET", "/regulatory/instruments/" + rev1.id, undefined, 404);
    check("another site's officer cannot open the renewal or the approval by direct link");
    await inLanguage("SO-KA2", "kn", async () => {
      const kn = await open(browser, "SO-KA2");
      await kn.go("/environment/renewals/" + made.id);
      await kn.page.getByRole("heading", { name: made.case_no }).waitFor();
      const text = await kn.page.locator("main.sw-register").innerText();
      check("the renewal page renders in Kannada with no untranslated keys", /[ಀ-೿]/.test(text) && !/\b(rnw|cns|env|reg)\.[a-zA-Z_.]+/.test(text) && !/Granted|Preparation steps/.test(text));
      await kn.page.screenshot({ path: path.join(out, "renewal-kannada.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
