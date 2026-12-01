# 3. SafeWorks — advanced internals

## 3.1 Offline sync (the hardest part)

**Principle: commands, not rows.** The phone never writes a status. It queues commands:

```
{ commandId (uuid, idempotency key), seq (per device, monotonic), entityType, op,
  entityClientUuid, payload, capturedAt, dependsOn: [commandId…] }
```
Ops: `observation.create|triage|comment|reply|ack_critical`, `action.create|start|complete|verify|request|comment`, `inspection_run.start|answers|submit`.

Server (`sync.py`): applies in order after `dependsOn`; each in one DB transaction; a repeated `commandId` returns the stored result as `duplicate`; a validation failure is `rejected` with a readable reason (the phone shows "Fix and resend" and may reuse the id); a decision on a record someone else already changed becomes `conflict_saved_as_comment` (stored as a comment of kind `rejected_offline_decision`). Create payloads carry `MediaRef`s (client uuid, sha256, bytes, mime, capturedAt); the result returns upload URLs. **Text first, photos after.**

Phone (`field/offline/`): one IndexedDB per user (`sw-field-<uid>`), stores for ref data, records, outbox, media blobs, drafts; outbox payloads, drafts and photo bytes are sealed with a non-extractable WebCrypto AES-GCM key; `enqueue()` writes record + command + media in one transaction. `push()` sends batches of 50 in `seq` order; rewrites client ids to server ids via an id map; retry backoff 5 s → 15 s → 1 min → 5 min → 15 min → hourly (±20 % jitter), immediate on reconnect/Sync Now; 4xx = failed, never blindly retried. `uploadMedia()` one at a time, smallest first. `pull(cursor)` merges reference data with tombstones and replaces list caches; unsynced local placeholders survive. Triggers: start, `online`, visibility, every 2 min, after each enqueue. Logout is refused while anything is pending.

Conflict policy: observations append-only after submit; triage/action transitions server-wins (loser saved as comment); inspection answers last-write-wins by `answeredAt`, locked after submit.

## 3.2 State machines (server-enforced; `workflow/*.py`)

**Observation:** `submitted → returned → submitted`, `submitted → merged | discarded | closed | action_assigned | escalated`, `action_assigned → closed` (when the last action is verified), `closed → action_assigned` (reopen with reason). Triage `accept_assign` needs categories, likelihood, severity, IS 3786 code (B-3 unsafe act, B-2 unsafe condition), employer and ≥1 action; band *extreme* or "danger now" needs an interim control and fires a stop-work alert (critical, must be acknowledged; re-alerted after 30 min).

**Action:** `open → in_progress → completed → verified`, `completed → reopened` (not effective; same owner, new due date, `reopen_count+1`), `open|in_progress → disputed → open`, any → `cancelled` (reason + site-head approval). Complete requires note + cause addressed + ≥1 after-photo. Verify requires a verifier who is neither owner nor completer (else 403). Date-change requests keep `original_due_at` (used by the on-time KPI); the third needs the site head.

**Inspection run:** `scheduled → in_progress → completed → closed`, `scheduled → missed` (due + grace), `completed → reopened → completed`. Submit refused while a required question is unanswered or a flagged answer with `actionOnFail` has no action. Score excludes N/A; any-Fail rule; `repeat_finding` when the same question failed in the previous run at the same area/asset; a locked self-contained HTML report is stored as media (prints to PDF with Tamil/Kannada shaping intact).

## 3.3 Risk, due dates, reminders (all seed configuration with status labels)

- 5×5 matrix v1: bands 1–3 low, 4–6 moderate, 8–12 high, 15–25 extreme; severity anchors 1 first aid … 5 fatality. Versioned; each rated record stores the version id.
- Due dates: extreme 72 h, high 7 d, moderate 30 d, low 90 d (interim control required for extreme/high); verify windows 24 h / 3 / 5 / 10 working days.
- Reminder ladder: owner T-7, T-3, T-0 → T+1 officer + site head → T+3 HSE manager (extreme: T-24 h, T-4 h, T-0 → T+2 h → T+24 h); ≤5 reminder pushes per person per day, rest into the digest; quiet hours 21:00–07:00 IST for non-critical.
- Triage SLA: officer reminded after 1 working day, site head after 2. Duplicates suggested (same site+area, category overlap, 24 h, ±30 m), never auto-merged.
- Same arithmetic on the phone (`shared/risk.ts`) for live previews; the server recomputes on write.

## 3.4 Security and privacy

- **Auth:** scrypt passwords (12+ chars staff, 8+ workers); sessions as hashed bearer tokens (`kind` field|admin); lockout after 10 failures/15 min; TOTP MFA required for admin, hse_manager, site_head (pre-auth token valid 10 min only for `/auth/mfa*`); officer-issued one-time enrolment codes (24 h) instead of paid OTP.
- **Scope:** every route checks role and site; out of scope → 404; exports and file links scope-checked too.
- **Anonymity:** anonymous reports store no reporter id; the id goes only into `observation_reporter_seals` (AES-GCM) with an HMAC so "my reports" and closure notices work; no role or API response ever carries it. Named QR contacts are encrypted; phones masked in lists and audit diffs.
- **Field encryption:** `FIELD_ENCRYPTION_KEY` (AES-GCM) for phones, contacts, seals, TOTP secrets. Phone-side: encrypted outbox/drafts/photos.
- **Audit chain:** every create/update/transition/delete/login/export/config change writes an `audit_log` row with `hash = sha256(prev_hash | canonical row)` under a per-org advisory lock; `POST /admin/audit-log/verify` walks the chain and reports the first bad row (tested: editing a row breaks verification).
- **Signed links:** pages opened in a new tab (QR posters, inspection reports) use 5-minute HMAC-signed links bound to record + user (`POST …/poster-link`, `POST …/report-link` → `GET /api/v1/links/…`); never a token in a URL.
- **Public QR form:** per-area random 128-bit tokens; limits 30/token/hour, 10/IP/hour (salted IP hashes, 24 h), 15 MB, honeypot field; one-time upload tickets.
- **Headers:** strict CSP, HSTS, no-sniff, same-origin; 16 MB body guard; per-user API rate limit 600/min.
- **Retention/DPDP:** versioned privacy notice in 4 languages with acknowledgements; privacy requests (90-day clock); retention policies and legal holds; the retention job only reports (dry run) — nothing is deleted automatically.

## 3.5 Languages (i18n)

Flat JSON packs per app and language (`shared/field/admin/qr` × `en/hi/ta/kn`) with `{name}` placeholders and a small plural form; company overrides from the server's `translations` table layer on top; missing keys fall back to English and are listed in the admin "Languages" screen. Server messages, notifications, posters and digests use `safeworks/i18n/*.json` and `Accept-Language`. Non-English packs are drafts flagged for site-staff review. Data objects from the server carry `{en,hi,ta,kn}` and are picked client-side.

## 3.6 Background jobs (`jobs.py`; one process wins each job via `job_marks` + `select … for update skip locked`)

critical_ack_watcher (1 min) · ladder + triage/verification SLAs (15 min) · inspection scheduler + missed (daily 00:30 IST) · closure notices (5 min, 30 min after last verification) · digests (daily 07:30; Mon 07:00/08:00) · push sender (Web Push/VAPID; marked failed when keys unset) · email sender (SMTP outbox) · retention dry run (Sun 03:00). `python -m safeworks.jobs` runs all once.

## 3.7 Industries as the backbone

`src/data/data-industries.js` (library) exports to `data/industries.json`, which the portal seed reads into `industry_profiles`: names in 4 languages, hazards, PPE, category codes, template codes, default areas, library links (regs/procs/checklists/talks/tasks). `POST /admin/sites/{id}/setup {industryCode}` applies them to a site and creates its QR posters. Library task packs link to the same ids.

## 3.8 Testing and CI

- `pytest` (35): workflow rules, verifier separation, after-photo, any-Fail, versions, site scope 404, anonymity through the seal, QR rate limit, MFA, sync idempotency/dependency/conflict, audit chain, signed links (valid/expired/tampered/other record).
- `portal/e2e/e2e-real.cjs` (Playwright, 84 checks): seeds a fresh DB, starts the real server, drives phone and admin flows incl. offline → sync, extreme triage alert, inspection fail → action, Tamil QR, MFA enrolment with computed TOTP, site wizard, template approval by a different author, chain verify, scope isolation.
- Library: Playwright over every route/hub/pack at phone and desktop sizes (0 errors, 0 overflow); weekly link checker on all 396 document links (opens/closes a GitHub issue).
- GitHub Actions `portal.yml`: typecheck + build, pytest ×2 (disk/db storage), 100-user load test, Docker image start-up check, one-command install on an Arm runner incl. backup/restore, Android APK + release `portal-v2.0.N`. `android.yml`: library APK `v4.0.N`. Render deploys only when checks pass.

## 3.9 Known limits and what is next

- Phase 2 (not built): incidents with live statutory clocks (rule sets and timer rules are seeded and shown, with status labels), equipment registers with examination schedules, man-hours and LTIFR, WhatsApp escalation, exports/digests per site.
- Phase 3: permits to work with gas tests, HIRA/JSA, toolbox talks with QR attendance, certificate expiry, AI photo-to-draft.
- Writes serialise on the per-organisation audit lock: ~1.3 s per create at 300 simultaneous users on one worker — fine for a 5-site pilot.
- Android push needs Firebase (FCM); Web Push needs VAPID keys set on the server. Email needs `SMTP_URL`.
- Legal values (`VERIFY.md`) and library text (`CONTENT-REVIEW.md`) need a qualified reviewer; translations need site-staff review.
