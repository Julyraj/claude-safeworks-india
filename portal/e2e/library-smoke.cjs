/* Serve the unmodified Library build on loopback and check the phone PWA without a network. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const root = path.resolve(__dirname, "../..");
async function main() {
  const mime = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
  };
  const server = http.createServer((request, res) => {
    const uri = new URL(request.url, "http://localhost").pathname;
    const file = path.resolve(
      root,
      "." + uri + (uri.endsWith("/") ? "index.html" : ""),
    );
    if (
      !file.startsWith(root + path.sep) ||
      !fs.existsSync(file) ||
      !fs.statSync(file).isFile()
    ) {
      res.writeHead(404).end();
      return;
    }
    res.setHeader(
      "Content-Type",
      mime[path.extname(file)] || "application/octet-stream",
    );
    fs.createReadStream(file).pipe(res);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const browser = await launchBrowser();
  try {
    const base = "http://localhost:" + server.address().port;
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    const p = await ctx.newPage();
    await p.goto(base + "/");
    assert.match(await p.title(), /SafeWorks India/);
    await p.waitForFunction(
      () => !!navigator.serviceWorker.controller,
      undefined,
      { timeout: 20000 },
    );
    await ctx.setOffline(true);
    await p.reload();
    await p.goto(base + "/#permits");
    await p.waitForFunction(
      () =>
        /permit/i.test(
          document.querySelector("h1,h2")?.textContent ||
            document.body.innerText,
        ) && document.body.innerText.length > 100,
    );
    const text = await p.locator("body").innerText();
    assert.match(text, /permit/i);
    await p.goto(base + "/#procedures");
    await p.waitForFunction(() =>
      document.body.innerText.includes("Permit-to-Work"),
    );
    await ctx.close();
    const bundle = fs.readFileSync(path.join(root, "app/www/index.html"));
    assert(bundle.equals(fs.readFileSync(path.join(root, "index.html"))));
    console.log(
      "PASS standalone Library first load, offline reload, permit guidance, procedures and byte-identical bundled Android HTML",
    );
  } finally {
    await browser.close();
    server.close();
  }
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
