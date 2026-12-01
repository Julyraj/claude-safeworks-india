# Audits, findings, management review, gap review and the evidence pack

Stage D on branch `feature/ehs-environment-ims` (2 December 2026). Together with the standards register and the
clause-to-evidence register (see `ENVIRONMENT.md`, step 2 and step 10) this covers scenarios I and J.

Everything in the demo is synthetic. Controls and findings are written in the site's own words against a clause
number; SafeWorks stores no text of any standard.

## Scenario I: from a control to a worker's concern and back

Nothing new is needed for the concern itself. A worker reports it (Report), the officer triages it and records the
interim control, the owner completes the fix with an after-photo, a verifier confirms it, and the worker is told the
outcome. What is new is the link:

1. **Officer** → Standards and evidence → the control (for example "8.1.2 Machine safeguarding") → **Link a record**:
   record type *Observation*, the case number printed on the report.
2. **Auditor** → the same control → the evidence list → the report. The record opens under its own access rules and
   shows the concern, the interim control, the action with its completion evidence, and the independent verification.
3. From any record, *Standards and evidence* can also answer "which controls does this record evidence?"
   (`GET /ims/evidence`).

## Internal audit

| Step | Who | Where | What they record | Rule the server enforces |
|---|---|---|---|---|
| Plan | Site officer | Internal audits → **Plan an audit** | Title, date, scope, criteria, lead auditor, the controls to audit | The lead auditor may not own or review a control in scope. The audit stores the edition of each control as it stands that day |
| Start, sample | Lead auditor (any site user; works on a phone) | The audit | **Start the audit**; for each control, what was looked at | Only the lead auditor. Every control must have a sample before the close-out meeting |
| Finding | Lead auditor | The audit → **Raise a finding** | Kind (major or minor nonconformity, observation, opportunity), control, requirement, objective evidence, owner | The owner cannot be the lead auditor. The finding keeps the edition and clause |
| Answer | Finding owner (or an officer) | Internal audits → the finding | Immediate correction and, for a nonconformity, the cause | Stale tab → refused |
| Action | Site officer | The finding → **Assign action** | Corrective action in the one action register | The action shows "Audit finding AUD… / 1" as its source |
| Close | Lead auditor or a site head, never the owner | The finding → **Close finding** | What was checked | A nonconformity needs at least one action; every action must be independently verified. **Reopen** is available |
| Close-out meeting | Lead auditor | The audit | Date, who attended, the agreed summary | |
| Report | Site head or HSE manager, not the lead auditor | The audit → **Approve the report** | | The approved report is a frozen copy with scope, criteria, sampled controls, findings and the editions audited against |

A combined audit simply selects controls of more than one standard: the samples are shared, and each finding is
raised against one control, so it carries one standard, edition and clause.

## Management review

1. **Officer** → Management reviews → **Record a management review**: site, period, date held, chair (a site head or
   the HSE manager), who attended.
2. The **inputs** are read from the records for the period, not typed: reports from workers by type, anonymous
   reports and reports closed with feedback to the reporter; incidents, high-potential ones and open investigations;
   validated environmental results and **every exception found in the period, whatever became of it**; fire
   impairments; pending renewals; audits held and their findings; open, overdue, verified and failed corrective
   actions; "N of M applicable controls have current reviewed evidence"; open decisions of earlier reviews.
   Objectives, committee minutes and training coverage are not recorded in SafeWorks yet; the page says so.
3. **Officer** adds each **decision** with an owner and a date, and the resource needs.
4. **The chair** presses **Approve the minutes**. The inputs are fixed as they stood. No decision, no approval.
5. An owner or officer records the **follow-up** when a decision is done. Decisions still open appear as an input
   to the next review of that site.

## A revised standard (scenario J)

1. **HSE manager** adds the new edition and records its verification (Standards and evidence → Standards register).
2. **Site head** → **Record the site's decision** for the new edition. If the site already has controls under
   another edition of the same standard, a **gap-review date** is required, and saving opens a gap review
   `SITE-GAP-YEAR-00001` with **one line per existing control, each with that control's owner and the date**.
3. Each line's **owner** (or an officer) decides it: *carried over unchanged* (the control is copied under the new
   edition, with a new clause number if it moved), *revised* (new wording), or *not applicable any more*. An officer
   adds a line for a requirement that is new in the edition and writes its control.
4. A **site head** closes the gap review once no line is undecided.
5. **Nothing historical moves.** Earlier audits, their findings and approved reports keep the edition they were
   carried out against, also after the earlier edition's adoption is retired. Evidence linked to the earlier
   controls stays with them.

## Evidence pack

Standards and evidence → site → **Download evidence pack**: one self-contained page (it prints to PDF) for that site:
applicable references and the site's decisions, regulatory approvals, each control with its evidence index, audits,
findings, corrective actions, management decisions and gap reviews.

- Site officers, site heads, the HSE manager and auditors of that site can download it; every download is audited.
- It names records **by number and date**. It contains no reporter's identity, no report text, no witness
  statement, no medical or health record, and nothing from another site. Each listed record opens in SafeWorks under
  its own access rules.
- Finding text (requirement and objective evidence) is included as the auditor wrote it. Auditors are told on the
  form not to name individual workers.

## Not built yet

- Scope and interested parties, policies and responsibilities, objectives with targets, worker consultation and
  committee records, management of change, periodic compliance evaluation as records of their own.
- External certification register (certificate evidence, body, scope, dates).
- Auditor competence records and an audit calendar with reminders.
- Dashboard tiles for audits and reviews; the registers and the review inputs carry the figures today.

## Open decisions for the owner

1. Who may be a lead auditor at the pilot site, and whether auditors from another site should be given access for
   the audit only (today the lead auditor needs a role at the site).
2. The review period and the list of inputs the organisation wants beyond those above.
3. A named standards reviewer, and authorised copies of the standards for writing the real controls.
4. Hindi, Tamil and Kannada wording in `audits.<lang>.json` is a draft for site review.
