# Browser evidence

These images were captured from Chromium against a disposable PostgreSQL database with invented people and records. The phone viewport was 390 × 844. The desktop admin viewport was 1250 × 860. The Tamil PDF is a browser print of a submitted report revision.

| Journey | What to inspect |
|---|---|
| A · Offline hazard and independent closure | [Pending report on the worker's phone](hazard-offline.png) and [the worker's closed case](hazard-closed.png) |
| B · Near-miss investigation | [Auditor's frozen investigation report](investigation-report.png) |
| C · Confidential accident record | The automated test checks the assigned investigator's permitted download and checks the denial paths. See the [pilot test](../../e2e/pilot.cjs) and [access-control assertions](../../server/tests/test_investigations.py). The evidence pack contains general operational records only. |
| D · Equipment certificate renewal | [Two examinations and their certificate history](examination-history.png) |
| E · Permit before and after suspension | [Public phone status](permit-qr-active.png), [officer's suspended permit](permit-suspended.png) and [Tamil QR status](permit-qr-tamil.png) |
| F · Failed inspection and independent closure | [Auditor's retrieved report with the inspection template revision](inspection-template-revision.png) |
| Toolbox attendance | [Attendance register with authorized correction](toolbox-register.png) |
| Signed site form | [Job safety analysis and its original evidence](site-jsa.png) |
| Shift reporting | [Records behind a saved report](shift-report.png) and [Tamil print of the submitted revision](shift-report-tamil.pdf) |
| E · Spill to a drain and a new chemical through change review (2 Dec 2026) | [Worker's spill report on a phone](spill-report-phone.png), [the same page in Tamil](spill-report-tamil.png), [the auditor's view of the whole record](spill-record.png), [closed by the verifier](spill-closed-phone.png), [storage reviewer sees the conflict on a phone](change-storage-review-phone.png), [approved change request](change-request.png), [the same request in Hindi](change-request-hindi.png), [chemical page with SDS, stock and movements](chemical-register.png) and [stock on the store supervisor's phone](chemical-stock-phone.png). Captured by `portal/e2e/chemicals.cjs` |
| I · From an ISO control to a worker's concern (2 Dec 2026) | [Auditor opens the report from the control](iso-control-to-report.png). Captured by `portal/e2e/audits.cjs` |
| J · Audit, management review, revised standard and evidence pack (2 Dec 2026) | [Lead auditor on a phone](audit-lead-phone.png), [approved audit report](audit-report.png), [management review minutes](management-review.png), [gap review opened by the new edition](gap-review.png), [the evidence pack](evidence-pack.png) and [a finding in Tamil](audit-finding-tamil.png) |
| G · Consent renewal pending until the grant is confirmed (2 Dec 2026) | [Responsible person marks a step done on a phone](renewal-step-phone.png), [submitted and still pending](renewal-pending.png), [granted](renewal-granted.png), [auditor's view of the renewal file](renewal-auditor.png) and [the renewal in Kannada](renewal-kannada.png). Captured by `portal/e2e/renewals.cjs` |
| F · Fire impairment blocks hot work (2 Dec 2026) | [Officer's report on a phone](fire-report-phone.png), [warning on the supervisor's permits page](fire-permit-banner.png), [site head's view with the blocked jobs](fire-impairment-console.png), [returned to service](fire-returned.png) and [the case in Kannada](fire-impairment-kannada.png). Captured by `portal/e2e/fire.cjs` in Chrome against the local preview |
| D · ETP exceedance to verified closure (2 Dec 2026) | [Operator entry on a phone](env-operator-phone.png), [result judged against the consent condition](env-result-exceeded.png), [exception closed by an independent verifier](env-exception-closed.png), [submitted monthly plant report](env-monthly-report.png), [auditor: control and its evidence](env-control-evidence.png) and [the exception in Tamil](env-exception-tamil.png). Captured by `portal/e2e/environment.cjs` in Chrome against the local preview |
