/* The report form behind a QR poster (no sign-in) keeps what a person sent, in a real browser.

   1. "Too many reports". The server takes a limited number of reports an hour from one poster and from one connection.
      A report that arrives over the limit stays on the phone; the screen says when it will be sent again; nothing is
      sent before that time; after it the report reaches the server.
   2. Photos. The report arrived, but the connection dropped while its photos were going up, and the page was closed.
      When the page is opened again the photos go up on the links the server gave; no second report is made.
   3. An upload link that has run out (a link lasts an hour). The phone asks the server for a new one and the photo
      arrives.
   4. A report the server will not take: the poster was withdrawn after the form was opened. The screen says plainly
      that the report was not sent and shows what was written; the report stays on the phone until the person removes
      it. It is a danger-now report, so the screen also says that nobody has been alerted and repeats the site's
      emergency instructions.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/qr.cjs

   See preview.cjs for the environment variables. Uses the synthetic TN3 demo site and only adds records: three reports
   and one QR code, which it withdraws again. "Too many reports" is the server's answer played back to the page (the
   real limit would need thirty reports first; the server test `test_qr_no_login_and_rate_limit` checks the real
   answer). The server takes ten QR reports an hour from one connection (QR_PER_IP_HOUR) and this run sends four, so
   it can run twice in an hour against the same preview. */
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, finish, photo } = start("qr");
const tag = crypto.randomUUID().slice(0, 6).toUpperCase();
const jpeg = (n) => ({ name: "photo-" + n + ".jpg", mimeType: "image/jpeg", buffer: fs.readFileSync(n === 1 ? photo : photo.replace("photo-1", "photo-2")) });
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
const SUBMIT = "**/api/v1/public/qr/*/observations", UPLOAD = "**/api/v1/public/upload/**";
const TOO_MANY = { error: "Too many reports from this connection in the last hour. Please try again later.", code: "rate_limited", details: { retryAfterSeconds: 1800 } };

/* ---------------------------------------------------------------- the phone's own list of reports it still holds */
const ask = "(r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); })";
const queue = (p) => p.evaluate(`(async () => {
  const ask = ${ask};
  if (!(await indexedDB.databases()).some((d) => d.name === "sw-qr")) return [];
  const db = await ask(indexedDB.open("sw-qr"));
  const all = await ask(db.transaction("queue").objectStore("queue").getAll());
  db.close();
  return all.map((x) => ({ caseNo: x.caseNo, photos: x.blobs.length, uploaded: x.uploaded.length, links: (x.uploads || []).length, attempts: x.attempts,
    nextAttemptAt: x.nextAttemptAt || null, refused: x.refused || null }));
})()`);
/** Changes what the phone holds, the way time would: "later" = the time to try again has come; "stale-links" = the
    upload links have run out (the server answers a link it cannot read exactly like one that is too old). */
const rewrite = (p, how) => p.evaluate(`(async () => {
  const ask = ${ask};
  const db = await ask(indexedDB.open("sw-qr"));
  const store = db.transaction("queue", "readwrite").objectStore("queue");
  for (const x of await ask(store.getAll())) {
    if (${JSON.stringify(how)} === "later" && x.nextAttemptAt) x.nextAttemptAt = new Date(Date.now() - 1000).toISOString();
    if (${JSON.stringify(how)} === "stale-links") x.uploads = (x.uploads || []).map((u) => ({ ...u, url: u.url.slice(0, -6) + "AAAAAA" }));
    await ask(store.put(x));
  }
  db.close();
})()`);

(async () => {
  const so = await login("SO-TN3"), desk = await login("SO-TN3", "admin");
  const site = so.me.sites.find((s) => s.code === "TN3").id;
  const codes = await call(desk.token, "GET", "/admin/qr-codes?siteId=" + site);
  const poster = codes.find((c) => c.active && c.targetType === "area");
  if (!poster) throw Error("The demo site needs an active QR code for an area.");
  /** The report as the safety team has it, found by what was written. */
  const onServer = async (text) => {
    const list = await call(so.token, "GET", `/observations?siteId=${site}&channel=qr&pageSize=100`);
    const hit = list.items.filter((o) => (o.description || "").includes(text));
    return hit.length === 1 ? call(so.token, "GET", "/observations/" + hit[0].id) : hit.length ? { duplicates: hit.length } : null;
  };

  const browser = await launchBrowser();
  const visitor = async () => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => console.log("page error:", e.message));
    const sent = { reports: 0 };
    page.on("request", (r) => { if (r.method() === "POST" && /\/public\/qr\/[^/]+\/observations$/.test(r.url())) sent.reports++; });
    return { ctx, page, sent };
  };
  const openForm = async (page, token, text, photos = 0) => {
    await page.goto(base + "/q/" + token, { waitUntil: "networkidle" });
    await page.getByTestId("type-unsafe_condition").click();
    for (let n = 1; n <= photos; n++) {
      await page.getByTestId("photo-input").first().setInputFiles(jpeg(n));
      await until(async () => (await page.locator(".thumb img").count()) === n, "photo " + n + " is on the form");
    }
    await page.getByTestId("description").fill(text);
  };
  const submit = async (page) => {
    await page.getByTestId("submit").click();
    await page.getByTestId("submitted").or(page.getByTestId("not-sent")).first().waitFor();
  };
  const shot = (page, name) => page.screenshot({ path: path.join(out, name + ".png"), fullPage: true });

  try {
    // ---------------------------------------------------------------- 1. "too many reports": kept, and sent when the time comes
    const limit = async () => {
      const { ctx, page, sent } = await visitor();
      const text = "Oil on the stair to the mezzanine (demo " + tag + "-1)";
      await page.route(SUBMIT, (route) => route.fulfill({ status: 429, contentType: "application/json", headers: { "Retry-After": "1800" }, body: JSON.stringify(TOO_MANY) }));
      await openForm(page, poster.token, text);
      await submit(page);
      await until(async () => { const h = await queue(page); return h.length === 0 || h[0].nextAttemptAt || h[0].refused; }, "the server's answer");
      let held = await queue(page);
      check("a report the server answered with \"too many\" is still on the phone", held.length === 1 && !held[0].caseNo);
      const wait = Date.parse(held[0].nextAttemptAt || "") - Date.now();
      check("the phone noted when to try again: the half hour the server asked for", wait > 28 * 60_000 && wait < 31 * 60_000);
      const screen = await page.getByTestId("submitted").innerText();
      check("the screen says the report is saved on this phone and when it will be sent again", screen.includes("Saved on this phone") && /sent again at about \d/.test(await page.getByTestId("retry-at").innerText()));
      check("the screen does not claim the report arrived", !screen.includes("We will tell you when it is fixed") && (await page.getByTestId("case-no").innerText()).trim() === "Pending number");
      await shot(page, "1-too-many");

      await page.unroute(SUBMIT);
      await page.reload({ waitUntil: "networkidle" });
      await sleep(2500);
      held = await queue(page);
      check("opening the page again before that time sends nothing", sent.reports === 1 && held.length === 1 && !held[0].caseNo && (await onServer(text)) === null);
      check("the form says a report is waiting and when the next try is", /1 report on this phone waiting to send/.test(await page.getByTestId("queued-banner").innerText()) && /next try is at about \d/.test(await page.getByTestId("queued-banner").innerText()));

      await rewrite(page, "later");
      await page.reload({ waitUntil: "networkidle" });
      await until(async () => (await queue(page)).length === 0, "the report leaves the phone");
      const got = await until(() => onServer(text), "the report is on the server");
      check("when the time has come the report reaches the safety team, once", sent.reports === 2 && got.channel === "qr" && got.status === "submitted" && got.description === text);
      await ctx.close();
    };

    // ---------------------------------------------------------------- 2. photos interrupted, page closed and opened again
    const photos = async () => {
      const { ctx, page, sent } = await visitor();
      const text = "Guard missing on the bench grinder (demo " + tag + "-2)";
      await page.route(UPLOAD, (route) => route.abort("connectionfailed"));
      await openForm(page, poster.token, text, 2);
      await submit(page);
      const caseNo = await until(async () => { const s = (await page.getByTestId("case-no").innerText()).trim(); return /-OBS-/.test(s) && s; }, "the case number");
      await until(async () => (await queue(page))[0]?.attempts >= 1, "the failed photo upload is noted");
      let held = await queue(page);
      check("the report arrived without its photos, and the phone still holds both", held.length === 1 && held[0].caseNo === caseNo && held[0].photos === 2 && held[0].uploaded === 0);
      check("the phone kept the upload links the server gave", held[0].links === 2);
      let got = await onServer(text);
      check("the server is still waiting for the two photos", got.caseNo === caseNo && got.media.length === 2 && got.media.every((m) => m.uploadStatus === "pending"));
      await shot(page, "2-photos-waiting");

      await page.unroute(UPLOAD);
      const before = sent.reports;
      await page.reload({ waitUntil: "networkidle" });
      await until(async () => (await queue(page)).length === 0, "the photos leave the phone");
      got = await onServer(text);
      check("after the page is opened again both photos reach the server, unchanged", got.media.length === 2 && got.media.every((m) => m.uploadStatus !== "pending" && m.hashMatch === true));
      check("no second report was sent for it", sent.reports === before && !got.duplicates);
      await ctx.close();
    };

    // ---------------------------------------------------------------- 3. an upload link that has run out
    const expired = async () => {
      const { ctx, page, sent } = await visitor();
      const text = "Fire door wedged open at the paint store (demo " + tag + "-3)";
      await page.route(UPLOAD, (route) => route.abort("connectionfailed"));
      await openForm(page, poster.token, text, 1);
      await submit(page);
      await until(async () => { const h = (await queue(page))[0]; return h && h.caseNo && h.attempts >= 1; }, "the report arrived and the photo did not");
      await rewrite(page, "stale-links");
      await page.unroute(UPLOAD);
      const before = sent.reports;
      const refusals = [];
      page.on("response", (r) => { if (r.url().includes("/public/upload/")) refusals.push(r.status()); });
      await page.reload({ waitUntil: "networkidle" });
      await until(async () => (await queue(page)).length === 0, "the photo leaves the phone");
      const got = await onServer(text);
      check("the server refused the link that had run out", refusals[0] === 403);
      check("the phone asked once for a new link and the photo reached the server", sent.reports === before + 1 && refusals[refusals.length - 1] === 200 && !got.duplicates && got.media.length === 1 && got.media[0].hashMatch === true);
      await ctx.close();
    };

    // ---------------------------------------------------------------- 4. a report the server will not take
    const refused = async () => {
      const setup = await call(so.token, "GET", "/permits/setup/" + site);
      const code = await call(desk.token, "POST", "/admin/qr-codes", { targetType: "area", targetId: setup.areas[0].id, label: "Withdrawn poster (demo " + tag + ")" });
      const { ctx, page } = await visitor();
      const text = "Cable across the gangway at bay 4 (demo " + tag + "-4)";
      await openForm(page, code.token, text);
      await page.locator(".toggle", { hasText: "Danger now" }).getByRole("switch").click(); // a danger-now report: it would alert the site head at once
      await call(desk.token, "PUT", "/admin/qr-codes/" + code.id, { active: false }); // the poster is withdrawn while the form is open
      await submit(page);
      await until(async () => { const h = await queue(page); return h.length === 0 || h[0].refused; }, "the server's answer");
      const held = await queue(page);
      check("a report the server refused is still on the phone, marked as refused", held.length === 1 && held[0].refused && held[0].refused.status === 410 && !held[0].caseNo);
      const screen = await page.getByTestId("not-sent").innerText();
      check("the screen says plainly that it was not sent, and why", screen.includes("Not sent") && screen.includes("has not reached the safety team") && screen.includes("This QR code is no longer active"));
      check("the screen shows what was written, and no \"saved\" tick or case number", screen.includes(text) && (await page.getByTestId("submitted").count()) === 0 && (await page.getByTestId("case-no").count()) === 0);
      check("for a danger-now report it says that nobody has been alerted, with the site's emergency instructions",
        (await page.getByTestId("danger-not-sent").innerText()).includes("Nobody has been alerted yet") && screen.includes("Site emergency instructions"));
      await shot(page, "4-not-sent");

      await page.reload({ waitUntil: "networkidle" });
      const banner = page.getByTestId("refused-banner");
      check("when the page is opened again the form still says a report was not accepted", /1 report on this phone was not accepted/.test(await banner.innerText()) && (await queue(page)).length === 1);
      await banner.getByTestId("show-refused").click();
      await page.getByTestId("remove-report").click();
      await until(async () => (await queue(page)).length === 0, "the report is removed");
      check("the person can remove it from the phone, and the form is there again", (await page.getByTestId("refused-banner").count()) === 0 && (await page.getByTestId("submit").count()) === 1 && (await onServer(text)) === null);
      await ctx.close();
    };

    for (const step of [limit, photos, expired, refused]) await step();
  } finally {
    await browser.close();
    finish();
  }
})().catch((e) => { console.error(e); process.exit(1); });
