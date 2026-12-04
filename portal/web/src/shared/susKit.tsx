/* Small pieces shared by the water, waste, tree and ESG screens. */
import { useState } from "react";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { lastMonth, useLoad } from "./envKit";
import type { Me } from "./types";

/** First and last day of a month given as YYYY-MM. */
export function monthRange(m: string) {
  const [y, mo] = m.split("-").map(Number);
  return { start: m + "-01", end: m + "-" + String(new Date(y, mo, 0).getDate()).padStart(2, "0") };
}
export const qty = (v: unknown) => (v == null ? "—" : String(Number(v)));

/** The signed-in user's sites among the given ids, and the one chosen (the only one is chosen by itself). */
export function useSites(api: Api, ids: string[] | undefined) {
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const sites = (me.data?.sites || []).filter((s) => ids?.includes(s.id));
  const [picked, setSite] = useState("");
  return { me: me.data, sites, site: picked || (sites.length === 1 ? sites[0].id : ""), setSite };
}

export function SitePick({ sites, site, setSite }: { sites: { id: string; code: string }[]; site: string; setSite: (s: string) => void }) {
  const { t } = useI18n();
  if (sites.length < 2) return null;
  return (
    <label>{t("env.site")}
      <select name="site" value={site} onChange={(e) => setSite(e.target.value)}>
        <option value="" />
        {sites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
      </select>
    </label>
  );
}

/** Two dates, last month by default. */
export function usePeriod() {
  const [period, setPeriod] = useState(() => monthRange(lastMonth()));
  return { ...period, setPeriod };
}

export function PeriodFields({ start, end, setPeriod }: { start: string; end: string; setPeriod: (p: { start: string; end: string }) => void }) {
  const { t } = useI18n();
  return (
    <div className="reg-fields">
      <label>{t("sus.from")}<input name="start" type="date" required value={start} onChange={(e) => setPeriod({ start: e.target.value, end })} /></label>
      <label>{t("sus.to")}<input name="end" type="date" required value={end} min={start} onChange={(e) => setPeriod({ start, end: e.target.value })} /></label>
    </div>
  );
}
