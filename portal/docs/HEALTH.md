# Occupational-health records with restricted access

Stage D item 8 on branch `feature/ehs-environment-ims` (3 December 2026). It covers the brief's "occupational-health
surveillance with restricted access", "restrict access to personal exposure and health records" and "general IT
administration must not grant access to medical records".

Everything in the demo is synthetic. The software holds no legal examination interval, exposure limit or fitness
standard: the site sets each programme's interval and writes its own reference values, and a doctor decides fitness.
This is a record-keeping tool, not a medical device, and it gives no medical advice.

## Three circles of access

The server decides what each person receives; the screens only show what arrives.

| Who | What they see | What they can do |
|---|---|---|
| **Health custodian** named for the site (for example the site nurse or doctor) | A person's whole file at that site: every examination with its findings and report, every exposure measurement | Record examinations and exposure measurements, correct a record, void a measurement. Not for themselves |
| **The person concerned** | Their own results, work restrictions, due dates, medical reports and exposure measurements. Not the doctor's private notes | Read and download their own |
| **Supervisors, officers, verifiers, site heads, auditors** | The **fitness register** only: who is in which programme, fit or not, the restriction in work terms, the next due date | Officers enrol people and export the register. Site heads approve programmes and name custodians |
| **Administrator** (IT) | Nothing: no register, no file, no export | Cannot name a custodian |

Everyone at the site can see who the custodians are, so they know whom to ask.

## How it is used

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Site head or HSE manager | **Name a health custodian**, with the reason | The appointment is written to the audit trail as a change of permission. Nobody can name themselves |
| 2 | Custodian or officer | **Add a health programme**: the work or exposure it is for, months between examinations, the site procedure it rests on | "Waiting for approval" |
| 3 | Site head or HSE manager, not the author | **Approve the programme** | People can be enrolled |
| 4 | Officer or custodian | **Put a person in a programme**, with the job or exposure | The fitness register shows them as due |
| 5 | Custodian | The person's file → **Record an examination**: date, examiner, result, work restriction, next due date, findings, advice, the report | The register shows the result and restriction. The person is told a result was recorded; officers are told only of a work restriction |
| 6 | Custodian | **Record an exposure measurement**: what was measured, value, unit, duration, method, who measured, the site's reference value, the report | Visible to the custodian and the person only |
| 7 | Custodian | **Correct this record**, with the reason | A new record; the earlier one stays, marked as corrected |
| 8 | Site head | **End this appointment** | The former custodian's access ends at once |

A result is one of: fit for the work, fit with restrictions, temporarily unfit for the work, unfit for this task.
A restriction is written in work terms ("no work at height") because supervisors read it; the form says not to
write a diagnosis there.

## What the server enforces

- Findings, advice, medical reports and every exposure measurement are **encrypted at rest** with the same field key
  that already protects restricted investigation entries.
- Every read of clinical findings, a report, a person's file or an exposure measurement writes a `view_sensitive`
  entry to the audit trail, also when the person reads their own.
- The audit trail records that a result exists, whether it restricts work and when the next one is due. It never
  holds findings or measured values. Notifications hold the programme name, or the work restriction for officers.
- A "fit" result has no restriction; any other result must have one.
- An examination is recorded only for a person enrolled in an approved programme, and never by the custodian for
  themselves.
- The register export contains names, programmes, results, restrictions and due dates, and nothing medical. There is
  no export of clinical data.
- Health records cannot be linked as evidence to a management-system control, so they cannot enter an evidence pack.
- Site scope: a record of another site answers 404. A person outside the three circles also gets 404, not 403, so
  the reply does not confirm that a record exists.
- A repeated save with the same client ID returns the first record.

## Not built yet

- People without a login. Today a person in a programme is a site user, as for competencies.
- Reminders before an examination falls due, and a permit check that a worker's fitness covers the work.
- Consent and privacy-notice wording shown to the worker, retention periods and erasure on request.
- Pre-employment and exit examinations as their own programme types; injury and first-aid treatment records.
- Group statistics with small-group suppression (for example for ESG reporting).
- Rotation of the field encryption key.

## Open decisions for the owner

- Who the custodian is at a pilot site, and whether an HSE manager may name one for any site (today: yes).
- Whether workers should also see the doctor's notes about them (today: results, restrictions and reports only).
- Whether supervisors should see the restriction text or only "fit with restrictions" (today: the text).
- The privacy notice, the retention period for health records and who answers a worker's request for a copy or a
  correction. This needs a named legal reviewer; nothing here states what the law requires.
