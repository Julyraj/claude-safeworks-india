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
