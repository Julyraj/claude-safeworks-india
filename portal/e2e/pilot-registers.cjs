/* Add a site-owned form, submit a report snapshot, then review them with other identities. */
const assert = require("node:assert/strict");
const path = require("node:path");
module.exports = async function ({
  browser,
  base,
  worker,
  officer,
  head,
  auditor,
  site,
  call,
  sql,
  out,
  photo,
}) {
  const template = await call(officer.token, "POST", "/site-forms/templates", {
    siteId: site,
    kind: "jsa",
    title: "Pilot job safety analysis",
    procedureRef: "Pilot JSA revision 1",
    fields: [
      { label: "Job described by crew", kind: "text", required: true },
      { label: "Discussed with crew", kind: "yes_no", required: true },
    ],
    signers: ["site_head"],
  });
  await head.page.goto(base + "/site-forms");
  await head.page.getByLabel("Register type").selectOption("jsa");
  await head.page
    .getByRole("button", { name: "Approve this revision" })
    .click();
  const p = worker.page;
  await p.goto(base + "/site-forms");
  await p.getByLabel("Register type").selectOption("jsa");
  await p.getByLabel("Job described by crew").fill("Pilot pump inspection");
  await p.locator("select[name=f1]").selectOption("yes");
  await p
    .locator("input[type=file]")
    .setInputFiles({
      name: "site-evidence.jpg",
      mimeType: "image/jpeg",
      buffer: photo,
    });
  await p.getByRole("button", { name: "Submit for approval" }).click();
  await p.waitForURL(/\/site-forms\/[\da-f-]{36}/);
  const fid = p.url().split("/").pop();
  await head.page.goto(base + "/site-forms/" + fid);
  await head.page.getByRole("button", { name: "Sign this record" }).click();
  await head.page
    .getByText(/Signed off/)
    .first()
    .waitFor();
  await auditor.page.goto(base + "/admin/site-forms/" + fid);
  await auditor.page.getByText("Pilot pump inspection").waitFor();
  const blob = auditor.page.waitForEvent("download");
  await auditor.page.getByRole("button", { name: "Evidence file" }).click();
  assert.equal((await blob).suggestedFilename(), "site-evidence.jpg");
  await auditor.page.screenshot({ path: path.join(out, "site-jsa.png") });
  const stats = officer.page;
  await stats.goto(base + "/shift-reports");
  await stats.getByRole("button", { name: /Open investigations/ }).waitFor();
  await stats.getByRole("button", { name: /Permits by status/ }).click();
  const permitLink = stats.locator('.reg-list a[href*="permits"]').first();
  await permitLink.waitFor();
  assert((await permitLink.innerText()).includes("PTW"));
  await stats
    .getByRole("button", { name: "Submit this report revision" })
    .click();
  await stats.getByRole("heading", { name: "Revision 1" }).waitFor();
  const report = sql(
    "select id from shift_report_copies where site_id=$1 order by submitted_at desc limit 1",
    [site],
  )[0];
  await auditor.page.goto(base + "/admin/shift-reports");
  await auditor.page
    .locator("main.sw-register")
    .getByLabel("Site", { exact: false })
    .first()
    .selectOption(site);
  await auditor.page.getByLabel("Final reports").selectOption(report.id);
  await auditor.page.getByRole("heading", { name: "Revision 1" }).waitFor();
  await auditor.page.getByRole("button", { name: /Permits by status/ }).click();
  await auditor.page.screenshot({ path: path.join(out, "shift-report.png") });
  const exportFile = auditor.page.waitForEvent("download");
  await auditor.page.getByRole("button", { name: "Export register" }).click();
  assert.match((await exportFile).suggestedFilename(), /r1.csv/);
  await auditor.page
    .getByRole("combobox", { name: "Language" })
    .selectOption("ta");
  await auditor.page.getByRole("heading", { name: "திருத்தம் 1" }).waitFor();
  await auditor.page.emulateMedia({ media: "print" });
  assert(await auditor.page.locator(".print-summary").isVisible());
  await auditor.page.pdf({
    path: path.join(out, "shift-report-tamil.pdf"),
    format: "A4",
    printBackground: true,
  });
  await auditor.page.emulateMedia({ media: "screen" });
  const instruction = await call(officer.token, "POST", "/emergency", {
    siteId: site,
    procedureRef: "Pilot emergency procedure rev 1",
    instructions: {
      en: "Pilot instruction: contact the site desk.",
      ta: "சோதனை வழிமுறை: தள அலுவலகத்தை அணுகவும்.",
    },
  });
  await call(head.token, "POST", "/emergency/" + instruction.id + "/approve");
  const token = sql(
    "select q.token from qr_codes q join areas a on q.target_type='area' and q.target_id=a.id where a.site_id=$1 limit 1",
    [site],
  )[0].token;
  const info = await call(null, "GET", "/public/qr/" + token);
  assert.equal(info.emergency.revision, 1);
  const permit = sql(
    "select public_token from work_permits where site_id=$1 order by created_at desc limit 1",
    [site],
  )[0].public_token;
  for (const [lang, title] of [
    ["hi", "कार्य परमिट"],
    ["ta", "வேலை அனுமதிகள்"],
    ["kn", "ಕೆಲಸದ ಪರವಾನಗಿಗಳು"],
  ]) {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 },
    });
    const q = await ctx.newPage();
    await q.goto(base + "/q/permit/" + permit);
    await q.getByTestId("lang-" + lang).click();
    await q
      .getByRole("heading", { name: title, exact: true })
      .first()
      .waitFor();
    assert(!(await q.locator("main").innerText()).includes("ptw."));
    if (lang === "ta")
      await q.screenshot({ path: path.join(out, "permit-qr-tamil.png") });
    await ctx.close();
  }
  const tablet = await browser.newContext({
    viewport: { width: 860, height: 900 },
  });
  const typed = await tablet.newPage();
  await typed.goto(base + "/");
  await typed.evaluate(
    ({ token }) => {
      localStorage.setItem("sw.field.token", token);
      localStorage.setItem("sw.lang", "en");
    },
    { token: worker.token },
  );
  await typed.goto(base + "/more");
  await typed.getByRole("button", { name: /sign out/i }).click();
  const confirm = typed
    .getByRole("dialog")
    .getByRole("button", { name: /sign out/i });
  if (await confirm.isVisible().catch(() => false)) await confirm.click();
  await typed.locator('input[autocomplete="username"]').waitFor();
  assert.equal(
    await typed.evaluate(() => localStorage.getItem("sw.field.token")),
    null,
  );
  await typed.goto(base + "/site-forms/" + fid);
  await typed.locator('input[autocomplete="username"]').waitFor();
  await tablet.close();
  console.log(
    "PASS site forms, shift drill-down and signed revision CSV, approved emergency instructions, three local-language permit pages and shared-tablet sign-out",
  );
};
