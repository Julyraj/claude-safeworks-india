# Changelog

## Portal — the next four findings of the review (branch `feature/ehs-environment-ims`, 7 Dec 2026, not released)
- **Fixed: a backup could not bring back its encrypted data on another server.** Phone numbers, second sign-in secrets, QR reporter contacts, health records, investigation notes and who made an anonymous report are encrypted with a key that was in no backup. A restore on a new server said "Done", and then nobody enrolled for the second sign-in step could sign in, the contacts were unreadable and a worker no longer saw their own anonymous reports. `deploy/backup.sh` now writes the id of the key beside each dump (`db-*.keyid`) and keeps the key itself once in a folder of its own (`/var/backups/safeworks-keys`, readable by root only). `deploy/restore.sh` checks the key before it replaces anything, takes the keys file with `--keys`, checks again against the restored data, and leaves SafeWorks stopped if the key does not fit. **To do once on a server that is already running:** after the next backup, copy the keys file to a safe place that is not where the data backups go (`docs/HOSTING.md` 4.4).
- **Fixed: the QR form deleted a report the server refused, and could lose its photos.** "Too many reports" (the hourly limit) and every other refusal removed the report from the phone, one of them under the "saved" tick; a photo whose upload failed once was never sent again. A report now leaves the phone only when the server has it and every photo, or when the person removes it. Over the limit it waits, and the screen says when it will be sent (the server's answer carries `details.retryAfterSeconds` and `Retry-After`). A refusal is shown as "Not sent" with the reason and what was written. Upload links are kept with the report and asked for again when they have run out. A danger-now report that has not reached the server says that nobody has been alerted yet and repeats the site's emergency instructions.
- **Fixed: reminders did not start again for a new due date.** A reminder step that had fired for the old date never fired again, so an action that was overdue and then got a new date (an approved date change, or a closure found not effective) ran up to its new date and past it in silence. A step now belongs to the due date it was counted from; a step whose time had already passed when the date was set is not sent late. The ladder's steps and timings are unchanged.
- **Fixed: "Learned at" of an incident raised on the phone was saved 5 h 30 min early** (India time) when the suggested time was left untouched. The sheet now suggests the phone's own time. Incidents raised that way before this fix keep the early time: they cannot be told from a time an officer typed (`DECISIONS.md`).
- Server tests: 122 (4 new: `test_reminders_start_again_for_a_new_due_date`, `test_request_limit_says_when_to_come_back` and two in `test_keycheck.py`; the QR test extended). New browser journeys `portal/e2e/qr.cjs` and `portal/e2e/triage.cjs`. New `server/scripts/keycheck.py`. `backup.sh` ends with exit code 2 when the data is backed up but the key is not. No database migration. The QR limits, the ladder's steps and every legal value are unchanged. Texts in English only.

## Portal — the four faults the review proved (branch `feature/ehs-environment-ims`, 7 Dec 2026, not released)
- **Fixed: an unfinished report with a photo broke the report form.** Coming back to it showed "Something went wrong", and Retry, Reload and going Home did not help: that phone could not file a report. Photos, voice notes and signatures of unfinished work are now kept beside the draft, for the quick report and for a check-list round. An unfinished report kept by the earlier build opens without its photo and says "A photo or recording from your unfinished work could not be kept. Please add it again."
- **Fixed: a report could stay on the phone as "Sending" for good.** If the phone dropped the page while a send was waiting for its answer, nothing ever sent the report again, and "Sync now" did nothing. It is now sent again 75 seconds after the lost try, or at once on "Sync now". Requests that hang are given up after 60 seconds of silence (90 for a pull) instead of blocking every later sync, and a send that ran out of time is tried again with fewer reports at a time. The server still ends with exactly one report.
- **Fixed: an anonymous report named its reporter in the audit log**, to the site's safety officer, the EHS Head and the auditor. The report, its photos and the reporter's comments are now logged as "Anonymous reporter" with no account, phone or address; older rows are shown the same way and a search by person does not find them. The notices log no longer names who was told the result.
- **Fixed: the EHS Head held two administrator powers that together opened the main administrator's account**: changing who must use the second sign-in step, and issuing an enrolment code for any account. The EHS Head now issues no enrolment codes, and only the main administrator changes who must use the second sign-in step (owner decisions, `DECISIONS.md`). Site administrators, officers and site heads issue codes as before; an account without any role gets one from an administrator only.
- Server tests: 118 (2 new: `test_anonymous_reporter_is_not_named_in_the_logs`, `test_c1_ehs_head_cannot_become_the_main_administrator`). New browser journeys `portal/e2e/phone.cjs` and `portal/e2e/anonymous.cjs`; three checks added to `site-admin.cjs`. No database migration. Texts in English only.

## Portal — stop-work alerts: one count on every screen (branch `feature/ehs-environment-ims`, 6 Dec 2026, not released)
- **Fixed: the console could say "0 · All clear" while the phone showed stop-work alerts waiting.** Three places each had their own idea of a critical alert (the console counted reports rated Extreme among the first 50, the phone counted reports raised as danger-now, the server repeated the alert for either). There is now one rule: an open report raised as danger-now or rated Extreme whose alert nobody has acknowledged. The console's "What needs attention" card, the list behind it, the phone's home card and its list, the alert that repeats and the digest line all use it.
- **A count that cannot be loaded is no longer shown as zero.** The card shows "—" and "Could not load this count. It is not known, not zero.", the page says which counts are missing, and the menu badge shows "!".
- **The list behind a card shows what the card counted.** A link from the attention board now starts from a clean register, so filters remembered from an earlier visit cannot turn "2 waiting" into an empty list. The filter is shown as a chip with "Show all reports".
- **Phone: a report rated Extreme (not raised as danger-now) now carries the stop-work banner and the Acknowledge button**, as it already did on the console.
- **Phone: a report older than 30 days that someone else closes, merges or discards now leaves the phone's lists at the next sync**, instead of staying "open" there until the next sign-in.
- New list filter `critical=unacked` (also on the CSV and XLSX exports). Server tests: 116 (2 new). New browser journey `portal/e2e/critical.cjs`. The alert's timing and escalation levels are unchanged. Texts in English only.

## Portal — charts over the dashboard tables (branch `feature/ehs-environment-ims`, 4 Dec 2026, not released)
- **Site dashboard and EHS Head dashboard**: one bar over each list, split into its parts with the count of each — observation points (new, open, overdue, waiting for closure approval, closed), permits (waiting, approved, at work, stopped, finished), checklists (in progress, failed, done) and audit points (open, closed). Over the table of sites, one bar a site: overdue, open and closed observations.
- **Console Dashboard**: bars over its three tables — median days to close for each risk band, reports raised and actions open (overdue and in time) for each department, and repeat findings.
- A split bar does the job of a pie chart and is easier to compare; the tables stay underneath, and the charts print with the page. Each part names itself on hover and on keyboard focus. Colours were checked for colour-blind readers in light and dark. No chart library, no server change. Texts in English only.

## Portal — main administrator and site administrators (branch `feature/ehs-environment-ims`, 4 Dec 2026, not released)
- **Site administrator**: a new role for one site or plant, named by the main administrator on the site's page. Adds and edits that site's people, logins, roles, locations, equipment and QR codes, and nothing at any other site. No company settings and no safety decisions.
- **Main administrator**: the existing administrator, now shown as such. The list of sites shows the employees added against the planned number, the locations and the site administrator of each.
- **People are seen by site**: lists show only the people of the reader's own sites and only the roles held there. The worker directory is now kept per site (migration 022). The EHS Head, the CEO, the head-office safety officer, auditors and the main administrator still read every site.
- **A person who works at several sites** keeps one account and is added at each site by that site's administrator with the exact employee code or email. An account that opens more than one site can be reset only by the main administrator.
- Demo logins `SADM-<site>`; server tests `test_site_admin.py`; browser journey `portal/e2e/site-admin.cjs`. Screens in English only.

## Portal — English only for now (branch `feature/ehs-environment-ims`, 4 Dec 2026, not released)
- **English only**: nobody is offered a language choice, and every screen, notification, e-mail, poster and report is in English, whatever language an account or a browser asks for. The QR report page opens the form at once.
- **Parked, not deleted**: Hindi, Tamil and Kannada stay in the repository behind one setting. `LANGUAGES=en,hi,ta,kn` (server setting and Docker build argument) offers them again.

## Portal — company hierarchy, site group, permit approvers, safety audits and dashboards (branch `feature/ehs-environment-ims`, 4 Dec 2026, not released)
- **Roles for the whole company**: site or department in-charge, department head or site manager, head-office safety officer and CEO, beside the safety officer, the plant or project head and the EHS Head. The CEO and the head-office safety officer see every site and can change nothing.
- **Site group**: a report is seen first by the safety officers of the same location. When one approves it and names the responsible person, the department and the due date, it is posted to the site group. The responsible person closes it; a safety officer approves the closure.
- **Where a point came from**: safety officers tag their points as general observation, safety walk or safety checklist, with a comment.
- **Checklists and inspections** are started and filled by safety officers only.
- **Permit approvers**: named when a site or department is set up. A permit goes to the head of the location or department first, then to the safety officer. Either can stop the work; the reason and the person are recorded.
- **Safety audits**: assigned by the EHS Head to a safety officer for a site and a date, kept apart from observations, reviewed once by the EHS Head and shared with the site with a responsible person and a due date for each point.
- **Closures are approved by safety officers only**: the separate Verifier role can no longer approve the closure of an action or close a spill, drill or environmental exception. The plant or project head no longer approves the closure of an action either. A safety officer of the location or the EHS Head does, and never the person who owns or completed the work. Spill, drill and exception records are still closed by a safety officer or the head who took no part. Every demo site has a second safety officer (`SO2-<site>`).
- **Dashboards**: a site dashboard and an EHS Head dashboard with filters for site, location, safety officer, open or closed and day, week, month or chosen dates; reports as CSV or a printed page.

## Portal — what is due, and reminders (branch `feature/ehs-environment-ims`, 3 Dec 2026, not released)
- **What is due**: one list worked out from the registers: expiring approvals, renewals, SDS and emergency plan reviews, planned drills, fire systems to restore, waste dispatches without a receipt, water meters without a reading and health examinations. An item leaves when the work is recorded.
- **Reminders**: a morning job tells each responsible person once when an item comes due and once when it is overdue, and again while overdue if the rule repeats. Health reminders go to the person and the custodian only.
- **Rules**: the HSE manager sets how early each reminder starts and how often it repeats. None is a legal deadline.

## Portal — occupational-health records with restricted access (branch `feature/ehs-environment-ims`, 3 Dec 2026, not released)
- **Health custodian**: named for a site by a site head or HSE manager, never by themselves; an administrator role gives no access.
- **Programmes and fitness register**: the site's own programmes and intervals, approved by a second person; supervisors and officers see who is fit, any restriction in work terms and the next due date.
- **Examinations and exposure measurements**: recorded by the custodian; findings, reports and measured values are encrypted, readable only by the custodian and the person concerned, and every read is logged. Corrections keep the earlier record.
- **My health records**: each person sees and downloads their own results, reports and exposure measurements.

## Portal — emergency plans, contacts and drills (branch `feature/ehs-environment-ims`, 3 Dec 2026, not released)
- **Emergency plans**: revisions with steps, roles, assembly point and document, approved by a site head who did not write them; every worker can open the approved revision.
- **Emergency contacts**: one approved list per site with tap-to-call numbers.
- **Drills**: planned against an approved plan with a named coordinator; recorded with attendance and a headcount that must explain anyone not accounted for; findings, corrective actions in the shared register, a review, and closure by someone who did not run the drill. A worker sees their own attendance, not the list of names.

## Portal — water balance, waste register, tree register and ESG figures (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **Water meters and balance**: borewells, purchased supply, consumption points, discharge points and tanks; readings with starting reading, rollover, labelled estimates and voids; a balance for any period that keeps recycled water apart from fresh withdrawal and names incomplete meters.
- **Waste register**: streams, what was generated, dispatches with their manifest followed to the facility's receipt; more cannot leave than is stored; a short receipt is explained and accepted by a second person.
- **Tree register**: batches, bulk import, inspections and care, moves that keep the history, deaths, removals approved by a site head, replacements in their own batch; stock reconciliation and survival per batch that replanting cannot raise.
- **ESG figures**: metrics with definition, boundary and method; figures added up from the records or entered with a source; a named reviewer who can follow each figure to its entries; approval by a third person; frozen versions and restatements.

## Portal — chemicals, spills and management of change (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **Chemical register**: identity, hazard classes, stock per area as the sum of receipts, issues, transfers, disposals and corrections, and a safety data sheet that a second person approves before workers see it. Every worker can look a chemical up and open its SDS.
- **Storage rules**: the site's own pairs of hazard classes that must not share an area, approved by a site head; a receipt or transfer that breaks one is refused and names the rule.
- **Change requests**: a new chemical, equipment, process, contractor or plant modification is reviewed topic by topic by named people and decided by a site head who did not propose it. A new chemical cannot be received before approval.
- **Spills and releases**: any worker reports at once; the record ties the chemical, area, drain, investigation, samples, clean-up waste and its disposal receipt together and is closed by someone who neither reported nor investigated it.

## Portal — audits, management review and standards transition (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **Internal audits**: programme, independent lead auditor, what was sampled per control, findings with objective evidence, close-out meeting and an approved, frozen report. The audit keeps the standard editions it was carried out against.
- **Findings**: the owner's correction and cause, corrective actions in the shared action register, closure by the lead auditor or a site head and never the owner, reopening.
- **Management review**: inputs read from the records for the period, decisions with owner and date, approval by the chair, follow-up, and open decisions carried into the next review.
- **Revised standard**: adopting a new edition opens a gap review with one line per existing control, each with its owner and a date.
- **Evidence pack**: one page per site with references, approvals, controls and their evidence index, audits, findings, actions, decisions and gap reviews, by number and date only.

## Portal — consent renewals (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **Renewal file** for each approval: preparation steps with a named responsible person, submission and acknowledgement each with its document, then grant, refusal or withdrawal.
- **A grant needs the authority's document**: it points at a new revision of the approval that an officer recorded and a different site head confirmed. Until then the renewal stays pending. The earlier revision, its conditions and its document stay retrievable.
- **Register** shows days to expiry and the state of any renewal; **sent under a condition** records each return or report with its document, across revisions.

## Portal — fire equipment and impairments (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **Fire equipment** joins the equipment register: hydrants, hose reels, alarms, detectors, sprinklers, pumps, emergency lights, exits and assembly points, with the existing inspection intervals and certificate history, and a fire-equipment view with availability and due dates.
- **Impairments**: report a fire system out of service for areas or the whole site with interim measures; a second person authorises them; a restoration test with its record; a site head who did not test it authorises the return to service.
- **Permit block**: an approved permit rule can say that the work is blocked while a fire system is impaired in its area. Authorisation, start and shift handover are then refused with the impairment's number, in the user's language. Supervisors see a warning on the permits page and are notified.

## Portal — environmental pilot and standards register (branch `feature/ehs-environment-ims`, 2 Dec 2026, not released)
- **STP / ETP**: plants with sampling points and assigned operators; an approved monitoring plan; shift log with handover acceptance; daily volumes that keep zero, estimated and missing apart; results from operator, instrument or laboratory with chain of custody and the laboratory report.
- **Judged against the right limit**: a result is validated by a second person and judged by the confirmed consent condition in force on its sampling date. The result page shows the limit, its source and the management-system control the monitoring serves.
- **Exceptions**: an exceedance, a missed sample or a reported plant event opens a case for the plant's named owner; investigation, corrective action in the shared action register, a linked resample and an independent closure review. The original result is never changed.
- **Monthly plant report**: volumes, water balance over complete days, parameter statistics with limit sources, every exception of the month; submitted copies are frozen revisions.
- **Consents and licences**: approvals with individual conditions, the authority's document, second-person confirmation and revision history.
- **Standards and evidence**: references with editions (seeded Unverified), site adoption, clause-to-evidence controls, automatic and manual evidence links, independent reviews, an evidence-index export.
- **Fixes**: text files are checked out with LF everywhere (`.gitattributes`), so the preview container starts from a Windows clone; `portal/compose.test.yaml` runs the backend tests in Docker.

## UI version 2 (branch `v2-ui-redesign`; version 1 stays on `main-d2jizp`)
- New look for the phone app, console and website library, after shadcn/ui and shadcn-admin: neutral surfaces, Inter font, thin borders, soft focus ring; hi-vis yellow kept for the main action on the phone. All colours WCAG AA in both themes. See `portal/docs/UI-V2.md` for sources and before/after screenshots.
- Console: light grouped sidebar and a Ctrl+K / ⌘K command menu (open any page, or paste a case number). New plan case EHS-ADM-291.
- Phone: light top bar, Material-style active pill in the bottom bar, cleaner home screen.

## Portal 2.1 — departments, charts and Excel reports (draft, not released)
- **Departments**: one company-wide list in the admin console (People & contractors → Departments), a department on each user (also in the user CSV import as `department`), and a *By department* table on the dashboard. An action records its owner's department when assigned; named reports record the reporter's. Anonymous and QR reports never count towards a department.
- **Field app → Actions → Department**: everything assigned to your department (read-only unless it is yours). Works from the offline copy and refreshes from the server when online.
- **Field app → Charts** (More → Charts): Mine / Department / Site, for the last 30, 90 or 365 days: reports, hazards, good practice, open and overdue actions, closed-on-time %, a trend chart, and breakdowns by type, risk, category and status; Site adds the department table. Counts only, never names.
- **Report and assign**: after an officer submits a report, *Score risk and assign owner now* opens the triage sheet at once (works offline).
- **Excel**: every register exports as `.xlsx` as well as CSV, and **Full report (Excel)** (dashboard and the phone's Charts page, officers) gives one workbook with a Summary, Reports, Actions and Departments sheet. No new library.
- **Fixes from the QA test plan** (`portal/docs/TEST-PLAN.md`, results in `TEST-RESULTS.md`): a report dated in the future keeps the received time; category and "what you did" (fixed on the spot) are checked on the server; exports limited to officers, site heads, HSE managers, admins and auditors for their own sites; CSV exports guard against spreadsheet formulas; dashboard dates entered the wrong way round are swapped; auditors are read-only in the phone app too; a site needs a name; emails are checked properly; console menus match the server for Notifications log and Health; every phone-app page now opens offline, also ones never opened before. From the second run (F14–F26): Extreme-risk reminders ignore quiet hours and the daily push limit; digest emails show real text; the triage-overdue reminder opens Reports → Triage; auditor accounts always have an expiry (CSV: 30 days); required category details, contractor emails, phone numbers, future-only new due dates and checklist answers are checked on the server; "Danger now" is not offered on good-practice reports; Charts explain when they are offline or out of date; the console case-number jump works from the same register and clears old filters; and work saved offline is sent as soon as the app reopens with signal.
- **Detailed QA pass** (`portal/docs/QA-DETAILED.md`): fixed MFA re-enrolment with only the password, officers issuing sign-in codes for site heads, lists showing sites where the user only reports, photo overwrite by viewers, an export site-check bypass, reversed-date gaps in Charts and the Excel report, and low-contrast amber/orange text (WCAG AA now passes on 37 screens). `cryptography` upgraded to 50.0.0 (13 known vulnerabilities). Added a Permissions-Policy header. 7 new security tests (70 server tests).
- **Language**: English is the default everywhere (the browser's own language is no longer used, and every demo user starts in English). Each person picks Hindi, Tamil or Kannada in the phone app's Settings → Language or in the console's account panel (name, top right) → Language; the choice is saved on the account, so the phone app, emails and notifications follow it. Pickers show each language in its own script with the English name (e.g. தமிழ் · Tamil).
- Database migration `003_departments.sql` (new table, three columns, two triggers; nothing dropped). Demo seed adds five departments. 28 new server tests (63 in total). The QA plan (767 cases) passes 755 of 769 automatically (API, timed jobs, 120 screen cases in `portal/e2e/ui_plan.cjs` and the 84-step browser run); the other 14 need a phone, microphone or manual steps (reasons in `TEST-RESULTS.md`).

## Portal 2.0 — rebuilt to the Portal Build Brief
- **New database schema** (52 tables) for one company with many sites: per-site roles, industries, risk matrices with versions, rule sets with status labels, areas, assets, QR codes, people and contractors, observations with anonymous reporter seals, media with SHA-256 checks, triage decisions, actions with events and requests, versioned inspection templates and runs, notifications, escalations, privacy notices and requests, retention policies and legal holds, hash-chained audit log. Portal 1.x tables are moved to schema `v1_archive`; nothing is dropped.
- **Field app** (installable web app + Android): one-screen quick report (type → photo → submit) that works offline with an outbox, photos uploaded after the text with a hash check, anonymous option, "Needs you now" home, triage sheet with a tap-to-set 5×5 matrix and a pre-filled action, complete with after-photo, side-by-side verification, inspections with fail follow-up and signature, notifications, Web Push alerts on the installed web app, English/Hindi/Tamil/Kannada.
- **QR form without login** at `/q/<token>`: report in four languages with a photo, case number and a status link; rate-limited.
- **Admin console** at `/admin/`: MFA (TOTP) for admin, HSE manager and site head; dashboard and attention board; observation, action and inspection registers with sorting, filters and CSV export; 3-step site set-up by industry with a QR poster per area; areas, equipment, QR codes, people, contractors, users (CSV import, enrolment codes), categories, risk matrix, due dates and reminder ladders, rule sets (a draft rule can't be enabled without a named reviewer), template builder (approver ≠ author), languages, audit log with chain verification, notifications log, privacy, retention dry run and legal holds, settings, health.
- **Workflow rules on the server**: site scope (out of scope = 404), verifier ≠ owner ≠ completer, extreme band needs an interim control and fires a stop-work alert, approved disputes reassign, inspection submit blocked while a failed item has no action, closure notices to the reporter (also anonymous), reminder ladder and escalations, quiet hours and a daily push cap.
- **Signed links** for posters and inspection reports opened in a new tab: 5-minute HMAC-signed, bound to the record and the user, scope-checked when issued and when opened, audited. Bearer tokens never go into a URL.
- Tests: 35 server tests (photos on disk and in the database), TypeScript typecheck and build, and a Playwright end-to-end run against the real server (field app at 390×844, console at 1280×800). Docker image, Render Blueprint, one-command installer (adds `FIELD_ENCRYPTION_KEY`) and CI updated for 2.0; Android releases `portal-v2.0.N`.

## Library 4.0 — industry-first (27 Oct 2026)
- New home: search plus **23 industry tiles** (names in Hindi, Tamil and Kannada). Each industry hub lists its hazards, PPE, statutory duties, regulations, procedures, checklists, toolbox talks, portal categories and KPIs.
- **181 task packs** (5–8 per industry): rules → procedures → live checklist → permits → toolbox talk → official documents for one job, printable to PDF, with copy link and *My packs*.
- New content: 57 procedures (now **117**), 57 checklists (now **107**) and 57 toolbox talks (now **96**). Totals: **123 regulations, 396 official documents**. Uncertain numbers carry "(verify)".
- Command palette (`/`, Ctrl/Cmd+K), keyboard shortcuts (`?`, `g h/i/r/c`), risk matrix and deadline calculators, checklist runner with Undo, skeleton loading, error cards, empty states, dark mode, phone bottom bar and desktop rail. One design-token palette shared with the portal (`design/tokens.css`). Every older link still works.

## 3.3 — 2026-10-25 — official documents
- New **Document downloads** view: 396 official documents for all 123 regulations (149 direct PDFs), from India Code, central ministries, Karnataka and Tamil Nadu departments, BIS, eCFR/govinfo, legislation.gov.uk, EUR-Lex and the standards publishers. Filter by jurisdiction, access and type, or search.
- Every regulation card now lists its **Official documents**: Download PDF / Open page, labelled Free, Free · login (e.g. BIS free download after registering) or Paid (e.g. ISO, NFPA, ASME), with an Internet Archive copy as a fallback.
- Links rather than copies: Indian Acts and BIS/ISO standards are copyrighted, and a link always gives the current amended text. Documents that may be shared (Gazette rules, US public-domain, UK open licence) can also be hosted in `files/` — see `files/README.md`.
- Weekly link check (GitHub Actions) opens an issue when an official link breaks.
- `CONTENT-REVIEW.md` lists about 30 places where the library text may be out of date (e.g. NBC 2016 → SP 7:2026, Tamil Nadu Fire and Rescue Services Act 2025, IS 15298 Part 2:2024), to verify and update.

## Portal 1.1 — 2026-10-24 — server rewritten in Python
- The portal server (`portal/server/`) is now Python 3.12: FastAPI, asyncpg and uvicorn. The old TypeScript server is removed.
- Same web addresses, request and response formats, database tables and password format. The website, the admin console and the installed Android app work unchanged, and an existing database and existing logins carry over.
- Tests are now pytest: the same 12 workflow and permission tests (run with photos on disk and in the database) plus 5 HTTP-layer tests. The load test is `scripts/loadtest.py`; it can drive users from several processes (`PROCS`) and reports when the test machine itself is the bottleneck.
- Docker image: Python runtime; Node is used only to build the screens. `WEB_CONCURRENCY` sets the number of API processes.
- Responses carry a `Server-Timing` header; slow API requests are logged (`SLOW_MS`).
- Uploads over 14 MB are refused even when the size is not declared up front. Database connections are kept warm and are not reset after every query.
- Fixed: the History list on a point squeezed its text into a narrow column.

## Portal 1.0 (Phase 1 MVP) — 2026-10-24
- New `portal/`: multi-site safety observation system with a user portal and installable web app, an Android app (Capacitor), and a separate admin console.
- Employee ID + password login, forced change of temporary passwords, lockout after 5 wrong attempts, admin set/reset/unlock/force-change, bulk user import, audit log.
- Observation points:
  - 1–2 photos, compressed and stamped on the phone
  - 165-item unsafe act/condition master list, hazards, 60 work activities, 12 Life-Saving Rules
  - tap-to-set 5×5 risk matrix, due dates by risk (editable in Settings)
  - safety walks, corrected-on-the-spot, repeat detection, offline queue
- Workflow: assign → supervisor closure (comment + optional photo) → safety officer approval or rejection. No self-approval. Every change is versioned.
- Dashboards: personal counters (created, open, overdue, awaiting approval, closed), site dashboard, company overview, CSV export with photo links.
- Tests:
  - 12 end-to-end workflow and permission tests
  - load test script, passed with 100 users on one site
  - Docker Compose deployment and a GitHub Actions workflow for tests and the APK


## 3.2 — 2026-10-24 — the app release
- Installable app: PWA manifest, offline service worker, app icons, install button; standalone `index.html` with proper document head.
- Android app (Capacitor 8.5.2) with launcher icons, splash, camera permission, native share and back button; GitHub Actions builds the APK and publishes it to Releases on every push.
- New SOS screen (one-tap emergency numbers, site emergency contacts, emergency cards) with a persistent SOS button and mobile bottom tab bar (Home · Observe · SOS · Permit · Menu).
- Observation card: camera photo capture (compressed, stored on device), photo thumbnails in the log, share card with photo.
- Share buttons for permits, incident notices and emergency sheets; App & my data screen with backup, restore and erase.

## 3.1 — 2026-10-20
- TN vs Karnataka regulatory & enforcement matrix view (table + 9 domains: PTW/LOTO, confined space, work at height, machinery/lifting/pressure, chemical/hazardous/explosives, construction, environment/waste/hygiene, electrical/fire/radiation, PPE BIS set).
- New regulation entries: IS 17893:2023, TN CIMAH Rules 1994, MAH Control (Karnataka) Rules 1994, BOCW (Karnataka Amendment) Rules 2024, Karnataka Boiler Rules 1982, TN Boiler Rules, BIS hygiene/electrical/construction/PPE sets.
- State rule/section/form citations injected into 35 procedures; Karnataka dangerous-operations rule corrected to Rule 129; KSPCB/TNPCB entries extended (portals, ZLD, river G.O.s, lake buffers, OCEMS, STP dual piping, TSDFs).
- Forms & registers: TN Forms 8/9/8-A, KA Forms 6/7/8, HW Forms 1/3/4/8/9/10, CTE/CTO portals, IS 17893 permit formats; new limits, keywords and portal contacts.

## 3.0 — 2026-10-20
- Safety protocols view: 12 Life-Saving Rules, site rule book, 17 standing protocols, 25 emergency protocols.
- Unsafe acts & conditions master list (165 items), causes and causation models; Observation card tool with on-device log and CSV export.
- First aid: 34 topics + programme (statutory basis, people, equipment, box contents, records); first-aid readiness checklist.
- Keywords & glossary merged: 357 terms across 17 categories.
- Extra toolbox talks (unsafe acts, unsafe conditions, Life-Saving Rules, first aid) and forms.
- Repository structure: `src/`, `build.py`, JSON export in `data/`.

## 2.0 — 2026-10-20
- 33 new regulation entries (energy/carbon/ESG: EC Act, CCTS, BRSR, CBAM, GHG standards, EPR, ECSBC, ODS; process safety & tanks; lifting gear, cranes, tools, forklifts/racking, machinery; foundry & dangerous-operations schedules; HT, batteries/solar; fire systems; tunnelling, piling, blasting, water, labs, bio, security, drones, road works).
- 26 new procedures (foundry, PSM, tanks, tank cleaning, tackles, tools, tower/EOT cranes, forklifts, substations, batteries/solar/EV, dust, toxic gas, tunnelling, piling, blasting, painting, water, road works, lab, bio, security, drones, GHG, ESG, fire systems, legionella) with matching checklists.
- Sector guides (12) and Carbon & ESG desk (Scope 1/2 calculator, CCTS/CBAM/BRSR checklists).

## 1.0 — 2026-10-20
- Initial release: 81 regulations, 34 procedures, 23 checklists, forms, reporting deadlines, toolbox talks, emergency contacts, limits, glossary, permit builder, incident navigator.
