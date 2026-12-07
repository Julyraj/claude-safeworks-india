# SafeWorks Portal 2.0 — API contract

JSON over HTTPS under `/api/v1`. Types are in `web/src/shared/types.ts` (the server's Pydantic models mirror them; names below refer to those types). Auth is `Authorization: Bearer <token>`. Every route checks role **and site scope** on the server; a record outside the caller's sites answers `404` (never `403`, so ids cannot be probed). Errors are `ApiError` with these codes: `bad_request` 400, `unauthorized` 401, `forbidden` 403, `must_change_password` 403, `mfa_required` 403, `not_found` 404, `conflict` 409, `too_large` 413, `rate_limited` 429, `server_error` 500. Error messages honour `Accept-Language` (en, hi, ta, kn) through the server's translation packs.

Role scope (brief §4): roles are per site (`user_site_roles`; `site_id null` = all sites, only `hse_manager`, `admin`, `auditor`). "Officer and above" = `site_safety_officer`, `site_head`, `hse_manager`. `admin` configures but never triages, assigns, verifies or sees medical data or anonymous identity. `auditor` is read-only, time-limited. Reporters see only their own reports; action owners their own reports and assigned actions.

## Auth and me

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| POST `/auth/login` | anyone | `LoginRequest` → `LoginResponse` | `login` is an employee code or an email. Lock after `MAX_FAILED_LOGINS` in 15 min. If the user's roles need MFA (`OrgSettings.mfaRequiredRoles`) the response has `mfaRequired: true` and a pre-auth token valid 10 min only for `/auth/mfa*` (and `mfaEnrolled`). Kind `admin` is for the console (admin, hse_manager, site_head, site_safety_officer, auditor); kind `field` for everyone. |
| POST `/auth/mfa/enrol` | pre-auth or signed in | → `MfaEnrolResponse` | TOTP secret (encrypted at rest) is pending until confirmed. Once MFA is set up, enrol and confirm need a session that has passed MFA (403 `err.mfa_already_enrolled`); a lost authenticator is reset by an admin. |
| POST `/auth/mfa/confirm` | pre-auth or signed in | `{code}` → `LoginResponse` | Confirms enrolment and signs in. Audit `mfa_enrol`. |
| POST `/auth/mfa` | pre-auth | `{code}` → `LoginResponse` | 6-digit TOTP, ±1 step; 5 tries then lock 15 min. |
| POST `/auth/enrol` | anyone | `EnrolRequest` → `LoginResponse` | One-time enrolment code issued by an officer (24 h); sets the password; signs in as `field`. |
| POST `/auth/logout` | signed in | → `{ok:true}` | Revokes the session. |
| POST `/auth/password` | signed in (also when must_change) | `{current,new}` → `{ok:true}` | Rule: 12+ chars for staff, 8+ for workers, letters and numbers; revokes other sessions. |
| GET `/me` | signed in | → `Me` | `Me.preferences` = `{digest, quietHours}` as saved; `Me.pushPublicKey` = the VAPID application server key, `null` when the server has no VAPID keys. |
| PUT `/me/preferences` | signed in | `Preferences` → `Me` | A `language` the server does not offer (`LANGUAGES` setting, English only by default) is saved as `en` |
| GET `/version` | anyone | → `{version, serverTime, languages}` | `languages` = what this server offers, e.g. `["en"]` |
| POST `/me/devices` | signed in | `PushSubscriptionBody` → `{ok:true}` | Web Push (VAPID) subscription (`PushSubscription.toJSON()`), keyed by `deviceUuid`; `subscription: null` unsubscribes. The field app's *Alerts on this phone* switch calls it. |
| POST `/me/privacy-ack` | signed in | `{version}` → `{ok:true}` | |

## Sync (the field app's main channel)

| Method, path | Who | Body → response |
|---|---|---|
| POST `/sync/push` | signed in | `SyncPushRequest` → `SyncPushResponse` |
| GET `/sync/pull?cursor=&deviceId=` | signed in | → `SyncPullResponse` (2.1 adds `departments`, `me.departmentId`, `directory[].departmentId`, and the open + last-30-days actions of my department) |

Push rules (brief §13): each command is applied inside one transaction; `commandId` is the idempotency key — a repeat returns the stored result with status `duplicate`, **except a command whose stored result is `rejected`: it can be re-sent with the same `commandId` (after the person fixed it, or after a dependency synced) and is applied afresh**. Commands are applied in request order after their `dependsOn`; a command whose dependency failed is `rejected` with code `dependency_failed`. Validation failures are `rejected` with a readable `error` (the phone shows "fix and resend"). A triage or a transition on a record someone else already changed is `conflict_saved_as_comment`: the content is stored as a `comments` row of kind `rejected_offline_decision` and the result says so. `observation create` with an existing `clientUuid` is `duplicate`. Server assigns `caseNo` (`<site code>-OBS-<year>-<00001>`, ACT, INS). Media referenced in a payload becomes `media` rows with `upload_status = pending`; the result carries `uploads` (one `PUT /media/{clientUuid}` URL each). The same ops exist as plain REST routes below for online clients (web, admin); both paths call the same workflow functions.

Pull: with no cursor (or one older than 30 days) `full: true` and the whole scope; otherwise only rows with `updated_at > cursor` plus tombstones. Scope: reference data for the caller's sites; observations = mine (via reporter id or the anonymous seal hash) plus, for officer and above, the site's open observations and the last 30 days (a pull with a cursor drops the "open or last 30 days" limit and sends every report in scope that changed since the cursor, so a phone that already holds an old report hears when someone else closes, merges or discards it); actions = owner/verifier mine plus site scope for officer and above; runs = mine plus scheduled runs for my role at my sites; templates = active versions in scope plus versions used by my open runs.

## Media

| Method, path | Who | Notes |
|---|---|---|
| PUT `/media/{clientUuid}` | signed in as the person who created the media row (not auditor-only accounts), or a public upload ticket. A photo already stored with a matching capture fingerprint cannot be replaced (409 `err.media_locked`) | Raw bytes with `Content-Type` (image/jpeg, image/png, image/webp, audio/webm, audio/mp4, audio/ogg). Server sniffs the type, enforces 10 MB, computes SHA-256 and sets `hash_match`, never re-encodes. Returns `Media`. Repeating an upload is idempotent. |
| GET `/media/{id}` | viewer of the parent record | → `Media` (fresh signed `url`). |
| GET `/files/{key}?e=&s=` | signed link | Bytes (existing route; thumbnails are the same file — the client scales). |

## Observations

| Method, path | Who | Body → response |
|---|---|---|
| GET `/observations?siteId=&status=&band=&type=&category=&areaId=&employerId=&q=&from=&to=&mine=1&critical=unacked&page=&pageSize=` | reporter (mine=1 only), officer+ | → `Paged<ObservationSummary>` critical first then oldest when `status=submitted`. `critical=unacked` keeps the stop-work alerts that still need an acknowledgement (rule below); any other value is 400. The same filter applies to the CSV and XLSX exports |
| GET `/observations/{id}` | reporter (own), owner/verifier of a linked action (no reporter identity), officer+ | → `ObservationDetail` |
| GET `/observations/{id}/duplicates` | officer+ | → `DuplicateSuggestion[]` (same site+area, category overlap, within `duplicateWindowHours`, not closed/discarded; same asset or GPS within `duplicateRadiusM` add weight; max 5) |
| POST `/observations` | signed in (not auditor-only accounts: 403) | `ObservationCreate` → `ObservationDetail` + `uploads` (online create; same as sync op). At least one category; `immediateAction` required when `fixedOnSpot`; a `capturedAt` more than 5 minutes ahead of the server is replaced by the received time (claimed time kept in the report's extra details); a category's required extra fields are required when `extra` is sent (signed-in reports); `imminentDanger` is ignored for `good_practice` |
| POST `/observations/{id}/triage` | officer+ of the site | `TriageRequest` → `ObservationDetail` |
| POST `/observations/{id}/comments` | reporter (own), officer+ | `{clientUuid, body}` → `Comment` |
| POST `/observations/{id}/reply` | reporter (own), status returned | `{clientUuid, body, media}` → `ObservationDetail` (status back to submitted) |
| POST `/observations/{id}/reopen` | officer+, hse_manager | `{reason}` → `ObservationDetail` (closed → action_assigned) |
| POST `/observations/{id}/ack-critical` | site_head, officer, hse_manager | → `ObservationDetail` |

Stop-work alert that still needs an acknowledgement (one rule, used by `critical=unacked`, the `critical_ack_watcher` job, the digest line "Critical alerts open", the console's "What needs attention" card and the phone's home card): the report was raised with `imminentDanger` **or** its `riskBand` is `extreme`, **and** `criticalAckedAt` is empty, **and** its status is `submitted`, `returned`, `action_assigned` or `escalated`. Server: `critical_unacked_sql()` in `workflow/observations.py`. The phone counts from its offline copy, so the web code carries the same rule in `web/src/shared/critical.ts`; the two are changed together.

Triage rules (brief §5.2, §6.1): `accept_assign` needs `categoryCodes` (≥1), `likelihood`, `severity`, `is3786Code`, `employerInvolvedId` (may be the own company) and ≥1 action; band from the site's active matrix version, version id stored on the observation and the decision; band `extreme` (or `imminentDanger`) requires `interimControl` and fires the stop-work alert to site head + HSE manager (push+email, `critical: true`, needs ack). `accept_fixed_on_spot` and `reviewed_no_action` close the observation (reason code+text required for reviewed_no_action and discard). `return_to_reporter` needs `question` and is refused for anonymous/QR reports. `merge_duplicate` needs an open master in the same site; the duplicate's reporter is notified when the master closes. `escalate_incident` records `learnedAt`, creates an `incidents` row with the same case number and status `escalated`. Decisions are append-only (`triage_decisions`). Un-triaged reports: reminder to the officer after `triageSlaWorkingDays`, to the site head after `triageEscalateWorkingDays` (job). When the last action of an observation is verified → observation `closed`, `closureSummary` = joined completion notes (officer may edit via `PUT /observations/{id}/closure-summary` before the notice goes; notice sent by job 30 min later). Category extra fields (`ObservationCreate.extra`, defined per category in `Category.extraFields`, plus `onBehalfOf` and a QR reporter's `employerName`) have no column of their own: they are stored as one system comment (`extra:{…}`, hidden from comment lists) and returned as `ObservationDetail.extra`. Reporter identity: `reporterName` is visible only to officer+ of that site; anonymous reports store the id only in `observation_reporter_seals` (AES-GCM + HMAC) and `mine` is computed from the hash.

## Actions

| Method, path | Who | Body → response |
|---|---|---|
| GET `/actions?siteId=&status=&band=&ownerId=&departmentId=&mine=1&verify=1&department=1&overdue=1&q=&page=` | owner (mine), closure approvers (`verify=1` = completed actions at my sites not mine), department members (`department=1` = actions assigned to my department at my sites; empty when I have none), officer+ | → `Paged<ActionSummary>` (each carries `departmentId`, the owner's department when it was assigned) |
| GET `/actions/{id}` | owner, verifier, officer+, members of the action's department (read-only: `can` stays false) | → `ActionDetail` |
| POST `/actions` | officer+ | `ActionCreateRequest` → `ActionDetail` |
| POST `/actions/{id}/start` | owner | → `ActionDetail` |
| POST `/actions/{id}/complete` | owner | `ActionCompleteRequest` → `ActionDetail` (+uploads). Rejected without `completionNote`, `causeAddressed` and ≥1 `purpose:"after"` photo. |
| POST `/actions/{id}/verify` | a safety officer of the site or the HSE manager who is neither owner nor completer (the `verifier` role and the site head get **403** since 4 Dec 2026) | `ActionVerifyRequest` → `ActionDetail`. Owner/completer get **403**. `not_effective` → `reopened`, same owner, new `dueAt` from the band rule, `reopenCount+1`. |
| POST `/actions/{id}/requests` | owner | `ActionRequestCreate` → `ActionDetail`. A dispute sets status `disputed` and pauses the ladder `disputePauseDays`. The 3rd date-change request needs the site head. A date change's `proposedDueAt` must be in the future (400). |
| POST `/actions/{id}/requests/{rid}/decide` | officer (site head when the officer is the owner), site_head, hse_manager | `ActionRequestDecide` → `ActionDetail`. Approved date change moves `dueAt` (to `newDueAt`, else the proposed date), never `originalDueAt`. Rejected dispute → `open`, same owner. Reassigned → new owner, `open`. **An approved dispute requires `newOwnerUserId` (400 "Choose the new owner." without it) and acts as a reassignment**: the action goes to the new owner, status `open`. |
| POST `/actions/{id}/cancel` | officer+ with `approvedByUserId` = a site head/HSE manager of the site | `ActionCancelRequest` → `ActionDetail` |
| POST `/actions/{id}/reassign` | officer+ | `{newOwnerUserId, reason}` → `ActionDetail` |
| POST `/actions/{id}/comments` | owner, verifier, officer+ | `{clientUuid, body, media?}` → `ActionEvent` |

Due date (brief §8.2): from `due_date_rules` for the site (or company default) at creation — extreme 72 h, high 7 d, moderate 30 d, low 90 d; extreme/high need `interimControl`. Overdue is computed. Ladder (§8.4) run by the jobs: owner reminders at T-7, T-3, T-0 days (extreme: T-24 h, T-4 h, T-0), escalation T+1 d to officer and site head, T+3 d to HSE manager (extreme: T+2 h, T+24 h); at most `dailyPushCap` reminder pushes per person per day, the rest into the digest; critical alerts never capped; quiet hours for non-critical pushes. A step belongs to the due date it was counted from: when the due date changes (an approved date change, or a closure found not effective) the steps of the new date fire again, except those whose time had already passed when the date was set.

## Inspections

| Method, path | Who | Body → response |
|---|---|---|
| GET `/inspections/templates?siteId=` | signed in | → `TemplateVersion[]` active versions that apply to the site (industry/area/asset) |
| GET `/inspections/runs?siteId=&status=&mine=1&page=` | inspector (mine), officer+ | → `Paged<RunSummary>` |
| GET `/inspections/runs/{id}` | inspector, officer+ | → `RunDetail` |
| POST `/inspections/runs` | signed in (any role at the site) | `RunStartRequest` → `RunDetail` (locks the template version; `scheduled` → `in_progress` when `scheduleId` given) |
| PUT `/inspections/runs/{id}/answers` | inspector | `{answers: Answer[]}` → `RunDetail` (upsert by question+repeatIndex; last write wins by `answeredAt`). A number answer must be numeric and a choice answer one of the question's options or NA (400 `err.answer_invalid`) |
| POST `/inspections/runs/{id}/submit` | inspector | `RunSubmitRequest` → `RunDetail`. Rejected while any required question is unanswered, or any flagged answer with `actionOnFail` has no `action`. Creates actions (source `inspection_answer`), computes `scorePct` (N/A excluded) and `result` (any-Fail rule), sets status `completed` — or `closed` straight away when the run raised no actions and has none open (a clean run is finished at submit; otherwise it closes when its last action is verified) — marks `repeatFinding` when the same question failed in the previous completed run at the same area/asset, stores the locked HTML report (`report_media_id`, kind html) and sets asset `do_not_use` when `tagStatus` says so. |
| GET `/inspections/runs/{id}/report` | inspector, officer+ | → `text/html` printable report (each photo beside its item; browser "Save as PDF") for API clients that send the bearer header |
| POST `/inspections/runs/{id}/report-link` | inspector, officer+ (scope checked now) | → `{url, expiresAt}`: a 5-minute signed link to the report for a new browser tab (see "Signed links"); audit `export` |
| POST `/inspections/runs/{id}/reopen` | admin, hse_manager | `{reason}` → `RunDetail` (report marked superseded) |
| POST `/inspections/runs/{id}/cancel` | officer+ | `{reason}` → `RunDetail` |

## Notifications, dashboard, exports

| Method, path | Who | Response |
|---|---|---|
| GET `/me/notifications?unread=1&page=` | signed in | `Paged<Notification>` |
| POST `/me/notifications/{id}/read`, `/ack` | signed in | `{ok:true}`; ack on a critical item also sets `observations.critical_acked_at` |
| POST `/me/notifications/read-all` | signed in | `{ok:true}` |
| GET `/dashboard?siteIds=a,b&from=&to=` | officer+, auditor, site viewers | `Dashboard` (drafts never counted; `n` on every KPI; percent-safe hidden under 30 behaviours) |
| GET `/exports/{observations|actions|inspections}.{csv|xlsx}?…same filters…` | officer+, admin, auditor — only for the sites where they hold that role (a verifier cannot export; with no site given, only those sites are exported) | `.csv`: UTF-8 with BOM (Excel opens Tamil correctly); text that starts with = + - @ tab or CR gets a leading apostrophe so a spreadsheet never runs it as a formula. `.xlsx`: a real Excel workbook (bold frozen header with filters, India-time dates). Audit `export` (`recordId` = format). Observations add *Reporter department* (only where the viewer sees reporter names); actions add *Overdue* and *Department* |
| GET `/exports/report.xlsx?siteIds=&from=&to=` | officer+, auditor | One workbook: *Summary* (site-level insights for the period, in the viewer's language), *Reports*, *Actions*, *Departments*. Period defaults to the last 90 days. One export towards the hourly limit |
| GET `/insights?level=me|department|site&siteIds=&from=&to=` | signed in (any role) | → `Insights` (2.1). `me`: my reports (named and my own anonymous ones, found through the seal; only I see them) and actions owned by me. `department`: named reports by members of my department and actions assigned to it; 404 when I have no department. `site`: everything at my sites (or the chosen ones in scope), plus `byDepartment`. Counts only, never names; anonymous and QR reports never count towards a department. Period defaults to 90 days; ≤ 120 days → weekly `trend`, else monthly |

## Public (no login)

| Method, path | Response |
|---|---|
| GET `/public/qr/{token}` | `QrInfo`; increments `scan_count` |
| POST `/public/qr/{token}/observations` | `QrObservationCreate` → `QrObservationResponse`. Rate limits: 30 per token per hour, 10 per IP per hour (salted hash, 24 h), 15 MB, honeypot field must be empty → else 429/400. A 429 says when the same report can be sent again: `details.retryAfterSeconds` and the `Retry-After` header (until the counter that refused it starts again, read from the counter itself and never longer than the rest of the hour); a refused report is not counted and leaves nothing behind. The same `clientUuid` sent again returns the same case, makes no second report, and lists upload links only for the photos the server still waits for (it counts against the limits). Channel `qr`, no account; named reports store name/phone encrypted. The general request limit (`USER_RATE_LIMIT`) answers 429 with the same two fields. |
| PUT `/public/upload/{ticket}` | bytes → `Media` (ticket = signed, 1 h, one media row). A ticket that has run out or cannot be read → 403; send the report again for a new one. |
| GET `/public/status/{caseNo}?s=` | `PublicStatus` |
| GET `/health` | `{ok:true, version, time}` |
| GET `/links/qr-codes/{id}/poster?t=&lang=&size=` | signed link (no bearer token) → the poster HTML (see "Signed links") |
| GET `/links/inspection-runs/{id}/report?t=` | signed link (no bearer token) → the locked report HTML |

## Signed links (pages opened in a new tab)

A new browser tab cannot send the `Authorization` header, and a bearer token must never be put in a URL (history, logs, `Referer`). So the console and the field app ask for a link first and open that:

1. `POST /admin/qr-codes/{id}/poster-link` `{lang?: "en,hi,ta,kn", size?: "A4"|"A5"}` or `POST /inspections/runs/{id}/report-link` (bearer, normal role and site-scope checks; out of scope = 404) → `{url, expiresAt}`. Each issue writes an audit row (`export`, `changes.signedLink`).
2. The client opens `url` (`/api/v1/links/…?t=<ticket>`). The ticket is `security.sign_ticket` (HMAC-SHA256 with `FILE_SIGNING_SECRET`) over a purpose (`link:qr-poster` / `link:run-report`), the record id and the user id, and expires after **5 minutes**.
3. The GET route checks the signature, the purpose, the expiry and that the ticket's record is the one in the path — any failure is **403 `link_expired`** — then loads the user again and re-checks role and scope (a user suspended or moved off the site meanwhile gets 404).

The bearer routes `GET /admin/qr-codes/{id}/poster` and `GET /inspections/runs/{id}/report` stay for API clients. There is no `access_token` query parameter anywhere.

## Admin (`kind: admin` session; `admin` for people/config, `hse_manager` for safety configuration, officers for their site's areas/QR/schedules/template copies, `auditor` read-only)

| Resource | Routes |
|---|---|
| Sites | GET/POST `/admin/sites`, GET `/admin/sites/{id}` (→ `Site` + `areas` + `qrCodes`); every site in both carries `peopleCount` (active logins with a role at the site plus directory people without one), `areaCount` and `admins` `[{id, name, employeeCode}]` (its site administrators); `workerCount` is the planned number of employees, PUT `/admin/sites/{id}` (main administrator; a site administrator for their own site, where `workerCount` and `active` are kept as they were), DELETE `/admin/sites/{id}` with JSON body `{reason}` (soft delete; reason required), POST `/admin/sites/{id}/setup` `{industryCode, areas?: string[]}` = the 3-step wizard: sets the industry, creates the areas (names that match the industry's default areas keep their code, translations and area type; other names become `A01…` of type `other`; no `areas` = the industry defaults), activates the industry's categories and templates, creates a site QR and one QR per area → `SiteSetupResult` `{site, areas, areasCreated, categoriesEnabled: string[], templatesEnabled: string[], posters: QrCode[]}` (posters = the site QR first, then one per area; idempotent) |
| Areas | GET/POST `/admin/sites/{id}/areas`, PUT/DELETE `/admin/areas/{id}` (DELETE body `{reason}`), POST `/admin/sites/{id}/areas/import` (CSV: code,name,type,parent[,name_hi,name_ta,name_kn]) → `ImportResult` |
| Assets | GET/POST `/admin/assets?siteId=`, PUT/DELETE `/admin/assets/{id}`, POST `/admin/assets/import` (CSV: site_code,tag_no,asset_class[,make_model,serial_no,swl_kg,area_code,next_exam_due]; with `{siteId, csv}` the site_code column may be left out and rows go to that site) → `ImportResult` |
| QR codes | GET `/admin/qr-codes?siteId=`, POST `/admin/qr-codes` `{targetType,targetId,label,prefill}`, POST `/admin/qr-codes/{id}/rotate` `{reason}` (old token answers 410; the reason goes in the audit row), PUT `/admin/qr-codes/{id}` (label/active), POST `/admin/qr-codes/{id}/poster-link` `{lang?, size?}` → `{url, expiresAt}` (see "Signed links"), GET `/admin/qr-codes/{id}/poster?lang=en,hi,ta,kn&size=A4` (bearer) → printable HTML poster ("See a hazard? Scan to report in 30 seconds" in the chosen languages, QR as inline SVG) |
| Users | GET `/admin/users?q=&siteId=&role=&status=&page=&pageSize=&sort=&dir=` → `Paged<UserAdmin>`, GET `/admin/users/{id}` → `UserAdmin`, POST `/admin/users/{id}/enrolment-code` (whoever holds the code sets that account's password, so it is issued by the main administrator for any account, by a site administrator for an account of their own site, and by officers and site heads only for people below them at sites where they are officer or above, else 403 `err.enrol_code_not_allowed`, also for an account without any role; the EHS Head issues none, 403 `err.enrol_code_hse`: owner decision of 6 Dec 2026), POST `/admin/users` `UserCreate` (an `auditor` role needs `expiresAt`; phone, where given, 7–16 digits with an optional +, also for people, contractors and the QR form) → `UserAdmin` + `UserCreated` `{tempPassword, enrolmentCode, enrolmentExpiresAt}` (one is set: a temporary password for `employee_code`/`email` logins, or the first 24-hour enrolment code `ABCD-EFGH` for `enrolment_code` logins; shown once), PUT `/admin/users/{id}`, POST `/admin/users/{id}/roles` `{roles}`, POST `/admin/users/{id}/reset-password` → `{tempPassword}`, POST `/admin/users/{id}/enrolment-code` → `{code, expiresAt}`, POST `/admin/users/{id}/unlock`, POST `/admin/users/{id}/status` `{status}`, POST `/admin/users/{id}/mfa/reset`, POST `/admin/users/{id}/devices/{deviceId}/revoke`, POST `/admin/users/import` (CSV: name,employee_code,email,language,employer,trade,phone,role,site_code) → `ImportResult` + `tempPasswords` (employee code → one-time password for each new user) |
| Site administrators (migration 022) | Role `site_admin`, given for one site by the main administrator (`admin`). **Who may change what:** the main administrator everything; a site administrator the people, logins, roles, areas, equipment and QR codes of their own site. POST `/admin/users`: a site administrator's `roles` must all be at their own sites and among reporter, action_owner, verifier, site_safety_officer, site_incharge, department_head, site_head (else 403 `err.role_not_grantable`); an employee code or email that already has an account answers 409 `err.add_existing`. POST `/admin/users/{id}/roles`: the main administrator replaces every role; a site administrator replaces only the rows of their own sites (never a `site_admin` row, never their own roles: 403 `err.own_roles`; `{roles: []}` takes the person off the site). POST `/admin/sites/{id}/members` `{login, role, medicalData?}` adds a person who already has an account, by exact employee code or email (404 `err.member_not_found`); the main administrator may give `site_admin` this way. DELETE `/admin/sites/{id}/members/{userId}?role=` takes one role away. PUT, reset-password, enrolment-code, unlock, status, mfa/reset and device revoke need the account to be **manageable**: every role of the person is at a site the caller administers; otherwise 403 `err.person_other_sites`. `UserAdmin` carries `manageable` and `worksElsewhere`; callers who are not all-sites roles get only the roles held at their own sites, and an account with no role there answers 404. Where `admin` needs a second sign-in step, `site_admin` does too |
| Departments (2.1) | GET `/admin/departments` → `Department[]` (with `memberCount`); POST/PUT `/admin/departments/{id}` `{code, name: I18n, sort, active}` (admin; `code` 1–20 letters, digits, `-`, `_`, stored upper-case, unique per company); DELETE (body `{reason}`) soft-deletes and takes the department off its members — past actions and reports keep their snapshot. Users and people take `departmentId` (null = none; left out of a user PUT = unchanged); the user CSV import takes an optional `department` column (department code) |
| People, contractors | CRUD `/admin/people`, `/admin/contractors` (+ `siteIds`; DELETE body `{reason}`), POST `/admin/people/import` (CSV: name[,phone,employer,trade,worker_type,language,site_code]) → `ImportResult`. A person is listed under the sites in `siteIds` (table `person_sites`) and under every site where their login holds a role. GET `/admin/people?siteId=` returns everyone to the all-sites roles and the people of their own sites to everyone else. Writing: the main administrator; a site administrator for a person listed under their sites only (`siteIds` required and within their sites; a person also listed elsewhere answers 403 `err.person_other_sites`) |
| Categories | GET/POST `/admin/categories` (`?all=1` includes inactive), PUT/DELETE `/admin/categories/{id}`, POST `/admin/categories/reorder` `{ids: string[]}` (new order) → `Category[]` |
| Risk matrices | GET `/admin/risk-matrices` → `RiskMatrixVersion[]` (every version of every matrix, flat; each carries `matrixId`, `name`, `size`), POST `/admin/risk-matrices/{id}/versions` (new draft from current), PUT `/admin/risk-matrix-versions/{id}`, POST `/admin/risk-matrix-versions/{id}/activate` (approver ≠ author; retires the previous active; sites keep their version until changed), POST `/admin/sites/{id}/risk-matrix` `{versionId}` |
| Due-date rules, ladders | GET/PUT `/admin/due-date-rules` (array), GET/PUT `/admin/ladders` |
| Rule sets | GET `/admin/rule-sets`, POST `/admin/rule-sets/{code}/enable` `{reviewedBy}` (refused for `draft_rule`, or when a timer rule has no deadline), POST `/admin/rule-sets/{code}/disable`, POST `/admin/sites/{id}/rule-set` `{code, effectiveFrom}` (audit `config_change`) |
| Industries | GET `/admin/industries` → `IndustryProfile[]` (with `defaultAreas`: English names of the industry's default areas, step 2 of the wizard) |
| Inspection templates | GET `/admin/inspections/templates` → `TemplateVersion[]` (one per template: its newest version, so drafts in progress show), POST `/admin/inspections/templates` `{code,name,type,…}` → the new draft `TemplateVersion` (v1), GET `/admin/inspections/templates/{id}` → `TemplateVersion[]` (all versions, oldest first), POST `/admin/inspections/templates/{id}/versions` (new draft copied from the latest), PUT `/admin/inspections/template-versions/{id}` (full sections/questions document while draft), POST `/admin/inspections/template-versions/{id}/submit` (→ in_review), POST `.../approve` (approver ≠ author → active; previous active → retired; `active_version_id` updated), POST `.../retire`, POST `/admin/inspections/templates/{id}/copy` `{code,name}` → the copy's draft `TemplateVersion` (officers may copy; editing, submitting and approving are admin / HSE manager), DELETE template (soft). Create, versions, PUT, submit, approve and retire all answer `TemplateVersion`. |
| Schedules | GET/POST `/admin/inspections/schedules?siteId=`, PUT/DELETE `/admin/inspections/schedules/{id}` |
| Translations | GET `/admin/translations?lang=` → `TranslationPack` (the web packs `web/src/shared/i18n/*.<lang>.json` + overrides + missing keys), PUT `/admin/translations/{lang}` `{overrides}` (empty text removes an override), GET `/admin/translations/export?lang=` (JSON file `{lang, strings}`), POST `/admin/translations/import` `{lang, overrides}` (or `{lang, strings}`) → `{imported}` + `TranslationPack` |
| Audit | GET `/admin/audit-log?from=&to=&actor=&action=&recordType=&recordId=&siteId=&siteCode=&q=&page=&pageSize=&sort=at&dir=` → `Paged<AuditRow>` (`q` searches action, record type, record id and reason), POST `/admin/audit-log/verify` → `AuditVerify` (recomputes the hash chain). What an anonymous reporter did on their own report (the report, its photos, their comments; an anonymous report cannot be returned with a question, so there is no reply) comes with `actorName: null` and `actorRole: "anonymous_reporter"`, also for rows written before 6 Dec 2026, and `actor=` does not find those rows |
| Notifications log | GET `/admin/notifications-log?status=&channel=&eventType=&from=&to=&q=&page=&sort=at&dir=` (admin, HSE manager) → `Paged<NotificationLogRow>`; `recipientName` is `null` on the notice that tells the reporter of an anonymous report what became of it |
| Privacy | GET `/admin/privacy/notices` → `PrivacyNotice[]`, POST `{version?, body: {en, hi?, ta?, kn?}, effectiveFrom}` (publishes the next version, retires the previous) → `PrivacyNotice[]`; GET `/admin/privacy/requests` → `PrivacyRequest[]`, POST `{personName, identifier, type, details}` (due 30 days after receipt) → `PrivacyRequest[]`, PUT `/admin/privacy/requests/{id}` `{status?, response?}` (`answered`/`rejected` close it) → `PrivacyRequest[]` |
| Retention | GET/PUT `/admin/retention-policies` (array of `RetentionPolicy`) → `RetentionPolicy[]`, GET `/admin/legal-holds` → `LegalHold[]`, POST `{scopeType, scopeId?, reason}` (`scopeId` null = every record of that type) → `LegalHold[]`, POST `/admin/legal-holds/{id}/release` → `LegalHold[]`, POST `/admin/retention/dry-run` → `RetentionDryRun` (counts only; no deletion in 2.0; the weekly job only reports) |
| Settings | GET `/admin/settings` → `OrgSettingsAdmin` = the flat `OrgSettings` + `orgName`, `legalName`, `address`, `phone`; PUT the same shape (unknown keys are dropped, `statusLabels` are read-only, the four organisation fields need the admin role, and so does a change of `mfaRequiredRoles`: 403 `err.mfa_roles_admin_only`; the list sent back unchanged passes, so the EHS Head still saves the other settings) → `OrgSettingsAdmin` |
| Health | GET `/admin/health` → `Health` |
| Observations/actions/runs | the same read routes as above with all-sites scope for admin/HSE/auditor; admin console triage uses the same `/observations/{id}/triage` |

### Admin request conventions

- **CSV imports** (users, people, areas, assets) are sent as JSON `{csv: "<text>"}` (assets may add `siteId`); raw `text/csv` and multipart `file` uploads are accepted too. The first row is the header (case-insensitive). → `ImportResult {created, updated, skipped, errors: [{row, message}]}`.
- **Edit bodies** (sites, areas, assets, categories, contractors, people, users, schedules, due-date rules, ladders, retention policies, risk-matrix versions) may carry the read-only fields of the record as it was loaded (`id`, `version`, `createdAt`, `updatedAt`, and e.g. `Site.areas`/`qrCodes`, `Area.siteId`, `Asset.qrToken`, `PersonAdmin.phoneMasked`, `RiskMatrixVersion.matrixId/name/size/status/statusLabel`); they are ignored. Any other unknown key is still refused with 400.
- **Registers** take `?sort=<column>&dir=asc|desc` (unknown columns fall back to the default order; empty values sort last): observations `receivedAt|caseNo|status|capturedAt`, actions `dueAt|caseNo|status`, inspection runs `dueAt|caseNo|status`, users `lastLoginAt|name|status`, audit log and notifications log `at`.
- **Deletes with a reason** send it as a JSON body: `DELETE …` `{reason}`.

### Admin response shapes (console only; TypeScript in `web/src/admin/types.ts`)

| Type | Fields |
|---|---|
| `SiteSetupResult` | `site: Site, areas: Area[], areasCreated: number, categoriesEnabled: string[], templatesEnabled: string[], posters: QrCode[]` |
| `UserCreated` (merged into `UserAdmin`) | `tempPassword: string \| null, enrolmentCode: string \| null, enrolmentExpiresAt: string \| null` |
| `OrgSettingsAdmin` | `OrgSettings` + `orgName, legalName, address, phone` |
| `NotificationLogRow` | `id, at, eventType, recordType, recordId, recipientName, channel (inapp\|push\|email\|whatsapp\|sms), language, title, critical, status (queued\|sent\|delivered\|failed\|acknowledged), attempts, sentAt, error, costEstimateInr` |
| `PrivacyNotice` | `version, status (active\|retired), effectiveFrom, body: {en, hi?, ta?, kn?}, createdAt` |
| `PrivacyRequest` | `id, personName, identifier, type (access\|correction\|erasure\|nomination\|grievance), details, receivedAt, dueAt, status (open\|in_progress\|answered\|rejected), handledBy, handledByName, response, closedAt` |
| `RetentionPolicy` | `id, recordType, retentionYears, basisNote, endAction (erase\|anonymise), statusLabel` |
| `LegalHold` | `id, scopeType, scopeId, reason, placedBy, placedByName, placedAt, releasedAt, releasedBy` |
| `RetentionDryRun` | `checkedAt, byRecordType: {<type>: {candidates, endAction, retentionYears, legalHold}}, legalHolds, note` |

## Audit log and hash chain

Every create/update/transition/delete, login (success/fail), permission or configuration change, export and sensitive view writes one `audit_log` row inside the same transaction. `hash = sha256(prev_hash + "|" + canonical_json(at, org_id, actor_user_id, action, record_type, record_id, changes, reason))`; `prev_hash` is the previous row's hash in the same organisation (a per-org advisory lock serialises inserts). `POST /admin/audit-log/verify` walks the chain and reports the first bad id. Sensitive fields (phones, contacts) are masked inside `changes`. What an anonymous reporter does on their own report is written with no actor, the role `anonymous_reporter`, no device and no address hash (`workflow/observations.py: audit_as`); older rows keep their stored actor, because the chain covers it, and are masked when read (`hide_anonymous_actors`).

## Jobs (asyncio tasks in the server process, `RUN_JOBS=true`; one process wins each job through `job_marks` + `select … for update skip locked`)

| Job | Every | Does |
|---|---|---|
| critical_ack_watcher | 1 min | stop-work alert that still needs an acknowledgement (rule under Observations) and is older than `criticalAckMinutes` → repeat push + email to site head and HSE manager, `escalations` row |
| ladder | 15 min | reminder ladder steps, triage SLA reminders, verification SLA reminders; respects quiet hours and the daily cap; marks `reminder_sent`/`escalated` events |
| inspection_scheduler | daily 00:30 IST and on schedule change | creates `scheduled` runs from `inspection_schedules`, marks `missed` after grace |
| closure_notices | 5 min | sends the reporter the closure notice 30 min after the last verification (status link for QR) |
| digests | daily 07:30, Monday 07:00/08:00 IST | officer daily digest; weekly digests for site heads, HSE managers and owners |
| push_sender | 30 s | sends queued `push` notifications through Web Push (VAPID keys in env); failures recorded |
| email_sender | 30 s | existing outbox sender |
| retention_report | Sunday 03:00 | dry-run counts into `job_marks`/log only |

## Environment, regulatory conditions and the standards register (Stage B, migration 010)

How to use these screens: `docs/ENVIRONMENT.md`. "Operator" = a site user assigned to the plant. "Reader" = verifier, officer and above, auditor of the site, or an assigned operator. Every write is refused for auditor-only accounts; a record of another site answers 404.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/regulatory/instruments?siteId=&export=` | officer+, auditor | → instruments (latest and earlier revisions) or CSV | |
| POST `/regulatory/instruments` | officer+ | `{siteId, seriesId?, previousRevision, kind, authority, jurisdiction, referenceNo, scope, effectiveFrom, expiresOn?, responsibleUserId?, document:{name,content}, conditions:[{conditionNo, summary, parameter, unit, limitMin?, limitMax?, monitoringFrequency, evidenceRequired, ownerUserId?}]}` → `{id, series_id, revision}` | `seriesId` + `previousRevision` records a new revision; a stale revision → 409 |
| GET `/regulatory/instruments/{id}` · GET `…/document` | officer+, auditor | → instrument with conditions and its revision list · the authority's document | Download is audited |
| POST `/regulatory/instruments/{id}/confirm` | site head / HSE manager, not the recorder | → `{confirmed}` | Only confirmed revisions are used to judge results |
| GET `/environment/plants?siteId=` | reader | → `{plants, officerSites}` | Counts of open exceptions and results awaiting review |
| GET `/environment/setup/{siteId}` | officer+ | → `{people, conditions, controls}` | For the plant and plan editors |
| POST `/environment/plants` | officer+ | `{siteId, kind: stp\|etp, code, name, designCapacityKld, ownerUserId, points:[{code,name,stage}]}` | |
| GET `/environment/plants/{id}` | reader | → plant, points, operators, approved plan, proposed plan, `can*` flags | |
| POST `…/operators` | officer+ | `{userIds}` | Replaces the list |
| POST `…/plan` · POST `…/plan/{revision}/approve` | officer+ · site head / HSE, not the author | `{previousRevision, procedureRef, items:[{key, pointCode, parameter, unit, source, frequency, conditionSeriesId?, conditionNo, controlId?}]}` | A line may name a confirmed condition (its limit) and a control (why it is monitored) |
| GET/POST `…/logs` · POST `/environment/logs/{id}/accept` | reader / operator · operator other than the writer | shift log with `clientId` | One log per plant, date and shift |
| POST `…/flows` | operator | `{flowDate, stream: inlet\|outlet\|reuse\|discharge, qualifier: measured\|estimated\|missing, volumeKl?, note}` → `{id, revision}` | Missing has no volume; zero is a volume. A change needs a note, supersedes (never overwrites) the earlier row, is marked `late` when dated before today, and is audited with before and after |
| POST `…/results` | operator | `{clientId, itemKey, sampledAt, qualifier: measured\|estimated\|below_detection\|missing, value?, detectionLimit?, source?, sampleId, collector, custody, method, laboratory, report?, instrumentRef, calibrationRef, note, resampleOf?}` | Laboratory results need sample ID, method, laboratory and report. `resampleOf` must be a validated exceedance of the same plan line |
| GET `/environment/results?plantId=&status=&period=` · GET `/environment/results/{id}` · GET `…/report` | reader | → results · one result with `limit` (condition and control) · the laboratory report | Before validation `limit` is the one that will apply; afterwards the stored snapshot |
| POST `/environment/results/{id}/validate` | officer+, not the recorder | `{decision: validated\|rejected, note}` → `{status, evaluation: within\|exceeded\|not_evaluated, exceptionId?}` | Opens an exception for an exceedance or a result recorded as missing; attaches a resample to the original exception |
| GET `/environment/exceptions?siteId=&status=&export=` · GET `/environment/exceptions/{id}` | reader, or the exception's owner | → register or CSV · detail with result, resample, limit text, controls, actions, timeline, `can*` flags | |
| POST `/environment/plants/{id}/exceptions` | operator | `{kind: bypass\|abnormal_discharge\|equipment_failure, summary, detectedAt}` | Routed to the plant's owner |
| POST `/environment/exceptions/{id}/investigation` | owner or officer+ | `{revision, cause, containment}` | Stale revision → 409 |
| POST `…/actions` | officer+ | `{revision, action: ActionDraft}` | Creates an action with `sourceType: environmental_exception` in the shared register |
| POST `…/close` · POST `…/reopen` | safety officer or site head who neither owns nor investigated it · officer+ | `{revision, note}` | Close needs every action verified and, for an exceedance, a validated resample within the limit |
| POST `/environment/plants/{id}/missed-check` | officer+ | → `{opened: [caseNo]}` | Same check as the nightly job |
| GET `/environment/plants/{id}/monthly?period=YYYY-MM&export=` | reader | → live report with submitted revisions, or CSV | Exceptions detected in the month stay listed whatever their status |
| POST `…/monthly` · GET `/environment/reports/{id}` | officer+ · reader | `{period, previousRevision}` → `{id, revision}` · the frozen copy | Only after the month has ended |
| GET `/ims/standards` | officer+, auditor | → `{standards:[{…, editions}], canEdit, sites}` | References only |
| POST `/ims/standards` · POST `/ims/standards/{id}/editions` · PUT `/ims/editions/{id}/verification` | HSE manager | reference · edition · `{publicationStatus, publishedOn?, officialRef, verification: verified_secondary\|verified_official, verificationNote, reviewerName, reviewedOn}` | New editions are `unverified` |
| GET `/ims/sites/{siteId}?export=` | officer+, auditor | → `{adoptions, controls, metric:{applicable, current}}` or the evidence-index CSV | `current` = reviewed as current, review not overdue, at least one linked record |
| POST `/ims/sites/{siteId}/adoptions` · POST `/ims/adoptions/{id}/retire` | site head / HSE manager | `{editionId, state: adopted\|transition_review, basis, reason, adoptedOn}` · `{retiredOn, reason}` | `adopted` needs a published, verified edition. Retiring keeps the decision row, controls and evidence |
| POST `/ims/controls` · PUT `/ims/controls/{id}` · GET `/ims/controls/{id}` | officer+ · officer+ · officer+, auditor, the control's owner or reviewer | `{siteId, editionId, clauseRef, summary, process, control, expectedEvidence, ownerUserId, reviewerUserId?, version}` | Summary is the site's own wording |
| POST `/ims/controls/{id}/evidence` | officer+ or the control's owner | `{recordType, caseNo \| recordId, note}` | The record must belong to the control's site. Plan lines that name a control link validated results and their exceptions automatically |
| POST `/ims/controls/{id}/reviews` | the control's reviewer or a site head, never the owner | `{conclusion: current\|gap, note, reviewedOn, nextReview}` | `current` needs at least one linked record |
| GET `/ims/evidence?recordType=&recordId=` | officer+, auditor | → controls a record evidences | From record back to control |

Job: `missed_samples` (daily 01:00 IST) opens one `missed_sample` exception per plan line and whole day, ISO week or calendar month that passed without a usable result.

## Fire equipment and impairments (Stage D, migration 011)

How to use: `docs/FIRE.md`. Fire equipment is the `assets` table with the classes `extinguisher`, `hydrant`, `hose_reel`, `fire_alarm`, `smoke_detector`, `sprinkler`, `fire_pump`, `emergency_light`, `fire_exit`, `assembly_point`; its examinations use `/equipment`. "Register roles" = action owner, verifier, officer and above, auditor.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/fire/assets?siteId=&export=` | register roles | → fire equipment with availability, last examination, next due, `overdue`; or CSV | |
| GET `/fire/setup/{siteId}` | officer+ | → `{areas, assets, people}` | For the report form |
| GET `/fire/impairments?siteId=&status=open\|closed\|all&export=` | anyone at the site; CSV for register roles | → `{impairments, officerSites}` | Workers see what is out of service and the interim measures |
| POST `/fire/impairments` | officer+ | `{clientId, siteId, system, wholeSite, areaIds, assetIds, reason, planned, startedAt, expectedRestoreAt?, interimMeasures, responsibleUserId}` → `{id, case_no, affectedPermits}` | Areas or whole site required. Listed in-service fire assets become `do_not_use`. Notifies the responsible person, officers, site heads and the supervisors of affected permits. Same `clientId` returns the first case |
| GET `/fire/impairments/{id}` | anyone at the site | → case with areas, assets, timeline, `can*` flags; `permits` (affected live permits, each with `blocked`) only for register roles | |
| POST `…/authorise` | site head / HSE manager, not the reporter | `{revision, note}` | `reported` → `authorised`. Stale revision → 409 |
| POST `…/test` | officer+ | `{revision, test, evidence:{name,content}}` | → `tested` |
| POST `…/return` | site head / HSE manager, not the tester | `{revision, note}` | → `closed`; assets this case took out go back to `in_service` |
| GET `…/evidence` | register roles | → the restoration test record | Audited |

Permit rule: `PermitRules.blockedByFireImpairment` (default false) in the approved template config. When true, `authorize`, `activate` and `accept_handover` answer 409 `pilot.fire_impairment` while an impairment that is not `closed` covers the job's area or the whole site.

## Renewals and condition submissions (Stage D, migration 012)

How to use: `docs/ENVIRONMENT.md` → "Renewing an approval". Readers are officers and above and auditors of the site, plus the renewal's named responsible person.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/regulatory/renewals?siteId=&status=open\|all&export=` | officer+, auditor | → renewals with `late_milestones`, or CSV | |
| POST `/regulatory/instruments/{id}/renewals` | officer+ | `{clientId, responsibleUserId, submitBy, notes, milestones:[{title, dueOn}]}` → `{id, case_no}` | Only the confirmed revision in force; one open renewal per approval; notifies the responsible person |
| GET `/regulatory/renewals/{id}` | reader | → renewal with milestones, timeline, `laterRevisions`, `granted`, `can*` flags | |
| POST `…/milestones` · POST `…/milestones/{mid}/done` | officer+ · officer+ or the responsible person | `{revision, title, dueOn}` · `{revision, note}` | Stale revision → 409 |
| POST `…/submit` · POST `…/acknowledge` | officer+ | `{revision, on, reference, document:{name,content}}` | Submit needs every step done; acknowledge needs a submission; dates cannot be in the future or out of order |
| POST `…/grant` | officer+ | `{revision, instrumentId}` | The instrument must be a later revision of the same approval **and confirmed**; otherwise 409 and the renewal stays pending |
| POST `…/refuse` · POST `…/withdraw` | officer+ | `{revision, on, note, document}` · `{revision, note}` | |
| GET `…/documents/{submission\|acknowledgement\|decision}` | reader | → the stored document | Audited |
| GET `/regulatory/instruments/{id}/submissions` | officer+, auditor | → what was sent under each condition of the approval (all revisions) | |
| POST `/regulatory/instruments/{id}/conditions/{conditionNo}/submissions` · GET `/regulatory/submissions/{id}/document` | officer+ · officer+, auditor | `{clientId, period, submittedOn, reference, document}` | The approval must be confirmed and carry that condition |

`GET /regulatory/instruments` now also returns `days_to_expiry` and `renewal` (state of the open renewal); `GET /regulatory/instruments/{id}` returns `daysToExpiry`, `renewals` and `canRenew`.

## Audits, management reviews, gap reviews and the evidence pack (Stage D, migration 013)

How to use: `docs/IMS.md`. Readers are officers and above and auditors of the site, plus an audit's lead auditor, a finding's owner and a gap-review line's owner for their own records.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/audits?siteId=&export=` | reader | → `{audits, officerSites}` or CSV | |
| POST `/audits` | officer+ | `{clientId, siteId, title, scope, criteria, plannedOn, leadAuditorId, team, controlIds}` → `{id, case_no}` | 409 when the lead auditor owns or reviews a control in scope. Stores `editions` and each control's reference and clause |
| GET `/audits/{id}` · GET `/audits/{id}/report/{revision}` | reader | → audit with controls, findings, reports, `can*` flags · the frozen report | |
| POST `/audits/{id}/start` · `/samples` · `/findings` · `/meeting` | lead auditor | `{revision}` · `{revision, controlId, sampled}` · `{revision, clientId, kind, controlId, requirement, objectiveEvidence, ownerUserId}` · `{revision, meetingOn, attendees, summary}` | Findings only while in progress; the meeting needs every control sampled |
| POST `/audits/{id}/report` | site head / HSE manager, not the lead auditor | `{revision}` | Needs the meeting; freezes a report revision; status `reported` |
| GET `/audits/findings?siteId=&status=open\|all&export=` · GET `/audits/findings/{id}` | reader (owners see their own) | → findings or CSV · one finding with actions and `can*` flags | |
| POST `/audits/findings/{id}/answer` | the owner or officer+ | `{revision, correction, cause}` | A nonconformity needs its cause |
| POST `…/actions` | officer+ | `{revision, action: ActionDraft}` | `sourceType: audit_finding` in the shared register |
| POST `…/close` · `…/reopen` | lead auditor or site head; close never by the owner | `{revision, note}` | Close needs every action verified, and at least one for a nonconformity |
| GET `/management-reviews?siteId=` · POST `/management-reviews` | officer+, auditor · officer+ | `{clientId, siteId, periodFrom, periodTo, heldOn, chairId, attendees, resourceNeeds}` | The chair is a site head or the HSE manager; the period has ended |
| GET `/management-reviews/{id}` | officer+, auditor | → review with `inputs` (live while draft, frozen once approved), decisions, `can*` flags | |
| POST `…/decisions` · `…/needs` · `…/approve` | officer+ · officer+ · the chair | `{revision, decision, ownerUserId, dueOn}` · `{revision, resourceNeeds}` · `{revision}` | Approve needs at least one decision and freezes the inputs |
| POST `/management-reviews/decisions/{id}/done` | the decision's owner or officer+ | `{followUp}` | Only for approved minutes |
| POST `/ims/sites/{siteId}/adoptions` | site head | adds `gapDueOn` | Required when the site has controls under another edition of the same standard; the response then carries `gapReview` |
| GET `/ims/sites/{siteId}/gap-reviews` · GET `/ims/gap-reviews/{id}` | officer+, auditor; a line's owner for the review | → gap reviews · one with its lines and `can*` flags | |
| POST `/ims/gap-reviews/{id}/items` · POST `/ims/gap-reviews/items/{id}/resolve` · POST `/ims/gap-reviews/{id}/close` | officer+ · the line's owner or officer+ · site head | `{clauseRef, summary, ownerUserId, dueOn}` · `{outcome: carried_over\|revised\|not_applicable, note, clauseRef?, control?}` · — | Carried over and revised create a control under the new edition; close needs no pending line |
| GET `/ims/sites/{siteId}/evidence-pack` | officer+, auditor of the site | → one HTML page (attachment) | Numbers and dates only; audited as an export |

Evidence links also accept `audit` and (once approved) `management_review` by case number.

## Chemicals, spills and change requests (Stage D, migration 014)

How to use: `docs/CHEMICALS.md`. "Register roles" are officer, site head, HSE manager, action owner, verifier and auditor of the site; "store roles" are the same without verifier and auditor.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/chemicals?siteId=&export=` | anyone in scope | → `{chemicals, officerSites, storeSites}` or CSV | Proposed chemicals only for register roles; CSV for register roles, audited |
| GET `/chemicals/setup/{siteId}` | register roles | → `{areas, rules, canPropose, canApprove}` | |
| POST `/chemicals` | officer+ | `{siteId, code, name, casNo, supplier, hazardClasses, unit}` → `{id}` | A chemical already on site; 409 on a duplicate code |
| GET `/chemicals/{id}` | anyone in scope (a proposed one: register roles) | → chemical with `sds`, `stock` per area, `can*` flags; `sdsRevisions` and `movements` for register roles | |
| POST `/chemicals/{id}/sds` · POST `…/sds/{rev}/approve` · GET `…/sds/{rev}/document` | officer+ · site head, not the recorder · anyone in scope for an approved revision | `{previousRevision, supplierRevision, issuedOn, reviewDue, document}` · — | |
| POST `/chemicals/{id}/movements` | store roles; disposal and adjustment officer+ | `{clientId, kind: receipt\|issue\|transfer\|disposal\|adjustment, areaId, toAreaId, quantity, increase, container, batchNo, expiryOn, reference, note, document}` → `{id}` | 409: chemical not approved or no approved SDS, a storage rule, more than is held. Idempotent on `clientId` |
| GET `/chemicals/movements/{id}/document` | register roles | → the disposal receipt | |
| POST `/chemicals/rules` · POST `/chemicals/rules/{id}/approve` | officer+ · site head, not the author | `{siteId, classA, classB, ruleRef}` · — | One rule per pair |
| GET `/spills?siteId=&status=open\|all&export=` · GET `/spills/setup/{siteId}` | anyone in scope (workers see their own reports) | → `{spills, sites}` or CSV · `{areas, chemicals}` | |
| POST `/spills` | anyone in scope who can write | `{clientId, siteId, areaId, chemicalId, substance, reached, drainRef, quantity, unit, occurredAt, immediateAction}` → `{id, case_no}` | `drainRef` required when `reached` has `drain`. Notifies officers and site heads |
| GET `/spills/{id}` | the reporter; officer+, verifier, auditor of the site | → spill with samples, wastes, actions, events, `can*` flags | |
| POST `/spills/{id}/chemical` · `/incident` · `/samples` · `/samples/{sampleId}/result` · `/wastes` · `/wastes/{wasteId}/disposal` · `/investigation` · `/actions` | officer+ | `{revision, …}`: `chemicalId` · `caseNo` · `takenAt, location, medium, parameter` · `result, report` · `description, quantity, unit, storedAt` · `disposedOn, facility, manifestRef, receipt` · `cause` · `action: ActionDraft` | Actions use `sourceType: chemical_spill` in the shared register |
| POST `/spills/{id}/close` · `/reopen` | safety officer or site head who neither reported nor investigated · officer+ | `{revision, note}` | Close needs the investigation, every sample result, every disposal receipt, and at least one action with all verified |
| GET `/spills/{id}/documents/{sample\|waste}/{itemId}` | officer+, verifier, auditor | → the laboratory report or disposal receipt | |
| GET `/changes?siteId=&status=open\|all&export=` · GET `/changes/setup/{siteId}` | proposer, reviewers, register roles · store roles | → `{changes, proposerSites}` or CSV · `{areas, people}` | |
| POST `/changes` | store roles | `{clientId, siteId, kind, title, description, targetOn, chemical?, reviews: [{topic, reviewerUserId, dueOn}]}` → `{id, case_no, chemicalId}` | A chemical change creates a proposed chemical and needs the five topics |
| GET `/changes/{id}` | proposer, reviewers, register roles | → request with reviews, `chemical`, `storageConflicts`, `context`, `can*` flags | |
| POST `/changes/{id}/reviews/{reviewId}` | the named reviewer | `{revision, outcome: acceptable\|conditions\|not_acceptable, note}` | 409: SDS review without an approved SDS; storage "acceptable" against a storage rule |
| POST `/changes/{id}/approve` · `/reject` | site head or HSE manager, not the proposer | `{revision, note}` | Approve needs every review recorded and none `not_acceptable` |

Evidence links also accept `spill` and `change_request` by case number.

## Water, waste, trees and ESG (Stage D, migration 015)

How to use: `docs/SUSTAINABILITY.md`. "Register roles" and "store roles" as in the chemicals section. Periods are given as `start` and `end` dates (at most 400 days).

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/water?siteId=` · GET `/water/setup/{siteId}` | register roles | → `{meters, sites, officerSites}` · `{areas}` | |
| POST `/water/meters` | officer+ | `{siteId, code, name, role, waterType, kind: totaliser\|volume\|level, areaId, rolloverAt}` → `{id}` | A storage tank is `level`; only a totaliser has a rollover |
| GET `/water/meters/{id}` | register roles | → meter with `entries` (each with `volume`, `flag`, `late`), `voided`, `can*` flags | |
| POST `/water/meters/{id}/readings` | store roles | `{clientId, readingOn, kind: reading\|baseline\|estimate\|volume\|level, value, volumeKl, reason, reference, document}` → `{id}` | 409: no starting reading, a lower reading without rollover, a retired meter. Idempotent on `clientId` |
| POST `/water/readings/{id}/void` · POST `/water/meters/{id}/retire` | officer+ | `{reason}` · `{on, reason}` | A void that would leave later readings without a starting reading is refused. A register meter is retired on the day of its final reading |
| GET `/water/readings/{id}/document` | register roles | → the file | |
| GET `/water/balance/{siteId}?start=&end=&export=` | register roles | → balance (`withdrawal`, `bySource`, `reuse`, `totalUse`, `freshUse`, `recycledUse`, `discharge`, `storage`, `unexplainedFresh`, `complete`, `estimated`, `meters` with entries and `gaps`) or CSV | |
| GET `/waste?siteId=&export=` · GET `/waste/setup/{siteId}` | register roles | → `{streams}` with `stored`, `awaiting_receipt`, `unreconciled`, or CSV | |
| POST `/waste/streams` · GET `/waste/streams/{id}` | officer+ · register roles | `{siteId, code, name, category, unit, storageAreaId, authorisationRef}` · → stream with entries and manifests | |
| POST `/waste/streams/{id}/entries` · POST `/waste/entries/{id}/void` | store roles · officer+ | `{clientId, generatedOn, quantity, source}` · `{reason}` | An entry already dispatched cannot be voided |
| GET `/waste/manifests?siteId=&status=open\|all&export=` · GET `/waste/manifests/{id}` | register roles | → manifests with `days_waiting`, `difference`, `can*` flags, or CSV | |
| POST `/waste/manifests` | officer+ | `{clientId, streamId, dispatchedOn, quantity, transporter, vehicleNo, facility, route, manifestNo, document}` → `{id, case_no}` | 409 above the stored quantity |
| POST `/waste/manifests/{id}/receipt` · `/reconcile` | officer+ · site head, not the dispatcher | `{revision, receivedOn, receivedQuantity, receipt, differenceNote}` · `{revision, note}` | A different quantity needs `differenceNote` and then `/reconcile` |
| GET `/waste/manifests/{id}/documents/{manifest\|receipt}` | register roles | → the file | |
| GET `/trees?siteId=&status=alive\|all&export=` · GET `/trees/setup/{siteId}` · GET `/trees/{id}` · GET `/trees/{id}/photo?event=` | anyone in scope (CSV: register roles) | → trees · `{areas, cohorts}` · tree with events, `replaces`, `replacedBy`, `can*` flags | |
| POST `/trees/cohorts` · POST `/trees` · POST `/trees/import` | officer+ | `{siteId, code, name, kind: existing\|planting, plantedOn}` · `{clientId, siteId, cohortId, tag, species, areaId, locationNote, registeredOn, ageYears, condition, responsible, photo}` · `{siteId, cohortId, registeredOn, rows: [{tag, species, areaCode, locationNote, ageYears, condition}]}` | Import is all rows or none (up to 500) |
| POST `/trees/{id}/events` | store roles | `{clientId, kind: inspection\|watering\|maintenance\|damage\|disease, onDate, condition, note, photo}` | |
| POST `/trees/{id}/relocate` · `/death` · `/transfer` · `/removal` · `/removed` · `/replacement` | officer+ | `{clientId, onDate, toAreaId, locationNote, note}` · `{clientId, onDate, note}` ×2 · `{clientId, reason}` · `{clientId, onDate, note}` · tree fields | `/removed` needs the approval; `/replacement` only on a dead or removed tree, once |
| POST `/trees/{id}/removal/decide` | site head, not the person who asked | `{clientId, approve, note}` | |
| GET `/trees/reconciliation/{siteId}?start=&end=&export=` | register roles | → `{stock, cohorts}` or CSV | `stock.balanced`; per cohort `planted`, `alive`, `survival`, `replacements_planted`, `inspected` |
| GET `/esg?siteId=` · GET `/esg/setup/{siteId}` | officer+, auditor; reviewers and owners see their periods · officer+ | → `{periods, metrics}` · `{people}` | |
| POST `/esg/metrics` · POST `/esg/metrics/{id}/retire` | officer+ | `{siteId, code, name, pillar, unit, definition, boundary, method, computedKey, frameworkRef, ownerUserId}` · — | `computedKey`: water_withdrawal, water_reused, water_discharged, waste_generated, waste_dispatched, tree_survival, env_exceedances; without it the figure is entered |
| POST `/esg/periods` | officer+ | `{clientId, siteId, periodFrom, periodTo, reviewerUserId}` → `{id, case_no}` | The period has ended and overlaps no other |
| GET `/esg/periods/{id}?export=` · GET `/esg/periods/{id}/versions/{n}` | as the list | → period with figures (`source`, `approvedValue`, `changedSinceApproval`, `drift`, `currentValue`, `can*` flags) and versions, or CSV · the frozen snapshot | |
| POST `/esg/periods/{id}/figures/{figureId}/refresh` · POST `…/figures/{figureId}` | the metric's owner or officer+ | `{revision}` · `{revision, qualifier: measured\|estimated\|missing\|zero, value, note, reference, document}` | 409 once approved |
| POST `…/figures/{figureId}/review` | the period's reviewer, not the person who entered the figure | `{revision, outcome: verified\|returned, note}` | |
| POST `/esg/periods/{id}/approve` · `/restate` | site head who neither entered nor reviewed · officer+ | `{revision}` · `{revision, reason}` | Approve needs every figure entered and reviewed; a restatement must change a figure |

Evidence links also accept `waste_manifest` and (once approved) `esg_period` by case number.

## Emergency plans, contacts and drills (Stage D, migration 016)

How to use: `docs/DRILLS.md`. "Wide" readers of a drill are its coordinator and the register roles (officer, site head, HSE manager, action owner, verifier, auditor).

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/emergency-plans?siteId=` | anyone in scope | → `{plans, contacts, waitingContacts, sites, officerSites}` | Plans without an approved revision and waiting contact lists only for officers of the site |
| POST `/emergency-plans` | officer+ | `{siteId, code, title, scenario, summary, roles, assemblyPoint, procedureRef, reviewDue, document}` → `{id}` | Creates revision 1, unapproved |
| GET `/emergency-plans/{id}` | anyone in scope once approved; officer+, auditor before | → plan with `approved`, `drills`, `can*` flags; `revisions` for officer+ and auditor | |
| POST `/emergency-plans/{id}/revisions` · POST `…/revisions/{n}/approve` · GET `…/revisions/{n}/document` | officer+ · site head, not the author · anyone in scope for an approved revision | `{previousRevision, summary, roles, assemblyPoint, procedureRef, reviewDue, document}` · — | 409 on a stale `previousRevision`; only the latest revision can be approved |
| POST `/emergency-plans/contacts` · POST `/emergency-plans/contacts/{id}/approve` | officer+ · site head, not the author | `{siteId, previousRevision, contacts: [{role, name, phone, kind: internal\|external}]}` · — | The list is replaced as a whole |
| GET `/drills?siteId=&status=open\|all&export=` · GET `/drills/setup/{siteId}` | anyone in scope (CSV: register roles) · officer+ | → `{drills}` with `overdue`, `mine`, `i_attended`, or CSV without names · `{plans, areas, people}` | |
| POST `/drills` | officer+ | `{clientId, siteId, planId, kind: evacuation\|tabletop\|functional, scenario, plannedAt, areaIds, coordinatorUserId}` → `{id, case_no}` | 409 unless the plan has an approved revision; stores `plan_revision`; notifies the coordinator |
| GET `/drills/{id}` | anyone in scope | → drill with `iAttended`, `attended`, `can*` flags; `attendance`, `findings`, `events`, the unaccounted note and the debrief only for wide readers | |
| POST `/drills/{id}/held` | coordinator or officer+ | `{revision, startedAt, endedAt, expectedCount, accountedCount, minutesToAccount, headcountSource, unaccountedNote, summary, attendees: [{userId} \| {name, employer}]}` | 400 when accounted exceeds expected, or falls short without `unaccountedNote` |
| POST `/drills/{id}/attendance` · `/findings` · `/review` | coordinator or officer+ | `{revision, attendees, reason}` · `{revision, kind: gap\|worked_well, description}` · `{revision, note}` | Review needs a finding |
| POST `/drills/findings/{findingId}/actions` | officer+ | `{revision, action: ActionDraft}` | Only on a gap; `sourceType: drill_finding` in the shared register |
| POST `/drills/{id}/close` · `/cancel` | safety officer or site head who did not coordinate or record it · officer+ | `{revision, note}` | Close needs the review, an action for every gap and every action verified; cancel only while planned |

Evidence links also accept `drill` (once held) by case number.

## Occupational-health records (Stage D, migration 017)

How to use: `docs/HEALTH.md`. The prefix is `/health-records`; `/health` remains the server's liveness check. "Register roles" as in the chemicals section (an administrator role is not one of them). A custodian is a user with an open row in `health_custodians` for the site.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/health-records?siteId=&export=` | anyone in scope | → `{custodians, programmes, register, mine, registerSites, custodianSites, headSites, officerSites}` or CSV | `register` only for register roles and custodians; `mine` is the caller's own enrolments; CSV has no medical content |
| GET `/health-records/mine` | anyone | → `{exams, exposures}` of the caller | Exposure values are decrypted for their owner and the read is logged |
| GET `/health-records/setup/{siteId}` | officer+ or custodian | → `{people}` | |
| POST `/health-records/custodians` · POST `…/custodians/{id}/end` | site head or HSE manager, never for themselves | `{siteId, userId, reason}` · `{reason}` | Audited as `permission_change` |
| POST `/health-records/programmes` · POST `…/programmes/{id}/approve` | officer+ or custodian · site head, not the author | `{siteId, code, name, hazard, intervalMonths, basis}` · — | |
| POST `…/programmes/{id}/enrolments` · POST `/health-records/enrolments/{id}/end` | officer+ or custodian | `{userId, reason}` · `{reason}` | Only into an approved programme |
| POST `/health-records/exams` | custodian, not for themselves | `{clientId, programmeId, userId, examOn, examiner, examinerReg, outcome: fit\|fit_with_restrictions\|temporarily_unfit\|unfit_for_task, restrictions, nextDue, findings, advice, document, correctsId, correctionReason}` → `{id}` | 400 unless "fit" has no restriction and any other outcome has one; a correction supersedes the current record |
| GET `/health-records/exams/{id}` · GET `…/exams/{id}/document` | custodian or the person concerned; everyone else 404 | → examination; `clinical` only for the custodian · the report | Each read of `clinical` or the report is audited as `view_sensitive` |
| GET `/health-records/people/{userId}?siteId=` | custodian | → `{person, exams, exposures, canRecord}` | Audited as `view_sensitive` |
| POST `/health-records/exposures` · POST `…/exposures/{id}/void` · GET `…/exposures/{id}/document` | custodian · custodian · custodian or the person | `{clientId, siteId, userId, agent, chemicalId, measuredOn, value, unit, duration, method, sampledBy, referenceValue, note, document}` · `{reason}` | The measurement is stored encrypted |

Health records are not an evidence-link type and never appear in an evidence pack.

## The due list and reminders (Stage D, migration 018)

How to use: `docs/REMINDERS.md`. The due list is computed from the registers on each request; only what was sent is stored.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| GET `/reminders?siteId=` | anyone in scope | → `{items: [{kind, site_code, record_id, label, due_on, days, stage: soon\|overdue, link, mine}], rules, canEdit}` | Items the caller is a recipient of; officers, site heads and auditors also get the other items of their sites, except `health_exam` and `health_exam_self`. `rules` for those readers and the HSE manager |
| PUT `/reminders/rules/{kind}` | HSE manager | `{leadDays, repeatDays, enabled}` → the rule | Per organisation; audited as `config_change` with before and after |
| POST `/reminders/run` | HSE manager | → `{sent}` | Runs today's reminders now; a repeat sends nothing new |

Kinds: consent_expiry, renewal_submit, renewal_step, sds_review, plan_review, drill_planned, fire_restore, waste_receipt, meter_reading, health_exam, health_exam_self. The daily job `register_reminders` runs at 06:00 local time and records each notification in `reminders_sent` (kind, record, user, stage, due date).

## Company hierarchy, site group, permit approvers, safety audits and dashboards (migrations 019–021)

How to use: `docs/HIERARCHY.md`. Roles added: `site_incharge`, `department_head`, `ho_safety_officer`, `ceo`. An account whose roles are all `ceo`, `ho_safety_officer` or `auditor` gets 403 (`err.read_only`) on every POST, PUT, PATCH and DELETE outside `/auth`, `/me` and `/sync`.

| Method, path | Who | Body → response | Notes |
|---|---|---|---|
| POST `/observations` | as before | adds `origin` (general \| safety_walk \| checklist), `originRunId`, `originNote` | Non-general origins: safety officer of the site only (403 `err.origin_officer_only`) |
| POST `/observations/{id}/triage` | safety officer of the site | each action draft may carry `departmentId` | `accept_assign` sets `sharedAt` and tells the site group |
| GET `/site-group?siteId=&departmentId=&state=&origin=&from=&to=` | group members, safety team, plant or project head, all-sites roles | → `{sites, departments, myDepartmentId, counts{open,awaiting,closed}, posts[{caseNo, origin, postedAt, approvedBy, actions[{ownerName, departmentId, dueAt, status, closureApprovedBy, overdue, mine}], state}]}` | 404 for a site the caller is not in the group of |
| POST `/inspections/runs` | safety officer, plant or project head, EHS Head | as before | 403 `err.inspection_officer_only` for anyone else |
| GET `/permits/approvers/{siteId}` | anyone in scope | → `{establishmentType, approvers, siteHeads, candidates, departments, canAssign}` | |
| POST `/permits/approvers` | plant or project head, EHS Head, administrator | `{siteId, userId, departmentId?}` | The person must be an in-charge, department head or plant or project head of the site; 409 if already named |
| POST `/permits/approvers/{id}/end` | the same | | Ends the naming; history is kept |
| GET `/permits/{id}` | as before | adds `approvalChain`, `nextApproval`, `lineApprovers`, `names` | `line_approver` comes first where the site has named approvers |
| POST `/permits/{id}/transition/{op}` | as before; `authorize` by the named approver first; `suspend` and `cancel` also by the named approver and the plant or project head | `{version, reason}` | The event keeps `detail.reason` and `detail.by` |
| GET `/safety-audits?siteId=&status=&from=&to=&export=csv` | auditor, site people, all-sites roles | → `{audits, canAssign}` | Point counts are null until the audit is shared |
| GET `/safety-audits/setup` | EHS Head | → `{canAssign, sites, auditors}` | |
| POST `/safety-audits` | EHS Head | `{clientId, siteId, title, scope, auditOn, auditorId}` → 201 | The auditor is a safety officer of any site; the date is today or later |
| GET `/safety-audits/{id}` | as the list | → the audit with `points`, `pointsHidden`, `counts`, `events`, `canRecord`, `canSubmit`, `canReview`, `canCancel` | |
| POST `/safety-audits/{id}/points` | the auditor | `{clientId, areaId?, location, description, recommendation, band, photo?}` → 201 | From the audit date onward, until sent |
| PUT `/safety-audits/{id}/points/{pid}`, POST `…/drop` | the auditor before sending; the EHS Head in review | `drop`: `{revision, reason}` | |
| POST `/safety-audits/{id}/submit` | the auditor | `{revision, summary}` | |
| POST `/safety-audits/{id}/return`, `/cancel` | EHS Head | `{revision, reason}` | |
| POST `/safety-audits/{id}/share` | EHS Head | `{revision, reviewNote, points: [{id, ownerUserId, departmentId?, dueOn}]}` | Every point gets a person and a date; each becomes an action |
| GET `/safety-audits/{id}/report.csv`, `…/points/{pid}/photo` | whoever sees the points | | |
| GET `/overview?siteId=&from=&to=&areaId=&officerId=&state=open\|closed` | site people for their sites; all-sites roles for every site | → `{wide, sites, totals, bySite, officers, areas, observations, permits, inspections, audits}` | Up to 13 months; lists capped at 500 rows |
| GET `/overview/report.csv?what=observations\|permits\|inspections\|audits\|audit_points` + the same filters | the same | CSV | Rate-limited and audited as an export |
