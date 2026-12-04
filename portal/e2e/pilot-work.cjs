/* Synthetic cross-role checks. The caller already enforces a disposable loopback environment. */
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const path = require("node:path");
async function eventually(f, limit = 30000) {
  const end = Date.now() + limit;
  while (Date.now() < end) {
    const v = await f();
    if (v) return v;
    await new Promise((r) => setTimeout(r, 250));
  }
  throw Error("Timed out waiting for the expected record");
}
module.exports = async function ({
  base,
  worker,
  officer,
  owner,
  verifier,
  head,
  auditor,
  site,
  area,
  ownerId,
  call,
  sql,
  complete,
  photo,
  out,
}) {
  const p = worker.page;
  await p.goto(base + "/report");
  await eventually(async () =>
    /TN1/.test(await p.locator('[data-testid="loc-chip"]').innerText()),
  );
  await p.locator('[data-testid="type-unsafe_condition"]').click();
  const desc = "Pilot A – damaged cable lying in water " + crypto.randomUUID();
  await p.locator('[data-testid="photo-input"]').first().setInputFiles({
    name: "cable.jpg",
    mimeType: "image/jpeg",
    buffer: photo,
  });
  await p.locator(".thumb img").first().waitFor();
  await p.locator('[data-testid="description"]').fill(desc);
  await eventually(async () => {
    const btn = p.getByTestId("submit");
    if (await btn.isEnabled()) return true;
    const chip = p.locator(".chipbar button,.chip-bar button").first();
    if (await chip.count()) await chip.click();
    return false;
  });
  let interrupted = false;
  await worker.ctx.route("**/api/v1/media/**", async (route) => {
    if (!interrupted && route.request().method() === "PUT") {
      interrupted = true;
      await route.abort("connectionfailed");
    } else await route.continue();
  });
  await worker.ctx.setOffline(true);
  await p.locator('[data-testid="submit"]').click();
  await p.locator('[data-testid="submitted"]').waitFor();
  assert.match(
    await p.locator('[data-testid="case-no"]').innerText(),
    /pending/i,
  );
  await p.screenshot({ path: path.join(out, "hazard-offline.png") });
  await worker.ctx.setOffline(false);
  const obs = await eventually(
    async () =>
      sql(
        "select id,case_no,client_uuid from observations where description=$1",
        [desc],
      )[0],
  );
  const read = () => call(worker.token, "GET", "/observations/" + obs.id);
  const detail = await eventually(async () => {
    const v = await read();
    return v.media.length === 1 && v.media[0].hashMatch === true && v;
  }, 95000);
  assert(interrupted, "The first photo upload was interrupted");
  const ref = detail.media[0];
  const retry = {
    clientUuid: obs.client_uuid,
    siteId: site,
    areaId: area,
    capturedAt: new Date().toISOString(),
    channel: "app",
    reporterType: "employee",
    anonymous: false,
    type: "unsafe_condition",
    categoryCodes: ["HEIGHT"],
    description: desc,
    descriptionLang: "en",
    fixedOnSpot: false,
    imminentDanger: false,
    media: [
      {
        clientUuid: ref.clientUuid,
        kind: "photo",
        purpose: "before",
        sha256: ref.sha256,
        bytes: ref.bytes,
        mime: "image/jpeg",
        capturedAt: new Date().toISOString(),
      },
    ],
  };
  assert.equal(
    (await call(worker.token, "POST", "/observations", retry)).id,
    obs.id,
  );
  assert.equal((await read()).media.length, 1);
  assert.equal(
    sql("select count(*)::int as n from observations where client_uuid=$1", [
      obs.client_uuid,
    ])[0].n,
    1,
  );
  const employer = sql(
    "select id from contractors where is_own_company limit 1",
  )[0].id;
  await call(officer.token, "POST", "/observations/" + obs.id + "/triage", {
    clientUuid: crypto.randomUUID(),
    decision: "accept_assign",
    categoryCodes: ["HEIGHT"],
    likelihood: 2,
    severity: 3,
    is3786Code: "B-2",
    employerInvolvedId: employer,
    capturedAt: new Date().toISOString(),
    actions: [
      {
        clientUuid: crypto.randomUUID(),
        title: "Repair the damaged cable",
        problem: "Cable lying in water",
        actionType: "corrective",
        controlLevel: "engineering",
        ownerUserId: ownerId,
      },
    ],
  });
  const action = (await call(officer.token, "GET", "/observations/" + obs.id))
    .actions[0];
  await complete(owner.token, verifier.token, action.id, "not_effective");
  assert.equal(
    (await call(owner.token, "GET", "/actions/" + action.id)).status,
    "reopened",
  );
  await complete(owner.token, verifier.token, action.id);
  assert.equal((await read()).status, "closed");
  await p.goto(base + "/o/" + obs.id);
  await p.getByText("Closed", { exact: true }).first().waitFor();
  await p.screenshot({ path: path.join(out, "hazard-closed.png") });
  console.log(
    "PASS A – offline hazard, interrupted photo upload and retry, one case and checksum, rejected fix, independent verification, worker sees closure",
  );
  const init = await call(owner.token, "GET", "/permits/setup/" + site);
  const cat = "pilot " + crypto.randomUUID().slice(0, 8);
  const template = await call(officer.token, "POST", "/permits/templates", {
    siteId: site,
    category: cat,
    title: "Pilot maintenance",
    procedureRef: "Pilot procedure rev 1",
    libraryProcedureId: "ptw",
    config: {
      controls: ["Work area inspected"],
      approvalRoles: ["site_safety_officer"],
      performerRoles: ["action_owner"],
      activationRoles: ["site_safety_officer"],
    },
  });
  await call(
    head.token,
    "POST",
    "/permits/templates/" + template.id + "/approve",
    {},
  );
  const own = owner.page;
  await own.goto(base + "/permits");
  await own.getByLabel("Approved site template").selectOption(template.id);
  await own.getByLabel("Work scope").fill("Synthetic pump maintenance");
  await own.getByLabel("Area", { exact: true }).selectOption(area);
  await own
    .getByLabel("Contractor or employer")
    .selectOption(init.contractors[0].id);
  await own
    .getByLabel("Risk assessment or JSA reference")
    .fill("RA pilot revision 1");
  const tm = (add) =>
    new Date(Date.now() + add * 3600000).toISOString().slice(0, 16);
  await own.getByLabel("Valid from").fill(tm(-1));
  await own.getByLabel("Valid until").fill(tm(10));
  await own
    .getByLabel("Conditions visible on the public QR")
    .fill("Synthetic work area restricted");
  await owner.ctx.setOffline(true);
  await own.getByRole("button", { name: "Save draft on this device" }).click();
  await own.getByText("Draft saved on this device", { exact: true }).waitFor();
  assert(
    await own
      .getByRole("button", { name: "Save draft to server" })
      .isDisabled(),
  );
  await owner.ctx.setOffline(false);
  await own.getByRole("button", { name: "Save draft to server" }).click();
  await own.waitForURL(/\/permits\/[\da-f-]{36}/);
  const id = own.url().split("/").pop();
  const url = base + "/permits/" + id;
  const apiPath = "/permits/" + id;
  async function step(page, label, state, reason) {
    await page.goto(url);
    if (reason) await page.getByLabel("Reason or handback record").fill(reason);
    await page.getByRole("button", { name: label, exact: true }).click();
    await page.getByText(state, { exact: true }).first().waitFor();
  }
  await step(own, "Submit for approval", "Submitted");
  await officer.page.goto(url);
  await officer.page
    .getByRole("button", { name: "Authorize this revision" })
    .click();
  await officer.page
    .getByRole("alert")
    .filter({ hasText: "control is incomplete" })
    .waitFor();
  await step(
    officer.page,
    "Return for correction",
    "Returned for correction",
    "Missing documented control",
  );
  await own.goto(url);
  await own.getByRole("button", { name: "Edit work conditions" }).click();
  await own.getByLabel("Work area inspected", { exact: true }).check();
  await own.getByRole("button", { name: "Save draft to server" }).click();
  await own.getByText("Draft", { exact: true }).waitFor();
  await step(own, "Submit for approval", "Submitted");
  await step(officer.page, "Authorize this revision", "Authorized");
  await step(own, "Accept permit", "Accepted");
  await officer.page.goto(url);
  const stale = await officer.ctx.newPage();
  await stale.goto(url);
  await stale.getByRole("button", { name: "Activate permit" }).waitFor();
  await step(officer.page, "Activate permit", "Active");
  const active = await call(officer.token, "GET", apiPath);
  const publicPage = await worker.ctx.newPage();
  await publicPage.goto(base + "/q/permit/" + active.public_token);
  const lang = publicPage.getByTestId("lang-en");
  if (await lang.isVisible().catch(() => false)) await lang.click();
  await publicPage.getByText("Active", { exact: true }).waitFor();
  await publicPage.screenshot({ path: path.join(out, "permit-qr-active.png") });
  await publicPage.waitForFunction(() =>
    navigator.serviceWorker.controller?.scriptURL.includes(
      "permit-status-sw.js",
    ),
  );
  await worker.ctx.setOffline(true);
  await publicPage
    .getByText("Live permit status cannot be confirmed.")
    .waitFor();
  assert.equal(
    await publicPage.getByText("Active", { exact: true }).count(),
    0,
  );
  await publicPage.reload();
  await publicPage
    .getByText("Live permit status cannot be confirmed.", { exact: true })
    .waitFor();
  assert.equal(
    await publicPage.getByText("Active", { exact: true }).count(),
    0,
  );
  await worker.ctx.setOffline(false);
  await step(officer.page, "Suspend work", "Suspended", "Shift paused");
  await stale.getByRole("button", { name: "Activate permit" }).click();
  await stale.getByRole("alert").filter({ hasText: "changed" }).waitFor();
  assert.equal((await call(officer.token, "GET", apiPath)).state, "suspended");
  await officer.page.screenshot({
    path: path.join(out, "permit-suspended.png"),
  });
  await stale.close();
  await publicPage.close();
  console.log(
    "PASS E – on-device draft, missing control, return, approval, acceptance, activation, QR live/offline and stale browser after suspension",
  );
  const session = await call(officer.token, "POST", "/toolbox", {
    siteId: site,
    talk: (await call(officer.token, "GET", "/toolbox/topics"))[0],
    location: "Pilot bay",
    startsAt: new Date(Date.now() - 3600000).toISOString(),
    endsAt: new Date(Date.now() + 3600000).toISOString(),
  });
  await worker.page.goto(base + "/toolbox/attend/" + session.token);
  const button = worker.page.getByRole("button", {
    name: "Record my attendance",
  });
  await button.click();
  await worker.page
    .getByRole("status")
    .filter({ hasText: "Present" })
    .waitFor();
  await button.click();
  await worker.page
    .getByText("Your attendance was already recorded.")
    .waitFor();
  const roster = await call(head.token, "GET", "/toolbox/" + session.id);
  assert.equal(roster.attendees.length, 1);
  assert.equal(roster.version_hash.length, 64);
  await head.page.goto(base + "/toolbox/" + session.id);
  await head.page
    .getByLabel("Person", { exact: true })
    .selectOption(roster.attendees[0].person_id);
  await head.page.getByLabel("Status", { exact: true }).selectOption("false");
  await head.page
    .getByLabel("Reason or handback record")
    .fill("Synthetic roster correction");
  await head.page.getByRole("button", { name: "Correct attendance" }).click();
  await head.page.getByText(/Synthetic roster correction/).waitFor();
  const csv = await call(
    auditor.token,
    "GET",
    "/toolbox/" + session.id + "?export=true",
  );
  assert(csv.includes("WORKER-TN1-1"));
  await auditor.page.goto(base + "/admin/toolbox/" + session.id);
  await auditor.page.getByText(/Synthetic roster correction/).waitFor();
  await auditor.page.screenshot({
    path: path.join(out, "toolbox-register.png"),
  });
  console.log(
    "PASS toolbox – QR scan, duplicate suppression, authorized correction and auditor register",
  );
};
