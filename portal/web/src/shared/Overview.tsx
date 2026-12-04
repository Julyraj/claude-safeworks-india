/* The dashboard of a site or plant, and the EHS Head's dashboard over every site.
   One screen: what was raised and done in a day, a week, a month or between two dates — observation points, safety
   walk points, permits, checklists and inspections, safety audits — with the day's report as a CSV file or as a
   printed page (the browser's "Save as PDF"). The same screen shows one site to its people and all sites to the EHS
   Head, the head-office safety officers and the CEO. */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { day, localToday, useLoad } from "./envKit";
import { saveBlob } from "./Investigations";
import { linkTo, rangeFor, type Mode } from "./hierKit";
import type { I18n } from "./types";
import { BarRows, ShareBar } from "./tableCharts";
import "./registers.css";

type Counts = {
  observations: { raised: number; new: number; open: number; awaiting: number; closed: number; overdue: number; general: number; checklist: number };
  safetyWalks: { points: number; open: number };
  permits: { requested: number; waiting: number; approved: number; active: number; stopped: number; finished: number };
  inspections: { done: number; inProgress: number; failed: number; actions: number };
  audits: { held: number; withEhsHead: number; shared: number; openPoints: number; closedPoints: number };
};
type Obs = {
  id: string; case_no: string; site_code: string; area_name: I18n | null; description: string; origin: string; received_at: string; state: string;
  officer: string | null; raised_by_officer: string | null; owner_name: string | null; due_at: string | null; overdue: boolean; risk_band: string | null;
};
type Permit = { id: string; case_no: string; site_code: string; state: string; created_at: string; scope: string | null; category: string; requested_by: string; department: string | null; approved_by: string | null; stop_reason: string | null; stopped_by: string | null };
type Run = { id: string; case_no: string; site_code: string; status: string; result: string | null; template_name: I18n; area_name: I18n | null; inspector: string | null; started_at: string; completed_at: string | null; actions: number; points: number };
type Audit = { id: string; case_no: string; site_code: string; title: string; audit_on: string; status: string; auditor: string; points: number | null; open_points: number | null; closed_points: number | null };
type Data = {
  wide: boolean; from: string; to: string;
  sites: { id: string; code: string; name: I18n }[];
  totals: Counts; bySite: ({ siteId: string; code: string; name: I18n } & Counts)[];
  officers: { id: string; name: string; sites: string[] }[];
  areas: { id: string; code: string; name_i18n: I18n }[];
  observations: Obs[]; permits: Permit[]; inspections: Run[]; audits: Audit[];
};
const REPORTS = ["observations", "permits", "inspections", "audits", "audit_points"] as const;

export default function Overview({ api, field = false }: { api: Api; field?: boolean }) {
  const { t, pick } = useI18n();
  const [mode, setMode] = useState<Mode>("day");
  const [anchor, setAnchor] = useState(localToday());
  const [custom, setCustom] = useState({ from: localToday(), to: localToday() });
  const [site, setSite] = useState("");
  const [area, setArea] = useState("");
  const [officer, setOfficer] = useState("");
  const [state, setState] = useState("");
  const period = mode === "custom" ? custom : rangeFor(mode, anchor);
  const query = { from: period.from, to: period.to, siteId: site || undefined, areaId: (site && area) || undefined, officerId: officer || undefined, state: state || undefined };
  const res = useLoad(() => api.get<Data>("/overview", query), [api, period.from, period.to, site, area, officer, state]);
  const d = res.data;
  const one = d ? (site ? d.sites.find((s) => s.id === site) : d.sites.length === 1 ? d.sites[0] : null) : null;
  const many = !!d && d.sites.length > 1;
  const stamp = period.from === period.to ? period.from : period.from + " – " + period.to;
  const file = (what: (typeof REPORTS)[number]) =>
    api.download("/overview/report.csv", { ...query, what }).then((b) => saveBlob(b, what.replace("_", "-") + "_" + period.from + "_" + period.to + ".csv")).catch((e) => res.setError(e.message));
  const tile = (n: number, label: string, sub?: string, testId?: string) => (
    <div className="ov-tile" data-testid={testId}><b>{n}</b><span>{label}</span>{sub ? <small>{sub}</small> : null}</div>
  );
  return (
    <main className="page sw-register ov-page">
      <h1>{t(d?.wide ? "nav.overviewAll" : "nav.overview")}</h1>
      <p>{t(d?.wide ? "ov.introAll" : "ov.intro")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      <div className="reg-tools">
        <label>{t("ov.period")}
          <select value={mode} onChange={(e) => setMode(e.target.value as Mode)} data-testid="ov-mode">
            {(["day", "week", "month", "custom"] as Mode[]).map((m) => <option key={m} value={m}>{t("ov.mode." + m)}</option>)}
          </select>
        </label>
        {mode === "custom" ? (
          <>
            <label>{t("sus.from")}<input type="date" value={custom.from} max={custom.to} onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })} data-testid="ov-from" /></label>
            <label>{t("sus.to")}<input type="date" value={custom.to} min={custom.from} onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })} data-testid="ov-to" /></label>
          </>
        ) : (
          <label>{t("ov.date")}<input type="date" value={anchor} onChange={(e) => e.target.value && setAnchor(e.target.value)} data-testid="ov-date" /></label>
        )}
        {many && (
          <label>{t("common.site")}
            <select value={site} onChange={(e) => { setSite(e.target.value); setArea(""); }} data-testid="ov-site">
              <option value="">{t("grp.allSites")}</option>
              {d!.sites.map((s) => <option key={s.id} value={s.id}>{s.code} · {pick(s.name)}</option>)}
            </select>
          </label>
        )}
        {d && d.areas.length > 0 && (
          <label>{t("ov.location")}
            <select value={area} onChange={(e) => setArea(e.target.value)} data-testid="ov-area">
              <option value="">{t("common.all")}</option>
              {d.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}
            </select>
          </label>
        )}
        {d && d.officers.length > 0 && (
          <label>{t("ov.officer")}
            <select value={officer} onChange={(e) => setOfficer(e.target.value)} data-testid="ov-officer">
              <option value="">{t("common.all")}</option>
              {d.officers.map((o) => <option key={o.id} value={o.id}>{o.name}{many ? " · " + o.sites.join(", ") : ""}</option>)}
            </select>
          </label>
        )}
        <label>{t("ov.openClosed")}
          <select value={state} onChange={(e) => setState(e.target.value)} data-testid="ov-state">
            <option value="">{t("common.all")}</option>
            <option value="open">{t("ov.open")}</option>
            <option value="closed">{t("ov.closed")}</option>
          </select>
        </label>
      </div>
      {d && (
        <>
          <p className="ov-buttons">
            <button className="btn primary" onClick={() => window.print()} data-testid="ov-print">{t("common.print")}</button>
            {REPORTS.map((w) => <button key={w} className="btn" onClick={() => file(w)} data-testid={"ov-csv-" + w}>{t("ov.csv." + w)}</button>)}
          </p>
          <div className="reg-print" data-testid="ov-report">
            <h2>{one ? one.code + " · " + pick(one.name) : t("ov.allSites")} · {stamp}</h2>
            <p className="print-summary">
              {t("ov.printed", { on: new Date().toLocaleString() })}
              {officer ? " · " + t("ov.officer") + ": " + (d.officers.find((o) => o.id === officer)?.name || "") : ""}
              {area ? " · " + t("ov.location") + ": " + pick(d.areas.find((a) => a.id === area)?.name_i18n) : ""}
              {state ? " · " + t("ov." + state) : ""}
            </p>
            <div className="ov-tiles">
              {tile(d.totals.observations.raised, t("ov.observations"), t("ov.obsSub", { ...d.totals.observations }), "ov-observations")}
              {tile(d.totals.safetyWalks.points, t("ov.walkPoints"), t("ov.stillOpen", { open: d.totals.safetyWalks.open }), "ov-walks")}
              {tile(d.totals.observations.checklist, t("ov.checklistPoints"))}
              {tile(d.totals.permits.requested, t("ov.permits"), t("ov.permitSub", { ...d.totals.permits }), "ov-permits")}
              {tile(d.totals.inspections.done, t("ov.inspections"), t("ov.inspSub", { ...d.totals.inspections }), "ov-inspections")}
              {tile(d.totals.audits.held, t("ov.audits"), t("ov.auditSub", { ...d.totals.audits }), "ov-audits")}
            </div>

            {d.bySite.length > 1 && (
              <>
                <h3>{t("ov.bySite")}</h3>
                <p className="chart-cap">{t("ov.chart.bySite")}</p>
                <BarRows label={t("ov.chart.bySite")} testId="ov-chart-sites"
                  series={[{ key: "overdue", label: t("ov.overdue"), tone: "red" }, { key: "open", label: t("ov.part.openNotOverdue"), tone: "blue" }, { key: "closed", label: t("ov.closed"), tone: "green" }]}
                  rows={d.bySite.map((s) => { const o = s.observations; return {
                    key: s.siteId, label: s.code + " · " + pick(s.name), name: s.code,
                    values: [o.overdue, Math.max(0, o.new + o.open + o.awaiting - o.overdue), o.closed],
                  }; })} />
                <div className="reg-scroll">
                  <table className="reg-table" data-testid="ov-by-site">
                    <thead>
                      <tr>
                        <th>{t("common.site")}</th><th>{t("ov.observations")}</th><th>{t("ov.open")}</th><th>{t("ov.overdue")}</th><th>{t("ov.closed")}</th>
                        <th>{t("ov.walkPoints")}</th><th>{t("ov.permits")}</th><th>{t("ov.stopped")}</th><th>{t("ov.inspections")}</th><th>{t("ov.audits")}</th><th>{t("ov.auditOpen")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.bySite.map((s) => (
                        <tr key={s.siteId}>
                          <td><button className="btn" onClick={() => { setSite(s.siteId); setArea(""); }}>{s.code}</button> {pick(s.name)}</td>
                          <td>{s.observations.raised}</td><td>{s.observations.new + s.observations.open + s.observations.awaiting}</td><td>{s.observations.overdue}</td><td>{s.observations.closed}</td>
                          <td>{s.safetyWalks.points}</td><td>{s.permits.requested}</td><td>{s.permits.stopped}</td><td>{s.inspections.done}</td><td>{s.audits.held}</td><td>{s.audits.openPoints}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            <h3>{t("ov.observationPoints")} ({d.observations.length})</h3>
            <ShareBar label={t("ov.observationPoints")} testId="ov-chart-obs" parts={[
              { key: "new", label: t("ov.part.new"), n: d.totals.observations.new, tone: "idle" },
              { key: "open", label: t("ov.part.openInTime"), n: Math.max(0, d.totals.observations.open - d.totals.observations.overdue), tone: "blue" },
              { key: "overdue", label: t("ov.overdue"), n: d.totals.observations.overdue, tone: "red" },
              { key: "awaiting", label: t("ov.state.awaiting"), n: d.totals.observations.awaiting, tone: "amber" },
              { key: "closed", label: t("ov.closed"), n: d.totals.observations.closed, tone: "green" },
            ]} />
            {!d.observations.length ? <p>{t("reg.noRecords")}</p> : (
              <div className="reg-scroll">
                <table className="reg-table" data-testid="ov-obs-table">
                  <thead>
                    <tr><th>{t("ov.no")}</th><th>{t("ov.raisedOn")}</th>{many && !site ? <th>{t("common.site")}</th> : null}<th>{t("grp.origin")}</th><th>{t("ov.what")}</th><th>{t("common.status")}</th><th>{t("ov.officer")}</th><th>{t("grp.responsible")}</th><th>{t("common.dueDate")}</th></tr>
                  </thead>
                  <tbody>
                    {d.observations.map((o) => (
                      <tr key={o.id} data-state={o.state}>
                        <td><Link to={linkTo(field, "observation", o.id)}>{o.case_no}</Link></td>
                        <td>{day(o.received_at)}</td>
                        {many && !site ? <td>{o.site_code}</td> : null}
                        <td>{t("origin." + o.origin)}</td>
                        <td>{o.description.slice(0, 160)}{o.area_name ? " · " + pick(o.area_name) : ""}</td>
                        <td>{t("ov.state." + o.state)}{o.overdue ? " · " + t("ov.overdue") : ""}</td>
                        <td>{o.officer || o.raised_by_officer || "—"}</td>
                        <td>{o.owner_name || "—"}</td>
                        <td>{o.due_at ? day(o.due_at) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <h3>{t("ov.permits")} ({d.permits.length})</h3>
            <ShareBar label={t("ov.permits")} testId="ov-chart-permits" parts={[
              { key: "waiting", label: t("ov.part.waiting"), n: d.totals.permits.waiting, tone: "amber" },
              { key: "approved", label: t("ov.part.approved"), n: d.totals.permits.approved, tone: "idle" },
              { key: "active", label: t("ov.part.atWork"), n: d.totals.permits.active, tone: "blue" },
              { key: "stopped", label: t("ov.stopped"), n: d.totals.permits.stopped, tone: "red" },
              { key: "finished", label: t("ov.part.finished"), n: d.totals.permits.finished, tone: "green" },
            ]} />
            {!d.permits.length ? <p>{t("reg.noRecords")}</p> : (
              <div className="reg-scroll">
                <table className="reg-table" data-testid="ov-permit-table">
                  <thead>
                    <tr><th>{t("ov.no")}</th><th>{t("ov.raisedOn")}</th>{many && !site ? <th>{t("common.site")}</th> : null}<th>{t("ov.what")}</th><th>{t("common.status")}</th><th>{t("ov.requestedBy")}</th><th>{t("ov.approvedBy")}</th><th>{t("ov.stopReason")}</th></tr>
                  </thead>
                  <tbody>
                    {d.permits.map((p) => (
                      <tr key={p.id}>
                        <td><Link to={linkTo(field, "permit", p.id)}>{p.case_no}</Link></td>
                        <td>{day(p.created_at)}</td>
                        {many && !site ? <td>{p.site_code}</td> : null}
                        <td>{p.category}{p.scope ? " · " + p.scope.slice(0, 120) : ""}</td>
                        <td>{t("ptw." + p.state)}</td>
                        <td>{p.requested_by}{p.department ? " · " + p.department : ""}</td>
                        <td>{p.approved_by || "—"}</td>
                        <td>{p.stop_reason ? (p.stopped_by ? p.stopped_by + ": " : "") + p.stop_reason : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <h3>{t("ov.inspections")} ({d.inspections.length})</h3>
            <ShareBar label={t("ov.inspections")} testId="ov-chart-insp" parts={[
              { key: "inProgress", label: t("ov.inProgress"), n: d.totals.inspections.inProgress, tone: "blue" },
              { key: "failed", label: t("ov.part.failed"), n: d.totals.inspections.failed, tone: "red" },
              { key: "done", label: t("ov.part.doneNoFail"), n: Math.max(0, d.totals.inspections.done - d.totals.inspections.failed), tone: "green" },
            ]} />
            {!d.inspections.length ? <p>{t("reg.noRecords")}</p> : (
              <div className="reg-scroll">
                <table className="reg-table" data-testid="ov-insp-table">
                  <thead>
                    <tr><th>{t("ov.no")}</th><th>{t("ov.doneOn")}</th>{many && !site ? <th>{t("common.site")}</th> : null}<th>{t("ov.checklist")}</th><th>{t("ov.doneBy")}</th><th>{t("ov.result")}</th><th>{t("ov.pointsRaised")}</th></tr>
                  </thead>
                  <tbody>
                    {d.inspections.map((r) => (
                      <tr key={r.id}>
                        <td><Link to={linkTo(field, "inspection", r.id)}>{r.case_no}</Link></td>
                        <td>{day(r.completed_at || r.started_at)}</td>
                        {many && !site ? <td>{r.site_code}</td> : null}
                        <td>{pick(r.template_name)}{r.area_name ? " · " + pick(r.area_name) : ""}</td>
                        <td>{r.inspector || "—"}</td>
                        <td>{r.completed_at ? t("ov.result." + (r.result || "none")) : t("ov.inProgress")}</td>
                        <td>{r.actions + r.points}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <h3>{t("ov.audits")} ({d.audits.length})</h3>
            <ShareBar label={t("ov.part.auditPoints")} testId="ov-chart-audits" parts={[
              { key: "open", label: t("ov.auditOpen"), n: d.totals.audits.openPoints, tone: "blue" },
              { key: "closed", label: t("ov.part.auditClosed"), n: d.totals.audits.closedPoints, tone: "green" },
            ]} />
            {!d.audits.length ? <p>{t("reg.noRecords")}</p> : (
              <div className="reg-scroll">
                <table className="reg-table" data-testid="ov-audit-table">
                  <thead>
                    <tr><th>{t("ov.no")}</th><th>{t("sau.on")}</th>{many && !site ? <th>{t("common.site")}</th> : null}<th>{t("sau.title")}</th><th>{t("sau.auditor")}</th><th>{t("common.status")}</th><th>{t("sau.points")}</th></tr>
                  </thead>
                  <tbody>
                    {d.audits.map((a) => (
                      <tr key={a.id}>
                        <td><Link to={linkTo(field, "audit", a.id)}>{a.case_no}</Link></td>
                        <td>{a.audit_on}</td>
                        {many && !site ? <td>{a.site_code}</td> : null}
                        <td>{a.title}</td>
                        <td>{a.auditor}</td>
                        <td>{t("sau.status." + a.status)}</td>
                        <td>{a.points == null ? "—" : t("sau.pointCounts", { points: a.points, open: a.open_points ?? 0, closed: a.closed_points ?? 0 })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {[d.observations, d.permits, d.inspections, d.audits].some((x) => x.length >= 500) && <p role="note">{t("ov.first500")}</p>}
          </div>
        </>
      )}
    </main>
  );
}
