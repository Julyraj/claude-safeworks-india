/* English only for now (owner decision, 4 December 2026), in a real browser.
   The preview is built with the LANGUAGES setting at its default, "en". Nobody is offered a language: not on the phone
   sign-in page, not in the phone settings, not on the console sign-in page, in its header, in the account sheet or in the
   organisation settings, and not on the QR report page. An account or a browser that still asks for Tamil reads English.
   The other languages are parked, not deleted: on a preview built with LANGUAGES=en,hi,ta,kn this file checks the
   opposite, that the choice is offered again.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) node portal/e2e/english.cjs

   See preview.cjs for the environment variables. Uses the synthetic KA1 demo users; it changes nothing but the worker's
   saved language, which it puts back. */
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { base, out, check, call, login, open, languages, finish } = start("english");

(async () => {
  const langs = await languages();
  const only = langs.length === 1 && langs[0] === "en";
  console.log("The server offers: " + langs.join(", "));
  check(only ? "the server offers English only" : "the server offers English and the languages switched on", langs[0] === "en" || langs.includes("en"));
  const worker = await login("WORKER-KA1-1"), so = await login("SO-KA1", "admin"), hse = await login("HSE01", "admin");
  const site = worker.me.sites.find((s) => s.code === "KA1").id;
  const prefs = (l) => ({ language: l, digest: worker.me.preferences?.digest || "daily", quietHours: worker.me.preferences?.quietHours ?? true });

  // ---------------------------------------------------------------- the server
  const asked = await call(worker.token, "PUT", "/me/preferences", prefs("ta"));
  check(only ? "an account that asks for Tamil is saved and shown as English" : "an account can choose Tamil", asked.language === (only ? "en" : "ta"));
  const wrong = await fetch(base + "/api/v1/auth/login", { method: "POST", headers: { "Content-Type": "application/json", "Accept-Language": "ta" },
    body: JSON.stringify({ login: "WORKER-KA1-1", password: "not-the-password-1", kind: "field" }) });
  const message = (await wrong.json()).error;
  check(only ? "a browser set to Tamil gets the English message" : "a browser set to Tamil gets the Tamil message", /[஀-௿]/.test(message) === !only);
  const settings = await call(hse.token, "GET", "/admin/settings");
  check(only ? "the organisation's settings list English alone" : "the organisation's settings list the languages switched on", settings.languages.length === langs.length && settings.defaultLanguage === "en");

  const browser = await launchBrowser();
  const shown = only ? 0 : 1;
  const word = only ? "no" : "a";
  try {
    // ---------------------------------------------------------------- the phone
    const anon = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "ta-IN" });
    await anon.addInitScript(() => localStorage.setItem("sw.lang", "ta")); // a choice made before the languages were parked
    const signin = await anon.newPage();
    await signin.goto(base + "/", { waitUntil: "networkidle" });
    await signin.getByRole("button", { name: only ? "Sign in" : /.+/ }).first().waitFor();
    check(`the phone sign-in page shows ${word} language choice`, Math.min(1, await signin.locator(".lang-grid").count()) === shown);
    if (only) {
      check("a phone that had Tamil saved, in a browser set to Tamil, reads English", (await signin.locator("body").innerText()).includes("Sign in")
        && !/[஀-௿ऀ-ॿಀ-೿]/.test(await signin.locator("body").innerText()) && (await signin.evaluate(() => document.documentElement.lang)) === "en-IN");
    }
    await signin.screenshot({ path: path.join(out, "phone-sign-in.png"), fullPage: true });
    await anon.close();

    const phone = await open(browser, "WORKER-KA1-1");
    await phone.go("/settings");
    await phone.page.locator("h1").first().waitFor();
    check(`the phone settings show ${word} language choice`, Math.min(1, await phone.page.locator(".lang-grid").count()) === shown);
    if (only) check("the phone settings are in English", (await phone.page.locator("h1").first().innerText()).trim() === "Settings");
    await phone.page.screenshot({ path: path.join(out, "phone-settings.png"), fullPage: true });

    // ---------------------------------------------------------------- the QR page (no sign-in)
    const codes = await call(so.token, "GET", "/admin/qr-codes?siteId=" + site + "&pageSize=50");
    const qr = (codes.items || codes).find((c) => c.active !== false && c.token);
    if (qr) {
      const visitor = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "ta-IN" });
      const form = await visitor.newPage();
      await form.goto(base + "/q/" + qr.token, { waitUntil: "networkidle" });
      const body = await form.locator("body").innerText();
      check(only ? "the QR page opens the report form at once, without asking for a language" : "the QR page asks for a language first",
        body.includes("Choose your language") === !only && (await form.locator('[data-testid^="lang-"]').count() > 0) === !only);
      if (only) check("the QR page has no language menu and reads English", (await form.getByRole("button", { name: "Language" }).count()) === 0 && !/[஀-௿]/.test(body));
      await form.screenshot({ path: path.join(out, "qr-form.png"), fullPage: true });
      await visitor.close();
    } else {
      console.log("SKIP the QR page: no active QR code at KA1");
    }

    // ---------------------------------------------------------------- the console
    const desk = await browser.newContext({ viewport: { width: 1250, height: 860 }, locale: "ta-IN" });
    const door = await desk.newPage();
    await door.goto(base + "/admin/", { waitUntil: "networkidle" });
    await door.getByRole("button", { name: only ? "Sign in" : /.+/ }).first().waitFor();
    check(`the console sign-in page shows ${word} language choice`, Math.min(1, await door.locator("select").count()) === shown);
    await door.screenshot({ path: path.join(out, "console-sign-in.png"), fullPage: true });
    await desk.close();

    const head = await open(browser, "HSE01", "admin");
    await head.go("/settings");
    await head.page.locator("main h1").first().waitFor();
    check(`the console header shows ${word} language choice`, Math.min(1, await head.page.locator('header select[aria-label="Language"], .topbar select[aria-label="Language"]').count()) === shown);
    const page = await head.page.locator("main").innerText();
    check(`the organisation settings show ${word} language list`, page.includes("Default language") === !only && page.includes("Languages offered") === !only);
    check("the console menu has no Languages page for the EHS Head", (await head.page.locator('a[href$="/languages"]').count()) === 0);
    await head.page.locator("button.who").click();
    await head.page.getByText("Change password").first().waitFor();
    check(`the account sheet shows ${word} language choice`, (await head.page.getByTestId("account-language").count()) === shown);
    await head.page.screenshot({ path: path.join(out, "console-account.png"), fullPage: true });
  } finally {
    await call(worker.token, "PUT", "/me/preferences", prefs(worker.me.language || "en"));
    await browser.close();
  }
  finish();
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
