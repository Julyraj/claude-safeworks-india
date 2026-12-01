# SafeWorks pilot handover

## Baseline on 1 December 2026

| Feature | Current evidence | Gap | Next action |
|---|---|---|---|
| Source | Main is at the owner's comparison commit `6caf9a3`. Both older feature branches are ancestors of main. `main-d2jizp` includes Portal QA fixes, department reports and spreadsheet export. `v2-ui-redesign` includes those code changes and the subsequent interface. | Main lacks the later development work. | The pilot branch starts from `v2-ui-redesign` at `324dc33` and incorporates the documentation from main. The QA branch's additional tip commit only updates historical test results. |
| Standalone Library | The public Pages URL returned HTTP 404 and GitHub reported `has_pages=false`. The locally served Portal returned the Library document at `/library/`. | Public Pages is disabled. | The owner decides whether to publish the standalone site. |
| Render | Both `/library/` and `/api/v1/health` timed out. The public health handler executes a PostgreSQL query. The local disposable server returned `ok:true`. | Hosted database readiness remains unknown. | Confirm the test database in Render. Lightsail Mumbai remains a production proposal. |
| Optional Web Push | Main's missing-VAPID test failed in isolation at its original assertion. Quiet hours can defer all eligible pushes. The QA branch releases queued rows, which still leaves an empty queue when this test runs alone. | The original test depended on earlier tests. | The pilot test creates its own immediate notification and asserts the missing-key failure and delivered in-app copy for that exact event. |
| Privacy requests | `portal/docs/API.md` specifies 30 days. `routes/admin/system.py` writes receipt time plus 90 days to new `privacy_requests.due_at`. The list, overdue indicator and detail drawer read that stored date. Updating a response or closing a request preserves it. The jobs and register exports have no privacy-request deadline consumer. | The intended policy and treatment of historical requests need a named owner decision. | Record the approved policy, effective date and any separately authorized backfill. No deadlines were changed in this work. |
| Incidents and equipment | Original escalation created a case stub, and assets held only the current next-examination date. | Audit history, separation of evidence, and statutory review were missing. | Evaluate the new investigation and examination registers with synthetic cases. |

## Browser entry points

| Role | Page or action | Expected result for another user |
|---|---|---|
| Worker, e.g. WORKER-TN1-1 | Field app → Report, or an area QR poster. Choose the event type or **Describe what happened**. | The officer sees the original report, case number and evidence in Triage. |
| Site safety officer, e.g. SO-TN1 | Escalate the observation, then open Investigations from the observation or the menu. Assign the investigator and record actual consequences separately from potential severity. Add an action. | The assigned owner receives it in the normal Actions register. A different verifier determines effectiveness. |
| Assigned investigator | Investigation → Restricted information. Medical entries additionally require the site's medical-data grant. | Witness and medical material and attachment bytes are available only through authorized endpoints. A general register, its CSV and printable final report omit them. |
| Site officer or head | Investigation → Statutory notices. Assess an applicable rule and confirm its triggering conditions. | Unresolved rules show **Requires review** with no deadline. A separate authorized site head/HSE user approves a draft. Staff record a submission receipt and then acknowledgement. No message is sent to an authority by this application. |
| Auditor, e.g. AUD01 | Admin → Investigations → case → Final reports → revision. | The saved report shows the original evidence checksums, actors and verified actions. Reopening the investigation preserves that revision. |
| Site head, then officer | Equipment examinations → asset. The head approves a site procedure reference and interval for its class. The officer records the examination and certificate. | The auditor can retrieve each certificate and its checksum and see which approved interval produced the due date. |

## Pilot inputs

The owner still needs to identify the real site, establishment type, workforce and contractors, role grants, crew languages, reviewers for the three translated packs, a named legal reviewer, the production domain, hosting account, backup owner and outage procedure. Templates and test identities in this branch are examples. No provider or production deployment was enabled. Retire a paper form only after the site tests the digital workflow, retrieves its evidence after a restore, agrees its outage process and signs off.

## Test environments

Use PostgreSQL 16, Python 3.12, Node 22 or newer, Chromium and the repository lockfiles. The legacy end-to-end suite resets its database. Supply a dedicated disposable database for it. Run `python -m pytest tests -q` in `portal/server` once with disk storage and once with `STORAGE_DRIVER=db`. Run the Portal typecheck and build from `portal`, then `python3 build.py` at the repository root.

`node portal/e2e/e2e-real.cjs` exercises the existing flows. `node portal/e2e/pilot.cjs` exercises the new registers against a locally seeded demo server. Set `DATABASE_URL`, `PILOT_BASE_URL`, `DEMO_PASSWORD` and `PYTHON` for that local instance. `CHROMIUM_PATH` can select an installed Chromium executable. The pilot script creates synthetic records and grants one synthetic investigator medical-data access. Screenshots are written under `portal/e2e/out/pilot` or `E2E_OUT`.

### Recorded Phase 2 milestone

The isolated baseline test failed at its original assertion on main. The repaired test passed alone. The development branch's 70 backend tests passed with disk storage and with database storage. Chromium reran all 84 inherited checks successfully. Four new backend tests covered linked investigations, restricted records, unverified Karnataka clocks and immutable examination history. The three new Chromium journeys B, C and D passed using synthetic identities. The local Portal returned a healthy database result and served the Library at its own route.

## Evaluate the pilot

The branch is `feature/ehs-pilot-workflows`. The foundation checkpoint is `a370962`, investigations and equipment are at `af4800a`, and the operational permit and site-register implementation is at `c2c381c`. The dated evidence and final verification sit at the tip of this branch. The branch incorporates both the UI development baseline and the documentation from main.

Use the [local Portal instructions](../README.md#run-it-locally) from this branch. The build needs PostgreSQL 16, Python 3.12 and Node 22. Use an empty pilot database and your own local secrets. Set both `SEED_ADMIN_PASSWORD` and `DEMO_PASSWORD` before running `python scripts/seed.py --demo`. Open `http://localhost:8080/` for the field app, `/admin/` for the console and `/library/` for reference material. A phone needs an HTTPS origin to use offline PWA capabilities outside localhost. All site codes and accounts below are synthetic. The project has not been deployed to a public pilot endpoint.

| Page | Role and action | What another user should see |
|---|---|---|
| `/report`, `/outbox`, `/reports` | A worker submits a hazard offline. Reconnect and inspect photos. The officer assigns a fix, the owner completes it and the verifier rejects it once. | The worker receives one case number and can follow the eventual independent closure. A retry retains the same photo. |
| `/investigations` or `/admin/investigations` | Open an escalated observation, record actual harm, potential severity and the high-potential flag, assign the investigator and corrective work. | The owner sees the shared action. An auditor can retrieve the frozen general report. Only the authorized investigator can retrieve confidential witness material and medical entries need the site medical grant. |
| `/admin/emergency` | The officer proposes the site's emergency instructions in the languages approved for use. A different site head approves the revision. | The worker sees the approved instructions when selecting immediate danger. The group of default example sites has no invented local emergency procedure. |
| `/examinations` or `/admin/examinations` | A head approves the examination interval by equipment class. An officer enters a renewal. | The auditor sees both certificates and the applicable policy revision. A do-not-use asset cannot pass permit prerequisites. |
| `/permits` or `/admin/permits` | The officer enters site procedure, controls, evidence, gas requirements, performers and approval sequence. A different head approves the template. The performing supervisor opens **Request a work permit**. | Another authorized user can return the request for a missing control, authorize its corrected revision, and activate only after the responsible supervisor accepts it. **View permit template** opens the standalone Library guidance. |
| Permit detail and `/q/permit/<token>` | Suspend an active permit, then try the previous activation in another tab. Scan the QR on a phone, then disconnect it. | The stale write is refused. The public page shows only permitted conditions, location, case, revision, validity and last confirmation. A disconnected revisit after the first successful scan displays an unconfirmed-status message. |
| `/permits` → Site procedures and isolations | The officer applies an isolation. Assign two permits to it and hand each back separately. The authorized head records release. | The isolation register lists the outstanding dependent permits. Closing one permit preserves the other's hold. The register and competency roster have scoped CSV exports. |
| `/toolbox` or `/admin/toolbox` | The officer schedules a Library talk. Two scans by the same signed-in worker record one attendance; the site head records a reasoned correction. | The auditor retrieves a register with the original talk checksum, original check-in and correction. |
| `/site-forms` or `/admin/site-forms` | A site officer describes the fields of an actual form and its signers. A second head approves its version. A worker submits the entries and an authorized person signs them. | Scoped users see the signed record, its attachment and its template revision. Signed RA/JSA records can be linked to permits. Controlled SOPs and SDSs retain prior document editions. |
| `/shift-reports` or `/admin/shift-reports` | Select the site, period, contractor or department, then open a total. A site officer submits the report revision. | The auditor retrieves the same contributing case IDs and may print or export the frozen revision. A later submission can create a new revision without changing the previous one. |

The [coverage register](PILOT-COVERAGE.md) maps each paper form to its digital owner, approval, evidence, export and outstanding site work. The [evidence gallery](pilot-evidence/README.md) contains the screenshots and Tamil printout captured in the browser. Shift times, site controls, permit categories and operating thresholds come from the owner or authorized site reviewers. The pilot does not enable automatic authority submissions, a WhatsApp provider or AI approvals.

The handover and browser evidence are in commit `f5a3d69`. A final integration check caught the district editor submitting a read-only emergency instruction with the editable site fields. The session now carries approved instructions separately. A scoped backend assertion covers that separation and the admin browser rerun saved the district successfully. Critical permit validation messages, including stale revision, incomplete controls, gas checks and isolation release, are available in all four languages.

## Verification on 1 December 2026

| Check | Result | Evidence |
|---|---|---|
| Historical main CI | Failed in the recorded run | Run `41529536893` reported 34 passed and one missing-VAPID assertion failure. Docker and Arm installation checks passed in that run. |
| Historical browser handover | Recorded as passed | 84 inherited checks were recorded before this work. |
| Foundation rerun | Passed | The missing-VAPID failure reproduced in isolation at `6caf9a3`. The repaired test passed independently on the feature branch. All 84 inherited Chromium checks passed on that foundation. |
| Current backend | Passed | 83 tests with disk storage and 83 with PostgreSQL-backed file storage. Includes optimistic revisions, simultaneous incompatible activations, shared isolation, expiry job, gas/competency rechecks, confidential reads, site-form approval and programmatic report access. |
| Current Chromium regression | Passed | 85/85 checks in the expanded inherited suite. The added check verifies independent closure after a failed inspection and auditor retrieval of the original template revision. |
| Current new Chromium journeys | Passed | A through E ran in the pilot suite. It also exercised interrupted photo retry, online/offline permit QR, toolbox duplicate and correction, signed JSA, report drill-down/CSV, shared-tablet sign-out and the Hindi, Tamil and Kannada permit pages. Backend tests separately exercised shared isolation, expiry and concurrent activation. |
| Portal frontend | Passed | TypeScript typecheck and production Vite build. |
| Library | Passed | The standalone build regenerated deterministically. Chromium loaded the Library, disconnected, reloaded and opened permit guidance and procedures offline. The bundled Android HTML matched the standalone build byte for byte. The data still contains 23 industries, 181 task packs, 117 procedures and 107 checklists. |
| Data upgrade and restore | Passed | Upgraded a seeded checkout at `6caf9a3` from migrations 001/002 through 009. Restored a custom-format PostgreSQL dump into a second empty database. Disk mode restored the media archive too. A signed-in site officer retrieved `TN1-OBS-2026-00001` and its 19,536-byte photo before upgrade, after upgrade and after restore in both modes. SHA-256 was `8048dc4b3b67f1844238ddc6c61785116e75e06b34a99623eee3a7e186f154a9`. |
| Standalone public URL | Failed | The supplied GitHub Pages URL returned 404 and Pages was disabled. |
| Render database readiness | Blocked | Remote readiness and Library requests timed out. The disposable Portal's database-backed health endpoint and its separate `/library/` route passed. |
| Physical devices and production operations | Not run | Physical Android tests, APK installation, a fresh Docker/Arm deployment, production load/failover, qualified legal review, linguistic sign-off and real-site acceptance require their own evidence. |

To reproduce the restore drill, use `portal/e2e/upgrade_restore.py --baseline PATH --driver disk` and repeat with `--driver db`. Set `UPGRADE_DATABASE_URL` and `RESTORE_DATABASE_URL` to two distinct empty loopback databases. Use a checkout at the comparison commit for `PATH`. The script exercises application-level retrieval of identical bytes before upgrade, after upgrade and after restore. The disk run restores both the database and media archive. Production continuity also needs custody and a tested restore of the appropriate encryption keys.

The next implementation step is to transcribe one real pilot site's approved JSA, permit procedure, isolation requirements, role grants and emergency instructions, then run A–F with that site's named participants. The site head records its language review, restore evidence and outage procedure before approving each paper form for retirement. The 30/90-day privacy discrepancy and the Karnataka factory accident clock remain open for their named policy and legal owners.
