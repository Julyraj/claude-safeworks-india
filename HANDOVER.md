# SafeWorks — complete handover (updated 2 December 2026)

**Changed on 4 December 2026 (same branch):** how the product works for a company with a head office, construction sites and plants — new roles (in-charge, department head, head-office safety officer, CEO), the site group for approved observations, permit approvers named at site set-up, officer-only checklists, safety audits assigned by the EHS Head, and a site dashboard and an EHS Head dashboard with CSV and printed reports. Guide: [the hierarchy guide](portal/docs/HIERARCHY.md). The same day added a **site administrator** for each site or plant beside the main administrator: the main administrator creates sites and names their administrators; a site administrator adds and edits the people, logins, roles and locations of one site only; people are listed by site, and a person who works at several sites is added at each by that site's administrator (same guide, "Administrators"; migration 022).

**Latest work (2 and 3 December 2026): branch `feature/ehs-environment-ims`** (emergency plans, contacts and drills, occupational-health records with restricted access, and a due list with reminders, were added on 3 December) adds the STP/ETP monitoring chain, the consent register, the standards and evidence register, fire equipment with impairments that block permits, consent renewals, internal audits with findings, management reviews, gap reviews and a site evidence pack, a chemical register with safety data sheets, spill records and change requests, and water meters with a site balance, a waste register, a tree register and ESG reporting periods, on top of the pilot branch below. Start with [the pilot handover](portal/docs/PILOT.md) (baseline, how to try it, test results, where to resume) and [the environment guide](portal/docs/ENVIRONMENT.md). This repository is the copy `Julyraj/claude-safeworks-india`; GitHub Actions is disabled here.

The December 2026 EHS pilot is on the separate branch `feature/ehs-pilot-workflows`. Its handover records the verified browser and restore results, reviewer decisions, and the procedure for evaluating the pilot. [Pilot handover](portal/docs/PILOT.md) · [Paper register coverage](portal/docs/PILOT-COVERAGE.md) · [Browser evidence](portal/docs/pilot-evidence/README.md)

> **Status: Library 4.0 and Portal 2.0 are merged into `main`** (2 Nov 2026). CI was green on the merge (server tests, Docker, one-command Arm install, Android APK); latest releases `v4.0.9` (library APK) and `portal-v2.0.10` (Portal APK). The Render test server is **down**: its free database expired on 24 Nov 2026 and the owner chose to leave it (section 2.2). Production hosting is planned in `portal/docs/HOSTING.md`, not started.
>
> **This repository is a copy.** `Julyraj/claude-safeworks-india` was copied from `Julyraj/safeworks-india` on 1 Dec 2026 with all branches, tags and history. GitHub Actions is **disabled** here (no CI, no releases, no link-check issues) and it is **not** connected to Render; the original repository is the one Render and CI were set up on. Issues, releases and secrets were not copied.

This file is the single source of truth for continuing SafeWorks in a **new Claude session** (claude.ai/code cloud session or any other). It covers everything done since the project started, the exact state of every part, every decision, every login, the hosting, the open items, and step-by-step instructions to finish the work. A new Claude session should read this file first, then `portal/docs/API.md`, `portal/docs/DECISIONS.md`, `VERIFY.md` and `CONTENT-REVIEW.md`.

Owner: **Makesh** (GitHub `Julyraj`), security engineer with an ME in Industrial Safety Engineering. Wants mentor-style explanations: one simple story with a small cast, technical terms mapped separately at the end; short, precise answers; no fluff.

---

## 1. What SafeWorks is

Two products in one public repository, **https://github.com/Julyraj/safeworks-india** (this copy: **https://github.com/Julyraj/claude-safeworks-india**):

| Product | What it is | Where |
|---|---|---|
| **SafeWorks India** (the "library" / website) | Offline safety library for Indian workplaces: 23 industries → task packs (rules, procedure, live checklist, permit, toolbox talk, official documents). 123 regulations (India central, Karnataka, Tamil Nadu, OSHA, UK/EU, international), 396 official document links, 117 procedures, 107 checklists, 96 toolbox talks, first aid, unsafe acts/conditions, protocols, glossary, forms, deadlines, limits, TN vs KA matrix, SOS, permit builder, incident navigator, observation card, carbon/ESG desk, risk matrix calculator, deadline calculator, checklist runner. Single HTML page + PWA + Android APK. | Repo root (`src/`, `build.py`, `index.html`). Published on GitHub Pages and inside the portal at `/library/`. |
| **SafeWorks Portal** | Multi-site safety observation system for one company with 5 sites (TN and KA): report a hazard in 30 s (offline, QR without login, anonymous option), officer triage on a 5×5 matrix, corrective actions with after-photo and independent verification, inspections from versioned checklists, reminders/escalation, dashboards, admin console, English/Hindi/Tamil/Kannada. Python server + React PWA + Android APK + admin console. | `portal/` |

---

## 2. Everything done so far, in order

### 2.1 Library (SafeWorks India)
1. Built the offline library (versions 1.x–3.2): regulations, procedures, checklists, first aid, protocols, unsafe acts, glossary, TN vs KA matrix, sector guides, permit builder, incident navigator, observation card, carbon desk, SOS; PWA; Android APK through Capacitor (`app/`); GitHub Actions builds the APK and publishes releases `v3.x.N`.
2. **3.3 (released, on `main`)** — "official documents": every regulation card got Download PDF / Open page buttons labelled **Free / Free · login / Paid**, an Internet Archive fallback, and a **Document downloads** screen (search + filters). Data in `src/data/data-docs.js` (fields `n` name, `u` url, `k` pdf|page, `a` free|free-login|paid, `share` gazette|act|public-domain|open-licence|no|unknown, `c` own-copy path, `v:false` unverified, `note`). Decision: link to official sources, don't host copies (Acts/BIS/ISO are copyrighted; links stay current); shareable documents (Gazette, US public domain, UK open licence) may be hosted in `files/` (rules in `files/README.md`; none hosted yet).
3. **Weekly link check** (`tools/check_links.py`, `.github/workflows/links.yml`, Sunday 22:00 UTC = Monday 03:30 IST): HEAD then GET, accepts incomplete certificate chains and HTTP 416, confirms a 404 against the site's home page (sites that block GitHub are "could not be checked", not broken), DNS NXDOMAIN = broken, also checks each card's official-site link; opens/updates/closes the GitHub issue **"Broken document links"**; manual mode: Actions → Check document links → Run workflow → paste URLs (results appear as a run annotation). Last run: **0 broken**; issue #1 closed. 8 dead links removed; Karnataka lifts card → India Code; Tamil Nadu lifts card → `tnei.tn.gov.in/pages/downloads` (`ceig.tn.gov.in` and `ceig.karnataka.gov.in` no longer exist).
4. `CONTENT-REVIEW.md` — about 30 places where library text may be outdated (NBC 2016 → SP 7:2026, IBR 2026, IS 15298-2:2024, TN Fire and Rescue Services Act 2025, KA fire NOC 21 m, ISO 14001:2026 …). Not changed yet — needs the owner's check.
5. **4.0 (merged into `main` on 2 Nov 2026, released as APK `v4.0.9`)** — complete redesign, industry-first:
   - `src/data/data-industries.js`: **23 industries** (construction, infrastructure, manufacturing, automotive, chemical, pharma, food, foundry, heavy/cement/steel, textiles, plastics/rubber, electronics, wind, solar, power, oil & gas/LPG/fuel, warehousing, mining, water, ports, agri-processing, facilities, corporate ESG), each with names in Hindi/Tamil/Kannada, hazards, **5–8 tasks (181 task packs total)**, regs, procedures, checklists, talks, PPE, statutory duties, portal categories, KPIs. Plus **57 new procedures (`PROCS3`, ids `p3-*`), 57 checklists (`CHECKLISTS4`, `cl4-*`), 57 toolbox talks (`TALKS4`)**. Uncertain numbers carry "(verify)".
   - `src/shell.html` rewritten: Home (hero search + industry tiles, My industry, Recently used, quick tools) → Industry hub `#industry/<id>/<tab>` → Task pack `#pack/<industry>/<task>` (Rules → Procedures → Checklist → Permits → Toolbox talk → Documents; print/save PDF, copy link, My packs). Command palette (`/`, Ctrl/Cmd+K), shortcuts (`?`, `g h/i/r/c`, Esc), risk matrix `#risk`, deadline calculator `#deadlines`, checklist runner with Undo, skeletons, error cards, empty states, dark mode, phone bottom bar + desktop rail. All old routes still work.
   - `design/tokens.css` = one palette for the library, field app and admin console (navy ink, concrete paper, hi-vis yellow primary, ISO 7010 colours for meaning). `build.py` inlines it at `/*__TOKENS__*/`.
   - Tested with Playwright: every route at 390×844 and 1280×800, 207 hub-tab routes and 181 packs, 0 errors, 0 horizontal overflow.

### 2.2 Portal 1.x (replaced by 2.0 on 2 Nov 2026; its tables are kept in schema `v1_archive`)
1. Built in TypeScript, then **rewritten in Python** at the owner's request ("lowest risk"): FastAPI 0.162, asyncpg, uvicorn, PostgreSQL 16, pure-ASGI guard middleware, scrypt passwords, signed photo links, Server-Timing. Load test: **1,000 users, 0 failures in 69,349 requests, screens p95 167 ms**.
2. Deployment kit: `portal/Dockerfile` (Node only builds the web; Python 3.12-slim runtime, non-root), `portal/docker-compose.yml`, `portal/deploy/install.sh` (one command on Ubuntu: Docker, firewall incl. Oracle iptables, `.env` with random secrets, Caddy HTTPS via `<ip-dashes>.sslip.io`, daily `pg_dump` + photo backups to `/var/backups/safeworks`, `restore.sh`), CI `.github/workflows/portal.yml` (pytest ×2, load test, Docker, Arm install test on `ubuntu-24.04-arm`, Android APK, releases `portal-v1.0.N`).
3. **Render test server — DOWN since 24 Nov 2026: https://safeworks-portal.onrender.com.** It served Portal 2.0 from 2 Nov until its free database expired; the owner chose to leave it (1 Dec). Render deletes the expired database around 8 Dec; it held demo data only. To bring the test server back, follow `portal/docs/HOSTING.md` §4.6. Setup, for reference: Blueprint `render.yaml`, free plan, Singapore, `STORAGE_DRIVER=db`, `autoDeployTrigger: checksPass` = deploys a new `main` commit only after CI passes). Free-plan limits: sleeps after 15 min idle (~1 min to wake), free database expires 30 days after creation (created 25 Oct 2026 → **expires 24 Nov 2026**, deleted ~8 Dec unless upgraded or recreated), Singapore region → test data only.
4. **Oracle Cloud Always Free** was chosen for testing but sign-up failed 3 times (card/verification). Advice given: use a credit card (not debit/prepaid), home Wi-Fi, wait a day; Plan B = Render (done). Production recommendation (3 Nov, owner to confirm): **AWS Lightsail Mumbai 2 GB, US$12/month + GST**; full comparison and steps in `portal/docs/HOSTING.md`.

### 2.3 Portal 2.0 (merged into `main` on 2 Nov 2026, released as APK `portal-v2.0.10`)
Rebuilt to the owner's Portal Build Brief (Parts 1–3) and the request: "3 steps or fewer for the primary goal, smart defaults, automation, proactive insights, clean responsive UI with keyboard shortcuts, full error handling, empty states, loading skeletons, undo safeguards, complete code with zero placeholders or TODOs."

| Piece | Files | State (integration pass, 2 Nov 2026) |
|---|---|---|
| Database schema | `portal/server/migrations/001_schema.sql`, `002_prefs_push.sql` | **Done, tested** on a fresh DB and on a 1.x DB (1.x tables are moved to schema `v1_archive`, nothing dropped; `file_blobs` kept). 52 tables: organisations, industry_profiles, risk matrices/versions, rule_sets/timer_rules, sites, areas, contractors, assets, qr_codes, people, users, user_site_roles, sessions, devices, enrolment_codes, categories, due_date_rules, reminder_ladders, translations, privacy notices/acks/requests, retention_policies, legal_holds, observations (+ reporter seals), media, triage_decisions, comments, actions, action_events, action_requests, inspection templates/versions/sections/questions/schedules/runs/answers, incidents (Phase 2 stub), notifications, escalations, email_outbox, job_marks, audit_log (hash chain), sync_commands, public_rate_counters. |
| API contract | `portal/docs/API.md`, `portal/web/src/shared/types.ts`, `portal/web/src/admin/types.ts` | **Done (reconciled 2 Nov).** All routes under `/api/v1`. Every admin body/response the console used without a documented shape is now settled and documented ("Admin request conventions", "Admin response shapes"), plus signed links, register sorting, rejected-command re-send, category extra fields, run closed at submit, approved dispute = reassign. |
| Python server | `portal/server/safeworks/**` (~11,400 lines incl. tests): config, crypto (AES-GCM), mfa (TOTP), audit (hash chain), rbac (per-site roles, out-of-scope = 404), numbers (case numbers `TN1-OBS-2026-00001`), i18n (4 languages), media (PUT upload, SHA-256 check), notify (in-app, email, Web Push, quiet hours, daily cap), sync (push/pull, idempotent commands, conflicts → comments), workflow/observations, actions, inspections, reports (locked HTML inspection report), scheduling, jobs, routes (auth, me, sync, media, observations, actions, inspections, dashboard + CSV, public QR, admin: sites/areas/assets/qr+posters/users/people/contractors/categories/matrix/due dates/ladders/rule sets/industries/templates/schedules/translations/audit/notifications/privacy/retention/settings/health), seed (`scripts/seed.py`, `seed_data.py`, demo photos), `loadtest.py`, tests (`test_workflow.py`, `test_auth_scope.py`, `test_admin.py`) | **Done and tested (27 Oct):** pyflakes clean; **pytest 35/35 green with photos on disk and 35/35 with `STORAGE_DRIVER=db`** (2 Nov; new: signed poster/report links valid/expired/tampered/other-record, console request and response shapes); curl smoke test passed (report → photo upload with hash match → triage → action → after-photo enforced → owner can't verify (403) → verifier verifies → report Closed; QR anonymous report in Tamil; ADMIN01 MFA enrol; audit chain verified over 522 rows; poster; CSV; inspection report); **300-user load run, 0 failed**. Notes: writes queue on the per-organisation audit-chain lock (create p50 ≈ 1.3 s at 300 concurrent users on one worker) — acceptable for the pilot; revisit if a site exceeds ~150 simultaneous reporters. |
| Shared web kit | `portal/web/src/shared/**` (api incl. `openSignedPage`, storage, hooks, format, risk, image (1,600 px JPEG, EXIF stripped, blur boxes, SHA-256), icons, ui components, base.css, i18n with `shared/field/admin/qr` packs in en/hi/ta/kn) | **Done**; typecheck clean, build clean. |
| Field app (PWA + Android) | `portal/web/src/field/**`: offline IndexedDB store + outbox + sync engine, session, Home, QuickReport, Reports, ObservationDetail, triage sheet, Actions, ActionDetail, Inspections, RunRoute, Scan, Outbox, Notifications, Settings (incl. Web Push switch), ServerAddress; `public/sw.js` (offline shell + push) | **Done, tested end to end (2 Nov)** against the real server at 390×844: online report → case number; offline anonymous report → outbox pending → online → synced; photos uploaded with SHA-256 match; triage accept_assign with inline action; extreme band → interim control required → stop-work alert to SH-TN1; complete refused without after-photo, accepted with one; owner cannot verify (no button, API 403); verifier → Closed, seen by the worker in My reports; inspection with a failed item blocked until its action exists → signed → submitted (score, Fail, 1 action) → report through the signed link; every other sync op and REST call with the exact bodies the app builds. |
| QR public form | `portal/web/src/qr/QrApp.tsx`, `portal/web/q/index.html` | **Done, tested end to end**: real area token, Tamil, anonymous with a photo → case number → status page. |
| Admin console | `portal/web/src/admin/**`: login with MFA, shell, Dashboard, Attention, Observations (+ triage drawer), Actions, Inspections, Sites (3-step wizard), Equipment, QR codes (posters), People, Contractors, Users (CSV import), Categories, Risk matrix, Due dates & reminders, Rule sets, Templates (builder), Languages, Audit log, Privacy, Retention, Settings, Health | **Done, tested end to end (2 Nov)** at 1280×800: ADMIN01 MFA enrolment with a computed TOTP → dashboard KPIs → attention → wizard creates TN7 (industry food, 9 areas, 10 posters) → poster through the signed link → users CSV import (3) → template copy + question with action-on-fail → submit for review → approved by HSE01 (MFA) → audit chain verified → site edit, equipment CSV import, settings, retention dry run + legal hold, privacy request saved → all 25 console pages open → Hindi and back. Site scope: SO-TN1 gets 404 for a KA1 observation. **Playwright run: 84/84 checks, twice in a row, no console errors, no failed requests** (only the deliberate refusals). |
| Deploy/CI for 2.0 | `portal/Dockerfile` (copies `design/`), `render.yaml` (health `/api/v1/health`, new `FIELD_ENCRYPTION_KEY` generated), `docker-compose.yml`, `deploy/install.sh` (adds `FIELD_ENCRYPTION_KEY`, also to existing installs), `.github/workflows/portal.yml` (v2 login bodies, APK `2.0.N`, releases `portal-v2.0.N`) | **Done**: green in CI on the merge to `main` (2 Nov); Render deployed 2.0; release `portal-v2.0.10`. |
| Docs | `portal/docs/API.md`, `portal/docs/DECISIONS.md`, `VERIFY.md` (root), `portal/web/src/shared/README.md`, `portal/README.md`, `README.md`, `CHANGELOG.md` | **Done (2 Nov)**: `portal/README.md` rewritten for 2.0 (roles, flows, run locally, tests, load test, Render, Android, every environment variable); `README.md` and `CHANGELOG.md` have the Library 4.0 and Portal 2.0 entries and the new counts. |

---

## 3. Logins

**Never put passwords in chat or in the repo.** On Render the password for every login below was whatever was typed into `SEED_ADMIN_PASSWORD` when the Blueprint was created (`DEMO_PASSWORD` was left empty, so the demo users share it). On a local or `install.sh --demo` server it is the password given to the seed script.

### Portal 2.0 — demo logins (created by `scripts/seed.py --demo`)
| Login | Role | Notes |
|---|---|---|
| `ADMIN01` | Admin | **MFA required**: first sign-in shows a QR to scan with an authenticator app (Google Authenticator, Microsoft Authenticator, Aegis) |
| `HSE01` | HSE manager (all sites) | MFA required |
| `AUD01` | Auditor (all sites, read only, time-limited) | |
| `SO-TN1` | Site safety officer, TN1 | same pattern for TN2, TN3, KA1, KA2 |
| `SH-TN1` | Site head, TN1 | MFA required |
| `VER-TN1` | Verifier, TN1 | reads only; closures are approved by safety officers (`SO-TN1`, `SO2-TN1`) since 4 Dec 2026 |
| `OWN-TN1-1` … `OWN-TN1-3` | Action owners, TN1 | |
| `WORKER-TN1-1` … `WORKER-TN1-5` | Reporters (workers), TN1 | |

Sample sites (placeholders until the real 5 sites are known): **TN1** construction site (Chennai, `BOCW_TN_LEGACY`), **TN2** construction site, **TN3** factory (`TN_FACTORY_LEGACY`), **KA1** construction site (`BOCW_KA_PROVISIONAL`), **KA2** chemical factory (`KA_FACTORY_LEGACY`).

QR form for a site area: `https://<server>/q/<token>` (tokens are printed on the posters in the admin console → QR codes).

Portal 1.x logins (`SO-PS01-1`, `SUP-PS01-1`, `VIEW01` …) no longer exist: 2.0 re-seeded the demo company and moved the 1.x tables to schema `v1_archive`.

---

## 4. Key decisions (full list in `portal/docs/DECISIONS.md`)

- Same repo, Python FastAPI + PostgreSQL (not PocketBase), React PWA + Capacitor Android, one Docker image.
- Industries are first-class: the same 23 codes drive the library hubs and each portal site's categories, inspection templates and default areas (`POST /admin/sites/{id}/setup {industryCode}`).
- The phone sends **commands** (idempotent, `commandId`), never statuses; REST and sync call the same workflow functions.
- Photos: text syncs first, photos follow; SHA-256 at capture checked on the server; EXIF stripped; blur burnt in; annotation kept as vectors.
- Inspection report = locked self-contained HTML (prints to PDF in any script) — server-side PDF with Tamil/Kannada shaping isn't possible on free hosts.
- Push = Web Push (VAPID, free). FCM for the Android wrapper needs a Firebase project (owner's decision).
- Workers sign in with employee code + password or an officer-issued enrolment code (no paid OTP). MFA (TOTP) for admin, HSE manager, site head.
- Statutory timers are configuration in 2.0 (shown with status labels); incidents with live clocks are Phase 2.
- Everything marked Unverified / draft / design default lives in seed data with its label (`VERIFY.md`). Draft rule packs can't be enabled without a named reviewer.
- Nothing is deleted automatically: retention runs a dry-run report only.
- Anonymous reports: reporter id only in an encrypted seal; "My reports" works through an HMAC; no role can see the identity.

---

## 5. Open items for the owner (not code)

1. Review `CONTENT-REVIEW.md` (~30 library items) and `VERIFY.md` (legal clocks, form numbers, intervals) with a qualified person; name a legal reviewer before Phase 2 (incidents).
2. Send PDF links for Karnataka state rules that still link only to the Labour Department home page (Karnataka sites block automated access), and the eGazette PDFs for OSH (Central) Rules 2026 G.S.R. 345(E) and IR (Central) Rules 2026 G.S.R. 342(E).
3. Confirm the 5 real sites (names, state, type), user count, crew languages per site, pilot site.
4. Decide production hosting before the pilot. Recommended: Lightsail Mumbai (plan and steps: `portal/docs/HOSTING.md`). First decide the production address, because it is printed in every QR poster. The Render test server has been down since its database expired on 24 Nov 2026.
5. Optional, paid or account-bound: SMTP for emails, Firebase for Android push, WhatsApp provider (Phase 2), a domain name.
6. Delete the merged GitHub branches `feature/document-downloads` and `feature/safeworks-2.0` (both fully contained in `main`; Claude's GitHub proxy can't delete branches). Say what to do with the three unmerged branches listed in section 9.
7. Translations are drafts — have site staff review Hindi, Tamil and Kannada. Since 4 Dec 2026 the product offers English only (`LANGUAGES` setting, `portal/docs/DECISIONS.md`); the review is needed before the other languages are switched on again.

---

## 6. How to continue in a new Claude cloud session — step by step

### Step 1 — Start the session
1. Open **https://claude.ai/code** and start a new session (cloud environment).
2. Connect GitHub if asked, and choose the repository **Julyraj/claude-safeworks-india** (this copy; the original is `Julyraj/safeworks-india`).
3. If you can pick a branch, pick **`main`**.
4. Optional but helpful: start it from the **"EHS Safety"** project so the briefs are available, or attach these files to the first message: `SafeWorks_India_Build_Brief.md`, `SafeWorks_Portal_Build_Brief.md` (or Parts 1–3). The essentials are already in the repo (`HANDOVER.md`, `portal/docs/API.md`, `DECISIONS.md`, `VERIFY.md`), so the session can work without them.

### Step 2 — Paste this first message (copy everything inside the box)

```
You are continuing the SafeWorks project in the repo Julyraj/claude-safeworks-india (branch main),
a copy of Julyraj/safeworks-india. Library 4.0 and Portal 2.0 are merged. GitHub Actions is disabled in this copy,
so "green" means the checks in step 2 pass on your machine. The Render test server is down (expired database).
1. Read HANDOVER.md fully, then portal/README.md, portal/docs/API.md, portal/docs/DECISIONS.md, VERIFY.md.
2. Set up the environment as HANDOVER.md section 7 says and confirm everything is still green:
   pyflakes + pytest (disk and STORAGE_DRIVER=db) in portal/server; npm run typecheck && npm run build in portal/web;
   python3 build.py; node portal/e2e/e2e-real.cjs (wipes the local database it points at).
3. Then do the next item I ask for (examples: apply my answers to HANDOVER.md section 5; Phase 2 incidents with
   statutory timers; equipment registers; production hosting). Work on a feature branch, keep the step-2 checks green, merge to main.
4. Commit and push after every finished step (stop hook requires it). Never put passwords in chat or in the repo.
5. Explain results to me briefly, mentor-style, in plain words. Ask me only for decisions listed in HANDOVER.md section 5.
```

### Step 3 — While it works
- Watch the task list on the right. If the session stops (limits), open it again and type **"Continue from HANDOVER.md where you stopped; check git log first."**
- Do not paste passwords. If Claude needs to sign in to test, it uses the demo password it sets itself on its own local database.

### Step 4 — Check a running server yourself (10 minutes)
`<server>` is the server's address: the production server once it exists (`portal/docs/HOSTING.md`), or the Render test server if it is brought back (§4.6 there). CI results are only on the original repository (https://github.com/Julyraj/safeworks-india/actions); this copy has Actions disabled.
1. Open **https://&lt;server&gt;/api/v1/health**. It should answer within a minute.
2. On a demo server (Render or `install.sh --demo`): sign in as `WORKER-TN1-1` → tap **Report** → pick a type → take a photo → **Submit**. Then sign in as `SO-TN1` → **Triage** → tap a matrix cell → **Assign**. Then `OWN-TN1-1` → the action → after-photo → **Complete**. Then `VER-TN1` → **Verify** → **Effective**. The report should show **Closed**.
3. Admin console: **https://&lt;server&gt;/admin/** → `ADMIN01` → scan the MFA QR with an authenticator app → Dashboard; Sites → New site → pick an industry → Create → print a QR poster.
4. Library: **https://&lt;server&gt;/library/** (and GitHub Pages) → pick an industry → a task → the pack.
5. Android: original repository → Releases → newest `portal-v2.0.N` → download `SafeWorks-Portal.apk` → install → enter the server address → sign in.

---

## 7. Environment setup (for the Claude session)

```bash
# PostgreSQL 16 for tests (cloud sessions usually have it installed; if not: apt-get install -y postgresql-16)
PGBIN=/usr/lib/postgresql/16/bin
sudo -u postgres mkdir -p /srv/swpg && sudo -u postgres $PGBIN/initdb -D /srv/swpg >/dev/null 2>&1 || true
sudo -u postgres $PGBIN/pg_ctl -D /srv/swpg -o "-p 55432 -k /tmp -c max_connections=200" -l /srv/swpg/log.txt start
sudo -u postgres psql -h /tmp -p 55432 -c "create role safeworks login password 'safeworks' createdb" || true
sudo -u postgres psql -h /tmp -p 55432 -c "create database safeworks owner safeworks" || true
sudo -u postgres psql -h /tmp -p 55432 -c "create database safeworks_test owner safeworks" || true

# Python server
cd portal/server
python3 -m venv /srv/swvenv && /srv/swvenv/bin/pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgres://safeworks:safeworks@127.0.0.1:55432/safeworks_test /srv/swvenv/bin/python -m pytest tests -q
STORAGE_DRIVER=db TEST_DATABASE_URL=postgres://safeworks:safeworks@127.0.0.1:55432/safeworks_test /srv/swvenv/bin/python -m pytest tests -q

# Web (field app, QR form, admin console) — Node 22
cd ../ && npm ci && cd web && npm run typecheck && npm run build    # output: portal/web/dist (index.html, q/, admin/, library/)

# Library
cd ../.. && python3 build.py      # builds index.html, safeworks-india.html, sw.js, app/www, data/*.json
```

If `requirements-dev.txt` lacks a package used by tests (pytest, httpx, pyflakes), add it there.

## 8. Smoke test (server running locally)

```bash
cd portal/server
export DATABASE_URL=postgres://safeworks:safeworks@127.0.0.1:55432/safeworks
export SEED_ADMIN_PASSWORD=LocalTest2026 DEMO_PASSWORD=LocalTest2026
/srv/swvenv/bin/python scripts/seed.py --demo
/srv/swvenv/bin/python -m safeworks &        # http://localhost:8080
curl -s localhost:8080/api/v1/health
T=$(curl -s -X POST localhost:8080/api/v1/auth/login -H 'content-type: application/json' \
  -d '{"login":"SO-TN1","password":"LocalTest2026","kind":"field"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s -H "Authorization: Bearer $T" "localhost:8080/api/v1/sync/pull" | head -c 400
```
Then (per `API.md`): push an `observation create` with one photo ref → `PUT /api/v1/media/{clientUuid}` the JPEG → triage `accept_assign` with an action for `OWN-TN1-1` → complete as the owner with an after-photo → verify as `VER-TN1` → the observation status is `closed`. Also `GET /api/v1/public/qr/<token>`, `POST /api/v1/public/qr/<token>/observations`, admin `GET /admin/health`, `POST /admin/audit-log/verify`, `POST /admin/qr-codes/<id>/poster-link` → open the returned `url` with no Authorization header (and `POST /inspections/runs/<id>/report-link` for a submitted run).

---

## 9. Repository map

```
/                         library (SafeWorks India)
  src/shell.html          the whole library UI (one IIFE starting "(function(){"; data constants before it)
  src/data/*.js           data: regs (REGS, REGS2, REGS4), procs (PROCS, PROCS2, PROCS3), checklists (1–4), talks (1–4),
                          forms, reporting deadlines, numbers, glossary, keywords, SECTORS, MATRIX, UNSAFE, PROTOCOLS,
                          FIRSTAID, DOCS (official documents), INDUSTRIES (data-industries.js)
  build.py                builds index.html, safeworks-india.html, sw.js, app/www, data/*.json
  design/tokens.css       shared design tokens (library + portal)
  app/                    Capacitor Android wrapper for the library
  files/                  own copies of shareable documents (none yet; rules in files/README.md)
  tools/check_links.py    weekly link checker
  CONTENT-REVIEW.md       library text to verify;  VERIFY.md  legal/numeric values to verify;  HANDOVER.md  this file
portal/
  server/                 Python FastAPI server (safeworks/), migrations/, scripts/ (seed, loadtest, start.sh), tests/
  web/                    Vite + React + TS: src/shared (kit), src/field (PWA), src/qr (QR form), src/admin (console);
                          pages: index.html, q/index.html, admin/index.html; scripts/ (sync-tokens, copy-library)
  mobile/                 Capacitor Android wrapper for the field app (webDir ../web/dist)
  deploy/                 install.sh, backup.sh, restore.sh, Caddyfile, docker-compose.https.yml
  docs/                   API.md (contract), DECISIONS.md
  Dockerfile, docker-compose.yml, README.md
render.yaml               Render Blueprint (test server)
.github/workflows/        portal.yml (tests, docker, arm install, APK), android.yml (library APK), links.yml (weekly link check)
```

Branches (checked 2 Dec 2026):
- `main` = library 4.0 + portal 2.0, plus the hosting plan and the colleague pack (`docs/colleague-pack/`).
- `feature/safeworks-2.0`, `feature/document-downloads`: fully merged into `main`; can be deleted.
- **Not merged, not described in this file** (made by other sessions; read their `git log` before using them): `feature/ehs-pilot-workflows` (27 commits ahead of `main`, last 1 Dec, "Run the private SafeWorks pilot directly from a Codespaces checkout"), `v2-ui-redesign` (21 ahead, last 5 Nov, "Enablement suite … guide deck, reference"), `main-d2jizp` (15 ahead, last 4 Nov, "Version 1 test results after F27 and the Firefox fixes").

Releases (on the original repository only; releases were not copied): library APK `v4.0.9` (earlier `v3.3.N`), portal APK `portal-v2.0.10` (earlier `portal-v1.0.N`).

---

## 10. Lessons learned (save time)

- **Stop hook**: the session requires every change to be committed and pushed before ending a turn. Use a feature branch for work in progress so `main` isn't touched (in the original repository `main` auto-deploys to Render after CI; this copy has neither).
- **GitHub from Claude**: `gh` works for runs, issues, releases; the proxy blocks GraphQL (`gh issue view` fails → use `gh api repos/...`), blocks deleting branches, and blocks downloading Actions logs (use run annotations or issue comments to read results).
- **Web fetching** is rate-limited per hour; Karnataka government sites and eGazette block or time out from abroad (GitHub runners and Claude's tools). Use the link checker's by-hand mode on GitHub to probe URLs.
- **Docker Hub** is blocked in the Claude sandbox; container builds are verified in CI (`docker` and `install-arm` jobs).
- Free hosts have no permanent disk → `STORAGE_DRIVER=db` keeps photos in PostgreSQL.
- Running a Python load-test client on the same machine saturates the CPU; run load tests from a different machine (or use `PROCS`).
- Long builds by several parallel agents can stop on usage limits; commit often so a new session can pick up from git.

---

## 11. Rules every Claude session must follow on this project

- Never hard-code legal values marked Draft rule / Unverified / Verified (secondary) / provisional / design default — they stay configuration with their status label.
- Server-side authorisation and site scope on every request (out of scope → 404); audit log for every change; every user-facing string through translation keys (en, hi, ta, kn).
- Verifier ≠ owner ≠ completer; template approver ≠ author; anonymous identity never leaves the server.
- No paid service, new personal-data processor or non-permissive licence (AGPL, BSL, FSL, source-available, non-commercial) without asking the owner.
- No secrets, real worker data or company data in the public repo; `.env.example` only.
- One primary (hi-vis) action per screen; skeletons, empty states, error cards with retry, Undo for destructive actions; keyboard shortcuts with a `?` help sheet; no placeholders or TODOs.
- This is product-design research, not legal advice; the app records, reminds and drafts — people decide.
