# SafeWorks pilot handover

## Baseline on 2 December 2026 (branch `feature/ehs-environment-ims`)

Checked from a Windows 11 PC with Docker Desktop, against `Julyraj/claude-safeworks-india` (the copy; GitHub Actions is disabled there). This branch starts from `feature/ehs-pilot-workflows` at `b7a6175`, which already holds Stage A, the Phase 2 investigations, statutory notices and equipment examinations, and the Stage C permits, isolations, toolbox attendance, site forms and shift reports.

| Workflow | Current evidence | Gap | Next action |
|---|---|---|---|
| Branches | `main` = Library 4.0 + Portal 2.0 + docs (`65a4c2b`). `feature/ehs-pilot-workflows` is 27 commits ahead of the comparison commit `6caf9a3` and contains `v2-ui-redesign`; `main-d2jizp` adds only historical test results. | The pilot work is not on `main`. | Owner decides when to merge. Nothing was merged or deleted in this session. |
| Local launch | `docker compose up -d --wait` built the image, but the app container exited: `scripts/start.sh: set: Illegal option -` (CRLF line endings from a Windows checkout). | The documented one-command launch failed on Windows. | **Fixed** (`.gitattributes`, commit `d291077`). Health, `/library/` and `/admin/` answered 200 afterwards. |
| Backend tests | 83 passed with photos on disk and 83 with `STORAGE_DRIVER=db` before any change, run in Docker (`portal/compose.test.yaml`). The missing-VAPID test passes on its own; core workflows do not depend on push. | This PC has no Python or PostgreSQL; the documented test commands could not run. | **Fixed**: tests run in Docker. Now 85 passed in both modes. |
| Frontend | `npm ci`, TypeScript check and production build passed. | None. | Keep green. |
| Standalone Library | `julyraj.github.io/safeworks-india/` and `…/claude-safeworks-india/` both return 404. The Portal's own `/library/` returns 200 locally. | GitHub Pages is off for both repositories. | Owner decides whether to publish the standalone site. |
| Render test Portal | `/api/v1/health` and `/library/` timed out after 75 s and 30 s. Its free database expired on 24 November and is deleted about 8 December. | No hosted test server. | Owner chose to leave it. The local preview is the working test build. Lightsail Mumbai stays a proposal (`HOSTING.md`). |
| Privacy-request deadline | `API.md` says 30 days; `routes/admin/system.py` writes `now() + 90 days` into `privacy_requests.due_at`. The list, overdue marker and detail drawer read the stored date. No job or export consumes it. | Policy not decided. | Owner names the policy and whether existing rows are backfilled. No deadline was changed. |
| Observation → action → verification (scenario A) | 84/85 inherited browser checks recorded as passed on 1 December; backend tests cover it and pass today. | Inherited browser suites need Python on the host and were not rerun on this PC. | Rerun them in a Linux session or a container before a release. |
| Investigations, statutory notices, restricted records (B) | Backend tests pass today (linked case, restricted reads, unverified Karnataka clock stays disabled). | As above for the browser journeys. | Named legal reviewer for the Karnataka factory accident clock. |
| Inspections and equipment examinations (C) | Backend tests pass today (template revision kept, certificate history kept). | As above. | Site approves intervals and examiners. |
| Permits to work, isolations, toolbox, shift reports (F) | Backend tests pass today (stale revision refused, shared isolation, expiry, concurrent activation). | At the baseline there was no fire-impairment register, so "impairment blocks hot work" was not demonstrable. | **Built in this session**: see "Fire equipment and impairments" below. Scenario F is now demonstrable end to end. |
| STP / ETP, water, exceptions (D) | Only free-form Site forms ("Environmental monitoring", "Waste register"). No plants, limits, exceptions or monthly report. | Whole chain missing. | **Built in this session**: see "Environmental pilot" below. |
| Regulatory consents and conditions (G) | None at the baseline. | Register, conditions, confirmation, revisions and renewals were all missing. | **Built in this session**: the register, then renewals and condition submissions (see "Consent renewals" below). Scenario G is demonstrable. |
| Standards, audits, reviews and evidence (I, J) | None at the baseline. | Everything was missing. | **Built in this session**: the standards and clause-to-evidence register, then audits, findings, management review, the gap review for a revised standard and the evidence pack (see "Audits and reviews" below). Scenarios I and J are demonstrable. |
| Chemicals, SDS, spills and management of change (E) | Site forms only ("Safety data sheet", "Spill record"). | No inventory, no approval of a new chemical, no link from a spill to its chemical, samples or waste. | **Built in this session**: see "Chemicals, spills and change requests" below. Scenario E is demonstrable. |
| Water balance, waste manifests, trees and ESG figures (H) | Site forms only ("Waste register", "Environmental monitoring"). | No meters, no stock of waste or trees, no reporting period. | **Built in this session**: see "Water, waste, trees and ESG" below. Scenario H is demonstrable. |
| Emergency plans, contacts and drills | Short emergency instructions, and a Site form for drills. | No plan revisions, no approved contact list, no drill record with attendance, headcount, findings and closure. | **Built on 3 December**: see "Emergency plans and drills" below. |
| Occupational-health surveillance and exposure records | Site forms only; restricted medical entries on an investigation. | No programmes, no fitness register, no restricted personal file. | **Built on 3 December**: see "Occupational-health records" below. |
| Reminders for the new registers | Each register showed its own due dates; nobody was told. | No single due list and no reminders for consents, renewals, SDS, plans, drills, impairments, waste receipts, meters or health examinations. | **Built on 3 December**: see "What is due, and reminders" below. |

## Environmental pilot delivered on 2 December 2026

Full guide with pages, roles and rules: [ENVIRONMENT.md](ENVIRONMENT.md). Coverage rows: [PILOT-COVERAGE.md](PILOT-COVERAGE.md). Screenshots: [pilot-evidence](pilot-evidence/README.md).

### Try it yourself (about 15 minutes)

```bash
docker compose up -d --build --wait                              # repository root
docker compose exec -T app cat /run/pilot-app/demo-password      # one password for every demo login
```

In Git Bash on Windows put `MSYS_NO_PATHCONV=1` before the second command; PowerShell needs nothing extra. Open http://localhost:8080/ for the field app and http://localhost:8080/admin/ for the console. `HSE01` and `SH-TN3` set up an authenticator app at first sign-in.

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `WORKER-TN3-1` (operator) | More → **STP / ETP and environment** → TN3 · ETP-1 | **Record a result**: OUT · COD, a date last month, value 310, sample ID, method, laboratory, attach any PDF or photo. Then **Daily volumes**: inlet 100; treated outlet **Missing** with a reason | The result shows "Awaiting review" in Records |
| 2 | `SO-TN3` (officer) | Same plant → Records → the result → **Review this result** | Read the limit, its source (`EXAMPLE/CTO/TN3/001`, revision, condition) and why it is monitored. Choose **Validated** | "Limit exceeded" and a case `TN3-ENV-2026-…`. `OWN-TN3-1` gets a notification |
| 3 | `OWN-TN3-1` (plant owner) | STP / ETP → **Needs attention** → the case | **Investigation**: cause and containment | Status "Investigated, action in progress" |
| 4 | `SO-TN3` | The case → Corrective actions | **Assign action** to `OWN-TN3-2` | `OWN-TN3-2` sees it in Actions, completes it with an after-photo; `VER-TN3` verifies it there |
| 5 | `WORKER-TN3-1` | The case → **Record the resample** | Value 180 with a new sample ID and report | `SO-TN3` validates it: "Within limit". The first result still says 310, exceeded |
| 6 | `SO2-TN3` (second safety officer) | The case → **Independent closure** | Write what you checked → **Close exception** | Status "Closed". `OWN-TN3-1` has no close button and the server refuses them |
| 7 | `WORKER-TN3-1` | Plant → Daily volumes | Enter the treated outlet for the same day as Measured, 90, with a reason | A new revision marked late; the "missing" entry is kept |
| 8 | `SO-TN3` | Plant → **Monthly plant report** → last month → **Show report** | Check volumes, balance, COD line and the closed case, then **Submit this month's report** | A frozen revision under "Submitted copies" |
| 9 | `AUD01` (auditor, console) | **Standards and evidence** → site TN3 → ISO 14001:2026 · 9.1.1 | Open the control, then the case from its evidence list | The limit source, original 310, resample 180 and the closure, with no write buttons |

Before step 9 works on a fresh database, the standards chain has to exist once: `HSE01` → Standards and evidence → ISO 14001 2026 → **Record verification**; `SH-TN3` → **Record the site's decision**; `SO-TN3` → **Add control** (clause 9.1.1), then Plant set-up → pick that control on the COD line → **Send plan for approval**; `SH-TN3` → **Approve plan**. The browser test below does all of this.

To check a result yourself in the database: `docker compose exec -T db psql -U safeworks -d safeworks -c "select case_no,kind,status from env_exceptions order by created_at desc limit 5"`.

## Fire equipment and impairments delivered on 2 December 2026

Guide: [FIRE.md](FIRE.md). Try it on the local preview:

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-TN1` (officer) | Work permits → Site procedures | Propose a category such as "hot-work", tick **Block this work while a fire system is impaired in its area**; `SH-TN1` approves it | The approved rule now applies to every permit of that category |
| 2 | `OWN-TN1-1` (supervisor) | Work permits → Request a work permit | Request a job in an area and submit it | The officer has a request to authorise |
| 3 | `SO-TN1` | More → **Fire systems and impairments** → Report an impairment | System, found or planned, the area, interim measures, the person responsible | Case `TN1-FIR-2026-…`; supervisors see a warning at the top of Work permits; workers see it under Fire systems |
| 4 | `SO-TN1` | The permit → Authorise | Try to authorise | Refused, naming the impairment |
| 5 | `SH-TN1` (site head, console) | Fire systems and impairments → the case | See the job marked "Blocked by this impairment"; **Authorise interim measures** | Still blocked |
| 6 | `SO-TN1` | The case → Restoration test | Result and the test record | Still blocked; `SO-TN1` cannot return it to service |
| 7 | `SH-TN1` | The case → **Return to service** | Say what was checked | "Returned to service". The permit can now be authorised, accepted and started |

## Consent renewals delivered on 2 December 2026

Guide: [ENVIRONMENT.md](ENVIRONMENT.md) → "Renewing an approval". Try it on the local preview with the KA2 demo users (`SH-KA2` sets up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-KA2` (officer) | Console → STP / ETP and environment → Consents and licences → Record an approval | Record an example approval with an expiry date a few weeks away; `SH-KA2` opens it and presses **Confirm transcription** | The register shows "Expires in N days" |
| 2 | `SO-KA2` | The approval → **Start renewal** | Responsible person `OWN-KA2-1`, a submit-by date, one preparation step | Case `KA2-REN-2026-…`, "Being prepared"; `OWN-KA2-1` is notified |
| 3 | `OWN-KA2-1` | The notification, or More → STP / ETP → Consents → the renewal | **Mark done** on the step | The officer can now record the submission |
| 4 | `SO-KA2` | The renewal → **Record the submission** | Date, application number, a copy or receipt | "Submitted, waiting for the authority". "This is the grant" has nothing to choose |
| 5 | `SO-KA2` | The approval → **Record a new revision** | The granted approval's dates and conditions, with the authority's document | Revision 2 "awaiting confirmation". On the renewal, "This is the grant" is greyed out and the server refuses it: still pending |
| 6 | `SH-KA2` (site head) | Revision 2 → **Confirm transcription** | Compare with the document and confirm | The officer can now press **This is the grant** |
| 7 | `SO-KA2` | The renewal → **This is the grant** | | "Granted", linked to revision 2 |
| 8 | `AUD01` (auditor) | Consents and licences → revision 1 | Read | Revision 1 with both conditions and its document, both revisions, and the renewal file with submission, acknowledgement and grant |

## Audits and reviews delivered on 2 December 2026

Guide: [IMS.md](IMS.md). The browser test `portal/e2e/audits.cjs` runs the whole chain with the TN2 demo users and is the quickest way to see it. By hand, in the console unless stated:

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-TN2` | Standards and evidence → a control → **Link a record** | Type Observation and the case number of a closed worker report | `AUD01` opens the control, then the report with its fix and verification |
| 2 | `SO-TN2` | Internal audits → **Plan an audit** | Tick two controls; choose a lead auditor who neither owns nor reviews them | Refused if the lead auditor is not independent |
| 3 | The lead auditor (field app) | More → Internal audits → the audit | Start; record what was sampled; **Raise a finding**; record the close-out meeting | The finding's owner is notified |
| 4 | The finding's owner (field app) | Internal audits → the finding | Correction and cause | Officer assigns an action; after it is verified the lead auditor closes the finding |
| 5 | `SH-TN2` | The audit → **Approve the report** | | A frozen report naming the edition audited against |
| 6 | `SO-TN2`, then `SH-TN2` | Management reviews | Create the review, add a decision with owner and date; the chair approves | Inputs fixed; the open decision appears in the next review |
| 7 | `HSE01`, then `SH-TN2` | Standards and evidence | Add and verify a new edition; record the site's decision with a gap-review date | A gap review with one line per existing control |
| 8 | Line owners, `SO-TN2`, `SH-TN2` | The gap review | Decide each line; add new requirements; close | New controls under the new edition; the earlier audit still shows the earlier edition |
| 9 | `AUD01` | Standards and evidence → **Download evidence pack** | | One page for the site, by number and date |

## Chemicals, spills and change requests delivered on 2 December 2026

Guide: [CHEMICALS.md](CHEMICALS.md). The browser test `portal/e2e/chemicals.cjs` runs the whole chain with the TN3 demo users. By hand (`SH-TN3` sets up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-TN3` (officer, console) | **Chemicals and safety data sheets** → Add a chemical already on site | Diesel, code DSL-1, litres, tick Flammable. Open it → **Record a new SDS revision** with any PDF or photo | "Recorded, waiting for approval by a second person" |
| 2 | `SH-TN3` (site head) | The chemical | **Approve this safety data sheet** | Workers can now open the SDS |
| 3 | `SO-TN3`, then `SH-TN3` | Chemicals → Storage rules → site TN3 | Propose "Oxidiser must not be stored with Flammable" with a procedure reference; the site head approves it | The rule now applies to receipts and transfers |
| 4 | `OWN-TN3-1` (store supervisor, phone) | More → Chemicals → Diesel → **Record** | Received 200 L into the first area; issued 50; moved 100 to a second area | Stock per area: 50 and 100 |
| 5 | `OWN-TN3-1` | More → **Change requests** → Propose a change | New chemical: sodium hypochlorite, tick Oxidiser and Corrosive, planned for the area that holds the diesel; name a reviewer for each of the five topics | Case `TN3-MOC-2026-…`. Reviewers are notified. The chemical cannot be received |
| 6 | Each reviewer | The notification, or Change requests → the case | Record the finding. The SDS review is refused until an SDS is recorded and approved; the storage reviewer sees the conflict with the diesel and can only record a condition or "not acceptable" | "Reviews to record" counts down |
| 7 | `SH-TN3` | The change request → Decision | **Approve the change** | The chemical joins the register |
| 8 | `OWN-TN3-1` | The new chemical → Record | Try a receipt into the diesel area, then into another area | Refused, naming the rule; then accepted |
| 9 | `WORKER-TN3-1` (phone) | More → **Spills and releases** | Report "unknown oily liquid", tick Reached a drain, name the drain, say what was done | Case `TN3-SPL-2026-…`; `SO-TN3` and `SH-TN3` are notified |
| 10 | `SO-TN3` | The spill record | Identify the chemical; link the investigation; add a sample and the clean-up waste; record the cause; assign an action; later the sample result and the disposal receipt | The owner completes the action; `VER-TN3` verifies it |
| 11 | `SO2-TN3` (second safety officer) | The spill record → Independent closure | **Close spill record** | Closed. `SO-TN3` has no closure form and the server refuses them |

## Water, waste, trees and ESG delivered on 2 December 2026

Guide: [SUSTAINABILITY.md](SUSTAINABILITY.md). The browser test `portal/e2e/sustainability.cjs` runs the whole chain with the KA1 demo users. By hand (`SH-KA1` sets up an authenticator app at first sign-in); choose last month as the period throughout:

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-KA1` (officer, console) | **Water meters and balance** → Add a meter | Borewell BW-1, register meter; tanker supply TNK-1, volume per entry | Two meters with no entry |
| 2 | `OWN-KA1-1` (supervisor, phone) | More → Water meters → BW-1 → Add an entry | A starting reading dated the day before the month; a reading mid-month | The volume between them. Water balance for the month: "incomplete, BW-1: no reading on the last day" |
| 3 | `OWN-KA1-1` | BW-1, TNK-1 | A reading on the month's last day; a tanker delivery with its challan number | The balance is complete: fresh withdrawal by source |
| 4 | `SO-KA1`, `OWN-KA1-1`, `SH-KA1` | **Waste register** | Officer adds a stream; supervisor records 120 kg; officer dispatches 100 kg with the manifest, then records a receipt for 95 kg with the reason; the site head accepts the difference | "Settled"; 20 kg in storage |
| 5 | `SO-KA1` | **Tree register** → Add a batch → Add many trees | A planting batch dated last month; ten lines "tag, species, area code" | Ten trees |
| 6 | `SO-KA1` | Two of the trees → Move, loss or removal | Record that each died; on one, **Plant a replacement** | Stock and survival for the month: 10 planted, 1 replacement, 2 died; the batch shows 80% with "replacements planted: 1" beside it |
| 7 | `SO-KA1` | **ESG figures** → Add a metric → Open a reporting period | A metric "added up from water meter readings", owner `OWN-KA1-1`; last month, reviewer `VER-KA1` | Case `KA1-ESG-2026-…`; the reviewer is notified |
| 8 | `OWN-KA1-1` | ESG figures → the period | **Add up again from the records** | The figure with "measured" |
| 9 | `VER-KA1` (reviewer, phone) | The period → the figure → **Where this figure comes from** | Open a reading's meter, come back, record "agrees with its source" | Reviewed |
| 10 | `SH-KA1` (site head) | The period | **Approve the period** | Version 1, frozen |
| 11 | `OWN-KA1-1`, then `SO-KA1` | TNK-1; then the period | Enter a late delivery dated in the month; the period now says what the records add up to; **Start a restatement** with the reason | "Being restated"; version 1 is unchanged |
| 12 | `OWN-KA1-1`, `VER-KA1`, `SH-KA1` | The period | Add up again; review; **Approve the restatement** | Version 2. `AUD01` opens Version 1 and Version 2 from the period |

## Emergency plans and drills delivered on 3 December 2026

Guide: [DRILLS.md](DRILLS.md). The browser test `portal/e2e/drills.cjs` runs the whole chain with the KA2 demo users. By hand (`SH-KA2` sets up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-KA2` (officer, console) | **Emergency plans and contacts** → Add an emergency plan | Code EP-FIRE, title, kind Fire, the steps, who does what, the assembly point, any PDF or photo | "Waiting for approval". `WORKER-KA2-1` does not see it |
| 2 | `SH-KA2` (site head) | The plan | **Approve the latest revision** | Every worker can open the plan and its document |
| 3 | `SO-KA2`, then `SH-KA2` | Emergency plans and contacts → Update the contact list | One line per contact: role, name, phone, internal or external; the site head presses **Approve this contact list** | Workers see the list, each number a tap-to-call link |
| 4 | `SO-KA2` | **Emergency drills** → Plan a drill | The approved plan, Evacuation drill, what will be simulated, a time, coordinator `OWN-KA2-1` | Case `KA2-DRL-2026-…`; the coordinator is notified |
| 5 | `OWN-KA2-1` (coordinator, phone) | The notification, or More → Emergency drills → the case → Record the drill | Times, 42 expected, 40 accounted for, where the 42 came from, what happened; tick who took part and write in a visitor | Refused until it says who the two were and how they were found. Then "Held" |
| 6 | `WORKER-KA2-1` (phone) | Emergency drills → the case | Read | "You are recorded as having taken part." No names, no findings |
| 7 | `OWN-KA2-1` | The case → Add a finding | One gap, one thing that worked well | The gap says "Needs a corrective action" |
| 8 | `SO-KA2` | The case → the gap → Assign action | Owner `OWN-KA2-2` | The owner completes it in Actions with a photo; `VER-KA2` verifies it there |
| 9 | `OWN-KA2-1` | The case → **Complete the review** | What the debrief concluded | "Reviewed, actions in progress" |
| 10 | `SO2-KA2` (second safety officer) | The case → **Close the drill record** | What was checked | "Closed". `OWN-KA2-1` has no closure form and the server refuses them |

## Occupational-health records delivered on 3 December 2026

Guide: [HEALTH.md](HEALTH.md). The browser test `portal/e2e/health.cjs` runs the whole chain with the TN1 demo users. By hand (`SH-TN1` sets up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SH-TN1` (site head, console) | **Health records** → Name a health custodian | Choose `OWN-TN1-2` and give the reason | Every worker sees the custodian's name under "Who keeps health records at this site" |
| 2 | `OWN-TN1-2` (custodian, phone) | More → Health records → Add a health programme | Code AUD-1, name, the work it is for, 12 months | "Waiting for approval"; `SH-TN1` approves it |
| 3 | `SO-TN1` (officer) | Health records → Put a person in a programme | `WORKER-TN1-1`, job "Compressor operator" | The fitness register shows "No examination recorded · due now" |
| 4 | `OWN-TN1-2` | Fitness register → the worker's name → Record an examination | Result "Fit with restrictions", a restriction in work terms, a next due date, findings, any PDF or photo as the report | Saved. A result of "fit" together with a restriction is refused |
| 5 | `OWN-TN1-1` (supervisor, phone) | More → Health records | Read the fitness register | "Fit with restrictions" and the restriction. No findings, no report, no link into the file |
| 6 | `WORKER-TN1-1` (phone) | More → Health records → Open my results and reports | Open the medical report | Their own result, restriction and report; not the doctor's notes |
| 7 | `OWN-TN1-2` | The worker's file → the examination | Read the findings; then **Correct this record** with a reason | The findings, under a notice that the read is recorded. The correction is a new record; the first stays |
| 8 | `SO-TN1` | Try the address of that examination, or Download register | | "Not found" for the examination; the CSV has results and restrictions only |
| 9 | `SH-TN1` | Health records → the custodian → **End this appointment** | Give the reason | `OWN-TN1-2` can no longer open the file; the worker still opens their own |

## What is due, and reminders delivered on 3 December 2026

Guide: [REMINDERS.md](REMINDERS.md). The browser test `portal/e2e/reminders.cjs` runs the whole chain with the TN3 demo users. By hand (`HSE01` sets up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `SO-TN3` (officer) | Waste register → a stream → Dispatch | Record what was generated 25 days ago, then a dispatch dated 20 days ago, with any PDF or photo as the manifest | The dispatch waits for its receipt |
| 2 | `SO-TN3` | **What is due** | Read "At your sites" | The dispatch, "overdue by 5 days" under the 15-day rule |
| 3 | `SO-TN3`, `SH-TN3` | Emergency drills → Plan a drill | An approved plan, tomorrow, coordinator `OWN-TN3-1` | `OWN-TN3-1` finds it under **For you**, "due tomorrow"; the item opens the drill |
| 4 | `HSE01` (HSE manager, console) | What is due → **Send today's reminders now** | Press it twice | A count the first time, 0 the second. The coordinator and the officer each have one notification |
| 5 | `SO-TN3` | The dispatch → Record the receipt | Same quantity, any file | The item is gone from What is due. Nothing was ticked off |
| 6 | `HSE01` | What is due → Reminder rules → Waste dispatch without a receipt | Change "Days allowed" | The row shows the new value with the default beside it, and the due list follows the new rule |
| 7 | A worker enrolled in a health programme | What is due | Read "For you" | "Your health examination" with the programme name. `SO-TN3` and `AUD01` do not see it on their lists |

## Company hierarchy, site group, permit approvers, safety audits and dashboards delivered on 4 December 2026

Guide: [HIERARCHY.md](HIERARCHY.md). Asked for by the owner as a change to how the existing product works. The browser test `portal/e2e/hierarchy.cjs` runs the whole chain with the KA1 (construction site) and KA2 (factory) demo users. New demo logins: `SI-<site>` (in-charge), `DH-<site>` (department head / site manager), `CEO01`, `HOSO01` (head-office safety officer). By hand (`HSE01` and `SH-…` set up an authenticator app at first sign-in):

| Step | Sign in as | Open | Do | What the next person sees |
|---|---|---|---|---|
| 1 | `WORKER-KA2-1` | Report | Report a hazard | `DH-KA2` → More → **Site group**: not there yet |
| 2 | `SO-KA2` (safety officer) | Reports → the case → Triage | **Accept and assign**: owner `OWN-KA2-3`, department MAINT, a due date | `DH-KA2` sees the post with the person, the department and the date, and can narrow to a department |
| 3 | `OWN-KA2-3` | Actions | Complete with an after-photo | The group sees "Waiting for the safety officer" |
| 4 | `SO-KA2` | Actions → verify | Approve the closure | The post is under **Closed**, "Closure approved by …" |
| 5 | `SO-KA1` | Report | Choose **Safety walk** under "Where is this point from?" and add a comment | The tag shows on the observation, in the group and on the dashboards. A worker has no such field |
| 6 | `WORKER-KA1-1` | Inspections | Look for a start button | None: "Checklists and inspections are filled by safety officers" |
| 7 | `SH-KA1` (project head, console) | Sites → KA1 → **Permit approvers** | Read; name or remove an approver | `SI-KA1` is named for the whole site |
| 8 | `OWN-KA1-1` → `SI-KA1` → `SO-KA1` | Work permits | Submit; the in-charge authorises; then the safety officer | The permit shows "Approval order" and who it waits for; the officer cannot go first |
| 9 | `SI-KA1` | The running permit | Type a reason → **Suspend work** | The reason and the name are on the timeline; requester and crew are told |
| 10 | `HSE01` (EHS Head, console) | **Safety audits** → Assign | Site KA1, today, auditor `SO-KA2` | `SO-KA2` and the site are told |
| 11 | `SO-KA2` | Safety audits → the audit | Record points with a photo → **Send the audit** | The site still sees no points |
| 12 | `HSE01` | The audit | A person and a due date for each point → **Share with the site** | `SI-KA1` sees the points; each is an action for its owner |
| 13 | `SH-KA1`, `HSE01`, `CEO01` | **Site dashboard** / **EHS Head dashboard** | Day, week, month or dates; site, location, officer, open or closed; CSV; Print / Save as PDF | `CEO01` and `HOSO01` see every site and have no button that changes anything |

## Verification on 2 and 3 December 2026

| Check | Result | Evidence |
|---|---|---|
| Local launch from a Windows checkout | Passed after the fix | `docker compose up -d --build --wait`; `/api/v1/health` returned `{"ok":true}`; `/library/` and `/admin/` returned 200. Before `d291077` the app container exited on CRLF line endings |
| Backend tests, photos on disk | Passed | 97 passed (`docker compose -f portal/compose.test.yaml run --rm tests`). 83 inherited + 14 new |
| Backend tests, photos in PostgreSQL | Passed | 97 passed with `-e STORAGE_DRIVER=db` |
| pyflakes | Passed | No findings in `safeworks`, `tests`, `scripts` |
| Frontend type check and production build | Passed | `npm run typecheck`, `npm run build` in `portal` |
| Scenario E (chemicals, spill, management of change) in a real browser | Passed | `portal/e2e/chemicals.cjs`, Chrome: 64 checks. Chemical added, SDS recorded and approved by a second person, storage rule proposed and approved, receipt, issue and transfer on a phone with stock per area, disposal with receipt, worker opens the SDS; new chemical proposed with five named reviewers, SDS review refused without an approved SDS, storage conflict shown and "acceptable" refused, only the named reviewer, no receipt before approval, proposer cannot approve, site head approves, storage rule still refuses the wrong area; spill reported on a phone, drain required, officer notified, chemical identified, investigation linked, sample, waste, cause, action, closure refused at each missing step, independent closure by the verifier, auditor retrieves the whole record and the receipt, site scope, exports, Tamil and Hindi pages |
| Scenario H (water balance, waste, trees, ESG period and restatement) in a real browser | Passed | `portal/e2e/sustainability.cjs`, Chrome: 52 checks. Meter added in the console; first reading refused without a starting reading; readings on a phone with the volume worked out; lower reading refused; balance incomplete until the closing reading; rollover counted; fresh withdrawal and unexplained difference; wrong entry voided by the officer only. Waste generated on a phone; dispatch refused above stock; short receipt refused without a reason, then accepted by the site head and not the dispatcher. Ten trees imported, a bad list refused whole; inspection on a phone; two deaths; one replacement in its own batch; move keeps tag and history; removal needs the site head; stock reconciles and batch survival stays 80%. ESG metric defined; figure added up on a phone; reviewer opens the sources and follows a reading to its meter; only the named reviewer reviews; site head approves version 1; locked; late delivery shows as drift; restatement refused when nothing changed, then reviewed and approved as version 2; auditor retrieves both; site scope; exports; Kannada and Tamil pages |
| Emergency plan, contacts and a drill in a real browser (3 Dec) | Passed | `portal/e2e/drills.cjs`, Chrome: 34 checks. Plan written in the console; hidden from workers and not approvable by its author; approved by the site head; opened with its document on a worker's phone. Contact list proposed, the earlier list stays until a site head approves the new one. Drill planned against the approved plan; coordinator notified; recorded on a phone with attendance; refused while two people are unexplained; a worker sees their own attendance and no names or findings; review refused without a finding; gap and good practice recorded; corrective action only on the gap, in the shared register; attendance corrected with a reason; review; closure refused while the action is unverified and for the coordinator; closed by the verifier; auditor retrieves the whole record; export without names; site scope; cancellation; Hindi and Tamil pages |
| Repeat runs of `reminders.cjs` | Passed, with one unexplained failure | On the fresh database the first run passed 20 of 20. The run started immediately after it failed one assertion; its message was not captured. Eight further consecutive runs on the same database passed 20 of 20, four of them back to back with full output kept. Cause not found; treat one isolated failure of this suite as a reason to rerun and keep the output |
| Restricted health records in a real browser (3 Dec) | Passed | `portal/e2e/health.cjs`, Chrome: 26 checks. Custodian named by the site head, not by an officer and not by themselves; programme proposed on a phone and approved by the site head; workers enrolled; supervisor sees who is due with no link into a file; officer and site head cannot record an examination; "fit" with a restriction refused; examination recorded on a phone with report and findings; supervisor sees the result and work restriction and nothing medical; supervisor, officer, site head, auditor, another worker and another site cannot open the examination, report or file; officer notified of the restriction only; worker sees and downloads their own; custodian reads the findings under a logging notice; exposure measurement visible to custodian and worker only; correction keeps the first record; export without medical content; auditor read-only; appointment ended and access gone; Kannada and Hindi pages |
| The due list and reminders in a real browser (3 Dec) | Passed | `portal/e2e/reminders.cjs`, Chrome: 20 checks. Officer sees a drill due tomorrow, a dispatch 5 days overdue and a meter 3 days overdue, reads the rules and cannot change them or send; coordinator sees their own drill on a phone and opens it from the list; a worker with nothing due sees an empty list; health items go to the person and the custodian and never to officer, site head or auditor; HSE manager sends reminders, each reaches the right person, the worker's arrives in Kannada with only the programme name, a second send reports 0; recording the receipt clears the item; a rule change by the HSE manager shows its default and changes the list; a switched-off rule removes the item; Tamil page |
| Health records: encryption at rest, audit of reads, no administrator access | Passed in tests | `tests/test_health.py`: stored findings, report and measurement begin with the cipher prefix and do not contain the text; the audit trail and notifications never contain findings or values; each read of findings or a report adds a `view_sensitive` entry; an administrator account gets an empty register, 404 on every record and 403 on export and on naming a custodian |
| Scenarios I and J (audit, review, revised standard, evidence pack) in a real browser | Passed | `portal/e2e/audits.cjs`, Chrome: 41 checks. Report linked to a control and opened from it by the auditor; lead auditor independence; audit run on a phone; nonconformity answered, actioned, verified and closed by someone other than its owner; report approved by a site head; management review inputs from the records, chair approval, decision carried forward; revised edition refused without a gap-review date, gap review with owners and dates, lines decided, earlier audit keeps its edition; evidence pack contents, no other site's records, no reporter name or report text; site scope; Tamil page |
| Scenario G (consent renewal) in a real browser | Passed | `portal/e2e/renewals.cjs`, Chrome: 25 checks. Days to expiry shown, renewal started with a named person and a step, submission refused while the step is open, step done on a phone by the responsible person, submission and acknowledgement with their documents, grant button disabled and server refusal while the granted approval is unconfirmed, recorder cannot confirm, grant after a site head confirms, auditor retrieves revision 1 with its conditions, unchanged document hash and the renewal file, submission under a condition visible from the earlier revision, site scope, Kannada page |
| Scenario F (fire impairment) in a real browser | Passed | `portal/e2e/fire.cjs`, Chrome: 25 checks. Report on a phone, warning on the permits page, notification to the job's supervisor, authorisation refused with the case number, interim measures authorised by a second person, restoration test, return by someone other than the tester, permit then authorised and started, stale tab cannot restart a suspended job, re-authorisation refused under a second impairment, site scope, auditor read-only, Kannada page |
| Scenario D in a real browser | Passed | `portal/e2e/environment.cjs`, Chrome, phone 390×844 and console 1250×860: 38 checks on a rerun (39 on a fresh database). Operator entry, validation against the consent condition, owner investigation, shared action, resample, independent closure, missing then late volume, frozen monthly report, auditor trace from control to record, site scope, Tamil page |
| All nine browser suites on a fresh database (3 Dec) | Passed | A second preview (`docker compose -p safeworks-e2e up -d --build --wait`, migrations 001–018 from nothing, then removed): reminders 20, health 26, drills 34, sustainability 52, chemicals 64, environment 39, fire 25, renewals 25, audits 41 checks. Before that, with migrations 001–017: health 26 (and 26 again when repeated on the same database), drills 34, sustainability 52, chemicals 64, environment 39, fire 25, renewals 25, audits 41 checks. Earlier the same day, with migrations 001–016: drills 34 (and 34 again when repeated on the same database), sustainability 52, chemicals 64, environment 39, fire 25, renewals 25, audits 41 checks. The run of 2 December (migrations 001–015) gave sustainability 52 (and 52 again when repeated on the same database), chemicals 64, environment 39, fire 25, renewals 25, audits 41 checks |
| Language switch on the long-lived preview database | Blocked | That database (and only it) carries a check constraint `users_english_language` (`language = 'en'`) that no migration, script or test in the repository creates. It refuses any change of account language, so the language-page checks of `chemicals.cjs`, `sustainability.cjs`, `drills.cjs`, `health.cjs` and `reminders.cjs` stop there. Not removed: its origin is unknown. `docker compose exec -T db psql -U safeworks -d safeworks -c "alter table users drop constraint users_english_language"` removes it; `docker compose down -v` starts a clean preview |
| Migration on older data | Passed | The preview database created by the pilot branch (migrations 001–009 with demo data) was upgraded in place to 010, 011, 012, 013, 014, 015, 016, 017 and 018; seeding added the standards and demo plants without touching existing rows |
| Backup and restore | Passed at database level only | `pg_dump` of the preview database restored into a second database: 11 results, 5 exceptions, 675 audit rows and the first laboratory report's SHA-256 (`ceba9501…4162`) were identical. Retrieval through a second running Portal was not repeated in this session |
| Concurrency and stale tabs for the new records | Passed in tests | Stale exception revision → 409; repeated save with the same client ID returns the first record; stale plan, consent and report revisions → 409 |
| Translations | Passed mechanically | `env.hi/ta/kn.json`: 318 keys each and `chemicals.hi/ta/kn.json`: 192 keys each, `sustain.hi/ta/kn.json`: 309 keys each, `drills.hi/ta/kn.json`: 118 keys each, `health.hi/ta/kn.json`: 71 keys each, `due.hi/ta/kn.json`: 39 keys each and 22 reminder titles per language on the server, no missing key or placeholder; the Tamil exception, spill and ESG pages, the Hindi change request and the Kannada tree page rendered with no untranslated key. Wording is a draft for site review. System-written exception summaries are stored in English |
| Inherited browser suites (85 checks, pilot A–F) | Not run | They start their own server with Python on the host; this PC has none. Last recorded pass: 1 December |
| Library build (`build.py`) | Not run | Needs Python and Node together on the host. No Library file was changed in this session |
| Standalone Library URL | Failed | GitHub Pages returns 404 for both repositories |
| Render test Portal | Blocked | Health and `/library/` timed out; its database expired on 24 November |
| GitHub Actions | Not run | Disabled in `claude-safeworks-india` |
| Physical Android phone, APK, production load, legal review, linguistic sign-off, real-site acceptance | Not run | Each needs its own evidence |

## Verification on 4 December 2026 (company hierarchy)

| Check | Result | Evidence |
|---|---|---|
| Backend tests, photos on disk | Passed | 105 passed (`docker compose -f portal/compose.test.yaml run --rm tests`): 98 earlier + 7 new in `tests/test_hierarchy.py` |
| Backend tests, photos in PostgreSQL | Passed | 105 passed with `-e STORAGE_DRIVER=db` |
| pyflakes | Passed | No findings in `safeworks`, `tests`, `scripts` |
| Frontend type check and production build | Passed | `npm run typecheck`, `npm run build` in `portal` |
| The hierarchy in a real browser | Passed | `portal/e2e/hierarchy.cjs`, Chrome, phone and console: 47 checks on a fresh database (migrations 001–021 from nothing), and 47 again on a repeat. A worker's report absent from the site group until the safety officer approves it; the post with person, department and due date; department filter; waiting for the safety officer; closure approved; a worker refused the group; safety-walk tag for officers only; no checklist start for a worker and a server refusal; permit approvers tab in site set-up; in-charge approves before the safety officer; work stopped by the in-charge with the reason on the timeline; audit assigned by the EHS Head, points recorded on a phone with a photo, hidden from the site, sent, shared with a person and a date per point, closed with its last point; site dashboard and EHS Head dashboard with period, site, location, officer and open/closed; CSV reports; printed page; CEO and head-office safety officer refused every change; Tamil page |
| The nine earlier browser suites on a fresh database | Passed | reminders 20, health 26, drills 34, sustainability 52, chemicals 64, environment 39, fire 25, renewals 25, audits 41 (326 checks). Run on the build made just before the new demo logins were moved into their own seed step and before the Kannada pack arrived; application code otherwise the same. Not repeated after that move |
| Migration on older data | Passed | The long-lived preview database was upgraded in place to 019, 020 and 021. The seed added `SI-…`, `DH-…`, `CEO01`, `HOSO01` without touching existing rows; 53 earlier approved reports appear in the site group; `CEO01` and `HOSO01` read every site and get 403 on a write |
| Translations | Passed mechanically | `hier.hi/ta/kn.json`: 185 keys each; 44 new server messages per language (443 keys each); no missing key or placeholder. Not reviewed by a native speaker |
| Printed report (Save as PDF) | Passed in Chrome | Print layout checked with print emulation and a generated PDF (`e2e/out/hierarchy/site-dashboard.pdf`). Not printed on paper; not tried in other browsers or on a phone |
| Inherited browser suites (85 checks, pilot A–F) | Not run | They need Python on the host. Two changes here can affect them: checklists are now started by safety officers only, and role names on screen changed (for example "Site head" → "Plant head / Project head") |
| Reporting, triage and checklists from the offline queue with the new fields | Not run in a browser | The source tag and the department travel in the same queued commands; covered by server tests only |
| Site group and dashboards with a large site (thousands of rows) | Not run | Lists are capped at 500 rows on screen and 2,000 in a file |
| Physical Android phone, APK, production load, legal review, linguistic sign-off, real-site acceptance | Not run | Each needs its own evidence |

## Verification on 4 December 2026 (closures by safety officers only)

The owner decided that the separate Verifier role no longer approves closures. No migration; a rule change on the server, the screens and the demo data.

| Check | Result | Evidence |
|---|---|---|
| Backend tests, photos on disk | Passed | 105 passed. The tests now approve closures as a third safety officer (`SO3`) who takes no part in the work; `test_workflow.py` checks that the Verifier gets 403 and has no verify permission |
| Backend tests, photos in PostgreSQL | Passed | 105 passed with `-e STORAGE_DRIVER=db` |
| pyflakes | Passed | No findings |
| Frontend type check and production build | Passed | `npm run typecheck`, `npm run build` in `portal` |
| All ten browser suites on a fresh database | Passed | hierarchy 48 (one new check: the Verifier cannot approve a closure), chemicals 64, drills 34, environment 39, audits 41, reminders 20, health 26, sustainability 52, fire 25, renewals 25 (374 checks). Spill, drill and exception closures are now done by the second safety officer `SO2-<site>` |
| The long-lived preview after the upgrade | Passed | The seed added `SO2-<site>` to the existing data. `SO2-KA2` sees two closures waiting and may approve them; `VER-KA2` has an empty approval queue and the server answers 403 |
| Wording in Hindi, Tamil and Kannada | Passed mechanically | Five sentences per language changed by replacing the word for verifier with the existing word for safety officer; keys and placeholders match. Not reviewed by a native speaker |
| Inherited suites (`run_test_plan.py`, `e2e-real.cjs`, `ui_plan.cjs`, `pilot.cjs`, `pilot-work.cjs`, `qa_extra.cjs`) | Not run, known to be out of date | They need Python or a direct database connection on the host. They still approve closures and fill checklists as `VER-TN1`, which the server now refuses; they need the same change as the suites above before they can pass |
| Reminder ladders saved with a "verifier" step | Not checked on real data | The demo ladders have none. Such a step now reaches the site's safety officers; covered by reading the code, not by a test |

Later the same day the owner also removed the plant or project head from approving the closure of an action. Checked again:

| Check | Result | Evidence |
|---|---|---|
| Backend tests, both photo storage modes; pyflakes; type check; build | Passed | 105 passed in each mode. `test_workflow.py` now also checks that the head gets 403 and that the EHS Head may approve |
| All ten browser suites on a fresh database | Passed | hierarchy 49 (new check: the project head cannot approve a closure), chemicals 64, drills 34, environment 39, audits 41, reminders 20, health 26, sustainability 52, fire 25, renewals 25 (375 checks) |
| The long-lived preview | Passed | `SH-KA2` has an empty approval queue, no approve permission and gets 403; `HSE01` may approve |
| Spill, drill and environmental-exception closure by the head | Unchanged, on purpose | Still allowed for a head who took no part; the owner confirmed on 4 December that it stays |
| Reminder for a closure waiting three times its limit, now also sent to the EHS Head | Not tested | Changed in `jobs.py`; no test covers the recipients of that step |

## Verification on 4 December 2026 (English only)

The owner asked to keep everything in English for now. One setting, `LANGUAGES` (default `en`), parks Hindi, Tamil and Kannada without deleting them; see the last section of `DECISIONS.md`. No migration.

| Check | Result | Evidence |
|---|---|---|
| Backend tests, photos on disk and in PostgreSQL | Passed | 108 passed in each mode: 105 earlier (run with all four languages on, so the translation code stays covered) + 3 new in `tests/test_english_only.py` (an account saved in Tamil and a browser asking for Tamil read English; a notice, the settings and a poster come out in English; a language that is not offered is saved as English; switching the setting back answers in Tamil again) |
| pyflakes; frontend type check and production build | Passed | No findings; `npm run typecheck`, `npm run build` (default build offers English only) |
| English only in a real browser, fresh database | Passed | New `portal/e2e/english.cjs`, Chrome: 15 checks. No language choice on the phone sign-in page or settings, the console sign-in page, header, account sheet or organisation settings; the QR page opens the report form without asking for a language; a phone with Tamil saved in a browser set to Tamil reads English |
| The ten earlier suites with English only, fresh database | Passed, one after a test fix | hierarchy 48, chemicals 62, drills 32, environment 38, audits 40, health 24, sustainability 50, fire 24, renewals 24; their 14 translated-screen blocks are skipped and counted. `reminders.cjs` stopped at first: it sent its reminders inside a "switch this worker to Kannada" block, which is skipped. The suite was changed to send them in either mode and then passed 19 on the long-lived preview |
| The switch brings the languages back | Passed for the 5 suites run | Preview built with `LANGUAGES=en,hi,ta,kn`: `english.cjs` 12 (the choice is offered again, Tamil is saved and answered), hierarchy 49, chemicals 64, drills 34, environment 39, all with their translated screens. Audits, reminders, health, sustainability, fire and renewals were **not run** in this mode after the change: the run was stopped to give the owner the preview back |
| The long-lived preview | Passed | Rebuilt with English only on the existing data; `english.cjs` 15 and `reminders.cjs` 19 against it |
| Departments, emergency procedure and category pages (their own per-language fields) | Not covered by a browser check | Changed to follow the same list after the fresh-database run; type check and build pass; they are in the build the preview runs |
| The phone app already installed on a device (cached screens, Android build) | Not run | A cached older copy still shows the language buttons until it updates; the server then answers in English and saves English |
| Hindi, Tamil and Kannada texts from here on | Not maintained | New work is written in English only; the three packs need a translation pass before `LANGUAGES` is widened |

## Verification on 4 December 2026 (main administrator and site administrators)

The owner asked for an admin panel: a main administrator with every site and plant, who creates a site with its locations and its number of employees and gives a "next admin" access to one site; nobody at one site sees another, except the EHS Head and the CEO; a manager of several sites is added at each by that site. Built as a new role `site_admin` beside `admin` (migration 022), with the worker directory kept per site. How it works: "Administrators" in `HIERARCHY.md`; why, and what is still the owner's to decide: `DECISIONS.md`.

Demonstrated workflow (browser, synthetic people): the main administrator creates a plant with 40 planned employees and names Meena its site administrator → Meena signs in with a second step and sees one plant → she adds an employee, a location and a worker without a login there, and is refused at any other site → she adds a KA1 manager by employee code and is shown only the role at her plant → neither site administrator can reset that shared account, the main administrator can → KA1's site administrator sees nothing of the new plant → the EHS Head, the CEO and the main administrator see it all, with "4 of 40 planned" on the list of sites.

| Check | Result | Evidence |
|---|---|---|
| Backend tests, photos on disk and in PostgreSQL | Passed | 114 passed in each mode: 108 earlier + 6 new in `tests/test_site_admin.py` (a site administrator sees one site; adds and edits only inside it; nobody sees another site's people or roles; a manager of two sites is added by each and keeps one account neither can reset; a site administrator cannot raise themself, triage or approve a closure; the worker directory is kept per site) |
| pyflakes; frontend type check and production build | Passed | No findings; `npm run typecheck`, `npm run build` |
| The story above in a real browser, fresh database | Passed | New `portal/e2e/site-admin.cjs`, Chrome: 30 checks |
| The eleven earlier suites, fresh database, English only | Passed | english 15, hierarchy 48, chemicals 62, drills 32, environment 38, audits 40, health 24, sustainability 50, fire 24, renewals 24, reminders 19; translated-screen blocks skipped and counted as before |
| First run of the new journey | Failed, then fixed | The console kept its own list of roles that may view a site (`admin/scope.tsx`); without the new role a site administrator's list of sites was empty. Fixed and re-run from a fresh database |
| The long-lived preview | Passed | Rebuilt on the existing data: migration 022 applied, the seed added `SADM-<site>`; `/api/v1/version` answers |
| Site administrator screens for CSV import, equipment and QR codes | Not covered by a browser check | Same server rules as the checked screens (`need_site_config`, `need_any_admin`); the user import is covered for refusal by the server rules, not by a test of its own |
| The main administrator signing in by hand on the preview | Blocked | `ADMIN01` and `SADM-<site>` ask for an authenticator code. On the preview the tests enrolled `ADMIN01`'s second step, so its code is not on the owner's phone; a reset of that second step is needed first (owner's go-ahead asked) |
| Inherited suites (`run_test_plan.py`, `e2e-real.cjs`, `ui_plan.cjs`, `pilot*.cjs`, `qa_extra.cjs`), Android, phone app | Not run | Unchanged by this work; still as recorded in the sections above |
| Hindi, Tamil and Kannada | Not written | New texts are English only (owner decision); the role and the new messages fall back to English |

## Verification on 4 December 2026 (charts over the dashboard tables)

The owner asked for "charts like bar or pie chart for all the tables for an easy view", pointing at the console Dashboard. Built for the two dashboards (the console Dashboard, and the site / EHS Head dashboard on the console and the phone): `web/src/shared/tableCharts.tsx`, plain HTML and CSS. A bar split into parts is used where a pie was asked for, because parts on one line compare better than slices; every table stays as the detailed view. The registers (lists of records with no counts to compare) have no chart.

| Check | Result | Evidence |
|---|---|---|
| Frontend type check and production build | Passed | `npm run typecheck`, `npm run build` |
| The charts in a real browser, fresh database | Passed | `portal/e2e/hierarchy.cjs`, Chrome: 54 checks (48 earlier + 6 new: the observation chart's parts equal the server's counts and add up to the total; the permit chart shows the stopped permit; a part names itself on keyboard focus; the printed page keeps the charts; one bar a site on the EHS Head dashboard; the departments' bars on the console Dashboard match the server) |
| English-only and site administrator journeys, fresh database | Passed | english 15, site-admin 30 |
| Looked at on the preview's data | Passed | Console Dashboard and EHS Head dashboard at desktop size in light and dark, and the dashboard at phone size |
| First look | Failed, then fixed | The stacked bars drew one part above the other: the chart's style names `stack` and `row` already existed in `base.css`. The chart's names now carry their own prefix (`tc-`) |
| Colour-blind check of the five state colours (dataviz validator, every pair) | Passed with one note | Dark mode passes after giving the charts their own red, green and grey. In light mode red beside green is in the "needs a second cue" band (7.6), so every part also has a gap, a name and a count |
| Backend tests | Not run | No server file changed |
| The nine other browser suites | Not run | They do not open the dashboards; last run recorded in the section above |
| Days-to-close and repeat-finding charts with real figures | Not covered by a browser check | The fresh test database has no verified actions with a closing time above zero and no repeat findings; the same component is checked on the department and site charts |
| Hindi, Tamil and Kannada | Not written | New texts are English only (owner decision) |

## Verification on 6 December 2026 (stop-work alerts: one count on every screen)

The owner asked for a deep review of the whole product. Its first finding, measured on the preview: the TN1 safety officer's phone showed two stop-work alerts waiting, while the console's "What needs attention" board said "Critical alerts not acknowledged: 0 · All clear". The owner said to fix that first.

What was wrong, and what it is now:

1. **Three definitions.** The console counted reports rated Extreme among the first 50 it loaded; the phone counted reports raised as danger-now; the server repeated the alert for either. Now one rule: an open report raised as danger-now or rated Extreme whose alert nobody has acknowledged (`critical_unacked_sql()` on the server, `web/src/shared/critical.ts` for the phone's offline copy). The console card, the list behind it (`critical=unacked`), the phone's card and list, the alert that repeats and the digest line use it.
2. **A failed request read as "0 · All clear".** A count that cannot be loaded now shows "—" and says so; the page names it and the menu badge shows "!".
3. **The list behind a card could be empty.** Filters remembered from an earlier visit were added to the link's filter. A link that names what to show now starts from a clean register.
4. **The phone could not acknowledge a report rated Extreme** that was not raised as danger-now: no banner, no button. It has both now.
5. **The phone never heard when someone else closed a report older than 30 days**, so it stayed "open" there until the next sign-in. A pull with a cursor now sends every report in scope that changed.

Not changed: when the alert repeats and how many times (the watcher's clock and level cap), who may acknowledge, the risk matrix. Those are the owner's and a qualified reviewer's to decide.

| Check | Result | Evidence |
|---|---|---|
| The original case, measured again on the preview | Passed | TN1 safety officer: server 2 = console card 2 = console list "2 records" = phone card 2 = phone list 2. EHS Head, all sites: server 10 = console card 10. Before: console 0, phone 2 |
| Backend tests, photos on disk and in PostgreSQL | Passed | 116 passed in each mode: 114 earlier + 2 new. `test_critical_unacked_is_one_definition` (both kinds count; an ordinary report does not; another site's officer and a worker do not see them; the watcher and the digest use the same rule; acknowledging or closing takes a report off; an unknown filter value is refused) and `test_pull_tells_the_phone_when_an_old_report_is_closed` |
| The new test catches a wrong rule | Passed | With "raised as danger-now" removed from the rule on purpose, the new test and the earlier watcher test both failed; the rule was put back |
| pyflakes; frontend type check and production build | Passed | No findings in `safeworks`, `tests`, `scripts`; `npm run typecheck`, `npm run build` |
| The alert on both screens in a real browser, fresh database | Passed | New `portal/e2e/critical.cjs`, Chrome: 13 checks (server, console card, list behind it, remembered filters, phone card and list, acknowledging on the phone and on the console, a count that cannot be loaded, the next refresh) |
| Suites that share the changed code, fresh database | Passed | hierarchy 54, site-admin 30, english 15 |
| `pilot-work.cjs` | Not run (corrected on 7 December) | This row first read "exit 0, no failed line" under Passed. The file is a part of the inherited `pilot.cjs` and runs no check when started by itself, so that result proved nothing |
| First run of the pull test | Failed, then fixed | Against the earlier pull query the closed report did not reach the officer's phone: that is cause 5 above |
| The other nine browser suites (chemicals, drills, environment, audits, health, sustainability, fire, renewals, reminders) | Not run | They do not open the attention board, the observation register or the phone's report lists; last run recorded on 4 December |
| The fix on the free test server | Not deployed | A push does not go live there by itself (`HOSTING.md` section 0): Render → Manual Deploy needs the owner's sign-in |
| A phone that is offline when a report is closed elsewhere | Not covered by a browser check | The server side is covered by the pull test; the phone applies the rows it is sent, as before |
| Inherited suites (`run_test_plan.py`, `e2e-real.cjs`, `ui_plan.cjs`, `pilot*.cjs`, `qa_extra.cjs`), Android | Not run | As recorded in the sections above |
| Hindi, Tamil and Kannada | Not written | New texts are English only (owner decision) |

The rest of the review (findings for the computer, the product, the safety officer and the users) was given to the owner in the session, not committed: it lists weaknesses, and this repository is public.

## Verification on 7 December 2026 (the four faults the review proved)

The review of 6 December proved four faults by running them. The owner said "fix all four" and gave the two rules the fourth one needed (`DECISIONS.md`, "Decisions for the four proven faults of the review").

What was wrong, and what it is now:

1. **An unfinished report with a photo broke the report form.** The phone keeps unfinished work as sealed text, and a photo is not text: it came back as an empty object, and the form could not be drawn at any later visit ("Something went wrong"; Retry, Reload and Home did not help). Now every photo, voice note and signature of unfinished work is kept in a sealed row of its own beside the draft (`web/src/field/offline/db.ts`), for the quick report and for a check-list round. An unfinished report kept by the earlier build opens with its words and without the photo, and says so once.
2. **A report could stay on the phone as "Sending" for good.** The phone marked a report "sending" before the request. If the phone dropped the page while the request waited, nothing put the report back in the queue: "Sync now" did nothing and the outbox had no button for it. A request also had no time limit, so one that never answered held up every later sync. Now a report left as "sending" with no request behind it is sent again 75 seconds after the lost try, or at once on "Sync now". A send is given up after 60 seconds of silence and a pull after 90, and a send that ran out of time is tried again with fewer reports in one request. The server answers a report it already has with the record it made the first time, so there is still exactly one.
3. **An anonymous report named its reporter in the audit log**, to the site's safety officer, the EHS Head and the auditor. What the reporter does on their own report (the report, its photo, a comment) is now written with no account, phone or address, as "anonymous reporter". Rows written earlier cannot be rewritten, because the hash chain covers the actor, so they are shown without the name, and a search of the log by person does not find them. The notices log no longer names who was told the result. Two smaller things of the same kind: the reporter's comment showed a name when the reporter also had another job at the site, and an officer who reported anonymously was the one officer not told about the report.
4. **The EHS Head held two administrator powers that together opened the main administrator's account**: changing who must use the second sign-in step, and issuing an enrolment code for any account. By the owner's rules the EHS Head now issues no enrolment codes, and only the main administrator changes who must use the second sign-in step. An account without any role gets a code from an administrator only.

Not changed: when and how often the stop-work alert repeats, the risk matrix, due dates and every legal value; who may read which record; the database tables (no migration). The other findings of the review are untouched. Three points are open with the owner in `DECISIONS.md`: what someone who reads the database directly can still tie to an anonymous report, the time of a report at a small site, and whether an enrolment code is refused for an account that has already signed in.

| Check | Result | Evidence |
|---|---|---|
| Backend tests, photos on disk and in PostgreSQL | Passed | 118 passed in each mode on the final tree: 116 earlier + 2 new, `test_anonymous_reporter_is_not_named_in_the_logs` and `test_c1_ehs_head_cannot_become_the_main_administrator` |
| The new tests catch the old behaviour | Passed | Each fix undone in turn, on purpose: the enrolment-code rule, the settings rule, the unnamed new rows, the masking of earlier rows, the unnamed recipient. The matching test failed all five times; the files were put back (same checksums) and the tests passed again |
| pyflakes; frontend type check and production build | Passed | No findings in `safeworks`, `tests`, `scripts`; `npm run typecheck`, `npm run build` |
| Faults 1 and 2 on the phone, real browser, fresh database | Passed | New `portal/e2e/phone.cjs`, Chrome, 18 checks. A report and a check-list round with a photo open again after a reload and are sent with the same bytes; a report kept by the earlier build opens with the notice, once. A page dropped mid-request: "Sync now" sends the report at once; left alone it went by itself 75 s after the first try; a request that hangs in an open page was given up and sent again after 66 s; an answer lost on the way back makes no second report and the phone shows the first one's number. One report on the server every time |
| Fault 3 in a real browser, fresh database | Passed | New `portal/e2e/anonymous.cjs`, 22 checks. A worker reports anonymously from the phone with a photo and a comment, the officer closes it under his own name. The EHS Head, the auditor and the site's safety officer read "anonymous reporter" on the worker's rows and the officer's name on his; searching by the worker's name, employee code or id finds none of those rows; the chain verifies; the notices log names no recipient; the console screen shows "Anonymous reporter" |
| Fault 4 in a real browser, fresh database | Passed | `site-admin.cjs`, 33 checks (30 earlier + 3 new): the EHS Head cannot change who must use the second sign-in step and her other settings still save; she gets no code for the main administrator, a site administrator, an officer or an employee; the main administrator and the plant's own administrator still issue one, another site's administrator does not |
| Every other maintained browser suite, fresh database | Passed | critical 13, english 15, hierarchy 54, chemicals 62, drills 32, environment 38, audits 40, reminders 19, health 24, sustainability 50, fire 24, renewals 24. With the three above: 468 checks in 15 suites, none failed, on 6 December. The five that run the changed code (phone, anonymous, site-admin, critical, english) were run again on the final tree on 7 December: 101 checks, none failed |
| First run of the new EHS Head test | Failed, then fixed | The first form of the settings rule let the EHS Head store the same roles written twice. It gained her nothing, but the stored list is now kept exactly as it was for everyone except the main administrator |
| The time limit as first written | Changed on review | It counted the whole request, which would cut off a long answer on a slow line. It counts silence now, and the answer is read piece by piece |
| A phone with no room left for a new photo | Not run | Read only: the draft's words and the photos already stored are kept, and the new photo is reported missing when the draft opens |
| An unfinished check-list round kept by the earlier build | Not run in a browser | It goes through the same repair as the report, which is covered |
| A real phone: weak signal, the camera, a page dropped by the phone itself | Not run | Needs a device. The browser test closes the page mid-request and holds the request with a listener that never answers |
| The fixes on the free test server | Not deployed | Render → Manual Deploy needs the owner's sign-in (`HOSTING.md` section 0) |
| Inherited suites (`run_test_plan.py`, `e2e-real.cjs`, `ui_plan.cjs`, `pilot*.cjs`, `qa_extra.cjs`), Android | Not run | As recorded in the sections above |
| Hindi, Tamil and Kannada | Not written | New texts are English only (owner decision) |

Correction to the section of 6 December above: its table said `pilot-work.cjs` passed ("exit 0, no failed line"). That file is a part of the inherited `pilot.cjs`; started by itself it runs no check, so the result proved nothing. The row now says Not run.

## Resume here

Branch `feature/ehs-environment-ims`, pushed to `Julyraj/claude-safeworks-india`. Commits: `d291077` (line endings), `a7103bb` (server), `5144958` (screens, browser test, docs), `d042a82` (fire equipment and impairments), `2bfee41` (consent renewals), `7d81dc6` and `8dac6ad` (audits, management review, gap review, evidence pack), `faaac16` and `2890453` (chemicals, spills, change requests), `184ed5a` and `fb5c206` (water balance, waste, trees, ESG). Stage B is complete for one ETP/STP chain, and Stage D item "fire equipment and impairments" is complete. "Consent renewals" and "Audits and reviews" are complete too, and so is "Chemicals, SDS, spills and management of change" (`faaac16` server, `2890453` screens, browser test and docs). "Water, waste, trees and ESG" is complete as well (`184ed5a` server, `fb5c206` screens, browser test and docs). Scenarios A–J are all demonstrable on the local preview. "Emergency plans and drills" followed on 3 December (`4d90dc8` and `86b5f53` server and tests, `11ea288` screens, browser test and docs). "Occupational-health records" followed the same day (`7dd3313` server and tests, `3656ed8` screens, browser test and docs). "What is due, and reminders" followed too (`d731b70` server and tests, `95ed1a9` screen, browser test and docs). On 4 December the owner asked for a change to how the product works — company hierarchy, site group, permit approvers, officer-only checklists, safety audits and two dashboards — delivered in `82f98ce` (server, migrations and tests) and `ab903b5` (screens in four languages, browser test and docs) (migrations 019–021; guide `HIERARCHY.md`). The same day the owner decided that closures are approved by safety officers only, not by the separate Verifier role: commit `5d95a16` (rule, tests, browser suites, demo logins `SO2-<site>`, docs). Then the plant or project head was removed from approving an action's closure as well: commit `1022b63`. Last, the owner asked for English only for now: commit `aa5b4a7` (one `LANGUAGES` setting, default `en`; the other languages are parked, and new work is written in English only). Then the owner asked for an admin panel with a main administrator and an administrator for each site or plant: commit `21188dd` (role `site_admin`, migration 022, worker directory per site, console screens, `test_site_admin.py`, `site-admin.cjs`, demo logins `SADM-<site>`). Then charts over the dashboard tables: commit `5cf8dea` (`shared/tableCharts.tsx`, both dashboards, six new checks in `hierarchy.cjs`). On 5 December the pilot build went live on the free test server, <https://safeworks-pilot.onrender.com>, demo company only (`f3f4fac`: `render.free.yaml` uses Render's own database, which expires on 4 January 2027; a push needs a manual deploy; see `HOSTING.md` section 0). On 6 December the owner asked for a deep review of the whole product (computer, product, safety officer and users); its first finding was fixed the same day on the owner's word: the stop-work alert count that differed between the console and the phone, commit `16e9b21` (one rule on the server and in `web/src/shared/critical.ts`, list filter `critical=unacked`, a count that cannot be loaded is no longer shown as zero, `test_critical_unacked_is_one_definition`, `critical.cjs`; see the verification section of 6 December above). On 7 December the four faults that review had proved by running them were fixed on the owner's word ("fix all four") and the owner's two rules for the EHS Head: commit `1bef8cf` (unfinished work keeps its photos; a report left as "Sending" is sent again; an anonymous reporter is not named in the audit log or the notices log; the EHS Head issues no enrolment codes and only the main administrator changes who must use the second sign-in step; `test_anonymous_reporter_is_not_named_in_the_logs`, `test_c1_ehs_head_cannot_become_the_main_administrator`, `phone.cjs`, `anonymous.cjs`; see the verification section of 7 December above). Demonstrated on the preview: the TN1 safety officer sees the same two alerts on the console card, in the list behind it and on the phone, and acknowledging on either takes them off both; a worker's unfinished report with a photo opens again after a reload and is sent with the photo; an anonymous report reads "Anonymous reporter" in the audit log; the EHS Head is refused an enrolment code and a change to the second sign-in step. Resume from: (1) the owner's choice of what to fix next from that review, whose full list (these four marked fixed) is kept out of this public repository, on the owner's PC in the git-ignored file `portal/e2e/out/review-2026-12-06.md`; (2) a manual deploy of this branch on the free test server, which needs the owner's sign-in at Render; (3) the three points these fixes left open with the owner (`DECISIONS.md`, "Decisions for the four proven faults of the review"); (4) the open owner inputs below, starting with how the owner signs in as `ADMIN01` on the preview (its second sign-in step was enrolled by the tests).

Next, in dependency order (each with migration, server rules, screens in English only since 4 December (the other languages are parked), tests, a browser journey and coverage rows):

1. ~~Fire assets and impairments~~ done on 2 December (`FIRE.md`). Left from that area: emergency plans and drills as records of their own, and a reminder when an impairment passes its expected restoration time.
2. ~~Consent renewals~~ done on 2 December (`ENVIRONMENT.md`). Left from that area: reminders before expiry and before a step's due date; the wider legal register (other obligations, aspects and impacts) beyond approvals.
3. ~~Audits, findings, management review, gap review, evidence pack~~ done on 2 December (`IMS.md`). Left from that area: scope and interested parties, policies, objectives with targets, worker consultation and committees, periodic compliance evaluation, external certification register.
4. ~~Chemical inventory, SDS and spill linkage, management of change~~ done on 2 December (`CHEMICALS.md`). Left from that area: alerts before a batch expires or an SDS review falls due, stock limits per area, container labels with QR codes, spill reporting on the offline queue.
5. ~~Waste manifests, site water balance with meters, trees, ESG workspace with period approval and restatements~~ done on 2 December (`SUSTAINABILITY.md`). Left from that area: a site map of drains, tanks and outfalls; energy, fuel and emission metrics with their factor sources; social metrics added up from the records; multi-site roll-up and small-group suppression; QR tags; file import of readings.
6. STP/ETP entry on the offline queue; operator and environmental-officer cards on the field Home screen.
7. ~~Emergency plans, contacts and drills~~ done on 3 December (`DRILLS.md`). Left from that area: a drill calendar with a site-approved frequency, plan acknowledgement by workers, QR attendance at the assembly point.
8. ~~Occupational health (restricted exposure and health-surveillance records)~~ done on 3 December (`HEALTH.md`). Left from that area: people without a login, a privacy notice and retention rules, a permit check against fitness, group statistics with small-group suppression.
9. ~~Reminders and one due list for the registers built in this pilot~~ done on 3 December (`REMINDERS.md`). Left from that area: rules per site, escalation, chemical batch and competency expiry on the list, a calendar view.
10. Entry from the offline queue for the newer registers (STP/ETP results, water readings, waste generated, tree care, spill and drill records), and role cards on the field Home screen.
11. ~~Company hierarchy, site group, permit approvers, safety audits, site and EHS Head dashboards~~ done on 4 December (`HIERARCHY.md`). Left from that area: cards for the site group and audits on the field Home screen; a server-made PDF if the printed page is not enough; an audit calendar and repeat audits; audit points and the site group on the offline queue; a supervisor role between worker and in-charge if the company wants one; updating the inherited browser suites to the officer-only checklist rule.

Owner inputs still open: from the fixes of 7 December (see `DECISIONS.md`), whether the database itself should stop holding what ties an anonymous report to its reporter, and whether an enrolment code is refused for an account that has already signed in or its holder is told; for the administrators (see `DECISIONS.md`), whether the planned number of employees should ever stop more people being added, whether the head-office safety officer and auditors keep their view of every site, whether a site administrator may name a second one for the same site, and whether departments and contractors should be per site; whether the Verifier role is removed from the role list; what applies between an approval's expiry and the grant of its renewal (today a result sampled after expiry is "not judged" until a confirmed revision covers the date); whether running hot work is suspended automatically when an impairment opens (today the supervisor and officer are notified and decide); the reminder lead times a pilot site wants and whether any of those dates is a legal deadline there (`REMINDERS.md`); who the health custodian is, whether workers see the doctor's notes, and the privacy notice and retention period for health records, which need a named legal reviewer (`HEALTH.md`); how often each emergency plan is exercised, who coordinates drills and whether workers see a drill's findings (`DRILLS.md`); who reads meters and looks after trees, whether a reporting period needs a reading exactly on its last day, which ESG metrics a pilot site reports and who reviews a framework mapping (`SUSTAINABILITY.md`); who approves an SDS and a storage rule, whether the storekeeper becomes a role of its own, and the site's real storage procedure (`CHEMICALS.md`); the privacy-request deadline (30 or 90 days); a named legal reviewer (Karnataka factory accident clock); a named standards reviewer; whether to add an environmental-officer role; the pilot site's real consent, monitoring procedure and people; translation reviewers; production address and hosting; whether to merge the pilot branches into `main`. From 4 December: whether the Verifier role should be removed from the list of roles (decided 4 Dec: the closure of an action is approved by safety officers and the EHS Head only, not by the Verifier role or the plant or project head; the head keeps closing spill, drill and environmental-exception records he took no part in); whether the CEO and head-office safety officer must sign in with an authenticator app; whether in-charges and department heads also need the console (today they use the field app, which also runs in a desktop browser); a native check of the new Hindi, Tamil and Kannada wording.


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
