/* The main administrator and the site administrators, in a real browser (owner request, 4 December 2026).

   The cast, all synthetic:
     ADMIN01    the main administrator: every site and plant
     Meena      a new employee of a new plant; the main administrator makes her its site administrator
     Lakshmi    SADM-KA1, the site administrator of the demo construction site KA1
     Shalini    DH-KA1, a manager of KA1 who also starts working at the new plant
     HSE01, CEO01   the EHS Head and the CEO: they see every site

   The main administrator creates a plant with a planned number of employees and names its site administrator. Meena
   then sees one plant: she adds people and locations there and nowhere else, and she adds Shalini by her employee code
   without being shown anything of KA1. Lakshmi, at KA1, never sees the new plant or its people. One account that opens
   two sites can be reset by neither site administrator.

     DEMO_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/demo-password) \
     ADMIN_PASSWORD=$(docker compose exec -T app cat /run/pilot-app/admin-password) node portal/e2e/site-admin.cjs

   See preview.cjs for the environment variables. It adds one plant (code P + three characters) and a few people on
   every run, so run it on a throw-away preview. */
const crypto = require("node:crypto");
const path = require("node:path");
const { launchBrowser } = require("./browsers.cjs");
const { start } = require("./preview.cjs");

const { out, check, call, login, open, finish } = start("site-admin");
const adminPw = process.env.ADMIN_PASSWORD;
if (!adminPw) throw Error("Set ADMIN_PASSWORD to the password of the main administrator ADMIN01 on the local preview.");
const tag = crypto.randomUUID().replace(/-/g, "").slice(0, 3).toUpperCase();
const plantCode = "P" + tag;
const meenaCode = "MEENA-" + tag;
const shot = (s, name) => s.page.screenshot({ path: path.join(out, name + ".png"), fullPage: true });
const post = (page, part, click) => Promise.all([page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes(part)), click()]).then(([r]) => r);

(async () => {
  const main = await login("ADMIN01", "admin", adminPw);
  const hse = await login("HSE01", "admin"), lakshmi = await login("SADM-KA1", "admin"), so1 = await login("SO-KA1", "admin");
  const ka1 = so1.me.sites.find((s) => s.code === "KA1").id;

  // ---------------------------------------------------------------- 1. the main administrator sets up a plant
  const industries = await call(main.token, "GET", "/admin/industries");
  const industry = (industries.find((i) => (i.establishmentTypes || [])[0] === "factory") || industries[0]).code; // the setup wizard takes the site type from the industry
  const plant = await call(main.token, "POST", "/admin/sites", { code: plantCode, name: { en: "Tumakuru plant " + tag }, state: "Karnataka", district: "Tumakuru", establishmentType: "factory", workerCount: 40 }, 201);
  await call(main.token, "POST", `/admin/sites/${plant.id}/setup`, { industryCode: industry });
  const made = await call(main.token, "POST", "/admin/users", { name: "Meena Pillai", employeeCode: meenaCode, roles: [{ siteId: plant.id, role: "reporter" }] }, 201);
  check("the main administrator creates a plant with a planned number of employees and its first employee", plant.workerCount === 40 && !!made.tempPassword);

  const browser = await launchBrowser();
  try {
    const desk = await open(browser, "ADMIN01", "admin");
    await desk.go("/sites");
    await desk.page.getByTestId("people-" + plantCode).waitFor();
    check("the main administrator's list shows every site and plant, the new one included", (await desk.page.getByTestId("people-KA1").count()) === 1 && (await desk.page.getByTestId("people-KA2").count()) === 1);
    check("the new plant shows the employees added against the planned number", (await desk.page.getByTestId("people-" + plantCode).innerText()).includes("1 of 40 planned"));
    check("each demo site names its own site administrator", (await desk.page.getByTestId("admins-KA1").innerText()).includes("Site administrator KA1"));
    await shot(desk, "main-admin-sites");

    await desk.go("/sites/" + plant.id);
    await desk.page.getByTestId("site-access").waitFor();
    check("the new plant has no site administrator yet", (await desk.page.getByTestId("site-admins").innerText()).includes("Not named yet"));
    await desk.page.getByTestId("site-admin-login").fill(meenaCode.toLowerCase());
    const gave = await post(desk.page, "/members", () => desk.page.getByTestId("give-site-admin").click());
    await desk.page.getByTestId("site-admins").getByText("Meena Pillai").waitFor();
    check("the main administrator gives Meena the site administrator access of that plant", gave.status() === 201);
    await shot(desk, "main-admin-names-site-admin");

    // ---------------------------------------------------------------- 2. Meena, site administrator of one plant
    const meena = await login(meenaCode, "admin", made.tempPassword, "Meena-Plant-" + tag + "-2026");
    check("a site administrator signs in with a second step and sets her own password", meena.me.mfaEnabled === true && meena.me.mustChangePassword === false);
    check("Meena has one plant, and no other site", meena.me.sites.length === 1 && meena.me.sites[0].id === plant.id);
    const m = await open(browser, meenaCode, "admin");
    await m.go("/sites");
    await m.page.getByTestId("people-" + plantCode).waitFor();
    check("her list of sites shows her plant only", (await m.page.locator("main table tbody tr").count()) === 1 && (await m.page.getByTestId("people-KA1").count()) === 0);
    check("her menu has Users, People and Sites, and no company settings", (await m.page.locator('a[href$="/users"]').count()) > 0 && (await m.page.locator('a[href$="/people"]').count()) > 0
      && (await m.page.locator('a[href$="/settings"]').count()) === 0 && (await m.page.locator('a[href$="/categories"]').count()) === 0);

    // she adds an employee and a location at her plant, through the same rules the screens use
    const kumar = await call(meena.token, "POST", "/admin/users", { name: "Kumar Gowda", employeeCode: "KUMAR-" + tag, roles: [{ siteId: plant.id, role: "action_owner" }] }, 201);
    await call(meena.token, "POST", `/admin/sites/${plant.id}/areas`, { code: "STORE" + tag, name: { en: "Stores" }, areaType: "other" }, 201);
    await call(meena.token, "POST", "/admin/people", { fullName: "Helper " + tag, workerType: "contractor", siteIds: [plant.id] }, 201);
    check("Meena adds an employee, a location and a worker without a login at her plant", !!kumar.tempPassword && kumar.manageable === true);
    await call(meena.token, "POST", "/admin/users", { name: "Not Hers", employeeCode: "NOT-" + tag, roles: [{ siteId: ka1, role: "reporter" }] }, 403);
    await call(meena.token, "POST", `/admin/sites/${ka1}/areas`, { code: "X" + tag, name: { en: "Not hers" }, areaType: "other" }, 404);
    await call(meena.token, "POST", "/admin/sites", { code: "Q" + tag, name: { en: "Not hers" } }, 403);
    await call(meena.token, "POST", "/admin/users", { name: "Another Admin", employeeCode: "ADM-" + tag, roles: [{ siteId: plant.id, role: "site_admin" }] }, 403);
    check("she cannot add anyone or anything at another site, create a site, or name another administrator");
    await call(meena.token, "GET", "/admin/users/" + so1.id, undefined, 404);
    await call(meena.token, "GET", "/admin/sites/" + ka1, undefined, 404);
    check("the people and the sites of the rest of the company do not exist for her");

    // ---------------------------------------------------------------- 3. a manager who works at two sites
    await call(meena.token, "POST", "/admin/users", { name: "Shalini Menon", employeeCode: "DH-KA1", roles: [{ siteId: plant.id, role: "department_head" }] }, 409);
    await m.go("/users");
    await m.page.getByTestId("add-existing").click();
    await m.page.getByTestId("existing-login").fill("DH-KA1");
    await m.page.getByTestId("existing-role").selectOption("department_head");
    const added = await post(m.page, "/members", () => m.page.getByTestId("save-existing").click());
    const shalini = await added.json();
    check("Meena adds the KA1 manager to her plant by the employee code", added.status() === 201);
    check("she is shown the role at her plant only, and told the person works elsewhere too",
      shalini.roles.length === 1 && shalini.roles[0].siteId === plant.id && shalini.worksElsewhere === true && shalini.manageable === false);
    await m.page.locator("main").getByText("Shalini Menon").first().waitFor();
    const list = await m.page.locator("main table tbody").innerText();
    check("her list of users holds the three people of her plant and nobody else", (await m.page.locator("main table tbody tr").count()) === 3
      && list.includes("Meena Pillai") && list.includes("Kumar Gowda") && list.includes("Shalini Menon") && !list.includes("Anitha Rao") && !list.includes("Lakshmi Nair"));
    await shot(m, "site-admin-users");
    await m.go("/users/" + shalini.id);
    await m.page.getByTestId("works-elsewhere").waitFor();
    await m.page.getByTestId("edit-user").waitFor();
    check("for an account shared with another site she can change the roles here, and there is no reset or deactivate button",
      (await m.page.getByRole("button", { name: "Reset password" }).count()) === 0 && (await m.page.getByRole("button", { name: "Deactivate" }).count()) === 0);
    await shot(m, "site-admin-shared-person");
    await call(meena.token, "POST", `/admin/users/${shalini.id}/reset-password`, undefined, 403);
    await call(lakshmi.token, "POST", `/admin/users/${shalini.id}/reset-password`, undefined, 403);
    await call(main.token, "POST", `/admin/users/${shalini.id}/unlock`);
    check("neither site administrator can reset an account that opens two sites; the main administrator can");
    const everyone = (await call(meena.token, "GET", "/admin/users?pageSize=500")).items;
    check("nothing in her list tells what anyone holds at another site", everyone.length === 3 && everyone.every((u) => u.roles.every((r) => r.siteId === plant.id)));
    const phone = await login("DH-KA1");
    check("the manager now has both sites on her own phone", phone.me.sites.some((s) => s.id === ka1) && phone.me.sites.some((s) => s.id === plant.id));

    // ---------------------------------------------------------------- 4. the site administrator of KA1 sees none of it
    const hers = (await call(lakshmi.token, "GET", "/admin/users?pageSize=500")).items;
    const seen = hers.find((u) => u.id === shalini.id);
    check("at KA1 the same manager shows her KA1 role only", !!seen && seen.roles.every((r) => r.siteId === ka1) && seen.worksElsewhere === true);
    check("KA1's site administrator sees nobody of the new plant", !hers.some((u) => u.id === meena.id || u.id === kumar.id));
    check("and not the new plant, nor its worker directory", (await call(lakshmi.token, "GET", "/admin/sites")).length === 1
      && (await call(lakshmi.token, "GET", "/admin/people?q=" + encodeURIComponent("Helper " + tag))).total === 0);
    const k = await open(browser, "SADM-KA1", "admin");
    await k.go("/sites");
    await k.page.getByTestId("people-KA1").waitFor();
    check("her list of sites shows KA1 only", (await k.page.locator("main table tbody tr").count()) === 1 && (await k.page.getByTestId("people-" + plantCode).count()) === 0);
    await shot(k, "ka1-site-admin-sites");

    // ---------------------------------------------------------------- 5. the EHS Head, the CEO and the main administrator see all
    const ceo = await login("CEO01", "admin");
    check("the EHS Head and the CEO see the new plant with every other site", hse.me.sites.length >= 5 && (await call(hse.token, "GET", "/me")).sites.some((s) => s.id === plant.id)
      && (await call(ceo.token, "GET", "/me")).sites.some((s) => s.id === plant.id));
    check("they see its people too", (await call(hse.token, "GET", "/admin/users?q=" + meenaCode)).total === 1 && (await call(ceo.token, "GET", "/admin/users?q=" + meenaCode)).total === 1);
    await desk.go("/sites");
    await desk.page.getByTestId("admins-" + plantCode).waitFor();
    check("the main administrator's list now shows 4 of 40 planned and Meena as the plant's administrator",
      (await desk.page.getByTestId("people-" + plantCode).innerText()).includes("4 of 40 planned") && (await desk.page.getByTestId("admins-" + plantCode).innerText()).includes("Meena Pillai"));
    await shot(desk, "main-admin-sites-after");

    // ---------------------------------------------------------------- 6. the site administrator takes no safety decision
    await call(meena.token, "POST", "/admin/rule-sets/OSH_CENTRAL/disable", undefined, 403);
    await call(meena.token, "PUT", "/admin/settings", {}, 403);
    check("a site administrator cannot change the safety rules or the company's settings");
    await call(meena.token, "POST", `/admin/users/${meena.id}/roles`, { roles: [{ siteId: plant.id, role: "site_safety_officer" }] }, 403);
    check("and cannot give herself a safety role");

    // ---------------------------------------------------------------- 7. the EHS Head cannot make herself an administrator
    // Whoever holds an enrolment code sets that account's password. With one for the administrator, and the
    // administrator taken off the second sign-in step, the EHS Head would be the administrator.
    const settings = await call(hse.token, "GET", "/admin/settings");
    await call(hse.token, "PUT", "/admin/settings", { ...settings, mfaRequiredRoles: settings.mfaRequiredRoles.filter((r) => r !== "admin") }, 403);
    await call(hse.token, "PUT", "/admin/settings", { ...settings, mfaRequiredRoles: [] }, 403);
    await call(hse.token, "PUT", "/admin/settings", settings); // what the console sends on every save: the list as it is
    check("the EHS Head cannot change who must use the second sign-in step; her other settings still save",
      (await call(main.token, "GET", "/admin/settings")).mfaRequiredRoles.join() === settings.mfaRequiredRoles.join() && settings.mfaRequiredRoles.includes("admin"));
    for (const person of [main.id, lakshmi.id, so1.id, kumar.id]) await call(hse.token, "POST", `/admin/users/${person}/enrolment-code`, undefined, 403);
    check("and she gets no enrolment code: not for the main administrator, a site administrator, an officer or an employee");
    const fromMain = await call(main.token, "POST", `/admin/users/${kumar.id}/enrolment-code`);
    const fromSite = await call(meena.token, "POST", `/admin/users/${kumar.id}/enrolment-code`);
    await call(lakshmi.token, "POST", `/admin/users/${kumar.id}/enrolment-code`, undefined, 404);
    check("the main administrator and the administrator of the person's own plant still issue one; another site's administrator does not",
      /^.{4}-.{4}$/.test(fromMain.code) && /^.{4}-.{4}$/.test(fromSite.code));

    // Meena takes the manager off her plant again: the KA1 role is untouched
    await call(meena.token, "POST", `/admin/users/${shalini.id}/roles`, { roles: [] });
    const back = (await call(lakshmi.token, "GET", "/admin/users/" + shalini.id));
    check("taking the manager off the plant leaves her KA1 role as it was", back.roles.length === 1 && back.roles[0].siteId === ka1 && back.worksElsewhere === false);
    await call(meena.token, "GET", "/admin/users/" + shalini.id, undefined, 404);
  } finally {
    await browser.close();
  }
  finish();
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
