/* What a person did on the phone is never lost, in a real browser.

   1. Unfinished work with a photo. A report, or a check-list round, that was started and left is still there when the
      page comes back, photo included, and is sent with its photo. An unfinished report kept by an earlier build of the
      app (which could not keep photo bytes) opens without the photo and says so, instead of an error screen.
   2. A send that got no answer. The report is sent again, and the server ends with exactly one report:
        a. the request never reached the server and the phone dropped the page: "Sync now" sends it at once;
        b. the same, and nobody taps anything: it goes by itself once the time limit of the lost request has passed;
        c. the request reached the server but its answer was lost: the phone learns the report is already there;
        d. the request hangs in a page that stays open: it is given up after a minute and sent again.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/phone.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN2 demo users and only adds records: six reports
   and one check-list round, which it cancels again. It waits out the app's own time limits, so it runs for about two
   minutes. "No answer" is a listener on this PC (loopback) that accepts the connection and never replies. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, finish, photo } = start("phone");
const tag = crypto.randomUUID().slice(0, 6).toUpperCase();
const jpeg = { name: "board.jpg", mimeType: "image/jpeg", buffer: fs.readFileSync(photo) };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (fn, label, ms = 30000, step = 300) => {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e; }
    await sleep(step);
  }
  throw Error("Timed out waiting for: " + label + (last instanceof Error ? " (" + last.message + ")" : ""));
};
const shot = (page, name) => page.screenshot({ path: path.join(out, name + ".png"), fullPage: true });

/* ---------------------------------------------------------------- what the screen shows */
const broken = async (p) => (await p.locator("body").innerText()).includes("Something went wrong");
/** Photos that are really drawn (a thumbnail whose picture could not be read has no size). */
const photosShown = (p, scope = "") => p.locator((scope + " .thumb img").trim()).evaluateAll((els) => els.filter((i) => i.complete && i.naturalWidth > 0).length);
const leaving = (p) => p.on("dialog", (d) => d.accept().catch(() => {})); // "leave this page?" on a form with unsaved work
const rows = (p) => p.locator(".ob-row").evaluateAll((els) => els.map((e) => ({ status: e.getAttribute("data-status"), text: e.innerText.replace(/\s+/g, " ") })));

/** The phone's own list of what it still has to send, read from its storage (the page is not touched). */
const outbox = (p, uid) => p.evaluate(async (uid) => {
  const name = "sw-field-" + uid;
  if (!(await indexedDB.databases()).some((d) => d.name === name)) return [];
  const ask = (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const db = await ask(indexedDB.open(name));
  const all = await ask(db.transaction("outbox").objectStore("outbox").getAll());
  db.close();
  return all.map((x) => ({ status: x.status, attempts: x.attempts, sendingSince: x.sendingSince ?? null, caseNo: x.caseNo }));
}, uid);

/** Rewrites the stored unfinished report the way the earlier build stored it: every photo as an empty object, because
    that build wrote the draft as text and a photo is not text. */
const asEarlierBuild = (p, uid) => p.evaluate(async (uid) => {
  const ask = (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const keys = await ask(indexedDB.open("sw-field-keys"));
  const key = await ask(keys.transaction("keys").objectStore("keys").get("k1"));
  keys.close();
  const db = await ask(indexedDB.open("sw-field-" + uid));
  const row = await ask(db.transaction("drafts").objectStore("drafts").get("quickreport"));
  let emptied = 0;
  const empty = (v) => JSON.parse(JSON.stringify(v, (_k, x) => (x && typeof x === "object" && typeof x.__swBlob === "string" ? (emptied++, {}) : x)));
  let sealed;
  if (row.sealed.v === 0) sealed = { v: 0, plain: empty(row.sealed.plain) };
  else {
    const text = new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: new Uint8Array(row.sealed.iv) }, key, row.sealed.data));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    sealed = { v: 1, iv: iv.buffer, data: await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(JSON.stringify(empty(JSON.parse(text))))) };
  }
  const tx = db.transaction("drafts", "readwrite");
  tx.objectStore("drafts").clear();
  tx.objectStore("drafts").put({ key: "quickreport", sealed, updatedAt: row.updatedAt });
  await new Promise((res, rej) => { tx.oncomplete = res; tx.onerror = () => rej(tx.error); });
  db.close();
  return emptied;
}, uid);

(async () => {
  const so = await login("SO-TN2");
  const site = so.me.sites.find((s) => s.code === "TN2").id;
  const found = async (text) => (await call(so.token, "GET", "/observations?q=" + encodeURIComponent(text) + "&pageSize=5"));
  const onServer = async (text) => (await found(text)).total;
  const withPhoto = (text) => until(async () => {
    const hit = (await found(text)).items[0];
    const obs = hit && (await call(so.token, "GET", "/observations/" + hit.id));
    return obs && obs.media.length === 1 && obs.media[0].hashMatch === true && obs;
  }, "the report on the server with its photo: " + text, 60000);

  /** Fills the quick report as a worker would: kind of report, optional photo, a few words. */
  const write = async (p, text, picture = false) => {
    await p.locator('[data-testid="loc-chip"]').waitFor();
    await p.locator('[data-testid="type-unsafe_condition"]').click();
    if (picture) {
      await p.locator('[data-testid="photo-input"]').first().setInputFiles(jpeg);
      await until(async () => (await photosShown(p)) === 1, "the photo on the form");
    }
    await p.locator('[data-testid="description"]').fill(text);
  };
  const send = async (p) => {
    const button = p.getByTestId("submit");
    await until(async () => {
      if (await button.isEnabled()) return true;
      const chip = p.locator('[data-testid^="cat-"]').first(); // the form proposes a category; pick one if it did not
      if (await chip.count()) await chip.click();
      return false;
    }, "the report ready to send", 15000, 500);
    await button.click();
    await p.locator('[data-testid="submitted"]').waitFor();
  };

  const browser = await launchBrowser();
  const hole = net.createServer((sock) => { sock.on("data", () => {}); sock.on("error", () => {}); }); // accepts, never answers
  await new Promise((r) => hole.listen(0, "127.0.0.1", r));
  const nowhere = `http://127.0.0.1:${hole.address().port}/api/v1/sync/push`;
  const PUSH = "**/api/v1/sync/push";

  /** A worker writes a report whose first send goes `where` says; resolves once that first request has left the page. */
  const interrupted = async (code, text, where) => {
    const w = await open(browser, code);
    const uid = (await login(code)).id;
    let sends = 0, left;
    const first = new Promise((r) => { left = r; });
    await w.ctx.route(PUSH, async (route) => { sends++; if (sends === 1) left(); return where(route, sends); });
    await w.go("/report");
    await write(w.page, text);
    await send(w.page);
    await first;
    return { ...w, uid, sends: () => sends, at: Date.now() };
  };
  /** The phone drops the page while the request waits; later the person opens the app again on a working network. */
  const reopened = async (w) => {
    await sleep(1500);
    await w.page.close();
    await w.ctx.unroute(PUSH);
    const p = await w.ctx.newPage();
    await p.goto(base + "/outbox", { waitUntil: "networkidle" });
    await p.locator(".ob-row").first().waitFor();
    return p;
  };

  try {
    /* ============================================================ 2b and 2d start first: they wait out a time limit */
    const quiet = (async () => {
      const text = "Guard rail loose on the east stair, nobody taps anything (" + tag + "-B)";
      const w = await interrupted("WORKER-TN2-3", text, (route) => route.continue({ url: nowhere }));
      const p = await reopened(w);
      const before = await rows(p);
      const none = await onServer(text);
      await until(async () => (await rows(p))[0]?.status === "synced", "the report sent by itself", 110000, 1000);
      return { text, before, none, seconds: Math.round((Date.now() - w.at) / 1000), after: await rows(p), page: p, ctx: w.ctx };
    })();
    const hung = (async () => {
      const text = "Oil on the floor at the press, the page stays open (" + tag + "-D)";
      const w = await interrupted("WORKER-TN2-4", text, (route, n) => (n === 1 ? route.continue({ url: nowhere }) : route.continue()));
      await sleep(3000);
      const waiting = await outbox(w.page, w.uid);
      const none = await onServer(text);
      await until(async () => (await outbox(w.page, w.uid))[0]?.status === "synced", "the hung request given up and the report sent again", 110000, 1000);
      return { text, waiting, none, seconds: Math.round((Date.now() - w.at) / 1000), sends: w.sends(), after: await outbox(w.page, w.uid), ctx: w.ctx };
    })();
    quiet.catch(() => {}); hung.catch(() => {}); // a failure is reported where the result is awaited, below

    /* ============================================================ 1. unfinished work with a photo */
    {
      const text = "Loose scaffold board on level 2, written before the phone was pocketed (" + tag + "-P)";
      const w = await open(browser, "WORKER-TN2-1");
      const p = w.page;
      leaving(p);
      await w.go("/report");
      await write(p, text, true);
      await sleep(1200); // unfinished work is kept shortly after the last change
      await p.reload({ waitUntil: "networkidle" });
      await p.locator('[data-testid="description"]').waitFor();
      check("an unfinished report with a photo opens again: no error screen, the words are there", !(await broken(p)) && (await p.locator('[data-testid="description"]').inputValue()) === text
        && (await p.locator('[data-testid="draft-restored"]').count()) === 1);
      await until(async () => (await photosShown(p)) === 1, "the kept photo drawn on the form");
      check("its photo is there too, and nothing is reported missing", (await p.locator('[data-testid="draft-media-lost"]').count()) === 0);
      await shot(p, "report-kept-with-photo");
      await send(p);
      const obs = await withPhoto(text);
      check("the report is sent with that photo, and the server holds the same bytes", obs.media[0].kind === "photo" && (await onServer(text)) === 1);
      await w.ctx.close();
    }
    {
      const text = "Cable across the walkway, kept by the earlier build (" + tag + "-E)";
      const w = await open(browser, "WORKER-TN2-2");
      const uid = (await login("WORKER-TN2-2")).id;
      const p = w.page;
      leaving(p);
      await w.go("/report");
      await write(p, text, true);
      await sleep(1200);
      const emptied = await asEarlierBuild(p, uid);
      await p.reload({ waitUntil: "networkidle" });
      await p.locator('[data-testid="description"]').waitFor();
      check("an unfinished report kept by the earlier build opens: no error screen, the words are there", emptied >= 1 && !(await broken(p)) && (await p.locator('[data-testid="description"]').inputValue()) === text);
      check("the form says that the photo could not be kept and shows none", (await p.locator('[data-testid="draft-media-lost"]').count()) === 1 && (await p.locator(".thumb img").count()) === 0);
      await shot(p, "report-from-earlier-build");
      await sleep(1000);
      await p.reload({ waitUntil: "networkidle" });
      await p.locator('[data-testid="description"]').waitFor();
      check("it says so once: the repaired report opens quietly the next time", !(await broken(p)) && (await p.locator('[data-testid="draft-media-lost"]').count()) === 0
        && (await p.locator('[data-testid="description"]').inputValue()) === text);
      await p.locator('[data-testid="photo-input"]').first().setInputFiles(jpeg);
      await until(async () => (await photosShown(p)) === 1, "the photo added again");
      await send(p);
      await withPhoto(text);
      check("the worker adds the photo again and the report is sent with it");
      await w.ctx.close();
    }
    {
      const list = await call(so.token, "GET", "/inspections/templates?siteId=" + site);
      const tpl = (Array.isArray(list) ? list : list.items).find((t) => t.code === "T1");
      const sections = [...tpl.sections].sort((a, b) => a.sort - b.sort);
      const at = sections.findIndex((s) => s.questions.some((q) => q.answerType === "pass_fail_na" && q.photoOnFail));
      const q = sections[at].questions.find((x) => x.answerType === "pass_fail_na" && x.photoOnFail);
      const w = await open(browser, "SO-TN2");
      const p = w.page;
      leaving(p);
      await w.go("/inspections");
      await p.locator('[data-testid="start-inspection"]').click();
      await p.locator('[data-testid="tpl-T1"]').click();
      await p.locator('[data-testid="start-run"]').click();
      await p.waitForURL(/\/inspections\/runs\/[0-9a-f-]{36}$/);
      const round = p.url().split("/").pop();
      await p.locator('[data-testid="header-next"]').click();
      for (let i = 0; i < at; i++) await p.locator('[data-testid="section-next"]').click();
      const scope = `[data-testid="q-${q.code}"]`;
      const card = p.locator(scope);
      await card.locator('[data-testid="ans-fail"]').click();
      await card.locator('[data-testid="fail-follow"]').waitFor();
      await card.locator('[data-testid="photo-input"]').last().setInputFiles(jpeg);
      await until(async () => (await photosShown(p, scope)) === 1, "the photo on the failed item");
      if (await card.locator('[data-testid="remove-draft"]').count()) await card.locator('[data-testid="remove-draft"]').click();
      await sleep(1200);
      await p.reload({ waitUntil: "networkidle" });
      await card.waitFor();
      check("an unfinished check-list round with a photo opens again at the same item: no error screen, the answer is there",
        !(await broken(p)) && (await card.locator('[data-testid="ans-fail"]').getAttribute("aria-pressed")) === "true");
      await until(async () => (await photosShown(p, scope)) === 1, "the kept photo drawn on the failed item");
      check("its photo is there too, and nothing is reported missing", (await p.locator('[data-testid="draft-media-lost"]').count()) === 0);
      await shot(p, "round-kept-with-photo");
      await p.getByRole("button", { name: "Save & exit" }).click();
      await p.waitForURL(/\/inspections$/);
      const run = await until(async () => (await call(so.token, "GET", `/inspections/runs?siteId=${site}&mine=1&pageSize=200`)).items.find((x) => x.clientUuid === round), "the round on the server");
      const answer = await until(async () => {
        const a = (await call(so.token, "GET", "/inspections/runs/" + run.id)).answers.find((x) => x.questionId === q.id);
        return a && a.media.length === 1 && a.media[0].hashMatch === true && a;
      }, "the answer on the server with its photo", 60000);
      check("the answer is saved on the server with that photo", answer.value === "fail");
      await call(so.token, "POST", `/inspections/runs/${run.id}/cancel`, { reason: "Browser test of the phone app " + tag });
      await w.ctx.close();
    }

    /* ============================================================ 2a. dropped mid-request, never reached the server */
    {
      const text = "Missing toe board on the loading platform (" + tag + "-A)";
      const w = await interrupted("WORKER-TN2-1", text, (route) => route.continue({ url: nowhere }));
      const p = await reopened(w);
      const before = await rows(p);
      check("after the page was dropped mid-request the report is still on the phone, shown as being sent, and the server has nothing",
        before.length === 1 && before[0].status === "sending" && (await onServer(text)) === 0);
      await shot(p, "outbox-after-the-page-was-dropped");
      await p.locator('[data-testid="sync-now"]').click();
      await until(async () => (await rows(p))[0]?.status === "synced", "the report sent after Sync now", 20000);
      await sleep(2500);
      check('"Sync now" sends it at once: the server has the report, once', (await onServer(text)) === 1 && /TN2/.test((await rows(p))[0].text));
      await shot(p, "outbox-after-sync-now");
      await w.ctx.close();
    }

    /* ============================================================ 2c. reached the server, the answer was lost */
    {
      const text = "Gas cylinder not chained in the store (" + tag + "-C)";
      const w = await interrupted("WORKER-TN2-2", text, async (route, n) => {
        if (n > 1) return route.continue();
        await route.fetch().catch(() => {}); // the server gets the report; the page never gets the answer
      });
      await until(async () => (await onServer(text)) === 1, "the report on the server while the phone still waits");
      const p = await reopened(w);
      const before = await rows(p);
      check("the server already has the report while the phone still shows it as being sent", before.length === 1 && before[0].status === "sending");
      await p.locator('[data-testid="sync-now"]').click();
      await until(async () => (await rows(p))[0]?.status === "synced", "the phone told that the report is already there", 20000);
      await sleep(2500);
      const obs = (await found(text)).items[0];
      check("sending it again makes no second report, and the phone now shows the number of the first", (await onServer(text)) === 1 && (await rows(p))[0].text.includes(obs.caseNo));
      await w.ctx.close();
    }

    /* ============================================================ 2b and 2d: the results */
    {
      const r = await quiet;
      check("left alone after the page was dropped: the report waits on the phone and the server has nothing", r.before.length === 1 && r.before[0].status === "sending" && r.none === 0);
      check(`it is sent by itself once the lost request's time limit has passed (${r.seconds} s after the first try), and the server has it once`,
        r.seconds >= 70 && r.seconds <= 125 && r.after[0].status === "synced" && (await onServer(r.text)) === 1);
      await shot(r.page, "outbox-sent-by-itself");
      await r.ctx.close();
    }
    {
      const r = await hung;
      check("a request that hangs in an open page: the report waits as being sent, and the server has nothing", r.waiting.length === 1 && r.waiting[0].status === "sending" && !!r.waiting[0].sendingSince && r.none === 0);
      check(`the hung request is given up after a minute and the report is sent again (${r.seconds} s, two requests), once on the server`,
        r.seconds >= 60 && r.seconds <= 110 && r.sends === 2 && r.after[0].status === "synced" && r.after[0].attempts === 1 && (await onServer(r.text)) === 1);
      await r.ctx.close();
    }
  } finally {
    await browser.close();
    hole.close();
  }
  finish();
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
