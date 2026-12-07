/* Shared helpers for browser tests that run against the local preview (docker compose up -d --wait) with its
   synthetic demo users. They only add records and never reset the database.

   DEMO_PASSWORD   password of the demo logins (docker compose exec -T app cat /run/pilot-app/demo-password)
   PILOT_BASE_URL  default http://localhost:8080 (loopback only)
   CHROMIUM_PATH   an installed Chrome or Edge
   E2E_OUT         where screenshots, results.json and mfa.json go (default portal/e2e/out/<name>)
   ADMIN_PASSWORD  password of the main administrator ADMIN01, for the tests that need it
                   (docker compose exec -T app cat /run/pilot-app/admin-password)
   MFA secrets of the demo head/HSE logins a test enrols are kept in portal/e2e/out/mfa.json (never committed), so a
   later run can sign in again. */
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

function start(name) {
  const base = process.env.PILOT_BASE_URL || "http://localhost:8080";
  if (!["127.0.0.1", "localhost"].includes(new URL(base).hostname)) throw Error("Run this against the local preview only.");
  const pw = process.env.DEMO_PASSWORD;
  if (!pw) throw Error("Set DEMO_PASSWORD to the password of the local demo users.");
  const out = process.env.E2E_OUT || path.join(__dirname, "out", name);
  fs.mkdirSync(out, { recursive: true });
  const mfaFile = path.join(__dirname, "out", "mfa.json");
  const legacy = path.join(__dirname, "out", "environment", "mfa.json");
  const secrets = fs.existsSync(mfaFile) ? JSON.parse(fs.readFileSync(mfaFile, "utf8")) : fs.existsSync(legacy) ? JSON.parse(fs.readFileSync(legacy, "utf8")) : {};
  const results = [];
  const sessions = {};

  const check = (label, ok = true) => {
    results.push({ name: label, ok: !!ok });
    console.log((ok ? "PASS " : "FAIL ") + label);
    assert(ok, label);
  };

  // TOTP (RFC 6238, SHA-1, 30 s, 6 digits) so the demo site head and HSE manager can pass MFA
  function totp(secret) {
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    let bits = "";
    for (const ch of secret.replace(/=+$/, "").toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
    const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
    const counter = Buffer.alloc(8);
    counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
    const mac = crypto.createHmac("sha1", key).update(counter).digest();
    const o = mac[mac.length - 1] & 15;
    return String((mac.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
  }

  async function call(token, verb, uri, body, expected) {
    const res = await fetch(base + "/api/v1" + uri, {
      method: verb,
      headers: { ...(token ? { Authorization: "Bearer " + token } : {}), "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const val = (res.headers.get("content-type") || "").includes("json") ? await res.json() : await res.text();
    if (expected !== undefined) assert.equal(res.status, expected, verb + " " + uri + " " + JSON.stringify(val).slice(0, 300));
    else assert(res.ok, verb + " " + uri + " " + res.status + " " + JSON.stringify(val).slice(0, 300));
    return val;
  }

  /** Signs in. `password` is for an account that does not use the demo password (the main administrator, or an
      account a test has just created); `setPassword` answers "set a new password" for a newly created account. */
  async function login(code, kind = "field", password = pw, setPassword = null) {
    const k = code + ":" + kind;
    if (sessions[k]) return sessions[k];
    let r = await call(null, "POST", "/auth/login", { login: code, password, kind, deviceUuid: "e2e-" + kind + "-" + code, platform: "web", appVersion: "e2e" });
    if (r.mfaRequired) {
      if (!r.mfaEnrolled) {
        const enrol = await call(r.token, "POST", "/auth/mfa/enrol", {});
        secrets[code] = enrol.secret;
        fs.writeFileSync(mfaFile, JSON.stringify(secrets));
        r = await call(r.token, "POST", "/auth/mfa/confirm", { code: totp(enrol.secret) });
      } else {
        assert(secrets[code], code + " already has MFA from an earlier database. Recreate the preview (docker compose down -v) or keep " + mfaFile);
        r = await call(r.token, "POST", "/auth/mfa", { code: totp(secrets[code]) });
      }
    }
    if (r.mustChangePassword && setPassword) {
      await call(r.token, "POST", "/auth/password", { current: password, new: setPassword });
      r = { token: r.token };
    }
    const me = r.me || (await call(r.token, "GET", "/me"));
    return (sessions[k] = { token: r.token, id: me.id, me });
  }

  /** A signed-in browser page: phone size for the field app, desktop size for the console. `options` are further
      settings of the browser context, such as the time zone the device is set to ({ timezoneId: "Asia/Kolkata" }). */
  async function open(browser, code, kind = "field", options = {}) {
    const s = await login(code, kind);
    const ctx = await browser.newContext({ viewport: kind === "admin" ? { width: 1250, height: 860 } : { width: 390, height: 844 }, ...options });
    await ctx.addInitScript(({ kind, token, id }) => {
      localStorage.setItem("sw." + kind + ".token", token);
      localStorage.setItem("sw." + kind + ".uid", id);
    }, { kind, token: s.token, id: s.id });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => console.log("page error:", e.message));
    const prefix = kind === "admin" ? "/admin" : "";
    return { ctx, page, go: (p) => page.goto(base + prefix + p, { waitUntil: "networkidle" }), token: s.token };
  }

  /** Fill a form by field name and submit it; resolves with the response to the request it sends. */
  async function save(page, testId, values, uriPart) {
    const form = page.getByTestId(testId);
    for (const [name, value] of Object.entries(values)) {
      const el = form.locator(`[name="${name}"]`);
      const tag = await el.first().evaluate((n) => n.tagName + ":" + (n.type || ""));
      if (tag.startsWith("SELECT")) await el.selectOption(String(value));
      else if (tag.endsWith(":file")) await el.setInputFiles(value);
      else if (tag.endsWith(":checkbox")) for (const v of [].concat(value)) await form.locator(`[name="${name}"][value="${v}"]`).check();
      else await el.fill(String(value));
    }
    const [res] = await Promise.all([
      page.waitForResponse((r) => r.request().method() !== "GET" && r.url().includes(uriPart)),
      form.locator("button.btn").last().click(),
    ]);
    return res;
  }

  /** The languages this server offers (LANGUAGES setting). English only unless more are switched on. */
  let offered = null;
  const skipped = [];
  async function languages() {
    if (!offered) offered = (await call(null, "GET", "/version")).languages || ["en", "hi", "ta", "kn"];
    return offered;
  }

  /** The app follows the language saved on the account: switch it for one check and put it back.
      While the server offers English only, the translated screens are not part of the product: the block is skipped and
      counted, not failed. Run with LANGUAGES=en,hi,ta,kn on the preview to check the translated screens. */
  async function inLanguage(code, lang, fn) {
    if (!(await languages()).includes(lang)) {
      skipped.push({ user: code, lang });
      console.log("SKIP " + lang + " screens for " + code + " (the server offers English only)");
      return undefined;
    }
    const s = await login(code);
    const set = (l) => call(s.token, "PUT", "/me/preferences", { language: l, digest: s.me.preferences?.digest || "daily", quietHours: s.me.preferences?.quietHours ?? true });
    await set(lang);
    try {
      return await fn();
    } finally {
      await set(s.me.language || "en");
    }
  }

  function finish() {
    fs.writeFileSync(path.join(out, "results.json"), JSON.stringify({ at: new Date().toISOString(), base, languages: offered, skippedTranslatedScreens: skipped, results }, null, 2));
    console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed` + (skipped.length ? "; " + skipped.length + " translated-screen blocks skipped (English only)" : ""));
  }

  return { base, out, check, call, login, open, save, inLanguage, languages, finish, photo: path.join(__dirname, "../server/tests/fixtures/photo-1.jpg") };
}

module.exports = { start };
