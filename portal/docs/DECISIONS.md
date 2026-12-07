# SafeWorks Portal 2.0 — decisions

The build briefs (`SafeWorks_India_Build_Brief.md`, `SafeWorks_Portal_Build_Brief.md` = Parts 1–3) left these open. Each line says what 2.0 does and why; change a line here before changing the code.

## Open decisions from the Portal brief §18

| # | Decision | What 2.0 does | Why |
|---|---|---|---|
| 1 | Repository | Stays in `Julyraj/safeworks-india` (library at the root, portal in `portal/`). Company data never enters the repo: seeds are synthetic, secrets come from the environment. | Already public, CI, releases and the Render blueprint point here; the library is served inside the portal at `/library/`. |
| 2 | Stack | **Python 3.12 FastAPI + asyncpg + PostgreSQL 16** server; React + TypeScript (Vite) PWA; Capacitor Android; one Docker image. Not PocketBase. | Makesh chose Python the day before; the 1.x Python server is load-tested (1,000 users, 0 failures) and deployed. PocketBase would discard that and add a pre-1.0 dependency run by one volunteer. The schema is plain SQL and portable. |
| 3 | Android app or PWA only | PWA + Capacitor Android APK built by CI (`SafeWorks-Portal.apk`). No iOS store app; iPhone users get the PWA. | As the brief recommends. |
| 4 | Production hosting | Recommended (owner to confirm): AWS Lightsail Mumbai 2 GB for production, Render stays the test server. Plan and steps in `docs/HOSTING.md`. The layout runs on any small Ubuntu VM through `portal/deploy/install.sh`; no code change between hosts. | Decide before Gate B and before the Render free database expires (24 Nov 2026). |
| 5 | WhatsApp provider | Not in 2.0 (Phase 2). The notification table has the `whatsapp` channel ready. | Paid; needs an INR-billed BSP before 31 Dec 2026. |
| 6 | SMS / DLT / worker OTP | Not in 2.0. Workers sign in with an employee code + password or an officer-issued **enrolment code** (free). Staff use email + password + TOTP. | Both OTP channels cost money; enrolment codes meet the "no login friction" goal for the pilot. |
| 7 | India-region hosting | Render has no India region (Singapore). Oracle Mumbai/Hyderabad or Lightsail Mumbai for production. | Data residency preference, not a legal requirement found. |
| 8 | User count | Built and load-tested for 150–1,000 users; no per-seat limits anywhere. | — |
| 9 | Languages per site | **English only for now** (owner decision, 4 Dec 2026; see the last section). Hindi, Tamil and Kannada are built and parked behind the `LANGUAGES` setting, per user when switched on; translations marked *draft — review by site staff*. | — |
| 10 | Rule set per site | Seeded as brief §16.5: TN construction → `BOCW_TN_LEGACY`, TN factory → `TN_FACTORY_LEGACY`, KA construction → `BOCW_KA_PROVISIONAL`, KA factory → `KA_FACTORY_LEGACY`. Drafts (`KA_OSH_DRAFT_2026`, `TN_OSH_DRAFT_2022`) ship disabled and cannot be assigned until a reviewer is named. | — |
| 11 | Legal reviewer | Not named. `rule_sets.reviewed_by` is empty; the admin screen shows which packs are unreviewed. | Needed before Gate C (Phase 2 incidents). |
| 12 | Data retention | 5 years after closure for observations, actions, inspections (design default); registers per statute; audit log ≥ 1 year. 2.0 only **reports** what retention would erase (dry run); nothing is deleted automatically. | Needs legal review first. |
| 13 | Anonymity | As brief §8.9: the anonymous reporter's id is stored only in an encrypted seal; no role sees it; "My reports" and the closure notice work through an HMAC. Break-glass database access is not built; it would be a logged manual query under a written legal requirement. | — |
| 14 | Who verifies | Anyone with the `site_safety_officer` or `hse_manager` role at the site (the separate `verifier` role and the `site_head` no longer do, owner decisions of 4 Dec 2026) who is neither the owner nor the completer (server returns 403 otherwise). | — |
| 15 | Pilot site and budget | Not decided. No paid service is enabled in 2.0 (push is Web Push/VAPID, free; email through the company SMTP). | — |

## Decisions made while building

- **Industries are first-class.** `industry_profiles` (the same 23 codes as the SafeWorks India library) seed a site's categories, inspection templates, default areas and library links. `POST /admin/sites/{id}/setup {industryCode}` is the 3-step site set-up.
- **Commands, not rows.** The phone never writes a status; it queues commands (`observation.create`, `observation.triage`, `action.complete`, `inspection_run.submit` …) with a `commandId`; the server applies them idempotently and both REST and sync paths call the same workflow functions.
- **Text first, photos after.** A report syncs without its photos; media rows start `pending`, bytes follow through `PUT /media/{clientUuid}` with a SHA-256 taken on the phone; the server records `hash_match`.
- **Inspection reports are locked HTML, printed to PDF by the browser.** Server-side PDF with Tamil/Kannada shaping needs a browser engine the free hosts cannot run; a self-contained HTML snapshot (photos beside items, signatures, times, GPS, template version) stored as media is immutable and prints to PDF correctly in every script. Labelled a design decision.
- **Web Push, not FCM.** Free, no Google account, works in the installed PWA and Chrome; the Android wrapper gets in-app notifications and email until FCM is added (needs a Firebase project — the owner's decision).
- **Fresh 2.0 schema; 1.x archived, not dropped.** A database with 1.x tables is moved into schema `v1_archive` on first start. Nothing is deleted.
- **MFA** (TOTP) is required for `admin`, `hse_manager`, `site_head` by default (`OrgSettings.mfaRequiredRoles`); officers can be added by the admin. Enrolment happens at first sign-in.
- **Statutory timers are configuration only in 2.0.** `rule_sets` and `timer_rules` are seeded with their status labels and shown in the admin console; incidents (Phase 2) will start clocks from them. Phase 1 "escalate" records `learned_at` and the paper procedure.
- **Signed links, never tokens in URLs.** Pages that open in a new browser tab (QR posters, inspection reports) cannot send the bearer header, and a token in a URL leaks through history, logs and `Referer`. The client asks for a 5-minute link (`POST …/poster-link`, `POST …/report-link`); the ticket is HMAC-signed with `FILE_SIGNING_SECRET`, bound to the record and the user, scope-checked and audited when issued and re-checked when opened (`GET /api/v1/links/…`). There is no `access_token` parameter.
- **The console may send back what it loaded.** Admin edit bodies ignore the record's own read-only fields (`id`, `version`, timestamps and the few listed in API.md) but still refuse any other unknown key, so a typo fails loudly while "load → edit → save" stays simple. CSV imports travel as JSON `{csv}`.

## Decisions for the environmental pilot and the standards register (2 Dec 2026)

- **No new roles yet.** A plant operator is any site user an officer assigns to the plant; "environmental officer" is the existing officer-and-above group. A separate environmental-officer role is an owner decision (it changes who may triage safety reports).
- **Every plant has a named owner.** Automatic exceptions (exceedance, missed sample) need someone to go to without a person choosing at the time.
- **A limit is never a number in code.** It is a condition row of a recorded approval, confirmed by a second person, selected by the sampling date. A result with no effective condition is "not judged", never a pass.
- **A plan line points at the approval series and condition number,** not at one revision, so a revised consent applies from its own effective date without rewriting the plan.
- **Volumes and results are append-only.** A correction supersedes the earlier row; a resample is a second result linked to the first. Reports read the current rows; submitted reports are frozen copies.
- **Closure is a review, not a status change by the owner:** safety officer or site head, not the owner or investigator, after verified actions and (for an exceedance) a passing resample.
- **Standards are references.** Code, edition, amendment, status and a catalogue link; never the text. Seeded editions are Unverified and cannot be adopted until a named reviewer verifies them. Controls are written in the site's own words against a clause number.
- **Evidence links carry no copy of the record.** They hold type, id, label and date; opening a linked record goes through that record's own permission check, so confidential records stay protected.
- **Language packs for these screens are separate files** (`env.<lang>.json`) merged into the shared pack, so site reviewers get one file per language to check.
- **STP/ETP entry is online-only for now.** Putting it on the offline command queue is the next usability step for operators.

## Decisions for the due list and reminders (3 Dec 2026)

- **The due list is computed, not stored.** It reads the registers each time, so it cannot disagree with them and nothing has to be ticked off: an item disappears when the work is recorded where it belongs.
- **Only what was sent is stored,** keyed by kind, record, person, stage and due date. That makes the daily job safe to run twice and gives a new cycle (the next examination, the next review) its own reminders.
- **Two stages, soon and overdue,** each sent once; overdue repeats only if the rule says so. Reminders use the existing in-app notification with the existing daily push limit.
- **Lead times are organisation settings with defaults in code,** changed by the HSE manager and audited. They are never legal deadlines; a legal date belongs on the approval's condition.
- **Recipients are the people already responsible in each register** (responsible person, coordinator, officers, custodian). Officers are added to a named person's item only once it is late.
- **Health examinations keep their privacy on this list too:** the custodian's item names the person, the person's item names only the programme, and neither appears on an officer's, site head's or auditor's list.
- **Registers that already notified are left alone** (action due dates, inspections, permits, investigation clocks), so nobody gets two reminders for one thing.

## Decisions for occupational-health records (3 Dec 2026)

- **Access follows a named appointment, not a role.** A site head or HSE manager names the health custodian for a site and can end the appointment. Nobody can name themselves. The `admin` role gives no access and cannot name anyone, so IT administration never reaches medical records.
- **The employer's view is fitness, not medicine.** Supervisors, officers, verifiers, site heads and auditors see the result, the restriction in work terms and the next due date. Findings, advice, reports and exposure values go to the custodian and the person concerned only.
- **Sensitive content is encrypted at rest** with the existing field key, and every read is audited as `view_sensitive`, including a person reading their own.
- **The audit trail and notifications carry no medical content:** only that a result exists, whether it restricts work, and for officers the work restriction itself.
- **A person outside the three circles gets 404,** not 403, so the reply does not confirm that a record exists.
- **"Fit" and a restriction cannot be combined;** every other result must say what the person must not do. The form tells the custodian not to write a diagnosis in the restriction.
- **Corrections are new records.** The corrected one stays and points to its successor. Exposure measurements are voided with a reason.
- **Health records are not evidence-link types,** so they cannot enter an evidence pack. There is no export of clinical data.
- **A custodian does not record their own examination or exposure.**
- **Subjects are site users,** as for competencies. People without a login are not covered yet.
- **The API lives at `/health-records`** because `/health` is the server's liveness check; a test caught the clash.
- **No interval, limit or legal statement is built in.** Privacy notice, retention and erasure need a named legal reviewer.

## Decisions for emergency plans and drills (3 Dec 2026)

- **Plans and contacts follow the rule already used for emergency instructions:** an officer writes, a site head who did not write approves, and the site sees only the approved revision. The earlier revision stays in force until then.
- **The contact list is one approved document,** replaced as a whole, so nobody reads a half-updated list.
- **A drill names the plan revision it exercised.** A later revision of the plan does not change what an earlier drill tested.
- **Accountability is two numbers and an explanation:** people expected, people accounted for, and for any shortfall who was missing and how each was found. The record is refused without it.
- **Attendance names are personal data.** They are shown to the coordinator and the register roles. A worker sees the drill and whether they themselves are listed. The CSV export carries counts, not names.
- **Findings are gaps or things that worked well.** Only a gap takes a corrective action, and it goes into the shared action register as `drill_finding`.
- **Closure is independent:** a safety officer or site head who neither coordinated nor recorded the drill, after every gap has an action and every action is verified.
- **No drill frequency is built in.** The site decides; each plan shows when it was last exercised.
- **The pages are not for use during an emergency** and say so; the short approved emergency instructions on report forms are unchanged.

## Decisions for water, waste, trees and ESG (2 Dec 2026)

- **Totals are computed, never stored.** A water volume, a waste stock, a tree count and a survival rate are added up from their entries on every read. A late or voided entry therefore changes the figure by itself, and the only stored totals are the frozen versions of an approved ESG period.
- **A register meter needs a starting reading** before its first reading and after a replacement, reset or estimate. That one rule covers meter replacement and reset and stops an estimated gap from being counted twice.
- **A reading is attributed to the day it was taken.** A period is complete for a register meter only with a reading on its last day; otherwise the balance says so and the ESG figure stays missing. The owner may later allow a tolerance.
- **Recycled water is a separate line.** Reuse comes from the treatment plants' daily volumes and is shown beside fresh withdrawal, never inside it.
- **Wrong entries are voided, not edited,** by an officer with a reason, for water readings and waste generation.
- **A waste dispatch is settled only by the facility's receipt.** A different quantity needs a reason and a second person. Until then a dispatched total counts as an estimate.
- **A replacement tree is a new tree in a replacement batch** that points to the tree it replaces. Survival is always "alive of those planted in the batch", so replanting cannot raise it. A moved tree keeps its record.
- **An ESG figure is missing rather than partial** when its sources are incomplete. It never shows a number that leaves a meter out.
- **Three people per period:** owner, named reviewer, approving site head. The reviewer is any site user named on the period, not a new role.
- **A restatement reopens the period and becomes the next version.** Earlier versions are never changed; each keeps its definitions and its source entries. A restatement that changes no figure is refused.
- **Framework mappings are free text** and stay unverified. No emission factor, legal limit or carbon method is built in.

## Decisions for chemicals, spills and management of change (2 Dec 2026)

- **Stock is never typed.** It is the sum of receipts, issues, transfers, disposals and corrections, so the figure can always be explained.
- **Hazard classes are labels a person ticks from the supplier's SDS.** The software does not classify chemicals and holds no compatibility table, exposure limit or legal threshold.
- **Storage compatibility is the site's own rule:** a pair of hazard classes with the procedure it comes from, approved by a second person. It is enforced on every receipt and transfer, and again in the storage review of a change request.
- **A new chemical is a chemical record in the state "proposed",** created by its change request. That lets the SDS be recorded and approved before the decision, while every movement is refused until a site head approves the change.
- **Reviews belong to named people, one per topic.** Five topics are mandatory for a chemical. The request shows the site's own consent conditions, permit procedures, competencies and emergency instructions instead of copying them.
- **A spill record keeps the reporter's words** and adds the identified chemical beside them. Any worker can report without knowing the chemical.
- **Samples and clean-up waste are on the spill record,** each with a result or a disposal receipt that closure waits for. Waste manifests as a register of their own come with scenario H.
- **Spill closure is independent:** a safety officer or site head who neither reported nor investigated it, as for environmental exceptions.
- **No new role.** Receipts and issues use the action-owner role (supervisors and storekeepers); disposals and corrections are the officer's. The owner decides whether a storekeeper role is wanted.

## Decisions for audits, management review and standards transition (2 Dec 2026)

- **An audit copies its editions and clauses when it is planned.** History then needs no special handling: retiring an edition or adopting a new one cannot touch an earlier audit, its findings or its report.
- **Independence is checked against the controls in scope:** the lead auditor may not own or review any of them, and may not own a finding of their own audit.
- **The lead auditor is any site user,** not a new role, and works from the field app. Auditor-role accounts stay read-only.
- **A finding is closed by the lead auditor or a site head, never its owner,** and only after every corrective action has been independently verified in the shared action register.
- **Management review inputs are computed, not typed,** and frozen when the chair approves. What SafeWorks does not hold (objectives, committee minutes, training coverage) is named on the page instead of being left blank.
- **A gap review is opened by the adoption itself,** so a site cannot record a revised standard without owners and a date for every existing control.
- **The evidence pack is server-rendered HTML that prints to PDF,** like the inspection report. It lists records by number and date and never copies report text, reporter identity, witness or health content.

## Decisions for consent renewals (2 Dec 2026)

- **"Granted" is not a status someone picks.** It is a link to a later, confirmed revision of the approval. That reuses the second-person confirmation already required before any result is judged, so a grant cannot exist without the authority's document.
- **No renewal deadline is built in.** `submit_by` is the site's own target. Statutory lead times vary by state and approval and are not encoded.
- **Nothing is assumed about validity after expiry.** A result sampled after the expiry date and before a confirmed revision covers it is "not judged". Whether an expired consent with a pending renewal counts as valid is for the legal reviewer.
- **The responsible person can read their renewal and mark its steps done** without being an officer; recording submission, acknowledgement and decision stays with officers.
- **Submission history is keyed by approval series and condition number,** so a yearly return recorded under revision 2 is visible when an auditor opens revision 1.

## Decisions for fire equipment and impairments (2 Dec 2026)

- **Fire equipment is equipment.** The nine new classes live in `assets`, so the approved-interval and certificate-history workflow already built for examinations applies without a second register.
- **The block is the site's rule, not ours.** `blockedByFireImpairment` is a field of the approved permit template, off by default; nothing treats a category name such as "hot work" specially.
- **An impairment blocks from the moment it is reported** and until the authorised return to service. Authorising the interim measures or recording a test does not lift it.
- **Running work is not stopped by software.** The impairment lists affected live jobs and notifies their supervisors; suspension stays an authorised human act. Whether to suspend automatically is an open owner decision.
- **Everyone at the site may see an open impairment and its interim measures;** which jobs it touches and the test record stay with planners, supervisors, verifiers, officers and auditors.

## Decisions for 2.1 (observation reporting and report generation)

Asked for by the owner after comparing with a commercial safety-observation app: report and assign from the phone, open and department reports, close with remarks and a photo, user / department / site charts, one-click Excel.

- **Already in 2.0, kept as is:** one-tap reporting (offline), the officers' open-reports list (Reports → Site with a status filter), closing with a completion note plus a required after-photo, and independent verification (verifier ≠ owner ≠ completer). Workers still see only their own reports; the site list stays with officers and verifiers.
- **Departments are one company-wide list** (owner's choice), not per site. A person belongs to at most one. `actions.department_id` and `observations.reporter_department_id` are **snapshots** set by a database trigger when the owner (or the named reporter) is set, so history does not move when someone changes department. Anonymous and QR reports never get a department, so a small department can't narrow down an anonymous reporter.
- **Department members may read their department's actions** (list, detail, sync), not change them: only the owner completes, and verifiers/officers verify, as before.
- **"Report and assign" is for officers only** (no preference from the owner; this is the default that keeps triage): after an officer of the site submits a report, the success screen offers the normal triage sheet (risk score, owner, due date). It is the ordinary `triage` command queued behind the report, so it works offline and passes the same server checks. Workers still report in one tap and an officer triages.
- **Charts (`/insights`) are counts only, never names**, at three levels: me, department, site. Every signed-in user may see the site level for their own sites. Charts need a connection; reporting does not.
- **Excel without a new dependency:** `safeworks/xlsx.py` writes Office Open XML with the standard library (inline strings, so Tamil, Kannada and Hindi open correctly; real dates in India time). CSV stays available. Exports keep the hourly limit and the audit row.

## Decisions for the company hierarchy, site group, permit approvers, safety audits and dashboards (4 Dec 2026)

Asked for by the owner. His four answers: a department head sees the whole plant with a filter for the department; the head-office safety officer sees everything and changes nothing, the EHS Head can do anything; safety audits are a new, simple section beside the ISO-style internal audits; the first permit approval is the site in-charge or site manager on a construction site and the department head or plant head in a plant, named when the location or department is set up.

- **Existing roles were kept and renamed on screen, not replaced.** `hse_manager` is shown as EHS Head, `site_head` as Plant head / Project head, `site_safety_officer` as Safety officer. Four roles were added: `site_incharge`, `department_head`, `ho_safety_officer`, `ceo`. One label covers both kinds of location ("Site in-charge / Department in-charge") because a role is given per site and the site already knows whether it is a construction site or a plant.
- **Read-only is enforced once, on the server.** An account whose roles are all CEO, head-office safety officer or auditor is refused on every changing request before the route runs; only its own sign-in, preferences and sync are let through. Screens hide the buttons as well, but do not carry the rule.
- **The head-office safety officer sees reporter names, the CEO does not.** The first does the EHS Head's reading work; the second needs the picture, not the person. (Our choice; the owner did not say.)
- **A report is posted to the site group at the moment a safety officer accepts and assigns it** (`observations.shared_at`). Before that only the reporter and the safety team see it. The group reads and does not approve. It does not see the reporter's name.
- **The department responsible is stored on the action.** It follows the responsible person's own department unless the safety officer names another.
- **Closures are approved by safety officers only** (owner decision, 4 Dec 2026). The separate `verifier` role no longer approves the closure of an action, and no longer closes a spill, a drill or an environmental exception. The plant or project head no longer approves the closure of an action either (second owner decision the same day). Those who approve an action's closure: a safety officer of the location and the EHS Head; never the owner or the person who completed the work. A spill, a drill or an environmental exception is still closed by a safety officer or the plant or project head who did not report, investigate or coordinate it: that rule comes from the earlier decisions for those registers, and the owner confirmed on 4 Dec 2026 that it stays as it is. The `verifier` role still exists and still reads its site's records; nobody needs to be given it. A step in a reminder ladder that names "verifier" now reaches the safety officers, and the first reminder for a closure waiting too long goes to the safety officers; the last one goes to the plant or project head (who is told) and now also to the EHS Head (who can approve). The demo has a second safety officer at every site (`SO2-<site>`) so an independent officer is always available. Open for the owner: whether the `verifier` role should be removed from the list of roles.
- **Origin is officer-only and has three values**: general, safety walk, checklist. A worker's report is always general; the server refuses the others from anyone who is not a safety officer of that site.
- **Checklists are officer-only as a hard rule** on the server (safety officer, plant or project head, EHS Head). This changes earlier behaviour, where any assigned person could start one.
- **The first permit approval exists only where approvers are named for the location**, and is fixed on the permit when it is submitted, so naming approvers later does not change a permit already with the safety officer. Without named approvers the permit goes straight to the safety officer and the page says so.
- **Stopping running work is "suspend", cancelling is for a permit that has not started.** Isolations stay in place until the hand-back, as before. Both need a reason; the person's name is written into the event.
- **Safety audit points are not observations.** They live in their own tables until the EHS Head shares the audit; then each becomes an action (source `safety_audit_point`), so reminders, the after-photo and the closure approval are the existing ones. The auditor cannot be the responsible person for a point of their own audit.
- **"PDF" is the printed page.** The server writes CSV; the page prints with the period and the filters in its heading and the browser saves it as PDF. No PDF library was added: Indic scripts print correctly through the browser, and a new dependency needs the owner's approval.
- **One dashboard endpoint serves both dashboards.** Whoever holds an all-sites role gets every site; everyone else gets their own. In-charges and department heads get only observations already posted to the group.
- **Sign-in with a second factor is unchanged**: required for administrators, the EHS Head and plant or project heads by default. The CEO and head-office safety officer can be added in Settings.

## Decisions for the main administrator and site administrators (4 Dec 2026)

The owner asked for an admin panel where the main administrator has every site and plant, creates a site with its
locations and its number of employees, and gives a "next admin" access to one site or plant; nobody at one site sees
another, except the EHS Head and the CEO; a manager who works at several sites is added at each by that site.

- **A new role, `site_admin`, beside the existing `admin`** (migration 022). `admin` is the main administrator and is
  given for all sites; `site_admin` is given for one site, by the main administrator only. A site administrator cannot
  name another one and cannot change their own roles, so the role cannot spread or be raised from inside a site.
- **What a site administrator gives** is the site's own roles: worker, responsible person, verifier, safety officer,
  in-charge, department head, plant or project head. Never a company-wide role.
- **Role changes by a site administrator touch that site's rows only.** The earlier "replace all roles" would have
  wiped what the person holds elsewhere; it is now the main administrator's alone.
- **One person, one account.** A second account for an employee code or email that exists is refused; the site
  administrator adds the existing person by the exact code or email. Knowing the code is the proof that the person is
  theirs to add; a wrong code tells them nothing.
- **An account that opens another site, or the whole company, is not a site administrator's to reset.** Resetting a
  password or a second sign-in step is a way into the account, and so into the other site. The rule is the same for the
  name, the status, devices and enrolment codes. Such accounts are the main administrator's.
- **Seeing is by site.** People lists were already limited to the reader's sites; they now also show, of each person,
  only the roles held at those sites, and a role filter cannot reveal a role held elsewhere. The worker directory
  (people without a login) had no site at all and showed the whole company to every console user; it is now kept per
  site (`person_sites`). People entered before this change who have no login are listed under no site until the main
  administrator assigns them.
- **A site administrator takes no safety decision.** Like the main administrator they read the site's records; triage,
  closures, permits, audits, rule sets, the risk matrix and due-date rules are refused. They are kept out of the lists
  of people a record can be assigned to.
- **Second sign-in step.** Wherever the company's setting requires it of `admin`, it is required of `site_admin`.
- **"How many employees"** is read as the planned number for the site (`sites.worker_count`, set by the main
  administrator) shown beside the number added so far. It is information, not a limit: refusing to add the 151st worker
  would leave that worker unable to report a hazard.
- **Company-wide lists stay company-wide**: departments, contractors, categories, templates, rule sets, settings. The
  site set-up wizard switches categories and templates on for the company, so it stays with the main administrator.

Open with the owner (built as the safer reading, easy to change):

1. Should the planned number of employees ever block adding more people?
2. The owner named the EHS Head and the CEO as the only ones who see across sites. The head-office safety officer and
   auditors (both read-only) were left with their all-sites view, because removing it changes earlier decisions.
3. May a site administrator name a second administrator for the same site?
4. Departments and contractors per site instead of company-wide.

## Decisions for English only (4 Dec 2026)

The owner asked to keep everything in English for now.

- **One setting, `LANGUAGES`, default `en`.** It lists the languages people are offered, out of en, hi, ta, kn. The server reads it when it starts; the screens read the same list when they are built (`VITE_LANGUAGES`, passed by the Docker build argument `LANGUAGES`). `docker compose` passes one value to both.
- **Parked, not deleted.** The Hindi, Tamil and Kannada packs, the per-language fields in the database (`name_i18n` and the like) and each account's saved language stay as they are. `LANGUAGES=en,hi,ta,kn` and a rebuild offer them again.
- **While a language is not offered, nobody reads it.** Every text a person reads goes through one function on the server (`norm_lang`), so an account saved in Tamil, a browser asking for Tamil, a notification, an e-mail, a printed poster or a report all come out in English. The screens draw every language picker and every per-language editor from one list, and do not show a picker when the list has one entry: phone sign-in and settings, console sign-in, header and account sheet, organisation settings, the Languages page, people and user forms, the QR poster sheet and the QR report page (which no longer asks for a language first).
- **A choice that is not offered is saved as English**, not refused, so an older copy of the phone app that still sends one keeps working. Saving other preferences therefore replaces a parked account language with English; the person chooses again when languages come back.
- **Text typed by people is untouched.** A worker can still write a report in Tamil; the description is stored as written.
- **New work is written in English only** from here on. The other three packs will fall behind: a missing text falls back to English, so nothing breaks, and they need a translation pass before `LANGUAGES` is widened again.
- **Tests keep both sides covered.** Server tests run with all four languages on, plus `test_english_only.py` for the default. The browser suites skip their translated-screen blocks when the server offers English only and run them when it offers more; `english.cjs` checks whichever mode the preview was built in.

## Decisions for the four proven faults of the review (6 Dec 2026)

The owner's review of 6 December proved four faults by running them. The owner said "fix all four" and gave two rules.

- **The EHS Head issues no enrolment codes** (owner: "No accounts"). Whoever holds a code sets that account's password, so issuing one is the power to sign in as that person. Codes come from the main administrator (any account), a site administrator (an account of their own site) and safety officers or site heads (people below them at their own site). An account without any role is nobody's subordinate: only the two kinds of administrator issue a code for it.
- **Only the main administrator changes who must use the second sign-in step** (owner: "Main admin only"), and may take any role off the list, their own included. There is no floor under the list: a main administrator who removes a role has decided so, and the audit log records it. The EHS Head still saves the other company settings; the console sends the list back unchanged with every save, and that passes.
- **An anonymous reporter is not named in any log the app shows.** What they do on their own report (the report, its photos, their comments) is written with no account, no phone and no address, under the role "anonymous reporter". The fourth thing a reporter does, answering an officer's question, does not exist for an anonymous report: it cannot be returned to its reporter (an earlier rule, now covered by a test). Rows written before this change cannot be rewritten, because the hash chain covers the actor, so they are masked when read, and a search of the log by person does not find them. The notices log does not name the reporter as the one who was told the result. An officer who reports anonymously is no longer left out of the "new report" and stop-work notices of their own site: being the only officer who was not told said who it was.
- **The phone's time limit counts silence, not the whole request**: 60 seconds for a send, 90 for a pull. A long answer on a slow line is not cut off while it is still arriving. A send that ran out of time is tried again with fewer reports in one request (50, then 12, 3, 1), so a slow line still gets each report through.
- **A report marked "sending" whose request is gone is sent again** 75 seconds after it was handed to the network, or at once on "Sync now". Sending twice is safe: the server answers a command it already has with the record it made the first time. The 75 seconds keep two open tabs from sending the same report at the same moment.
- **Unfinished work keeps its photos.** The photos, voice notes and signatures of an unfinished report or check-list round are kept on the phone beside the draft, sealed like the rest. One that cannot be read back is left out and the form says so; on a full phone the words are kept even when a new photo cannot be.

Open with the owner:

1. Inside the database an anonymous report can still be tied to its reporter by someone who reads the database directly: the phone's id on the report, who uploaded the photo, the sync command, the notice that told the reporter the result. The app shows none of these. Making the database itself blind means either the reporter is no longer told the result, or every such tie moves inside the encrypted seal.
2. At a small site, the time of a report beside who was signed in then can still narrow down who reported. Software cannot remove that; the privacy notice can say it.
3. Should an enrolment code be refused for an account that has already signed in, and should the holder be told when one is issued? Not built: no rule was given.

## Decisions for the next four findings of the review (7 Dec 2026)

The owner said "fix next four": the review's findings five to eight. No new rule was given, so each fix takes the smallest step that follows from rules already written; what is the owner's to decide is listed at the end.

- **A reminder belongs to the due date it was counted from.** The ladder itself is unchanged: who is told, and how long before or after the due date. What changed is the memory of "already sent". It was kept per action and step, so an action whose due date moved (an approved date change, or a closure found not effective, which sets a fresh due date) was never reminded or escalated again. It is now kept per action, step and due date. For a new due date, a step whose time had already passed when the date was set is not sent late: an owner given two more days is not told "7 days left". Every later step fires as it does for a new action. A rejected request changes nothing. A mark written by the earlier build still counts for the due date of its own time, so nobody is told twice on the day of the update.
- **"Learned at" is the phone's own "now".** The phone's triage sheet put the UTC clock time into a box the browser reads as local time, so a suggestion left untouched was saved 5 h 30 min early in India. It now suggests the phone's local time, like the due-date box beside it. A time the officer types was always kept as typed. Nothing else about incidents changed: the time is only recorded, and the notice rules with their status labels stay as configured.
- **The QR form never drops a report by itself.** A report leaves the phone when the server has it and every photo, or when the person removes it.
  - "Too many reports" (the hourly limit of a poster or of a connection, or the general request limit): the report stays. The server's answer now says when it can be sent again (`details.retryAfterSeconds` and the `Retry-After` header; for the QR limits, until the counter that refused it starts again, read from the counter itself) and the screen shows that time. A refused report is not counted against the limit.
  - A refusal that waiting will not change (the poster was withdrawn, the form was not accepted, the request was too large): the report stays, shown as "Not sent" with the server's reason and what the person wrote, until the person removes it. It no longer gets the "saved" tick.
  - Photos: the upload links are kept with the report, so photos go up after a failed try or a closed page. A link that has run out (they last an hour) is asked for again by sending the same report; the server answers with the same case and makes no second report.
  - A danger-now report that has not reached the server says "Nobody has been alerted yet" and repeats the site's emergency instructions, because the alert to the site head starts only when the server has the report.
  - Not changed: the limits themselves, and that the form sends only while its page is open.
- **A backup names its key, and a restore does not start the app on the wrong one.** Phone numbers, second sign-in secrets, QR reporter contacts, health records, investigation notes and who made an anonymous report are encrypted inside the database with `FIELD_ENCRYPTION_KEY`. A backup restored on a server with another key reported "Done" and then locked out everyone who uses the second sign-in step, lost the contacts, and no longer showed a worker their own anonymous reports.
  - `backup.sh` writes the id of the key beside each dump (a keyed hash cut to 16 digits: it names the key and gives nothing of it away) and keeps the key itself, with the link-signing secret, in a keys file in a folder of its own: written once per key, readable by root only, never deleted by the script.
  - `restore.sh` checks the key before it replaces anything, against the id beside the dump, and again afterwards against the restored values themselves. `--keys` takes the keys file of the server the backup came from and puts its values into this server's settings; the settings as they were are kept beside the file. If the key does not fit before the restore, nothing is changed. If that is found only afterwards (a backup without an id), the app is left stopped: started on the wrong key it could not read the old values, would write new ones the right key cannot read, and the mask over older audit rows of anonymous reports compares a keyed hash, so it would stop matching.
  - The keys file is as sensitive as the data. With a dump and the keys file everything can be read, which is why the script keeps it apart from the dumps and the guide says to copy it once to a different safe place.

Open with the owner:

1. Who keeps the copy of the keys file, and where (a password manager, or a sealed drive in the safe). It belongs with the earlier open point "who keeps the off-site backup copy", and it must not be the same place.
2. The limit of 10 QR reports an hour for one connection counts everyone on a site's shared internet connection as one sender. A report over the limit now waits instead of vanishing, but at a busy site it waits until the limit's hour is over, a danger-now report included (the screen then says that nobody has been alerted yet). `QR_PER_IP_HOUR` is a setting; the number is a choice between protection from abuse and delay.
3. An incident raised on the phone before this fix, with the suggested time left untouched, carries a "Learned at" 5 h 30 min early. Such a record cannot be told from one whose time an officer typed, so the software does not correct any. The pilot data is synthetic; a real record made that way would need correcting by hand.
4. After an approved date change an action keeps the escalation level it had reached. The steps of the new date tell people again, but the level shown does not go down. Whether a new due date should clear it was not decided here.
