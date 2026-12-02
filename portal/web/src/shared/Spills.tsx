/* Chemical spills: a report anyone can make at once, and the record that follows it to an independent closure. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, nowLocal, numOrNull, str, useLoad, uuid, when, type Person } from "./envKit";
import type { I18n, Me } from "./types";
import "./registers.css";

type Row = {
  id: string; case_no: string; site_code: string; area_code: string; substance: string; chemical_code: string | null; chemical_name: string | null;
  reached: string[]; drain_ref: string; quantity: number | null; unit: string; occurred_at: string; status: string; reporter: string; waste_without_receipt: number;
};
type Spill = Row & {
  site_id: string; chemical_id: string | null; area_name: I18n; immediate_action: string; revision: number; cause: string; closure_note: string;
  closed_at: string | null; reopen_count: number; incident_id: string | null; incident_case: string | null;
  samples: { id: string; taken_at: string; location: string; medium: string; parameter: string; result: string; report_name: string | null }[];
  wastes: { id: string; description: string; quantity: number; unit: string; stored_at: string; disposed_on: string | null; facility: string; manifest_ref: string; receipt_name: string | null; receipt_sha256: string | null }[];
  actions: { id: string; case_no: string; title: string; status: string }[];
  events: { kind: string; at: string; body: string; actor: string | null }[];
  canManage: boolean; canAssign: boolean; canClose: boolean; canReopen: boolean; chemicals?: { id: string; code: string; name: string }[]; people?: Person[];
};
type Setup = { areas: { id: string; code: string; name_i18n: I18n }[]; chemicals: { id: string; code: string; name: string }[] };
const REACHED = ["contained", "drain", "soil", "water"];

export default function Spills({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <SpillPage api={api} id={id} /> : <SpillList api={api} />;
}

function SpillList({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [all, setAll] = useState(false);
  const list = useLoad(() => api.get<{ spills: Row[]; sites: string[] }>("/spills", { status: all ? "all" : "open" }), [api, all]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const sites = me.data?.sites || [];
  const [site, setSite] = useState("");
  const chosen = site || (sites.length === 1 ? sites[0].id : "");
  const setup = useLoad(() => (chosen ? api.get<Setup>("/spills/setup/" + chosen) : Promise.resolve(null)), [api, chosen]);
  const [toDrain, setToDrain] = useState(false);
  return (
    <main className="page sw-register">
      <h1>{t("nav.spills")}</h1>
      <p role="note" className="reg-emergency"><b>{t("spill.emergency")}</b></p>
      {list.error && <p role="alert">{list.error}</p>}
      <section>
        <h2>{t("spill.report")}</h2>
        <SaveForm
          label={t("spill.send")}
          testId="spill-form"
          onSave={async (f) => {
            await api.post("/spills", {
              clientId: uuid(), siteId: chosen, areaId: str(f, "area"), chemicalId: str(f, "chemical") || null, substance: str(f, "substance"),
              reached: f.getAll("reached").map(String), drainRef: str(f, "drain"), quantity: numOrNull(f, "quantity"), unit: str(f, "unit"),
              occurredAt: new Date(str(f, "at")).toISOString(), immediateAction: str(f, "action"),
            });
            setToDrain(false);
            list.reload();
          }}
        >
          <div className="reg-fields">
            {sites.length > 1 && (
              <label>{t("env.site")}
                <select name="site" required value={site} onChange={(e) => setSite(e.target.value)}>
                  <option value="" />
                  {sites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
                </select>
              </label>
            )}
            <label>{t("spill.where")}
              <select name="area" required defaultValue="">
                <option value="" />
                {setup.data?.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}
              </select>
            </label>
            <label>{t("spill.what")}<input name="substance" required maxLength={200} /></label>
            <label>{t("spill.chemical")}
              <select name="chemical" defaultValue="">
                <option value="">{t("spill.unknown")}</option>
                {setup.data?.chemicals.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </select>
            </label>
            <label>{t("spill.when")}<input name="at" type="datetime-local" required defaultValue={nowLocal()} /></label>
            <label>{t("spill.howMuch")}<input name="quantity" type="number" min="0" step="any" /></label>
            <label>{t("env.unit")}<input name="unit" placeholder="L / kg" /></label>
          </div>
          <fieldset className="reg-fields">
            <legend>{t("spill.reached")}</legend>
            {REACHED.map((r) => (
              <label key={r} style={{ flexDirection: "row", alignItems: "center" }}>
                <input type="checkbox" name="reached" value={r} onChange={r === "drain" ? (e) => setToDrain(e.target.checked) : undefined} /> {t("spill.r." + r)}
              </label>
            ))}
          </fieldset>
          {toDrain && <label>{t("spill.drain")}<input name="drain" required /></label>}
          <label>{t("spill.action")}<textarea name="action" required /></label>
        </SaveForm>
      </section>
      <section>
        <h2>{all ? t("spill.all") : t("spill.open")}</h2>
        {list.data && !list.data.spills.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {list.data?.spills.map((s) => (
            <li key={s.id}>
              <Link to={"/spills/" + s.id}>{s.case_no}</Link>
              <b>{t("spill.status." + s.status)}</b>
              <span>{s.site_code} · {s.area_code} · {when(s.occurred_at)} · {s.reporter}</span>
              <span>{s.chemical_name ? s.chemical_name + " (" + s.chemical_code + ")" : s.substance} · {s.reached.map((r) => t("spill.r." + r)).join(", ")}{s.drain_ref ? " · " + s.drain_ref : ""}</span>
              {s.waste_without_receipt > 0 && <span>{t("spill.wasteWaiting", { count: s.waste_without_receipt })}</span>}
            </li>
          ))}
        </ul>
        <button className="btn" onClick={() => setAll((v) => !v)}>{all ? t("fire.showOpen") : t("fire.showAll")}</button>
        <button className="btn" onClick={() => api.download("/spills", { status: "all", export: true }).then((b) => saveBlob(b, "spill-register.csv")).catch((e) => list.setError(e.message))}>
          {t("reg.export")}
        </button>
      </section>
    </main>
  );
}

function SpillPage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Spill>("/spills/" + id), [api, id]);
  const s = res.data;
  if (!s) return <main className="page sw-register"><h1>{t("nav.spills")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/spills/" + s.id;
  const send = async (path: string, body: object) => {
    await api.post(url + path, { revision: s.revision, ...body });
    res.reload();
  };
  const file = (kind: string, item: string, name: string) => api.download(url + "/documents/" + kind + "/" + item).then((b) => saveBlob(b, name)).catch((e) => res.setError(e.message));
  return (
    <main className="page sw-register">
      <Link to="/spills">{t("nav.spills")}</Link>
      <h1>{s.case_no}</h1>
      <p>
        <b data-testid="spill-status">{t("spill.status." + s.status)}</b> · {s.site_code} · {s.area_code} {pick(s.area_name)} · {when(s.occurred_at)}
        <br />
        {t("spill.what")}: <b>{s.substance}</b>{s.quantity != null ? " · " + Number(s.quantity) + " " + s.unit : ""}
        <br />
        {t("spill.chemical")}: {s.chemical_id ? <Link to={"/chemicals/" + s.chemical_id}>{s.chemical_name} ({s.chemical_code})</Link> : t("spill.unknown")}
        <br />
        {t("spill.reached")}: {s.reached.map((r) => t("spill.r." + r)).join(", ")}{s.drain_ref ? " · " + s.drain_ref : ""}
        <br />
        {t("spill.action")}: {s.immediate_action} · {s.reporter}
      </p>
      {s.incident_case && <p>{t("spill.incident")}: <Link to={"/investigations/" + s.incident_id}>{s.incident_case}</Link></p>}
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {s.canManage && s.chemicals && (
        <section>
          <h2>{t("spill.identify")}</h2>
          <SaveForm label={t("spill.saveChemical")} primary={false} testId="identify-form" onSave={(f) => send("/chemical", { chemicalId: str(f, "chemical") })}>
            <label>{t("spill.chemical")}
              <select name="chemical" required defaultValue={s.chemical_id || ""}>
                <option value="" />
                {s.chemicals.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </select>
            </label>
          </SaveForm>
          <SaveForm label={t("spill.linkIncident")} primary={false} testId="incident-form" onSave={(f) => send("/incident", { caseNo: str(f, "caseNo") })}>
            <label>{t("spill.incidentCase")}<input name="caseNo" required defaultValue={s.incident_case || ""} /></label>
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("spill.samples")}</h2>
        {!s.samples.length && <p>{t("spill.noSamples")}</p>}
        <ul className="reg-list">
          {s.samples.map((x) => (
            <li key={x.id}>
              <b>{t("spill.m." + x.medium)} · {x.parameter}</b>
              <span>{x.location} · {when(x.taken_at)}</span>
              <span>{x.result || t("spill.resultWaiting")}</span>
              {x.report_name && <button className="btn" onClick={() => file("sample", x.id, x.report_name!)}>{t("env.labReport")}</button>}
              {s.canManage && !x.result && (
                <SaveForm label={t("spill.saveResult")} primary={false} testId="result-form" onSave={async (f) => { const r = f.get("report") as File | null; await send("/samples/" + x.id + "/result", { result: str(f, "result"), report: r && r.size ? await readFile(r) : null }); }}>
                  <div className="reg-fields">
                    <label>{t("spill.result")}<input name="result" required /></label>
                    <label>{t("env.labReport")}<input name="report" type="file" accept="application/pdf,image/jpeg,image/png" /></label>
                  </div>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
        {s.canManage && (
          <SaveForm label={t("spill.addSample")} primary={false} testId="sample-form" onSave={(f) => send("/samples", { takenAt: new Date(str(f, "at")).toISOString(), location: str(f, "location"), medium: str(f, "medium"), parameter: str(f, "parameter") })}>
            <div className="reg-fields">
              <label>{t("spill.sampleAt")}<input name="at" type="datetime-local" required defaultValue={nowLocal()} /></label>
              <label>{t("spill.sampleWhere")}<input name="location" required /></label>
              <label>{t("spill.medium")}
                <select name="medium" required defaultValue="water">{["water", "soil", "air", "other"].map((m) => <option key={m} value={m}>{t("spill.m." + m)}</option>)}</select>
              </label>
              <label>{t("env.parameter")}<input name="parameter" required /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("spill.waste")}</h2>
        {!s.wastes.length && <p>{t("spill.noWaste")}</p>}
        <ul className="reg-list">
          {s.wastes.map((w) => (
            <li key={w.id}>
              <b>{w.description} · {Number(w.quantity)} {w.unit}</b>
              <span>{t("spill.storedAt")}: {w.stored_at}</span>
              <span>{w.receipt_name ? t("spill.disposed", { on: w.disposed_on || "", facility: w.facility, ref: w.manifest_ref }) : t("spill.receiptWaiting")}</span>
              {w.receipt_name && <button className="btn" onClick={() => file("waste", w.id, w.receipt_name!)}>{t("spill.receipt")}</button>}
              {s.canManage && !w.receipt_name && (
                <SaveForm label={t("spill.saveDisposal")} primary={false} testId="disposal-form" onSave={async (f) => send("/wastes/" + w.id + "/disposal", { disposedOn: str(f, "on"), facility: str(f, "facility"), manifestRef: str(f, "ref"), receipt: await readFile(f.get("receipt") as File) })}>
                  <div className="reg-fields">
                    <label>{t("spill.disposedOn")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
                    <label>{t("spill.facility")}<input name="facility" required /></label>
                    <label>{t("spill.manifest")}<input name="ref" required /></label>
                    <label>{t("spill.receipt")}<input name="receipt" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
                  </div>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
        {s.canManage && (
          <SaveForm label={t("spill.addWaste")} primary={false} testId="waste-form" onSave={(f) => send("/wastes", { description: str(f, "description"), quantity: Number(str(f, "quantity")), unit: str(f, "unit"), storedAt: str(f, "stored") })}>
            <div className="reg-fields">
              <label>{t("spill.wasteWhat")}<input name="description" required /></label>
              <label>{t("chem.quantity")}<input name="quantity" type="number" min="0.001" step="any" required /></label>
              <label>{t("env.unit")}<input name="unit" required defaultValue="kg" /></label>
              <label>{t("spill.storedAt")}<input name="stored" required /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("env.investigation")}</h2>
        {s.cause ? <p><b>{t("env.cause")}:</b> {s.cause}</p> : <p>{t("env.notInvestigated")}</p>}
        {s.canManage && (
          <SaveForm label={t("env.saveInvestigation")} keep testId="spill-investigation-form" onSave={(f) => send("/investigation", { cause: str(f, "cause") })}>
            <label>{t("env.cause")}<textarea name="cause" required defaultValue={s.cause} /></label>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("reg.actions")}</h2>
        {!s.actions.length && <p>{t("env.noActions")}</p>}
        <ul className="reg-list">{s.actions.map((a) => <li key={a.id}><b>{a.case_no}</b><span>{a.title}</span><span>{t("action.status." + a.status)}</span></li>)}</ul>
        {s.canAssign && s.people && (
          <SaveForm label={t("reg.assign")} primary={false} testId="spill-action-form" onSave={(f) => send("/actions", { action: { clientUuid: uuid(), title: str(f, "title"), problem: s.substance, actionType: "corrective", controlLevel: "engineering", ownerUserId: str(f, "owner"), band: str(f, "band") } })}>
            <div className="reg-fields">
              <label>{t("reg.actionTitle")}<input name="title" required /></label>
              <label>{t("env.actionOwner")}
                <select name="owner" required defaultValue=""><option value="" />{s.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
              </label>
              <label>{t("reg.band")}
                <select name="band" required defaultValue="moderate">{["low", "moderate", "high"].map((b) => <option key={b} value={b}>{t("band." + b)}</option>)}</select>
              </label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("env.closure")}</h2>
        <p>{s.closed_at ? t("aud.closedOn", { at: when(s.closed_at) }) + " · " + s.closure_note : t("spill.closureHelp")}</p>
        {(s.canClose || s.canReopen) && (
          <SaveForm label={s.canClose ? t("spill.close") : t("spill.reopen")} testId="spill-decision-form" onSave={(f) => send(s.canClose ? "/close" : "/reopen", { note: str(f, "note") })}>
            <label>{s.canClose ? t("env.closeNote") : t("env.reopenNote")}<textarea name="note" required /></label>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("reg.timeline")}</h2>
        <ul className="reg-list">
          {s.events.map((e, n) => <li key={n}><b>{t("spill.event." + e.kind)}</b><span>{when(e.at)} · {e.actor || t("common.system")}</span><span>{e.body}</span></li>)}
        </ul>
      </section>
    </main>
  );
}
