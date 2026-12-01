/* Site register of regulatory approvals (consents, authorisations) and their individual conditions. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, str, useLoad, when } from "./envKit";
import type { Me } from "./types";
import "./registers.css";

type Row = {
  id: string; site_id: string; site_code: string; series_id: string; revision: number; kind: string; authority: string; jurisdiction: string;
  reference_no: string; scope: string; effective_from: string; expires_on: string | null; confirmed_at: string | null; document_name: string | null;
  document_sha256: string | null; conditions: number; latest: boolean;
};
type Condition = { id: string; condition_no: string; summary: string; parameter: string; unit: string; limit_min: number | null; limit_max: number | null; monitoring_frequency: string; evidence_required: string };
type Detail = Omit<Row, "conditions"> & {
  conditions: Condition[]; revisions: { id: string; revision: number; effective_from: string; expires_on: string | null; confirmed_at: string | null }[];
  canConfirm: boolean; canRevise: boolean; recorded_at: string;
};
type Line = { conditionNo: string; summary: string; parameter: string; unit: string; limitMin: string; limitMax: string; monitoringFrequency: string };
const KINDS = ["consent_to_establish", "consent_to_operate", "waste_authorisation", "water_permission", "fire_approval", "other"];
const blank = (): Line => ({ conditionNo: "", summary: "", parameter: "", unit: "", limitMin: "", limitMax: "", monitoringFrequency: "" });
const range = (c: { limit_min: number | null; limit_max: number | null; unit: string }) =>
  c.limit_min != null && c.limit_max != null ? c.limit_min + "–" + c.limit_max + " " + c.unit : c.limit_max != null ? "≤ " + c.limit_max + " " + c.unit : c.limit_min != null ? "≥ " + c.limit_min + " " + c.unit : "";

export default function Consents({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const list = useLoad(() => (id ? Promise.resolve(null) : api.get<Row[]>("/regulatory/instruments")), [api, id]);
  const one = useLoad(() => (id ? api.get<Detail>("/regulatory/instruments/" + id) : Promise.resolve(null)), [api, id]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const officerSites = (me.data?.sites || []).filter((s) => me.data?.roles.some((r) => ["site_safety_officer", "site_head", "hse_manager"].includes(r.role) && (!r.siteId || r.siteId === s.id)));
  const d = one.data;
  return (
    <main className="page sw-register">
      <Link to={id ? "/environment/consents" : "/environment"}>{id ? t("nav.consents") : t("nav.environment")}</Link>
      <h1>{t("nav.consents")}</h1>
      {(list.error || one.error) && <p role="alert">{list.error || one.error}</p>}
      {!id && (
        <>
          <p>{t("cns.intro")}</p>
          <button className="btn" onClick={() => api.download("/regulatory/instruments", { export: true }).then((b) => saveBlob(b, "regulatory-register.csv")).catch((e) => list.setError(e.message))}>
            {t("reg.export")}
          </button>
          {list.data && !list.data.length && <p>{t("reg.noRecords")}</p>}
          <ul className="reg-list">
            {list.data?.map((r) => (
              <li key={r.id}>
                <Link to={"/environment/consents/" + r.id}>{r.site_code} · {r.reference_no}</Link>
                <span>{t("cns.kind." + r.kind)} · {r.authority}</span>
                <span>{t("reg.revision")} {r.revision}{r.latest ? "" : " (" + t("cns.superseded") + ")"} · {r.effective_from} – {r.expires_on || "…"}</span>
                <span>{r.confirmed_at ? t("cns.confirmed") : t("cns.awaiting")} · {t("cns.conditions")}: {r.conditions}</span>
              </li>
            ))}
          </ul>
          {officerSites.length > 0 && <Editor api={api} sites={officerSites} onSaved={list.reload} />}
        </>
      )}
      {d && (
        <>
          <h2>{d.site_code} · {d.reference_no}</h2>
          <p>
            {t("cns.kind." + d.kind)} · {d.authority} · {d.jurisdiction}
            <br />
            {t("reg.revision")} {d.revision} · {t("env.inForce")} {d.effective_from} – {d.expires_on || "…"}
            <br />
            {d.confirmed_at ? t("cns.confirmed") + " " + when(d.confirmed_at) : t("cns.awaiting")}
          </p>
          {d.scope && <p>{d.scope}</p>}
          {d.document_name && (
            <p>
              <button className="btn" onClick={() => api.download("/regulatory/instruments/" + d.id + "/document").then((b) => saveBlob(b, d.document_name!)).catch((e) => one.setError(e.message))}>
                {t("cns.document")}
              </button>{" "}
              <code>{d.document_sha256}</code>
            </p>
          )}
          {d.canConfirm && (
            <p>
              {t("cns.confirmHelp")}{" "}
              <button className="btn primary" onClick={() => api.post("/regulatory/instruments/" + d.id + "/confirm").then(one.reload, (e) => one.setError(e.message))}>
                {t("cns.confirm")}
              </button>
            </p>
          )}
          <section>
            <h2>{t("cns.conditions")}</h2>
            <ul className="reg-list">
              {d.conditions.map((c) => (
                <li key={c.id}>
                  <b>{c.condition_no}</b>
                  <span>{c.summary}</span>
                  <span>{c.parameter} {range(c)}{c.monitoring_frequency ? " · " + c.monitoring_frequency : ""}</span>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h2>{t("cns.revisions")}</h2>
            <ul className="reg-list">
              {d.revisions.map((r) => (
                <li key={r.id}>
                  <Link to={"/environment/consents/" + r.id}>{t("reg.revision")} {r.revision}</Link>
                  <span>{r.effective_from} – {r.expires_on || "…"} · {r.confirmed_at ? t("cns.confirmed") : t("cns.awaiting")}</span>
                </li>
              ))}
            </ul>
          </section>
          {d.canRevise && d.revision === d.revisions[0]?.revision && <Editor api={api} sites={[]} from={d} onSaved={one.reload} />}
        </>
      )}
    </main>
  );
}

function Editor({ api, sites, from, onSaved }: { api: Api; sites: { id: string; code: string }[]; from?: Detail; onSaved: () => void }) {
  const { t } = useI18n();
  const [lines, setLines] = useState<Line[]>(() =>
    from
      ? from.conditions.map((c) => ({ conditionNo: c.condition_no, summary: c.summary, parameter: c.parameter, unit: c.unit, limitMin: c.limit_min == null ? "" : String(c.limit_min), limitMax: c.limit_max == null ? "" : String(c.limit_max), monitoringFrequency: c.monitoring_frequency }))
      : [blank()],
  );
  const set = (n: number, patch: Partial<Line>) => setLines((all) => all.map((l, i) => (i === n ? { ...l, ...patch } : l)));
  return (
    <section>
      <h2>{from ? t("cns.revise") : t("cns.record")}</h2>
      <p>{t("cns.recordHelp")}</p>
      <SaveForm
        label={t("common.save")}
        testId="consent-form"
        onSave={async (f) => {
          await api.post("/regulatory/instruments", {
            siteId: from ? from.site_id : str(f, "site"), seriesId: from?.series_id, previousRevision: from?.revision || 0, kind: str(f, "kind"),
            authority: str(f, "authority"), jurisdiction: str(f, "jurisdiction"), referenceNo: str(f, "reference"), scope: str(f, "scope"),
            effectiveFrom: str(f, "from"), expiresOn: str(f, "to") || null, document: await readFile(f.get("document") as File),
            conditions: lines.map((l) => ({ ...l, limitMin: l.limitMin === "" ? null : Number(l.limitMin), limitMax: l.limitMax === "" ? null : Number(l.limitMax) })),
          });
          onSaved();
        }}
      >
        <div className="reg-fields">
          {!from && (
            <label>{t("env.site")}
              <select name="site" required defaultValue="">
                <option value="" />
                {sites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
              </select>
            </label>
          )}
          <label>{t("cns.type")}
            <select name="kind" required defaultValue={from?.kind || ""}>
              <option value="" />
              {KINDS.map((k) => <option key={k} value={k}>{t("cns.kind." + k)}</option>)}
            </select>
          </label>
          <label>{t("cns.authority")}<input name="authority" required defaultValue={from?.authority} /></label>
          <label>{t("cns.jurisdiction")}<input name="jurisdiction" required defaultValue={from?.jurisdiction} /></label>
          <label>{t("cns.reference")}<input name="reference" required defaultValue={from?.reference_no} /></label>
          <label>{t("cns.from")}<input name="from" type="date" required /></label>
          <label>{t("cns.to")}<input name="to" type="date" /></label>
          <label>{t("cns.scope")}<textarea name="scope" defaultValue={from?.scope} /></label>
          <label>{t("cns.document")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
        </div>
        {lines.map((l, n) => (
          <fieldset key={n} className="reg-fields">
            <legend>{t("cns.condition")} {n + 1}</legend>
            <label>{t("cns.conditionNo")}<input required value={l.conditionNo} onChange={(e) => set(n, { conditionNo: e.target.value })} /></label>
            <label>{t("cns.summary")}<input required value={l.summary} onChange={(e) => set(n, { summary: e.target.value })} /></label>
            <label>{t("env.parameter")}<input value={l.parameter} onChange={(e) => set(n, { parameter: e.target.value })} /></label>
            <label>{t("env.unit")}<input value={l.unit} onChange={(e) => set(n, { unit: e.target.value })} /></label>
            <label>{t("cns.min")}<input type="number" step="any" value={l.limitMin} onChange={(e) => set(n, { limitMin: e.target.value })} /></label>
            <label>{t("cns.max")}<input type="number" step="any" value={l.limitMax} onChange={(e) => set(n, { limitMax: e.target.value })} /></label>
            <label>{t("env.frequency")}<input value={l.monitoringFrequency} onChange={(e) => set(n, { monitoringFrequency: e.target.value })} /></label>
            <button type="button" className="btn" disabled={lines.length === 1} onClick={() => setLines((all) => all.filter((_, i) => i !== n))}>{t("common.remove")}</button>
          </fieldset>
        ))}
        <button type="button" className="btn" onClick={() => setLines((all) => [...all, blank()])}>{t("cns.addCondition")}</button>
      </SaveForm>
    </section>
  );
}
