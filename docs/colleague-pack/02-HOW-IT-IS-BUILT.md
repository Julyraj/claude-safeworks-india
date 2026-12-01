# 2. How SafeWorks is built

## 2.1 The parts

```
Phones / laptops                              One server (Docker container)                PostgreSQL 16
┌──────────────────────┐   HTTPS /api/v1     ┌───────────────────────────────┐           ┌───────────────┐
│ Field app (PWA/APK)  │ ───────────────────▶│ Python 3.12 · FastAPI         │ asyncpg   │ 52 tables     │
│  IndexedDB + outbox  │ ◀───────────────────│  routes → workflow functions  │──────────▶│ audit chain   │
│ QR form  /q/<token>  │                     │  sync (commands)  media       │           │ photos (db or │
│ Admin console /admin │                     │  jobs: reminders, digests,    │           │  disk)        │
│ Library   /library   │ ◀── static files ───│  push, schedules, retention   │           └───────────────┘
└──────────────────────┘                     └───────────────────────────────┘
```

| Part | Technology | Folder |
|---|---|---|
| Server (API, jobs, static hosting) | Python 3.12, FastAPI 0.162, asyncpg, uvicorn, pydantic v2 | `portal/server/` |
| Database | PostgreSQL 16; numbered SQL migrations | `portal/server/migrations/` |
| Field app, QR form, admin console | React 18 + TypeScript, Vite; one build, three pages | `portal/web/src/field`, `src/qr`, `src/admin`; shared kit in `src/shared` |
| Android apps | Capacitor wrappers (portal: `portal/mobile/`; library: `app/`) | built by GitHub Actions |
| Library website | One hand-written HTML/JS page built by `build.py` from `src/shell.html` + `src/data/*.js` | repo root |
| Design | One token file for all UIs | `design/tokens.css` |
| Deployment | Dockerfile, docker-compose, one-command installer with HTTPS and backups, Render blueprint | `portal/Dockerfile`, `portal/deploy/`, `render.yaml` |
| CI | GitHub Actions: tests, Docker, Arm install test, APKs, weekly link check | `.github/workflows/` |

## 2.2 How a report travels

1. The phone builds the report locally: photo compressed to 1,600 px JPEG (EXIF removed, optional blur boxes), SHA-256 hash computed, record and a **command** (`observation.create`) saved in IndexedDB in one transaction. The screen shows "Pending number".
2. When online, the sync engine `POST /api/v1/sync/push`es commands in order. The server applies each inside one transaction, assigns the case number, and returns upload URLs for the photos.
3. Photos upload one by one (`PUT /api/v1/media/{clientUuid}`); the server re-hashes the bytes and records `hash_match`.
4. `GET /api/v1/sync/pull?cursor=` brings back everything in the user's scope that changed (sites, areas, categories, templates, their reports, actions, runs, notifications).
5. Triage, completion, verification, inspection answers — all are commands too, so they work offline as well. Online clients (admin console) call the same functions through plain REST routes.

## 2.3 Roles and scope

Roles are granted **per site** (`user_site_roles`): reporter, action_owner, verifier, site_safety_officer, site_head, hse_manager, admin, auditor. `hse_manager`, `admin` and `auditor` can be "all sites". The server checks role and site scope on every request; a record outside your sites returns 404, never 403, so ids cannot be probed. Admin configures but never triages or sees medical data or anonymous identities.

## 2.4 Data model in one glance

Organisation → sites (industry, state, rule set, matrix version) → areas, assets, QR codes. People → users → roles per site, sessions, devices. Configuration: categories, risk matrices (versioned), due-date rules, reminder ladders, rule sets + timer rules, translations, privacy notices, retention policies. Work: observations (+ encrypted reporter seals, media, triage decisions, comments), actions (+ append-only events, requests), inspection templates → versions → sections → questions; schedules; runs → answers. System: notifications, escalations, email outbox, audit log (hash chain), sync commands, job marks. Full SQL: `portal/server/migrations/001_schema.sql`.

## 2.5 Where to look in the code

| Want to understand… | Read |
|---|---|
| Any API route, shape or rule | `portal/docs/API.md`, then `portal/server/safeworks/routes/*.py` |
| Business rules (triage, actions, inspections) | `portal/server/safeworks/workflow/{observations,actions,inspections}.py` |
| Sync protocol | server `safeworks/sync.py`; phone `portal/web/src/field/offline/{db,sync,commands}.ts` |
| Security | `safeworks/{rbac,auth,mfa,crypto,audit,links,security}.py` |
| Background jobs | `safeworks/jobs.py` |
| Seed/demo data and legal packs | `portal/server/scripts/seed.py`, `seed_data.py` |
| Screens | `portal/web/src/field/pages/*.tsx`, `src/admin/pages/*.tsx`, `src/qr/QrApp.tsx` |
| Shared UI kit, i18n, formatting, risk maths | `portal/web/src/shared/` (see its `README.md`) |
| Library UI | `src/shell.html` (one IIFE); data in `src/data/*.js`; `build.py` |
| Tests | `portal/server/tests/` (pytest, 35 tests), `portal/e2e/e2e-real.cjs` (84 browser checks against the real server) |

## 2.6 Hosting and environments

| Environment | Where | Notes |
|---|---|---|
| Test (live) | Render free plan, Singapore, `render.yaml` | Photos stored in the database (no disk); sleeps after 15 min; free DB expires late Nov 2026; deploys automatically from `main` **only after CI passes** |
| Production (planned) | AWS Lightsail Mumbai 2 GB, `portal/deploy/install.sh` | One command installs Docker, PostgreSQL, HTTPS (Caddy), daily backups; see `HOSTING.md` |
| Local development | PostgreSQL 16, Python venv, Node 22 | Commands in `HANDOVER.md` §7–8 |

Secrets come only from environment variables (`FILE_SIGNING_SECRET`, `FIELD_ENCRYPTION_KEY`, `DATABASE_URL`, optional `SMTP_URL`, `VAPID_*`); `.env.example` lists them. Nothing secret is in the repo.

## 2.7 How to run it locally (short)

```bash
git clone https://github.com/Julyraj/safeworks-india.git && cd safeworks-india
# PostgreSQL 16 running with a database "safeworks" (user safeworks/safeworks); see HANDOVER.md §7
cd portal && npm ci && cd web && npm run build && cd ../server
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
export DATABASE_URL=postgres://safeworks:safeworks@127.0.0.1:5432/safeworks SEED_ADMIN_PASSWORD='Choose-One-2026'
python scripts/seed.py --demo        # demo company, 5 sites, users, 200 reports
python -m safeworks                  # http://localhost:8080  (admin console /admin/, library /library/)
python -m pytest tests -q            # 35 tests
```
