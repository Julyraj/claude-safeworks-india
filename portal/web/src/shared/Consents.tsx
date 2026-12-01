/* Site register of regulatory approvals (consents, authorisations) and their individual conditions. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, str, useLoad, uuid, when, type Person } from "./envKit";
import type { RenewalRow } from "./Renewals";
import type { Me } from "./types";
import "./registers.css";

type Row = {
  id: string; site_id: string; site_code: string; series_id: string; revision: number; kind: string; authority: string; jurisdiction: string;
  reference_no: string; scope: string; effective_from: string; expires_on: string | null; confirmed_at: string | null; document_name: string | null;
  document_sha256: string | null; conditions: number; latest: boolean; days_to_expiry: number | null; renewal: string | null;
};
type Condition = { id: string; condition_no: string; summary: string; parameter: string; unit: string; limit_min: number | null; limit_max: number | null; monitoring_frequency: string; evidence_required: string };
type Detail = Omit<Row, "conditions"> & {
  conditions: Condition[]; revisions: { id: string; revision: number; effective_from: string; expires_on: string | null; confirmed_at: string | null }[];
  canConfirm: boolean; canRevise: boolean; recorded_at: string; canRenew: boolean; daysToExpiry: number | null;
  renewals: { id: string; case_no: string; status: string; submit_by: string; submitted_on: string | null }[];
};
type Sent = { id: string; condition_no: string; period: string; submitted_on: string; reference: string; document_name: string; under_revision: number; recorded_by: string };
type Step = { title: string; dueOn: string };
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
  const open = useLoad(() => (id ? Promise.resolve(null) : api.get<RenewalRow[]>("/regulatory/renewals")), [api, id]);
  const sent = useLoad(() => (id ? api.get<Sent[]>("/regulatory/instruments/" + id + "/submissions") : Promise.resolve(null)), [api, id]);
  const people = useLoad(() => (d?.canRenew ? api.get<{ people: Person[] }>("/environment/setup/" + d.site_id) : Promise.resolve(null)), [api, d?.site_id, d?.canRenew]);
  const [steps, setSteps] = useState<Step[]>([{ title: "", dueOn: "" }]);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <main className="page sw-register">
      <Link to={id ? "/environment/consents" : "/environment"}>{id ? t("nav.consents") : t("nav.environment")}</Link>
      <h1>{t("nav.consents")}</h1>
      {(list.error || one.error) && <p role="alert">{list.error || one.error}</p>}
      {!id && (
        <>
          <p>{t("cns.intro")}</p>
          {open.data && open.data.length > 0 && (
            <section>
              <h2>{t("rnw.inProgress")}</h2>
              <ul className="reg-list">
                {open.data.map((w) => (
                  <li key={w.id}>
                    <Link to={"/environment/renewals/" + w.id}>{w.case_no}</Link>
                    <b>{t("rnw.status." + w.status)}</b>
                    <span>{w.site_code} · {w.reference_no} · {t("rnw.expires")} {w.expires_on || "…"}</span>
                    <span>{t("rnw.submitBy")} {w.submit_by} · {w.responsible}{w.late_milestones ? " · " + t("rnw.lateSteps", { count: w.late_milestones }) : ""}</span>
                  </li>
                ))}
              </ul>
              <button className="btn" onClick={() => api.download("/regulatory/renewals", { status: "all", export: true }).then((b) => saveBlob(b, "renewals.csv")).catch((e) => list.setError(e.message))}>
                {t("rnw.export")}
              </button>
            </section>
          )}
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
                {r.latest && r.days_to_expiry != null && (
                  <span>{r.days_to_expiry < 0 ? t("rnw.expired", { days: -r.days_to_expiry }) : t("rnw.expiresIn", { days: r.days_to_expiry })}{r.renewal ? " · " + t("rnw.status." + r.renewal) : ""}</span>
                )}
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
          <section>
            <h2>{t("rnw.title")}</h2>
            {d.daysToExpiry != null && <p>{d.daysToExpiry < 0 ? t("rnw.expired", { days: -d.daysToExpiry }) : t("rnw.expiresIn", { days: d.daysToExpiry })}</p>}
            {!d.renewals.length && <p>{t("rnw.none")}</p>}
            <ul className="reg-list">
              {d.renewals.map((w) => (
                <li key={w.id}>
                  <Link to={"/environment/renewals/" + w.id}>{w.case_no}</Link>
                  <b>{t("rnw.status." + w.status)}</b>
                  <span>{t("rnw.submitBy")} {w.submit_by}{w.submitted_on ? " · " + t("rnw.step.submitted") + " " + w.submitted_on : ""}</span>
                </li>
              ))}
            </ul>
            {d.canRenew && people.data && (
              <SaveForm
                label={t("rnw.start")}
                testId="renewal-form"
                onSave={async (f) => {
                  await api.post("/regulatory/instruments/" + d.id + "/renewals", {
                    clientId: uuid(), responsibleUserId: str(f, "responsible"), submitBy: str(f, "submitBy"), notes: str(f, "notes"),
                    milestones: steps.filter((s) => s.title && s.dueOn),
                  });
                  setSteps([{ title: "", dueOn: "" }]);
                  one.reload();
                }}
              >
                <p>{t("rnw.startHelp")}</p>
                <div className="reg-fields">
                  <label>{t("rnw.responsible")}
                    <select name="responsible" required defaultValue="">
                      <option value="" />
                      {people.data.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                  <label>{t("rnw.submitByLabel")}<input name="submitBy" type="date" required /></label>
                  <label>{t("env.note")}<input name="notes" /></label>
                </div>
                {steps.map((s, n) => (
                  <div key={n} className="reg-fields">
                    <label>{t("rnw.stepTitle")} {n + 1}<input data-testid={"step-title-" + n} value={s.title} onChange={(e) => setSteps((all) => all.map((x, i) => (i === n ? { ...x, title: e.target.value } : x)))} /></label>
                    <label>{t("rnw.due")}<input data-testid={"step-due-" + n} type="date" value={s.dueOn} onChange={(e) => setSteps((all) => all.map((x, i) => (i === n ? { ...x, dueOn: e.target.value } : x)))} /></label>
                  </div>
                ))}
                <button type="button" className="btn" onClick={() => setSteps((all) => [...all, { title: "", dueOn: "" }])}>{t("rnw.addStep")}</button>
              </SaveForm>
            )}
          </section>
          <section>
            <h2>{t("rnw.sent")}</h2>
            <p>{t("rnw.sentHelp")}</p>
            {sent.error && <p role="alert">{sent.error}</p>}
            {sent.data && !sent.data.length && <p>{t("reg.noRecords")}</p>}
            <ul className="reg-list">
              {sent.data?.map((x) => (
                <li key={x.id}>
                  <b>{x.condition_no} · {x.period}</b>
                  <span>{x.submitted_on} · {x.reference} · {t("reg.revision")} {x.under_revision} · {x.recorded_by}</span>
                  <button className="btn" onClick={() => api.download("/regulatory/submissions/" + x.id + "/document").then((b) => saveBlob(b, x.document_name)).catch((e) => sent.setError(e.message))}>
                    {t("rnw.document")}
                  </button>
                </li>
              ))}
            </ul>
            {d.canRevise && d.confirmed_at && (
              <SaveForm
                label={t("rnw.recordSent")}
                primary={false}
                testId="sent-form"
                onSave={async (f) => {
                  await api.post("/regulatory/instruments/" + d.id + "/conditions/" + encodeURIComponent(str(f, "condition")) + "/submissions", {
                    clientId: uuid(), period: str(f, "period"), submittedOn: str(f, "on"), reference: str(f, "reference"), document: await readFile(f.get("document") as File),
                  });
                  sent.reload();
                }}
              >
                <div className="reg-fields">
                  <label>{t("cns.condition")}
                    <select name="condition" required defaultValue="">
                      <option value="" />
                      {d.conditions.map((c) => <option key={c.id} value={c.condition_no}>{c.condition_no} · {c.summary}</option>)}
                    </select>
                  </label>
                  <label>{t("rnw.period")}<input name="period" required /></label>
                  <label>{t("rnw.submittedOn")}<input name="on" type="date" required max={today} defaultValue={today} /></label>
                  <label>{t("rnw.submissionRef")}<input name="reference" required /></label>
                  <label>{t("rnw.submissionCopy")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
                </div>
              </SaveForm>
            )}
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
