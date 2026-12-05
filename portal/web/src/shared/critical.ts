/* Stop-work alerts ("critical alerts").

   A report carries a stop-work alert when the reporter raised it as "danger now" or when triage rated it Extreme.
   The alert still needs an acknowledgement while the report is open and nobody has acknowledged it.

   The server owns this rule: `critical_unacked_sql` in server/safeworks/workflow/observations.py is behind the
   `critical=unacked` list filter (the console's attention card reads that list's total), the watcher that repeats the alert
   and the digest. The phone counts from its offline copy of the reports, so the same rule is written here once for both
   apps. Change the two together. */
import type { ObservationStatus, ObservationSummary } from "./types";

type AlertFields = Pick<ObservationSummary, "imminentDanger" | "riskBand" | "criticalAckedAt" | "status">;

const OPEN: readonly ObservationStatus[] = ["submitted", "returned", "action_assigned", "escalated"];

/** The report has (or had) a stop-work alert: raised as danger-now, or rated Extreme. */
export function hasCriticalAlert(o: Pick<AlertFields, "imminentDanger" | "riskBand">): boolean {
  return o.imminentDanger || o.riskBand === "extreme";
}

/** The stop-work alert of this report still needs an acknowledgement. */
export function isCriticalUnacked(o: AlertFields): boolean {
  return hasCriticalAlert(o) && !o.criticalAckedAt && OPEN.includes(o.status);
}
