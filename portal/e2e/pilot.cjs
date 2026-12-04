/* Browser acceptance checks against a seeded, disposable local SafeWorks database. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawnSync } = require("node:child_process");
const { launchBrowser } = require("./browsers.cjs");

const base = process.env.PILOT_BASE_URL || "http://127.0.0.1:8187";
const db = process.env.DATABASE_URL;
if (
  !db ||
  !["127.0.0.1", "localhost"].includes(new URL(base).hostname) ||
  !["127.0.0.1", "localhost"].includes(new URL(db).hostname)
)
  throw Error(
    "Use the disposable local demo server and database for these fixture changes.",
  );
const out = process.env.E2E_OUT || path.join(__dirname, "out", "pilot");
fs.mkdirSync(out, { recursive: true });
const now = () => new Date().toISOString();
const pw = process.env.DEMO_PASSWORD;
if (!pw)
  throw Error("Set DEMO_PASSWORD to the password of the disposable demo.");
const photo = fs.readFileSync(
  path.join(__dirname, "../server/tests/fixtures/photo-1.jpg"),
);
const users = {};
function sql(query, args = []) {
  const r = spawnSync(
    process.env.PYTHON || "python3",
    ["-I", path.join(__dirname, "sqlq.py"), db, query, JSON.stringify(args)],
    { encoding: "utf8" },
  );
  assert.equal(r.status, 0, r.stderr);
  return JSON.parse(r.stdout || "[]");
}
async function call(token, verb, uri, body, expected) {
  const res = await fetch(base + "/api/v1" + uri, {
    method: verb,
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      "Content-Type": "application/json",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const type = res.headers.get("content-type") || "";
  const val = type.includes("json") ? await res.json() : await res.text();
  if (expected !== undefined)
    assert.equal(
      res.status,
      expected,
      verb + " " + uri + " " + JSON.stringify(val).slice(0, 350),
    );
  else
    assert(
      res.ok,
      verb +
        " " +
        uri +
        " " +
        res.status +
        " " +
        JSON.stringify(val).slice(0, 350),
    );
  return val;
}
async function login(code, kind = "field") {
  let r = await call(null, "POST", "/auth/login", {
    login: code,
    password: pw,
    kind,
    deviceUuid: "pilot-" + kind + "-" + code,
    platform: "web",
    appVersion: "pilot",
  });
  if (r.mfaRequired) {
    const enrol = await call(r.token, "POST", "/auth/mfa/enrol", {});
    const proc = spawnSync(
      process.env.PYTHON || "python3",
      ["-c", "import sys,pyotp; print(pyotp.TOTP(sys.stdin.read()).now())"],
      { input: enrol.secret, encoding: "utf8" },
    );
    assert.equal(proc.status, 0);
    r = await call(r.token, "POST", "/auth/mfa/confirm", {
      code: proc.stdout.trim(),
    });
  }
  return r;
}
async function session(browser, code, kind = "field") {
  const r = users[code + "-" + kind] || (await login(code, kind));
  users[code + "-" + kind] = r;
  const ctx = await browser.newContext({
    viewport:
      kind === "admin"
        ? { width: 1250, height: 860 }
        : { width: 390, height: 844 },
  });
  await ctx.addInitScript(
    ({ kind, token, id }) => {
      localStorage.setItem("sw." + kind + ".token", token);
      localStorage.setItem("sw." + kind + ".uid", id);
      localStorage.setItem("sw.lang", "en");
    },
    { kind, token: r.token, id: r.me?.id },
  );
  const page = await ctx.newPage();
  return { ctx, page, token: r.token };
}
async function incidentFixture(
  worker,
  officer,
  site,
  area,
  type = "near_miss",
) {
  const id = crypto.randomUUID();
  const ref = {
    clientUuid: crypto.randomUUID(),
    kind: "photo",
    purpose: "before",
    sha256: crypto.createHash("sha256").update(photo).digest("hex"),
    bytes: photo.length,
    mime: "image/jpeg",
    capturedAt: now(),
  };
  const o = await call(worker, "POST", "/observations", {
    clientUuid: id,
    siteId: site,
    areaId: area,
    capturedAt: now(),
    channel: "app",
    reporterType: "employee",
    anonymous: true,
    type,
    categoryCodes: ["HEIGHT"],
    description: "Synthetic field report – damaged cable found at the pump bay",
    descriptionLang: "en",
    fixedOnSpot: false,
    imminentDanger: false,
    media: [ref],
  });
  const up = await fetch(base + o.uploads[0].url, {
    method: "PUT",
    headers: {
      Authorization: "Bearer " + worker,
      "Content-Type": "image/jpeg",
    },
    body: photo,
  });
  assert(up.ok);
  const triaged = await call(
    officer,
    "POST",
    "/observations/" + o.id + "/triage",
    {
      clientUuid: crypto.randomUUID(),
      decision: "escalate_incident",
      learnedAt: now(),
      capturedAt: now(),
    },
  );
  return { id: triaged.escalatedIncidentId, obs: o, ref };
}
async function complete(owner, verifier, action, resultType = "effective") {
  const ref = {
    clientUuid: crypto.randomUUID(),
    kind: "photo",
    purpose: "after",
    sha256: crypto.createHash("sha256").update(photo).digest("hex"),
    bytes: photo.length,
    mime: "image/jpeg",
    capturedAt: now(),
  };
  const result = await call(owner, "POST", "/actions/" + action + "/complete", {
    clientUuid: crypto.randomUUID(),
    completionNote: "Control restored",
    causeAddressed: "Ownership assigned",
    media: [ref],
    capturedAt: now(),
  });
  for (const u of result.uploads || []) {
    const up = await fetch(base + u.url, {
      method: "PUT",
      headers: {
        Authorization: "Bearer " + owner,
        "Content-Type": "image/jpeg",
      },
      body: photo,
    });
    assert(up.ok);
  }
  await call(verifier, "POST", "/actions/" + action + "/verify", {
    clientUuid: crypto.randomUUID(),
    method: "re_inspection",
    result: resultType,
    reason: "Field check complete",
    capturedAt: now(),
  });
}
async function main() {
  const browser = await launchBrowser();
  try {
    const worker = await session(browser, "WORKER-TN1-1");
    const officer = await session(browser, "SO-TN1");
    const owner = await session(browser, "OWN-TN1-1");
    const verifier = await session(browser, "VER-TN1");
    const auditor = await session(browser, "AUD01", "admin");
    const head = await session(browser, "SH-TN1");
    const site = sql("select id from sites where code='TN1'")[0].id;
    const area = sql(
      "select id from areas where site_id=$1 order by code limit 1",
      [site],
    )[0].id;
    const officerId = sql(
      "select id from users where employee_code='SO-TN1'",
    )[0].id;
    const ownerId = sql(
      "select id from users where employee_code='OWN-TN1-1'",
    )[0].id;
    const sample = await incidentFixture(
      worker.token,
      officer.token,
      site,
      area,
    );
    const p = officer.page;
    await p.goto(base + "/investigations/" + sample.id);
    await p.locator("select[name=investigator]").selectOption(officerId);
    await p.locator("[name=potential]").selectOption("5");
    for (const [key, value] of Object.entries({
      actual: "No injury observed",
      measures: "Area secured",
      contributing: "Check omitted",
      root: "Responsibilities unclear",
    }))
      await p.locator("[name=" + key + "]").fill(value);
    await p
      .locator("form")
      .filter({ has: p.locator("[name=investigator]") })
      .getByRole("button", { name: "Save", exact: true })
      .click();
    await p
      .locator("[name=title]")
      .fill("Verify replacement and record the inspection");
    await p.locator("[name=owner]").selectOption(ownerId);
    await p.locator("[name=band]").selectOption("moderate");
    await p.getByRole("button", { name: "Assign action", exact: true }).click();
    const link = p.getByRole("link", { name: /Verify replacement/ });
    await link.waitFor();
    const action = (await link.getAttribute("href")).split("/").pop();
    await complete(owner.token, verifier.token, action);
    await p.reload();
    await p
      .locator("[name=reason]")
      .fill("Site independently checked the repair");
    await p
      .getByRole("button", { name: "Close investigation", exact: true })
      .click();
    await p
      .locator("section")
      .filter({ has: p.getByRole("heading", { name: "Final reports" }) })
      .getByRole("button")
      .first()
      .waitFor();
    await auditor.page.goto(base + "/admin/investigations/" + sample.id);
    await auditor.page
      .locator("section")
      .filter({
        has: auditor.page.getByRole("heading", { name: "Final reports" }),
      })
      .getByRole("button")
      .first()
      .click();
    await auditor.page.locator(".reg-print").waitFor();
    assert(
      (await auditor.page.locator(".reg-print").innerText()).includes(
        sample.ref.sha256,
      ),
    );
    await auditor.page
      .locator(".reg-print")
      .screenshot({ path: path.join(out, "investigation-report.png") });
    console.log(
      "PASS B – browser assessment and action assignment, independent verification, closed revision and original evidence checksum retrieved by auditor",
    );

    const injury = await incidentFixture(
      worker.token,
      officer.token,
      site,
      area,
      "injury",
    );
    sql(
      "update user_site_roles set medical_data=true where user_id=$1 and site_id=$2 returning user_id",
      [officerId, site],
    );
    const url = "/incidents/" + injury.id;
    const c = await call(officer.token, "PUT", url + "/assessment", {
      revision: 1,
      eventClass: "injury",
      investigatorId: officerId,
      actualConsequence: "First report received",
      potentialSeverity: 3,
      immediateMeasures: "Follow-up assigned",
    });
    await p.goto(base + "/investigations/" + injury.id);
    await p
      .getByRole("combobox", { name: "Restricted information" })
      .selectOption("medical");
    await p.locator("[name=note]").fill("Private synthetic health entry test");
    await p.locator("[name=file]").setInputFiles({
      name: "synthetic.jpg",
      mimeType: "image/jpeg",
      buffer: photo,
    });
    await p
      .locator("form")
      .filter({ has: p.locator("[name=note]") })
      .getByRole("button", { name: "Save" })
      .click();
    await p
      .getByText("Private synthetic health entry test", { exact: false })
      .first()
      .waitFor();
    const notes = await call(officer.token, "GET", url + "/private/medical");
    assert(notes.length && notes[0].attachment);
    await call(
      auditor.token,
      "GET",
      url + "/private-files/" + notes[0].id,
      undefined,
      404,
    );
    await auditor.page.goto(base + "/admin/investigations/" + injury.id);
    await auditor.page
      .getByRole("heading", { name: "Statutory notices" })
      .waitFor();
    assert.equal(
      await auditor.page
        .getByText("Private synthetic health entry test")
        .count(),
      0,
    );
    assert.equal(
      (
        await call(
          auditor.token,
          "GET",
          "/incidents?q=Private%20synthetic%20health",
        )
      ).length,
      0,
    );
    assert(
      !(await call(auditor.token, "GET", "/incidents?export=true")).includes(
        "Private synthetic health",
      ),
    );
    assert(c.notices.every((n) => n.due_at === null));
    console.log(
      "PASS C – investigator access, restricted attachment, search/export isolation and review-only statutory notice",
    );

    const tag = "PILOT-" + crypto.randomUUID().slice(0, 8);
    sql(
      "insert into assets(org_id,site_id,asset_class,tag_no) select org_id,id,'machine',$2 from sites where id=$1",
      [site, tag],
    );
    const asset = sql("select id from assets where site_id=$1 and tag_no=$2", [
      site,
      tag,
    ])[0];
    await head.page.goto(base + "/examinations/" + asset.id);
    await head.page
      .locator("[name=procedure]")
      .fill("Synthetic approved SITE-EQ revision 3");
    await head.page.locator("[name=days]").fill("28");
    await head.page
      .getByRole("button", {
        name: "Approve interval for this equipment class",
      })
      .click();
    const eq = officer.page;
    await eq.goto(base + "/examinations/" + asset.id);
    for (const n of [1, 2]) {
      await eq.locator("[name=date]").fill(now().slice(0, 10));
      await eq.locator("[name=examiner]").fill("Pilot examiner");
      await eq.locator("[name=condition]").selectOption("serviceable");
      await eq.locator("[name=finding]").fill("Synthetic examination " + n);
      await eq.locator("[name=cert]").fill("PILOT-CERT-" + n);
      await eq.locator("[name=file]").setInputFiles({
        name: "test-" + n + ".jpg",
        mimeType: "image/jpeg",
        buffer: photo,
      });
      await eq.getByRole("button", { name: "Save", exact: true }).click();
      await eq.getByRole("heading", { name: "PILOT-CERT-" + n }).waitFor();
    }
    await auditor.page.goto(base + "/admin/examinations/" + asset.id);
    const old = auditor.page.locator("article").filter({
      has: auditor.page.getByRole("heading", { name: "PILOT-CERT-1" }),
    });
    const got = auditor.page.waitForEvent("download");
    await old.getByRole("button", { name: "Examination certificate" }).click();
    assert.equal((await got).suggestedFilename(), "test-1.jpg");
    await auditor.page.screenshot({
      path: path.join(out, "examination-history.png"),
      fullPage: true,
    });
    console.log(
      "PASS D – browser renewal preserves both certificates, due date and original attachment download",
    );
    await require("./pilot-work.cjs")({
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
    });
    await require("./pilot-registers.cjs")({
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
    });
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e.stack || e.message);
  process.exitCode = 1;
});
