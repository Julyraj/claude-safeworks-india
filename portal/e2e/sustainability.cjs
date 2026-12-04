/* Scenario H in a real browser, with the water balance and the waste register it rests on.
   Water: meters, a starting reading, a register that rolls over, a month that stays incomplete until its closing
   reading, a wrong entry voided. Waste: more cannot leave than is stored; a short receipt is explained and accepted
   by a second person. Trees: ten planted, two die, one is replaced; stock reconciles and the batch's survival stays
   at 80%. ESG: a reviewer traces the water figure to its readings, a site head approves the period, a late delivery
   note leads to a restatement, and both versions stay retrievable.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/sustainability.cjs

   See preview.cjs for the environment variables. Uses the synthetic KA1 demo users and only adds records. Each run
   takes the next free week of the last nine as its reporting period, and takes earlier runs' meters and metrics out
   of use (as an officer would), so it can be repeated nine times on one database. */
const crypto = require("node:crypto");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, save, inLanguage, finish, photo } = start("sustainability");
const tag = crypto.randomUUID().slice(0, 5).toUpperCase();
const two = (n) => String(n).padStart(2, "0");
const isoOf = (d) => d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate());
const text = (page) => page.locator("main.sw-register").innerText();
const id = () => crypto.randomUUID();

/** Fill a form that only reads (a GET), press its button and wait for the answer. */
async function show(page, testId, values, uriPart) {
  const form = page.getByTestId(testId);
  for (const [name, value] of Object.entries(values)) await form.locator(`[name="${name}"]`).fill(value);
  const [res] = await Promise.all([page.waitForResponse((r) => r.url().includes(uriPart)), form.locator("button.btn").last().click()]);
  return res;
}

(async () => {
  const so = await login("SO-KA1"), sh = await login("SH-KA1"), ver = await login("VER-KA1"), keeper = await login("OWN-KA1-1"), own2 = await login("OWN-KA1-2");
  const worker = await login("WORKER-KA1-1"), aud = await login("AUD01", "admin"), outsider = await login("SO-TN1");
  const site = so.me.sites.find((s) => s.code === "KA1").id;
  const { areas } = await call(so.token, "GET", "/trees/setup/" + site);
  const [a1, a2] = areas;

  // ---------------------------------------------------------------- this run's week, and earlier runs' meters and metrics taken out of use
  const earlier = (await call(so.token, "GET", "/esg?siteId=" + site));
  const leftover = (await call(so.token, "GET", "/water?siteId=" + site)).meters; // an interrupted run leaves meters without a period
  const lastEnd = earlier.periods.map((p) => p.period_to).concat(leftover.map((m) => m.last_on || "")).sort().pop() || "";
  const today = new Date();
  const weeks = [9, 8, 7, 6, 5, 4, 3, 2, 1].map((k) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - 7 * k));
  const first = weeks.find((d) => isoOf(d) > lastEnd);
  if (!first) throw Error("No free week left for this test's reporting period. Recreate the preview (docker compose down -v).");
  const D = (n) => isoOf(new Date(first.getFullYear(), first.getMonth(), first.getDate() + n));
  const from = D(0), to = D(6), period = `?start=${from}&end=${to}`;
  for (const m of (await call(so.token, "GET", "/water?siteId=" + site)).meters.filter((m) => m.status === "active"))
    await call(so.token, "POST", `/water/meters/${m.id}/retire`, { on: m.last_on || D(-1), reason: "Meter of an earlier demonstration run" });
  for (const m of earlier.metrics.filter((m) => m.site_id === site && m.status === "active")) await call(so.token, "POST", `/esg/metrics/${m.id}/retire`);

  const reading = (who, meter, on, kind, body, expected) => call(who.token, "POST", `/water/meters/${meter}/readings`, { clientId: id(), readingOn: on, kind, ...body }, expected);
  const balance = () => call(so.token, "GET", `/water/balance/${site}${period}`);

  const browser = await launchBrowser();
  try {
    // ================================================================ water
    const officer = await open(browser, "SO-KA1", "admin");
    await officer.go("/water");
    let res = await save(officer.page, "meter-form", { code: "BW-" + tag, name: "Borewell (demo " + tag + ")", role: "groundwater", kind: "totaliser", rollover: 100000 }, "/water/meters");
    check("officer added a borewell meter whose register rolls over at 100000", res.ok());
    const bw = (await res.json()).id;
    const tnk = (await call(so.token, "POST", "/water/meters", { siteId: site, code: "TNK-" + tag, name: "Tanker supply", role: "purchased", kind: "volume" })).id;
    const can = (await call(so.token, "POST", "/water/meters", { siteId: site, code: "CAN-" + tag, name: "Canteen", role: "consumption", kind: "totaliser", areaId: a1.id })).id;
    await call(worker.token, "GET", "/water/meters/" + bw, undefined, 404);
    check("a worker is not shown the meters");

    const store = await open(browser, "OWN-KA1-1"); // the supervisor reads meters on a phone
    await store.go("/water/" + bw);
    res = await save(store.page, "reading-form", { kind: "reading", on: D(3), value: 99980 }, "/readings");
    await store.page.getByRole("alert").first().waitFor();
    check("a first reading is refused until the meter has its starting reading", res.status() === 409 && (await store.page.getByRole("alert").first().innerText()).includes("starting reading"));
    res = await save(store.page, "reading-form", { kind: "baseline", on: D(-1), value: 99900 }, "/readings");
    res = await save(store.page, "reading-form", { kind: "reading", on: D(3), value: 99980 }, "/readings");
    await store.page.getByTestId("vol-" + D(3)).waitFor();
    check("the supervisor entered the starting reading and a reading on a phone; the volume is worked out", res.ok() && (await store.page.getByTestId("vol-" + D(3)).innerText()).startsWith("+80 kL"));
    await reading(keeper, tnk, D(3), "volume", { volumeKl: 12, reference: "Challan 4411" });
    await reading(keeper, can, D(-1), "baseline", { value: 500 });
    await reading(keeper, can, D(3), "reading", { value: 480 }, 409);
    check("a reading lower than the one before is refused on a meter without a rollover value");
    await reading(keeper, can, to, "reading", { value: 620 });

    await officer.go("/water");
    await show(officer.page, "balance-form", { start: from, end: to }, "/water/balance/");
    await officer.page.getByTestId("bal-gaps").waitFor();
    const gaps = await officer.page.getByTestId("bal-gaps").innerText();
    check("the week's balance is marked incomplete and names the meter without a closing reading", gaps.includes("BW-" + tag) && gaps.includes("no reading on the last day"));
    res = await save(store.page, "reading-form", { kind: "reading", on: to, value: 150 }, "/readings");
    await store.page.getByTestId("vol-" + to).waitFor();
    check("the closing reading after the register rolled over counts 170 kL", (await store.page.getByTestId("vol-" + to).innerText()).includes("+170 kL") && (await store.page.getByTestId("vol-" + to).innerText()).includes("rolled over"));
    await store.page.screenshot({ path: path.join(out, "water-readings-phone.png"), fullPage: true });
    await show(officer.page, "balance-form", {}, "/water/balance/");
    await officer.page.getByTestId("bal-withdrawal").filter({ hasText: "262 kL" }).waitFor();
    check("fresh withdrawal 262 kL (250 borewell + 12 purchased); 142 kL not explained by the canteen meter",
      (await officer.page.getByTestId("bal-unexplained").innerText()) === "142 kL" && (await officer.page.getByTestId("bal-gaps").count()) === 0);
    await officer.page.screenshot({ path: path.join(out, "water-balance.png"), fullPage: true });

    await reading(keeper, tnk, D(3), "volume", { volumeKl: 900, reference: "typing error" });
    const wrong = (await call(so.token, "GET", "/water/meters/" + tnk)).entries[0].id;
    await call(keeper.token, "POST", `/water/readings/${wrong}/void`, { reason: "x" }, 403);
    await officer.go("/water/" + tnk);
    const voidForm = officer.page.getByRole("listitem").filter({ hasText: "+900 kL" }).getByTestId("void-form"); // each entry has its own
    await voidForm.locator('[name="reason"]').fill("Entered 900 instead of 9; the challan belongs to another week");
    [res] = await Promise.all([officer.page.waitForResponse((r) => r.url().endsWith("/void")), voidForm.locator("button.btn").click()]);
    check("only the officer voids a wrong entry; it stays on the record with its reason and the balance is 262 kL again",
      res.ok() && Number((await balance()).withdrawal) === 262 && (await call(aud.token, "GET", "/water/meters/" + tnk)).voided[0].void_reason.startsWith("Entered 900"));

    // ================================================================ waste
    await officer.go("/waste");
    res = await save(officer.page, "stream-form", { code: "UOIL-" + tag, name: "Used oil (demo " + tag + ")", category: "used_oil", unit: "kg", ref: "EXAMPLE/HW/1" }, "/waste/streams");
    const stream = (await res.json()).id;
    await store.go("/waste/" + stream);
    res = await save(store.page, "entry-form", { on: D(3), quantity: 120, source: "DG set service" }, "/entries");
    await store.page.getByTestId("stored").filter({ hasText: "120 kg" }).waitFor();
    check("officer added a waste stream; the supervisor recorded 120 kg generated on a phone", res.ok() && (await store.page.getByTestId("dispatch-form").count()) === 0);
    await officer.go("/waste/" + stream);
    const load = { on: D(4), quantity: 200, transporter: "Synthetic Hauliers", vehicle: "KA 00 X 0000", facility: "Synthetic Recyclers", route: "recycling", manifest: "M-" + tag, document: photo };
    res = await save(officer.page, "dispatch-form", load, "/waste/manifests");
    check("more cannot be dispatched than is recorded in storage", res.status() === 409);
    res = await save(officer.page, "dispatch-form", { quantity: 100 }, "/waste/manifests"); // the form kept the rest
    const manifest = await res.json();
    check("officer dispatched 100 kg with its manifest", res.ok() && /^KA1-WST-/.test(manifest.case_no));
    await officer.page.getByTestId("receipt-form").waitFor();
    check("the dispatch is listed as waiting for its receipt", (await call(so.token, "GET", "/waste?siteId=" + site)).streams.find((s) => s.id === stream).awaiting_receipt === 1);
    res = await save(officer.page, "receipt-form", { quantity: 95, receipt: photo }, "/receipt");
    check("a receipt for less than was dispatched is refused without an explanation", res.status() === 400);
    res = await save(officer.page, "receipt-form", { note: "Weighbridge at the facility read 95 kg; drum residue" }, "/receipt");
    check("with the explanation it is recorded as received with a difference", res.ok() && (await res.json()).status === "received");
    const murl = "/waste/manifests/" + manifest.id;
    await call(so.token, "POST", murl + "/reconcile", { revision: (await call(so.token, "GET", murl)).revision, note: "ok" }, 403);
    check("the officer who dispatched the load cannot accept the difference");
    const head = await open(browser, "SH-KA1", "admin");
    await head.go("/waste");
    res = await save(head.page, "reconcile-form", { note: "Weighbridge slip seen" }, "/reconcile");
    await head.page.getByTestId("manifest-" + manifest.case_no).waitFor({ state: "detached" });
    check("the site head accepted the difference; the dispatch is settled and 20 kg remain in storage",
      res.ok() && (await res.json()).status === "reconciled" && Number((await call(so.token, "GET", "/waste/streams/" + stream)).stored) === 20);
    await officer.go("/waste/" + stream);
    await officer.page.getByTestId("manifest-" + manifest.case_no).waitFor();
    await officer.page.screenshot({ path: path.join(out, "waste-manifest.png"), fullPage: true });
    await call(worker.token, "GET", "/waste/streams/" + stream, undefined, 404);
    await call(outsider.token, "GET", murl, undefined, 404);

    // ================================================================ trees
    await officer.go("/trees");
    res = await save(officer.page, "cohort-form", { code: "MON-" + tag, name: "Monsoon planting (demo " + tag + ")", kind: "planting", on: D(1) }, "/trees/cohorts");
    const cohort = (await res.json()).id;
    const T = (n) => `T${tag}-${two(n)}`;
    const lines = Array.from({ length: 10 }, (_, n) => `${T(n + 1)}, Neem, ${a1.code}, Gate 2 verge`);
    res = await save(officer.page, "import-form", { cohort, on: D(1), rows: lines.concat(`${T(11)}, Neem, NOPE`).join("\n") }, "/trees/import");
    await officer.page.getByRole("alert").first().waitFor();
    const tagsOf = async () => (await call(so.token, "GET", "/trees?siteId=" + site)).trees.filter((t) => t.tag.startsWith("T" + tag));
    check("a list with an unknown area code is refused and nothing is added", res.status() === 400 && (await officer.page.getByRole("alert").first().innerText()).includes("Row 11") && (await tagsOf()).length === 0);
    res = await save(officer.page, "import-form", { rows: lines.join("\n") }, "/trees/import");
    check("officer added ten trees to the planting batch in one go", res.ok() && (await res.json()).added === 10);
    const tree = Object.fromEntries((await tagsOf()).map((t) => [t.tag, t.id]));

    await store.go("/trees/" + tree[T(1)]);
    res = await save(store.page, "care-form", { kind: "inspection", on: D(2), condition: "fair", note: "Leaf curl" }, "/events");
    check("the supervisor recorded an inspection on a phone", res.ok());
    const hand = await open(browser, "WORKER-KA1-1");
    await hand.go("/trees/" + tree[T(1)]);
    await hand.page.getByTestId("tree-status").waitFor();
    check("a worker sees the tree and its history, with no forms", (await text(hand.page)).includes("Leaf curl") && (await hand.page.locator("main.sw-register form").count()) === 0);

    await officer.go("/trees/" + tree[T(2)]);
    await officer.page.getByTestId("leave-form").waitFor();
    res = await save(officer.page, "leave-form", { leave: "death", on: D(3), note: "Dried out during the pump failure" }, "/death");
    await officer.page.getByTestId("replacement-form").waitFor();
    check("officer recorded that a tree died", res.ok() && (await officer.page.getByTestId("tree-status").innerText()) === "Dead");
    await call(so.token, "POST", `/trees/${tree[T(3)]}/death`, { clientId: id(), onDate: D(3), note: "Dried out during the pump failure" });
    res = await save(officer.page, "replacement-form", { tag: "R" + tag + "-01", species: "Neem", area: a1.id, on: D(4), condition: "good" }, "/replacement");
    const sapling = (await res.json()).id;
    check("officer planted a replacement for it", res.ok());
    await call(so.token, "POST", `/trees/${tree[T(2)]}/replacement`, { clientId: id(), tag: "R" + tag + "-02", species: "Neem", areaId: a1.id, registeredOn: D(4) }, 409);
    const planted = await call(so.token, "GET", "/trees/" + sapling);
    check("the replacement is in the replacement batch of its year and points back to the tree it replaces; only one per lost tree",
      planted.cohort_kind === "replacement" && planted.cohort_code.startsWith("REPL-") && planted.replaces.tag === T(2));
    await officer.go("/trees/" + tree[T(4)]);
    res = await save(officer.page, "relocate-form", { area: a2.id, on: D(4), note: "Moved for the new drain" }, "/relocate");
    const moved = await res.json();
    check("a tree moved within the site keeps its tag and its history", res.ok() && moved.tag === T(4) && moved.area_id === a2.id && moved.events.map((e) => e.kind).join() === "relocated,registered");

    await call(so.token, "POST", `/trees/${tree[T(5)]}/removal`, { clientId: id(), reason: "In the line of the new internal road" });
    await call(so.token, "POST", `/trees/${tree[T(5)]}/removal/decide`, { clientId: id(), approve: true, note: "x" }, 403);
    await call(so.token, "POST", `/trees/${tree[T(5)]}/removed`, { clientId: id(), onDate: isoOf(today), note: "x" }, 409);
    check("a removal waits for the site head; the officer who asked cannot approve it");
    await head.go("/trees/" + tree[T(5)]);
    res = await save(head.page, "removal-decision-form", { decision: "approve", note: "Road drawing checked; a replacement will be planted" }, "/removal/decide");
    await call(so.token, "POST", `/trees/${tree[T(5)]}/removed`, { clientId: id(), onDate: isoOf(today), note: "Removed by the contractor" });
    check("the site head approved the removal and the officer recorded it", res.ok() && (await call(so.token, "GET", "/trees/" + tree[T(5)])).status === "removed");

    await officer.go("/trees");
    await show(officer.page, "reconciliation-form", { start: from, end: to }, "/trees/reconciliation/");
    await officer.page.getByTestId("cohort-MON-" + tag).waitFor();
    const rec = await call(so.token, "GET", `/trees/reconciliation/${site}${period}`);
    const k = rec.stock, batch = rec.cohorts.find((c) => c.code === "MON-" + tag);
    check("stock reconciles for the week: opening + 10 planted + 1 replacement − 2 died = closing",
      k.planted === 10 && k.replacements === 1 && k.deaths === 2 && k.removals === 0 && k.balanced && k.closing === k.opening + 9 && (await officer.page.getByTestId("closing-stock").innerText()) === String(k.closing));
    const row = await officer.page.getByTestId("cohort-MON-" + tag).innerText();
    check("the batch's survival is 80% (8 of 10): the replacement is shown beside it and not counted in it",
      batch.planted === 10 && batch.alive === 8 && Number(batch.survival) === 80 && batch.replacements_planted === 1 && row.includes("80%"));
    await officer.page.screenshot({ path: path.join(out, "tree-survival.png"), fullPage: true });
    const now = (await call(so.token, "GET", `/trees/reconciliation/${site}?start=${D(7)}&end=${isoOf(today)}`)).stock;
    check("and to today the approved removal has left the stock too", now.removals >= 1 && now.balanced); // earlier runs removed a tree today as well

    // ================================================================ ESG
    await officer.go("/esg");
    const words = { definition: "Fresh water drawn by the site from all sources", boundary: "Site KA1, every meter at the site boundary", method: "Sum of the meter readings and delivery notes of the period" };
    res = await save(officer.page, "metric-form", { code: "WATER-" + tag, name: "Fresh water withdrawal", pillar: "environmental", unit: "kL", key: "water_withdrawal", owner: keeper.id, ...words, framework: "BRSR Principle 6 (mapping not reviewed)" }, "/esg/metrics");
    check("officer defined the water metric with its definition, boundary, method and owner", res.ok());
    const metric = (code, owner, more) => call(so.token, "POST", "/esg/metrics", { siteId: site, code: code + "-" + tag, name: code, pillar: "environmental", unit: "%", definition: "d", boundary: "b", method: "m", ownerUserId: owner.id, ...more });
    await metric("TREES", own2, { computedKey: "tree_survival", name: "Survival of planting batches" });
    await metric("HOURS", own2, { unit: "hours", pillar: "social", name: "Hours worked" });
    await officer.page.locator('[data-testid="period-form"] select[name="reviewer"] option[value="' + ver.id + '"]').waitFor({ state: "attached" });
    res = await save(officer.page, "period-form", { start: from, end: to, reviewer: ver.id }, "/esg/periods");
    const esg = await res.json();
    check("officer opened the reporting period and named its reviewer", res.ok() && /^KA1-ESG-/.test(esg.case_no));
    const eurl = "/esg/periods/" + esg.id;
    const get = (who = so) => call(who.token, "GET", eurl);
    const fig = async (code, who) => (await get(who)).figures.find((f) => f.code === code + "-" + tag);
    const act = async (who, code, pathPart, body = {}, expected) => call(who.token, "POST", `${eurl}/figures/${(await fig(code)).id}${pathPart}`, { revision: (await get()).revision, ...body }, expected);

    await store.go("/esg/" + esg.id);
    await Promise.all([store.page.waitForResponse((r) => r.url().endsWith("/refresh")), store.page.getByTestId("refresh-WATER-" + tag).click()]);
    await store.page.getByTestId("value-WATER-" + tag).filter({ hasText: "262 kL" }).waitFor();
    check("the metric's owner added the water figure up from the readings on a phone: 262 kL, measured", (await store.page.getByTestId("value-WATER-" + tag).innerText()) === "262 kL · measured");
    await act(own2, "WATER", "/refresh", {}, 403);
    check("another person cannot enter that owner's figure");
    await act(own2, "TREES", "/refresh");
    await act(own2, "HOURS", "", { qualifier: "measured", value: 12480 }, 400);
    await act(own2, "HOURS", "", { qualifier: "measured", value: 12480, reference: "Attendance summary for the week" });
    check("an entered figure is refused without its source", Number((await fig("TREES")).value) <= 100);

    const reviewer = await open(browser, "VER-KA1"); // the reviewer is a verifier, not an officer
    await reviewer.go("/esg");
    await reviewer.page.getByRole("link", { name: esg.case_no }).click();
    const card = reviewer.page.getByTestId("figure-WATER-" + tag);
    await card.getByTestId("sources").locator("summary").click();
    const sources = await card.getByTestId("sources").innerText();
    check("the reviewer opens the figure's sources: each reading with its meter, date, volume and who entered it",
      ["BW-" + tag, "TNK-" + tag, D(3), to, "+80 kL", "+170 kL", "+12 kL", "rolled over"].every((x) => sources.includes(x)));
    await reviewer.page.screenshot({ path: path.join(out, "esg-figure-sources-phone.png"), fullPage: true });
    await card.getByTestId("sources").getByRole("link", { name: "BW-" + tag }).first().click();
    await reviewer.page.getByTestId("vol-" + to).waitFor();
    check("and follows a reading to the meter's own page", (await text(reviewer.page)).includes("99980") && (await reviewer.page.getByTestId("reading-form").count()) === 0);
    await reviewer.page.screenshot({ path: path.join(out, "esg-trace-to-meter-phone.png"), fullPage: true });
    await reviewer.go("/esg/" + esg.id);
    await act(so, "WATER", "/review", { outcome: "verified" }, 403);
    res = await save(reviewer.page, "review-WATER-" + tag, { outcome: "verified", note: "Readings checked against the meter log" }, "/review");
    check("only the named reviewer records the check", res.ok());
    await act(ver, "TREES", "/review", { outcome: "verified", note: "Counted against the register" });
    await act(ver, "HOURS", "/review", { outcome: "verified", note: "Summary seen" });

    await call(so.token, "POST", eurl + "/approve", { revision: (await get()).revision }, 403);
    check("the officer cannot approve the period");
    await head.go("/esg/" + esg.id);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/approve")), head.page.getByTestId("approve-period").click()]);
    await head.page.getByTestId("esg-status").filter({ hasText: "Approved" }).waitFor();
    check("the site head, who neither entered nor reviewed a figure, approved the period as version 1", (await get()).version === 1);
    await act(keeper, "WATER", "/refresh", {}, 409);
    check("an approved period is locked");

    // a delivery note for the week turns up later
    await reading(keeper, tnk, to, "volume", { volumeKl: 8, reference: "Challan 4412, found later" });
    await head.go("/esg/" + esg.id);
    await head.page.getByTestId("drift-WATER-" + tag).waitFor();
    check("the approved 262 kL stays, and the page says the records now add up to 270 kL",
      (await head.page.getByTestId("value-WATER-" + tag).innerText()).startsWith("262 kL") && (await head.page.getByTestId("drift-WATER-" + tag).innerText()).includes("270 kL"));
    await head.page.screenshot({ path: path.join(out, "esg-approved-drift.png"), fullPage: true });
    await officer.go("/esg/" + esg.id);
    res = await save(officer.page, "restate-form", { reason: "Tanker challan 4412 for the week was entered late" }, "/restate");
    check("officer started a restatement with its reason", res.ok() && (await res.json()).status === "restating");
    check("a restatement that changes nothing is refused", (await call(sh.token, "POST", eurl + "/approve", { revision: (await get()).revision }, 409)).error.includes("nothing to restate"));
    await act(keeper, "WATER", "/refresh");
    await call(sh.token, "POST", eurl + "/approve", { revision: (await get()).revision }, 409);
    check("the changed figure needs a fresh review before approval", (await fig("WATER")).reviewed_by === null && Number((await fig("WATER")).value) === 270);
    await act(ver, "WATER", "/review", { outcome: "verified", note: "Challan 4412 seen" });
    await head.go("/esg/" + esg.id);
    await Promise.all([head.page.waitForResponse((r) => r.url().endsWith("/approve")), head.page.getByTestId("approve-period").click()]);
    await head.page.getByRole("link", { name: "Version 2" }).waitFor();
    check("the site head approved the restatement as version 2", (await get()).version === 2);

    const auditor = await open(browser, "AUD01", "admin");
    await auditor.go("/esg/" + esg.id + "/1");
    await auditor.page.getByTestId("frozen-WATER-" + tag).waitFor();
    const v1 = await auditor.page.getByTestId("frozen-WATER-" + tag).innerText();
    await auditor.page.screenshot({ path: path.join(out, "esg-version-1.png"), fullPage: true });
    await auditor.go("/esg/" + esg.id + "/2");
    await auditor.page.getByTestId("frozen-WATER-" + tag).waitFor();
    const v2 = await auditor.page.getByTestId("frozen-WATER-" + tag).innerText();
    check("the auditor retrieves both: version 1 with 262 kL and version 2 with 270 kL and the reason for the restatement",
      v1.includes("262 kL") && v2.includes("270 kL") && (await text(auditor.page)).includes("Tanker challan 4412") && (await auditor.page.locator("main.sw-register form").count()) === 0);
    await auditor.page.screenshot({ path: path.join(out, "esg-version-2.png"), fullPage: true });
    const frozen = await call(aud.token, "GET", eurl + "/versions/1");
    const was = frozen.snapshot.figures.find((f) => f.code === "WATER-" + tag);
    check("version 1 keeps the three readings it was added up from, its definition and the unreviewed framework label",
      was.source.rows.length === 3 && was.definition === words.definition && was.frameworkRef.includes("not reviewed") && was.reviewedBy === ver.me.name);
    await call(worker.token, "GET", eurl, undefined, 404);
    await call(outsider.token, "GET", eurl, undefined, 404);
    await call(outsider.token, "GET", "/trees/" + tree[T(1)], undefined, 404);
    check("a worker and another site's officer cannot open the period; another site cannot open the tree");
    const csv = async (u) => (await fetch(base + "/api/v1" + u, { headers: { Authorization: "Bearer " + aud.token } })).text();
    check("the registers export for the auditor",
      (await csv(`/water/balance/${site}${period}&export=true`)).includes("BW-" + tag) && (await csv("/waste/manifests?status=all&export=true")).includes(manifest.case_no)
      && (await csv("/trees?status=all&export=true")).includes(T(2)) && (await csv(eurl + "?export=true")).includes("WATER-" + tag));

    await inLanguage("WORKER-KA1-1", "kn", async () => {
      const kn = await open(browser, "WORKER-KA1-1");
      await kn.go("/trees/" + tree[T(2)]);
      await kn.page.getByTestId("tree-status").waitFor();
      const seen = await text(kn.page);
      check("the tree page renders in Kannada with no untranslated keys", /[ಀ-೿]/.test(seen) && !/\b(tree|wat|wst|esg|sus|nav|env|reg)\.[a-zA-Z_.]+/.test(seen) && !/Replaced by|History/.test(seen));
      await kn.page.screenshot({ path: path.join(out, "tree-kannada.png"), fullPage: true });
    });
    await inLanguage("VER-KA1", "ta", async () => {
      const ta = await open(browser, "VER-KA1");
      await ta.go("/esg/" + esg.id);
      await ta.page.getByTestId("esg-status").waitFor();
      const seen = await text(ta.page);
      check("the ESG period renders in Tamil with no untranslated keys", /[஀-௿]/.test(seen) && !/\b(tree|wat|wst|esg|sus|nav|env|reg)\.[a-zA-Z_.]+/.test(seen) && !/Approved versions|measured/.test(seen));
      await ta.page.screenshot({ path: path.join(out, "esg-period-tamil.png"), fullPage: true });
    });
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
