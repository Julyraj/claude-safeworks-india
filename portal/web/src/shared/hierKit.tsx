/* Small pieces shared by the site group, the safety audits and the dashboards. */
import type { I18n } from "./types";

export type Named = { id: string; code: string; name_i18n: I18n };
export type Mode = "day" | "week" | "month" | "custom";

const pad = (n: number) => String(n).padStart(2, "0");
const iso = (d: Date) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());

/** The day itself, its week (Monday to Sunday) or its month, as two calendar dates. */
export function rangeFor(mode: "day" | "week" | "month", anchor: string) {
  const [y, m, d] = anchor.split("-").map(Number);
  if (!y || !m || !d || mode === "day") return { from: anchor, to: anchor };
  if (mode === "week") {
    const back = (new Date(y, m - 1, d).getDay() + 6) % 7;
    return { from: iso(new Date(y, m - 1, d - back)), to: iso(new Date(y, m - 1, d - back + 6)) };
  }
  return { from: iso(new Date(y, m - 1, 1)), to: iso(new Date(y, m, 0)) };
}

/** Where a record opens: the phone app and the console use different addresses for the same record. */
export function linkTo(field: boolean, kind: "observation" | "action" | "inspection" | "permit" | "audit", id: string) {
  if (kind === "observation") return (field ? "/o/" : "/observations/") + id;
  if (kind === "action") return (field ? "/a/" : "/actions/") + id;
  if (kind === "inspection") return (field ? "/inspections/runs/" : "/inspections/") + id;
  if (kind === "permit") return "/permits/" + id;
  return "/safety-audits/" + id;
}
