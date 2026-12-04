/* Emergency plans, contacts and a drill in a real browser.
   An officer writes a plan and the contact list; workers see neither until a site head approves them. A drill is
   planned against the approved plan, recorded on a phone by its coordinator with attendance and headcount, and two
   people who were not accounted for have to be explained. A gap becomes a corrective action in the shared register.
   The drill is closed by a second safety officer, not by its coordinator, after the action is verified. A worker sees the drill and
   their own attendance, not the list of names.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/drills.cjs

   See preview.cjs for the environment variables. Uses the synthetic KA2 demo users and only adds records. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("drills");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const two = (n) => String(n).padStart(2, "0");
const local = (hours) => {
  const d = new Date(Date.now() + hours * 36e5);
  return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + "T" + two(d.getHours()) + ":" + two(d.getMinutes());
};
const now = () => new Date().toISOString();
const text = (page) => page.locator("main.sw-register").innerText();

(async () => {
  const so = await login("SO-KA2"), sh = await login("SH-KA2"), ver = await login("SO2-KA2") /* a second safety officer: closes and verifies */, lead = await login("OWN-KA2-1"), own2 = await login("OWN-KA2-2");
  const worker = await login("WORKER-KA2-1"), worker2 = await login("WORKER-KA2-2"), aud = await login("AUD01", "admin"), outsider = await login("SO-TN1");
  const site = so.me.sites.find((s) => s.code === "KA2").id;
  const areas = (await call(so.token, "GET", "/drills/setup/" + site)).areas;
  const mine = async (who, key) => (await call(who.token, "GET", "/emergency-plans?siteId=" + site))[key];

  const browser = await launchBrowser();
  try {
    // ---------------------------------------------------------------- the plan: written by an officer, approved by a site head
    const officer = await open(browser, "SO-KA2", "admin");
    await officer.go("/emergency-plans");
    const steps = "Raise the alarm. Leave by the nearest exit. Go to the assembly point (demo " + tag + ").";
    let res = await save(officer.page, "plan-form", { code: "EP-" + tag, title: "Fire and evacuation (demo " + tag + ")", scenario: "fire", summary: steps,
      roles: "Shift supervisor: sweep the floor. Gate: stop entry.", assembly: "Gate 2 car park", procedure: "ERP-01", document: photo }, "/emergency-plans");
    check("officer wrote an emergency plan with its steps, roles, assembly point and document", res.ok());
    const plan = (await res.json()).id;
    await call(worker.token, "GET", "/emergency-plans/" + plan, undefined, 404);
    check("workers are not shown a plan nobody has approved", !(await mine(worker, "plans")).some((p) => p.id === plan));
    await call(so.token, "POST", `/emergency-plans/${plan}/revisions/1/approve`, undefined, 403);
    await officer.go("/emergency-plans/" + plan);
    await officer.page.getByTestId("revision-form").waitFor();
    check("the officer who wrote it has no approve button and the server refuses them", (await officer.page.getByTestId("approve-plan").count()) === 0);
    const head = await open(browser, "SH-KA2", "admin");
    await head.go("/emergency-plans/" + plan);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/revisions/1/approve")), head.page.getByTestId("approve-plan").click()]);
    await head.page.getByTestId("approved-plan").waitFor();
    check("the site head approved the plan");

    const hand = await open(browser, "WORKER-KA2-1");
    await hand.go("/emergency-plans");
    await hand.page.getByRole("link", { name: "EP-" + tag }).click();
    await hand.page.getByTestId("approved-plan").waitFor();
    const seen = await text(hand.page);
    check("a worker opens the approved plan on a phone: steps, assembly point and the reminder to raise the alarm first",
      seen.includes(steps) && seen.includes("Gate 2 car park") && seen.includes("raise the alarm") && (await hand.page.locator("main.sw-register form").count()) === 0);
    const [doc] = await Promise.all([hand.page.waitForResponse((r) => r.url().endsWith("/revisions/1/document")), hand.page.getByTestId("open-plan").click()]);
    check("and opens the plan document", doc.ok());
    await hand.page.screenshot({ path: path.join(out, "emergency-plan-phone.png"), fullPage: true });

    // ---------------------------------------------------------------- the contact list is approved as a whole
    const before = (await mine(worker, "contacts"))[0]?.revision || 0;
    await officer.go("/emergency-plans");
    const controller = "Synthetic Controller " + tag;
    res = await save(officer.page, "contacts-form", { rows: `Site emergency controller, ${controller}, +91 00000 00000, internal\nAmbulance, Synthetic Hospital, 000, external` }, "/contacts");
    check("officer proposed the emergency contact list", res.ok());
    check("workers still see the earlier list (or none) until it is approved", ((await mine(worker, "contacts"))[0]?.revision || 0) === before);
    await call(so.token, "POST", `/emergency-plans/contacts/${(await res.json()).id}/approve`, undefined, 403);
    await head.go("/emergency-plans");
    await Promise.all([head.page.waitForResponse((r) => r.url().includes("/contacts/") && r.url().endsWith("/approve")), head.page.getByTestId("approve-contacts").click()]);
    await head.page.getByTestId("approve-contacts").waitFor({ state: "detached" });
    await hand.go("/emergency-plans");
    await hand.page.getByTestId("contacts-KA2").waitFor();
    const contacts = await hand.page.getByTestId("contacts-KA2").innerText();
    check("after the site head approves it, a worker sees the new contacts with numbers to call", contacts.includes(controller) && contacts.includes("Ambulance") && contacts.includes("000"));
    await head.page.screenshot({ path: path.join(out, "emergency-plans-console.png"), fullPage: true });

    // ---------------------------------------------------------------- a drill against the approved plan
    await officer.go("/drills");
    const scenario = "Fire in the paint store during the day shift (demo " + tag + ")";
    res = await save(officer.page, "drill-form", { plan, kind: "evacuation", at: local(24), coordinator: lead.id, scenario, area: [areas[0].id] }, "/drills");
    const drill = await res.json();
    check("officer planned an evacuation drill against the approved plan and named its coordinator", res.ok() && /^KA2-DRL-/.test(drill.case_no));
    const durl = "/drills/" + drill.id;
    check("the coordinator was notified", JSON.stringify(await call(lead.token, "GET", "/me/notifications")).includes(drill.case_no));
    const get = (who = so) => call(who.token, "GET", durl);
    check("the drill records the plan revision it exercises", (await get()).plan_revision === 1);

    const coord = await open(browser, "OWN-KA2-1"); // the coordinator records the drill on a phone
    await coord.go("/drills");
    await coord.page.getByRole("link", { name: drill.case_no }).click();
    await coord.page.getByTestId("held-form").waitFor();
    const record = { start: local(-2), end: local(-1), expected: 42, accounted: 40, minutes: 9.5, source: "Gate register and contractor muster sheets",
      summary: "Alarm raised at the paint store; evacuation by stairs B and C", attendee: [worker.id, own2.id], others: "Visitor One, Synthetic Supplies" };
    res = await save(coord.page, "held-form", record, "/held");
    await coord.page.getByRole("alert").first().waitFor();
    check("two people short at the headcount: the record is refused until it says who was missing and how each was found", res.status() === 400);
    res = await save(coord.page, "held-form", { unaccounted: "Two contract workers in the pump house did not hear the alarm; found by the sweep at 11 minutes" }, "/held");
    await coord.page.getByTestId("headcount").waitFor();
    const headcount = await coord.page.getByTestId("headcount").innerText();
    check("the coordinator recorded the drill on a phone: 40 of 42 people accounted for", res.ok() && headcount.includes("40 of 42 people accounted for"));
    check("the headcount line shows the time taken and the size of the attendance list", headcount.includes("9.5 minutes") && headcount.includes("3 on the attendance list"));
    await coord.page.screenshot({ path: path.join(out, "drill-record-phone.png"), fullPage: true });

    await hand.go(durl);
    await hand.page.getByTestId("my-attendance").waitFor();
    check("a worker who took part sees that they are on the list, but not the names, the missing people or the findings",
      (await hand.page.getByTestId("my-attendance").innerText()).includes("recorded as having taken part") && (await hand.page.getByTestId("attendance").count()) === 0
      && !(await text(hand.page)).includes("pump house") && (await hand.page.locator("main.sw-register form").count()) === 0);
    await hand.page.screenshot({ path: path.join(out, "drill-worker-phone.png"), fullPage: true });
    check("a worker who did not take part is told so", (await get(worker2)).iAttended === false && (await get(worker2)).attendance.length === 0);

    const post = async (who, part, body, expected) => call(who.token, "POST", durl + part, { revision: (await get()).revision, ...body }, expected);
    await post(lead, "/review", { note: "x" }, 409);
    check("the review is refused until a finding is recorded");
    res = await save(coord.page, "finding-form", { kind: "gap", description: "The alarm cannot be heard in the pump house (demo " + tag + ")" }, "/findings");
    res = await save(coord.page, "finding-form", { kind: "worked_well", description: "Stair wardens swept both floors within four minutes" }, "/findings");
    check("the coordinator recorded a gap and something that worked well", res.ok() && (await res.json()).findings.length === 2);

    await officer.go(durl);
    await officer.page.getByTestId("finding-action-1").waitFor();
    check("only the gap offers a corrective action", (await officer.page.getByTestId("finding-action-2").count()) === 0);
    res = await save(officer.page, "finding-action-1", { title: "Fit a sounder and beacon in the pump house (demo " + tag + ")", owner: own2.id, band: "moderate" }, "/actions");
    const action = (await res.json()).findings[0].actions[0];
    check("officer assigned a corrective action for the gap in the shared action register",
      res.ok() && (await call(own2.token, "GET", "/actions/" + action.id)).sourceCaseNo === drill.case_no + " / 1");
    await officer.page.getByTestId("attendance-form").waitFor();
    res = await save(officer.page, "attendance-form", { attendee: [worker2.id], reason: "Signed the muster sheet at the gate" }, "/attendance");
    check("officer corrected the attendance list with a reason; the other worker is now on it", res.ok() && (await res.json()).attended === 4 && (await get(worker2)).iAttended === true);

    await coord.go(durl);
    res = await save(coord.page, "review-form", { note: "Sounder coverage is the main lesson; repeat the drill on the night shift" }, "/review");
    check("the coordinator completed the review", res.ok() && (await res.json()).status === "reviewed");
    check("closure is refused while the action is unverified", (await post(ver, "/close", { note: "x" }, 409)).error.includes("verified"));
    const ref = { clientUuid: crypto.randomUUID(), kind: "photo", purpose: "after", sha256: crypto.createHash("sha256").update(fs.readFileSync(photo)).digest("hex"), bytes: fs.statSync(photo).size, mime: "image/jpeg", capturedAt: now() };
    const done = await call(own2.token, "POST", `/actions/${action.id}/complete`, { clientUuid: crypto.randomUUID(), completionNote: "Sounder and beacon fitted and tested", causeAddressed: "No sounder in the pump house", media: [ref], capturedAt: now() });
    for (const u of done.uploads || []) await fetch(base + u.url, { method: "PUT", headers: { Authorization: "Bearer " + own2.token, "Content-Type": "image/jpeg" }, body: fs.readFileSync(photo) });
    await call(ver.token, "POST", `/actions/${action.id}/verify`, { clientUuid: crypto.randomUUID(), result: "effective", method: "re_inspection", reason: "", capturedAt: now() });
    await post(lead, "/close", { note: "x" }, 403);
    check("the coordinator cannot close their own drill");
    const verifier = await open(browser, "SO2-KA2");
    await verifier.go(durl);
    res = await save(verifier.page, "close-form", { note: "Sounder heard in the pump house; muster sheets checked" }, "/close");
    await verifier.page.getByTestId("drill-status").filter({ hasText: "Closed" }).waitFor();
    check("a second safety officer closed the drill after the action was verified", res.ok());

    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go(durl);
    await auditor.page.getByTestId("attendance").locator("summary").click();
    const whole = await text(auditor.page);
    check("the auditor retrieves one record: plan and revision, headcount, the missing people, attendance, findings, action, review and closure",
      ["EP-" + tag, "40 of 42 people accounted for", "pump house", "Visitor One", action.case_no, "Stair wardens", "repeat the drill on the night shift", "muster sheets checked"].every((x) => whole.includes(x))
      && (await auditor.page.locator("main.sw-register form").count()) === 0);
    await auditor.page.screenshot({ path: path.join(out, "drill-closed.png"), fullPage: true });
    check("the timeline holds every step in order", (await get(aud)).events.map((e) => e.kind).join(",") ===
      "planned,held,finding_gap,finding_worked_well,action_assigned,attendance_corrected,reviewed,closed");
    const csv = await (await fetch(base + "/api/v1/drills?status=all&export=true", { headers: { Authorization: "Bearer " + aud.token } })).text();
    check("the drill register exports for the auditor, with no names in it", csv.includes(drill.case_no) && !csv.includes("Visitor One"));
    await call(worker.token, "GET", "/drills?export=true", undefined, 403);
    await call(outsider.token, "GET", durl, undefined, 404);
    await call(outsider.token, "GET", "/emergency-plans/" + plan, undefined, 404);
    check("another site's officer cannot open the drill or the plan");
    check("the plan now shows when it was last exercised", !!(await mine(worker, "plans")).find((p) => p.id === plan).last_drill_at);

    const second = await call(so.token, "POST", "/drills", { clientId: crypto.randomUUID(), siteId: site, planId: plan, kind: "tabletop", scenario: "Night shift repeat", plannedAt: new Date(Date.now() + 864e5).toISOString(), areaIds: [], coordinatorUserId: lead.id });
    await call(lead.token, "POST", `/drills/${second.id}/cancel`, { revision: 1, note: "x" }, 403);
    const cancelled = await call(so.token, "POST", `/drills/${second.id}/cancel`, { revision: 1, note: "Plant shutdown moved; to be planned again" });
    check("a planned drill is cancelled by an officer with a reason", cancelled.status === "cancelled");

    await inLanguage("WORKER-KA2-1", "hi", async () => {
      const hi = await open(browser, "WORKER-KA2-1");
      await hi.go("/emergency-plans/" + plan);
      await hi.page.getByTestId("approved-plan").waitFor();
      const page = await text(hi.page);
      check("the plan page renders in Hindi with no untranslated keys", /[ऀ-ॿ]/.test(page) && !/\b(epl|drl|nav|env|reg|sus)\.[a-zA-Z_.]+/.test(page) && !/Assembly point|What to do/.test(page));
      await hi.page.screenshot({ path: path.join(out, "emergency-plan-hindi.png"), fullPage: true });
    });
    await inLanguage("OWN-KA2-1", "ta", async () => {
      const ta = await open(browser, "OWN-KA2-1");
      await ta.go(durl);
      await ta.page.getByTestId("drill-status").waitFor();
      const page = await text(ta.page);
      check("the drill record renders in Tamil with no untranslated keys", /[஀-௿]/.test(page) && !/\b(epl|drl|nav|env|reg|sus|aud)\.[a-zA-Z_.]+/.test(page) && !/Headcount and attendance|Findings/.test(page));
      await ta.page.screenshot({ path: path.join(out, "drill-tamil.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
