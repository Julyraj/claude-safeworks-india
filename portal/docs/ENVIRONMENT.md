# STP / ETP monitoring, consents and the standards register

Stage B environmental pilot on branch `feature/ehs-environment-ims` (2 December 2026). One complete chain:
reading → exception → investigation → corrective action → independent verification → monthly report, with the
consent condition and the management-system control visible on every record.

Everything in the demo is synthetic. The demo consent limits are **examples**, labelled as such; a real site records
its own consent conditions. The software records, routes and reports. Running the plant stays under the site's
approved procedures.

## Who does what

| Person | Role in SafeWorks | Opens | Does |
|---|---|---|---|
| Plant operator | Any site user the officer assigns to the plant (no new role) | Field app → More → **STP / ETP and environment** → the plant | Shift log, daily volumes, results; reports a bypass, abnormal discharge or equipment failure |
| Environmental officer | Site safety officer (see open decision 1) | Same page, or Admin → **STP / ETP and environment** | Registers plants, proposes the monitoring plan, validates results, assigns actions, submits the monthly report |
| Plant owner | The named person on the plant | **Needs attention** on the same page, or the notification | Investigates each exception (cause, containment) |
| Site head | Site head or HSE manager | Plant → **Plant set-up**; **Consents and licences** | Approves the monitoring plan and confirms a consent record. Never their own work |
| Verifier | Verifier, or a site head who is not involved | The exception | Independent closure review |
| HSE manager | HSE manager | **Standards and evidence** | Verifies an edition against the publisher's catalogue, adds references |
| Auditor | Auditor (read only) | Admin → **Standards and evidence** | Control → evidence → record; exports |

## The chain, step by step

1. **Consent.** Officer: *Consents and licences* → **Record an approval**. Copy the authority, reference, dates and each
   condition (number, parameter, unit, lower/upper limit) and attach the authority's document. A different site head
   opens it and presses **Confirm transcription**. Until then nothing is judged against it. A change is **Record a new
   revision**; earlier revisions stay and results keep the revision that was in force on their sampling date.
2. **Standard and control.** HSE manager: *Standards and evidence* → **Record verification** on the edition (publisher's
   catalogue link, reviewer's name, date). Site head: **Record the site's decision** (adopted or transition review, basis,
   reason). Officer: **Add control** with the clause number and the control in the site's own words.
3. **Plant and plan.** Officer: **Register a plant** (type, code, capacity, named owner, sampling points), tick its
   **operators**, write the **monitoring plan**: one line per parameter with point, unit, source, frequency, the consent
   condition that sets its limit and the control it serves. A site head who did not write it presses **Approve plan**.
4. **Operator's shift.** *Record a result* (zero is a value; choose *Below detection limit* or *Missing* when that is the
   truth; a laboratory result needs sample ID, method, laboratory and the report). *Daily volumes*: inlet, treated
   outlet, reused, discharged; choose **Missing** with a reason when a meter could not be read. *Shift log*: hours,
   downtime, sludge, handover notes. The incoming person presses **Accept handover**.
5. **Review.** An officer other than the recorder opens the result. The page shows the **limit**, its **source**
   (consent reference, revision, condition number, dates in force) and **why it is monitored** (standard, edition,
   clause). **Validated** judges it; **Rejected** needs a reason.
6. **Exception.** An exceedance, a result recorded as missing, a planned sample with no result (checked nightly, or
   **Check for missed samples now**), or a reported plant event opens `SITE-ENV-YEAR-00001` for the plant's named owner,
   who is notified. Owner: **Investigation**. Officer: **Assign action** (the same action register as everything else;
   the owner completes with an after-photo, a verifier verifies). Operator: **Record the resample** from the exception.
   The first result is never changed.
7. **Closure.** A verifier or site head who neither owns nor investigated the exception presses **Close exception**.
   The server refuses until every action is verified and, for an exceedance, a validated resample is within the limit.
   An officer can **Reopen**.
8. **Late reading.** Enter the missing volume when it is known and give the reason. It is stored as a new revision
   marked late, with an audit record; the earlier "missing" entry stays.
9. **Monthly report.** Plant → **Monthly plant report** → pick the month → **Show report**: volumes per stream with missing
   days, the water balance over the days that have all readings, each parameter's results and exceedances with the
   limit source, every exception detected in the month whatever its status, and the shift-log totals. **Submit** freezes
   a copy; a later submission is a new revision. Export CSV or print.
10. **Auditor.** *Standards and evidence* → site → the line "N of M applicable controls have current reviewed evidence" →
    a control → its evidence list → the record. Each record opens under its own access rules. **Export evidence index**.

## Renewing an approval (scenario G)

A renewal is its own record, `SITE-REN-YEAR-00001`, opened from the approval's page. Its four steps are separate,
and each later step needs its proof.

| Step | Who | Where | What they record | What it means |
|---|---|---|---|---|
| Prepare | Officer starts it; the named responsible person does the steps | Consents and licences → the approval → **Start renewal**, then the renewal page | Who is responsible, the date the site wants it submitted, preparation steps with due dates; each step is marked done | "Being prepared". The submission cannot be recorded while a step is open |
| Submit | Officer | Renewal → **Record the submission** | Date sent, application or receipt number, a copy of what was sent or the receipt | "Submitted, waiting for the authority" |
| Acknowledge | Officer | Renewal → **Record the acknowledgement** | Date, acknowledgement number, the authority's acknowledgement | "Acknowledged, waiting for the decision" |
| Grant | Officer records the granted approval as a **new revision** from the authority's document; a different site head **confirms** it; the officer then presses **This is the grant** on the renewal | The approval's page, then the renewal | The new revision's dates and conditions with the authority's document | "Granted", linked to the new revision |

Until the granted approval exists **and** is confirmed, the renewal stays pending: the server refuses the grant. A
refusal by the authority is recorded with its letter; a withdrawal with its reason. The earlier revision, its
conditions, its document and the whole renewal file stay on the approval's page for ever.

The register shows the days left before each approval expires and the state of any renewal. The submit-by date is the
site's own target. SafeWorks holds no statutory renewal deadline and assumes nothing about whether an expired approval
remains valid while a renewal is pending: a result sampled after the expiry date is "not judged against a limit"
until a confirmed revision covers that date. That question belongs to the site's legal reviewer.

**Sent under a condition.** On the approval's page, *Sent to the authority under each condition* records each return,
report or certificate (period, date, reference, the document). The history is kept by approval and condition number,
so it stays visible across revisions.

## Rules the server enforces

- Site scope on every route: a record of another site answers 404. A worker sees a plant only when assigned to operate it.
- Separation: recorder ≠ validator; plan author ≠ approver; consent recorder ≠ confirmer; exception owner and
  investigator ≠ closer; control owner ≠ reviewer. Auditor accounts cannot write.
- A result is judged only against a **confirmed** condition **in force on its sampling date**. No effective condition,
  a unit mismatch, or a detection limit above the limit gives "Not judged against a limit", never a silent pass.
- Missing ≠ zero ≠ estimated ≠ below detection limit, in the database and in every report.
- An edition seeded or added is **Unverified** and cannot be adopted until a named reviewer verifies it. Only
  references are stored, never the text of a standard.
- Stale tabs: every exception change carries the revision it was made against; a stale one is refused (409).
- Retries: results, shift logs and actions carry a client ID, so a repeated save returns the first record.

## What is not built yet

- STP/ETP entry needs a connection. The offline command queue covers observations, actions and inspections only.
- Site-wide water balance (borewells, purchased water, meters with rollover and replacement), drain and outfall maps,
  air, noise, soil and groundwater programmes, waste manifests: Stage D.
- Reminders before an approval expires or a renewal step falls due; the register shows the dates but sends nothing yet.
- Statutory incident submissions to authorities remain in Investigations → Statutory notices.
- Management review, internal audits, nonconformities, objectives, management of change, standards transition gap
  review: Stage D. The register, adoption, controls, evidence links and reviews they need are in place.
- Operator and environmental-officer first screens on the field Home page. Today the entry point is More → STP / ETP.

## Open decisions for the owner

1. **Environmental officer role.** Today "officer" for the environment means site safety officer, site head or HSE
   manager. A separate environmental-officer role (who would not triage safety reports) is a permissions change.
2. **Who validates results** at a site with one officer: today the site head or HSE manager must validate a result
   the officer recorded.
3. **Real consent conditions** for the pilot site, a named reviewer for standards editions, and the site's own
   monitoring procedure and sampling frequencies.
4. **Translations** of these screens (`env.hi.json`, `env.ta.json`, `env.kn.json`) are drafts for site review.
