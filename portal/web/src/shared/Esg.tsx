/* ESG workspace: metrics, figures per period with their sources, review, approval, and restatements. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, lastMonth, str, useLoad, uuid, when, type Person } from "./envKit";
import { SitePick, monthRange, qty, useSites } from "./susKit";
import "./registers.css";

type SourceRow = Record<string, string | number | null>;
type Source = { rows: SourceRow[]; gaps?: { meter?: string; plant?: string; gap: string; on?: string }[]; noSource?: boolean; notCounted?: string[] } | null;
type PeriodRow = { id: string; case_no: string; site_code: string; period_from: string; period_to: string; status: string; version: number; reviewer: string; figures: number; to_enter: number; to_review: number; reviewer_is_me: boolean };
type MetricRow = { id: string; site_id: string; site_code: string; code: string; name: string; pillar: string; unit: string; definition: string; boundary: string; method: string; source: string; computed_key: string | null; framework_ref: string; owner: string; status: string };
type Figure = {
  id: string; code: string; name: string; pillar: string; unit: string; definition: string; boundary: string; method: string; kind: string; framework_ref: string; owner: string;
  value: number | null; qualifier: string; note: string; reference: string; document_name: string | null; source: Source; entered_by: string | null; entered_name: string | null;
  reviewed_name: string | null; review_note: string; canEnter: boolean; canReview: boolean; approvedValue: number | null; approvedQualifier: string | null;
  changedSinceApproval: boolean; drift: boolean; currentValue: number | null; currentQualifier: string | null;
};
type Period = Omit<PeriodRow, "figures"> & { revision: number; restate_reason: string; figures: Figure[]; versions: { version: number; kind: string; reason: string; approved_at: string; approved_by: string }[]; ready: boolean; canApprove: boolean; canRestate: boolean };
type Frozen = { version: number; kind: string; reason: string; approved_at: string; approved_by: string; case_no: string; site_code: string;
  snapshot: { from: string; to: string; reviewer: string; figures: { code: string; name: string; pillar: string; unit: string; definition: string; boundary: string; method: string; frameworkRef: string; value: number | null; qualifier: string; note: string; reference: string; documentName: string | null; source: Source; owner: string; enteredBy: string; reviewedBy: string; reviewNote: string }[] } };
const KEYS = ["water_withdrawal", "water_reused", "water_discharged", "waste_generated", "waste_dispatched", "tree_survival", "env_exceedances"];

export default function Esg({ api }: { api: Api }) {
  const { id, version } = useParams();
  return id && version ? <VersionPage api={api} id={id} version={version} /> : id ? <PeriodPage api={api} id={id} /> : <Workspace api={api} />;
}

function Amount({ value, qualifier, unit }: { value: number | null; qualifier: string; unit: string }) {
  const { t } = useI18n();
  return <>{value == null ? "—" : qty(value) + " " + unit} · {t("esg.q." + qualifier)}</>;
}

/** The entries a figure was added up from, each with a link to where it was recorded. */
function Sources({ source }: { source: Source }) {
  const { t } = useI18n();
  if (!source) return null;
  const line = (r: SourceRow) => {
    switch (r.type) {
      case "water_reading": return <><Link to={"/water/" + r.meterId}>{r.meter}</Link> · {r.on} · {t("wat.entry." + r.entry)}{r.reading != null ? " " + qty(r.reading) : ""} · +{qty(r.volume)} kL{r.flag ? " · " + t("wat.flag." + r.flag) : ""} · {r.by}</>;
      case "plant_flow": return <>{r.plant} · {r.on} · {qty(r.volume)} kL · {t("esg.q." + r.flag)} · {r.by}</>;
      case "waste_entry": return <><Link to={"/waste/" + r.streamId}>{r.stream}</Link> · {r.on} · {qty(r.quantity)} kg · {r.by}</>;
      case "waste_manifest": return <>{r.caseNo} · {r.stream} · {r.on} · {qty(r.quantity)} kg → {r.facility} · {t("wst.status." + r.status)}</>;
      case "tree_cohort": return <><Link to="/trees">{r.cohort}</Link> · {t("tree.planted")} {r.planted} · {t("tree.alive")} {r.alive} · {qty(r.survival)}% · {t("esg.replacementsNotCounted", { count: Number(r.replacementsNotCounted) })}</>;
      default: return <>{r.caseNo} · {r.on} · {r.status}</>;
    }
  };
  return (
    <details data-testid="sources">
      <summary>{t("esg.sources", { count: source.rows.length })}</summary>
      {source.noSource && <p>{t("esg.noSource")}</p>}
      {source.gaps && source.gaps.length > 0 && <p role="alert">{t("esg.gaps")} {source.gaps.map((g) => (g.meter || g.plant) + ": " + t("wat.gap." + g.gap) + (g.on ? " " + g.on : "")).join("; ")}</p>}
      {source.notCounted && source.notCounted.length > 0 && <p>{t("esg.notCounted")} {source.notCounted.join(", ")}</p>}
      <ul className="reg-list">{source.rows.map((r, n) => <li key={n}><span>{line(r)}</span></li>)}</ul>
    </details>
  );
}

function Definition({ f }: { f: { definition: string; boundary: string; method: string; frameworkRef?: string; framework_ref?: string; owner: string } }) {
  const { t } = useI18n();
  const mapping = f.frameworkRef ?? f.framework_ref;
  return (
    <details>
      <summary>{t("esg.definition")}</summary>
      <p>{f.definition}<br /><b>{t("esg.boundary")}:</b> {f.boundary}<br /><b>{t("esg.method")}:</b> {f.method}<br /><b>{t("esg.owner")}:</b> {f.owner}{mapping ? <><br /><b>{t("esg.framework")}:</b> {mapping}</> : null}</p>
    </details>
  );
}

function Workspace({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ periods: PeriodRow[]; metrics: MetricRow[]; sites: string[]; officerSites: string[] }>("/esg"), [api]);
  const { sites, site, setSite } = useSites(api, list.data?.officerSites);
  const setup = useLoad(() => (site ? api.get<{ people: Person[] }>("/esg/setup/" + site) : Promise.resolve(null)), [api, site]);
  const month = monthRange(lastMonth());
  const people = <>{setup.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</>;
  return (
    <main className="page sw-register">
      <h1>{t("nav.esg")}</h1>
      <p>{t("esg.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      <h2>{t("esg.periods")}</h2>
      {list.data && !list.data.periods.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {list.data?.periods.map((p) => (
          <li key={p.id}>
            <Link to={"/esg/" + p.id}>{p.case_no}</Link>
            <b>{t("esg.status." + p.status)}{p.version ? " · " + t("esg.version", { version: p.version }) : ""}</b>
            <span>{p.site_code} · {p.period_from} – {p.period_to} · {t("esg.reviewer")}: {p.reviewer}{p.reviewer_is_me ? " · " + t("esg.youReview") : ""}</span>
            {p.status !== "approved" && <span>{t("esg.progress", { enter: p.to_enter, review: p.to_review, figures: p.figures })}</span>}
          </li>
        ))}
      </ul>
      {list.data && list.data.metrics.length > 0 && (
        <section>
          <h2>{t("esg.metrics")}</h2>
          <ul className="reg-list">
            {list.data.metrics.map((m) => (
              <li key={m.id}>
                <b>{m.code} · {m.name} ({m.unit})</b>
                <span>{m.site_code} · {t("esg.pillar." + m.pillar)} · {m.computed_key ? t("esg.key." + m.computed_key) : t("esg.entered")} · {m.owner}{m.status === "retired" ? " · " + t("esg.retired") : ""}</span>
                <Definition f={m} />
                {m.status === "active" && list.data?.officerSites.includes(m.site_id) && (
                  <button className="btn" data-testid={"retire-metric-" + m.code} onClick={() => api.post("/esg/metrics/" + m.id + "/retire").then(list.reload, (e) => list.setError(e.message))}>{t("esg.retireMetric")}</button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {sites.length > 0 && (
        <>
          <SitePick sites={sites} site={site} setSite={setSite} />
          {site && (
            <>
              <section>
                <h2>{t("esg.openPeriod")}</h2>
                <p>{t("esg.openHelp")}</p>
                <SaveForm label={t("esg.openSave")} testId="period-form" onSave={async (f) => { await api.post("/esg/periods", { clientId: uuid(), siteId: site, periodFrom: str(f, "start"), periodTo: str(f, "end"), reviewerUserId: str(f, "reviewer") }); list.reload(); }}>
                  <div className="reg-fields">
                    <label>{t("sus.from")}<input name="start" type="date" required defaultValue={month.start} /></label>
                    <label>{t("sus.to")}<input name="end" type="date" required defaultValue={month.end} /></label>
                    <label>{t("esg.reviewer")}<select name="reviewer" required defaultValue=""><option value="" />{people}</select></label>
                  </div>
                </SaveForm>
              </section>
              <section>
                <h2>{t("esg.addMetric")}</h2>
                <p>{t("esg.metricHelp")}</p>
                <SaveForm label={t("common.save")} primary={false} testId="metric-form" onSave={async (f) => {
                  await api.post("/esg/metrics", { siteId: site, code: str(f, "code"), name: str(f, "name"), pillar: str(f, "pillar"), unit: str(f, "unit"), definition: str(f, "definition"), boundary: str(f, "boundary"),
                    method: str(f, "method"), computedKey: str(f, "key") || null, frameworkRef: str(f, "framework"), ownerUserId: str(f, "owner") });
                  list.reload();
                }}>
                  <div className="reg-fields">
                    <label>{t("esg.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,24}" /></label>
                    <label>{t("esg.name")}<input name="name" required /></label>
                    <label>{t("esg.pillarOf")}<select name="pillar" defaultValue="environmental">{["environmental", "social", "governance"].map((p) => <option key={p} value={p}>{t("esg.pillar." + p)}</option>)}</select></label>
                    <label>{t("env.unit")}<input name="unit" required /></label>
                    <label>{t("esg.sourceOf")}<select name="key" defaultValue=""><option value="">{t("esg.entered")}</option>{KEYS.map((k) => <option key={k} value={k}>{t("esg.key." + k)}</option>)}</select></label>
                    <label>{t("esg.owner")}<select name="owner" required defaultValue=""><option value="" />{people}</select></label>
                    <label>{t("esg.definition")}<textarea name="definition" required /></label>
                    <label>{t("esg.boundary")}<textarea name="boundary" required /></label>
                    <label>{t("esg.method")}<textarea name="method" required /></label>
                    <label>{t("esg.framework")}<input name="framework" /></label>
                  </div>
                </SaveForm>
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}

function PeriodPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Period>("/esg/periods/" + id), [api, id]);
  const p = res.data;
  const [busy, setBusy] = useState(false);
  if (!p) return <main className="page sw-register"><h1>{t("nav.esg")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/esg/periods/" + p.id;
  const send = async (path: string, body: object = {}) => { await api.post(url + path, { revision: p.revision, ...body }); res.reload(); };
  const click = (path: string) => { setBusy(true); send(path).catch((e) => res.setError(e.message)).finally(() => setBusy(false)); };
  return (
    <main className="page sw-register">
      <Link to="/esg">{t("nav.esg")}</Link>
      <h1>{p.case_no}</h1>
      <p>
        <b data-testid="esg-status">{t("esg.status." + p.status)}</b>{p.version ? " · " + t("esg.version", { version: p.version }) : ""} · {p.site_code} · {p.period_from} – {p.period_to}
        <br />
        {t("esg.reviewer")}: {p.reviewer}
        {p.status === "restating" && <><br /><b>{t("esg.restatingBecause")}</b> {p.restate_reason}</>}
      </p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {p.versions.length > 0 && (
        <section>
          <h2>{t("esg.versions")}</h2>
          <ul className="reg-list">
            {p.versions.map((v) => (
              <li key={v.version}>
                <Link to={"/esg/" + p.id + "/" + v.version}>{t("esg.version", { version: v.version })}</Link>
                <b>{t("esg.vkind." + v.kind)}</b>
                <span>{v.approved_by} · {when(v.approved_at)}{v.reason ? " · " + v.reason : ""}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>{t("esg.figures")}</h2>
        <ul className="reg-list">
          {p.figures.map((f) => (
            <li key={f.id} data-testid={"figure-" + f.code}>
              <b>{f.code} · {f.name}</b>
              <span data-testid={"value-" + f.code}>{f.entered_by || p.status === "approved" ? <Amount value={f.value} qualifier={f.qualifier} unit={f.unit} /> : t("esg.notEntered")}</span>
              <span>{t("esg.pillar." + f.pillar)} · {f.kind === "computed" ? t("esg.computed") : t("esg.entered")}{f.entered_name ? " · " + t("esg.enteredBy", { name: f.entered_name }) : ""}{f.reviewed_name ? " · " + t("esg.reviewedBy", { name: f.reviewed_name }) : f.entered_by ? " · " + t("esg.awaitingReview") : ""}</span>
              {(f.note || f.reference || f.review_note) && <span>{[f.reference, f.note, f.review_note].filter(Boolean).join(" · ")}</span>}
              {f.changedSinceApproval && <span data-testid={"changed-" + f.code}><b>{t("esg.changed")}</b> <Amount value={f.approvedValue} qualifier={f.approvedQualifier || "missing"} unit={f.unit} /></span>}
              {f.drift && <span role="alert" data-testid={"drift-" + f.code}>{t("esg.drift")} <Amount value={f.currentValue} qualifier={f.currentQualifier || "missing"} unit={f.unit} /></span>}
              {f.document_name && <button className="btn" onClick={() => api.download(url + "/figures/" + f.id + "/document").then((b) => saveBlob(b, f.document_name!)).catch((e) => res.setError(e.message))}>{t("esg.document")}</button>}
              <Definition f={f} />
              <Sources source={f.source} />
              {f.canEnter && f.kind === "computed" && <button className="btn" disabled={busy} data-testid={"refresh-" + f.code} onClick={() => click("/figures/" + f.id + "/refresh")}>{t("esg.refresh")}</button>}
              {f.canEnter && f.kind === "entered" && (
                <SaveForm label={t("esg.saveFigure")} primary={false} testId={"enter-" + f.code} onSave={async (x) => {
                  const file = x.get("document") as File | null;
                  const q = str(x, "qualifier");
                  await send("/figures/" + f.id, { qualifier: q, value: q === "missing" ? null : q === "zero" ? 0 : Number(str(x, "value")), note: str(x, "note"), reference: str(x, "reference"), document: file && file.size ? await readFile(file) : null });
                }}>
                  <div className="reg-fields">
                    <label>{t("esg.qualifier")}<select name="qualifier" defaultValue="measured">{["measured", "estimated", "zero", "missing"].map((q) => <option key={q} value={q}>{t("esg.q." + q)}</option>)}</select></label>
                    <label>{t("env.value")} ({f.unit})<input name="value" type="number" step="any" /></label>
                    <label>{t("esg.reference")}<input name="reference" /></label>
                    <label>{t("esg.document")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" /></label>
                    <label>{t("esg.note")}<input name="note" /></label>
                  </div>
                </SaveForm>
              )}
              {f.canReview && (
                <SaveForm label={t("esg.saveReview")} testId={"review-" + f.code} onSave={(x) => send("/figures/" + f.id + "/review", { outcome: str(x, "outcome"), note: str(x, "note") })}>
                  <div className="reg-fields">
                    <label>{t("esg.reviewOutcome")}<select name="outcome" defaultValue="verified"><option value="verified">{t("esg.verified")}</option><option value="returned">{t("esg.returned")}</option></select></label>
                    <label>{t("esg.reviewNote")}<input name="note" /></label>
                  </div>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>{t("esg.approval")}</h2>
        <p>{p.status === "approved" ? t("esg.approvedHelp") : t("esg.approvalHelp")}</p>
        {p.canApprove && <button className="btn primary" disabled={busy} data-testid="approve-period" onClick={() => click("/approve")}>{p.version ? t("esg.approveRestatement") : t("esg.approve")}</button>}
        {p.canRestate && (
          <SaveForm label={t("esg.restate")} primary={false} testId="restate-form" onSave={(x) => send("/restate", { reason: str(x, "reason") })}>
            <label>{t("esg.restateReason")}<textarea name="reason" required /></label>
          </SaveForm>
        )}
        <button className="btn" onClick={() => api.download(url, { export: true }).then((b) => saveBlob(b, "esg-" + p.case_no + ".csv")).catch((e) => res.setError(e.message))}>{t("reg.export")}</button>
      </section>
    </main>
  );
}

function VersionPage({ api, id, version }: { api: Api; id: string; version: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Frozen>("/esg/periods/" + id + "/versions/" + version), [api, id, version]);
  const v = res.data;
  if (!v) return <main className="page sw-register"><h1>{t("nav.esg")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register reg-print">
      <Link to={"/esg/" + id}>{v.case_no}</Link>
      <h1>{v.case_no} · {t("esg.version", { version: v.version })}</h1>
      <p>
        <b>{t("esg.frozen")}</b> · {t("esg.vkind." + v.kind)} · {v.site_code} · {v.snapshot.from} – {v.snapshot.to}
        <br />
        {t("esg.approvedBy", { name: v.approved_by })} · {when(v.approved_at)} · {t("esg.reviewer")}: {v.snapshot.reviewer}
        {v.reason && <><br /><b>{t("esg.restatingBecause")}</b> {v.reason}</>}
      </p>
      <ul className="reg-list">
        {v.snapshot.figures.map((f) => (
          <li key={f.code} data-testid={"frozen-" + f.code}>
            <b>{f.code} · {f.name}</b>
            <span><Amount value={f.value} qualifier={f.qualifier} unit={f.unit} /></span>
            <span>{t("esg.pillar." + f.pillar)} · {t("esg.enteredBy", { name: f.enteredBy })} · {t("esg.reviewedBy", { name: f.reviewedBy })}</span>
            {(f.reference || f.note || f.reviewNote || f.documentName) && <span>{[f.reference, f.documentName, f.note, f.reviewNote].filter(Boolean).join(" · ")}</span>}
            <Definition f={f} />
            <Sources source={f.source} />
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => window.print()}>{t("esg.print")}</button>
    </main>
  );
}
