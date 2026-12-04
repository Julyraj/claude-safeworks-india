/* Waste register: streams, what was generated, and each dispatch followed to the facility's receipt. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, str, useLoad, uuid, when } from "./envKit";
import { SitePick, qty, useSites } from "./susKit";
import type { I18n } from "./types";
import "./registers.css";

type StreamRow = { id: string; site_id: string; site_code: string; code: string; name: string; category: string; unit: string; authorisation_ref: string; status: string; area_code: string | null; stored: number; generated: number; dispatched: number; awaiting_receipt: number; unreconciled: number };
type Manifest = {
  id: string; case_no: string; site_code: string; stream_id: string; stream_code: string; stream_name: string; unit: string; dispatched_on: string; quantity: number; transporter: string;
  vehicle_no: string; facility: string; route: string; manifest_no: string; status: string; revision: number; received_on: string | null; received_quantity: number | null;
  difference: number | null; difference_note: string; days_waiting: number | null; document_name: string; receipt_name: string | null; dispatcher: string; canReceive: boolean; canReconcile: boolean;
};
type Stream = StreamRow & { entries: { id: string; generated_on: string; quantity: number; source: string; entered_by: string; entered_at: string; voided_at: string | null; void_reason: string }[]; manifests: Manifest[]; canEnter: boolean; canDispatch: boolean };
const CATEGORIES = ["hazardous", "non_hazardous", "used_oil", "e_waste", "battery", "sludge", "biomedical", "construction", "other"];
const ROUTES = ["recycling", "recovery", "co_processing", "incineration", "landfill", "other"];
const FILES = "application/pdf,image/jpeg,image/png";

export default function Waste({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <StreamPage api={api} id={id} /> : <Streams api={api} />;
}

function ManifestItem({ api, m, reload, onError }: { api: Api; m: Manifest; reload: () => void; onError: (e: string) => void }) {
  const { t } = useI18n();
  const url = "/waste/manifests/" + m.id;
  const file = (kind: string, name: string) => api.download(url + "/documents/" + kind).then((b) => saveBlob(b, name)).catch((e) => onError(e.message));
  return (
    <li data-testid={"manifest-" + m.case_no}>
      <b>{m.case_no} · {t("wst.status." + m.status)}</b>
      <span>{m.site_code} · <Link to={"/waste/" + m.stream_id}>{m.stream_code} {m.stream_name}</Link> · {qty(m.quantity)} {m.unit} · {m.dispatched_on}</span>
      <span>{m.transporter}{m.vehicle_no ? " (" + m.vehicle_no + ")" : ""} → {m.facility} · {t("wst.route." + m.route)} · {t("wst.manifestNo")} {m.manifest_no} · {m.dispatcher}</span>
      <span>
        {m.received_on
          ? t("wst.received", { on: m.received_on, quantity: qty(m.received_quantity), unit: m.unit }) + (Number(m.difference) ? " · " + t("wst.difference", { quantity: qty(m.difference), unit: m.unit }) + " · " + m.difference_note : "")
          : t("wst.waiting", { days: m.days_waiting ?? 0 })}
      </span>
      <span>
        <button className="btn" onClick={() => file("manifest", m.document_name)}>{t("wst.manifestCopy")}</button>{" "}
        {m.receipt_name && <button className="btn" onClick={() => file("receipt", m.receipt_name!)}>{t("wst.receipt")}</button>}
      </span>
      {m.canReceive && (
        <SaveForm label={t("wst.saveReceipt")} primary={false} testId="receipt-form" onSave={async (f) => {
          await api.post(url + "/receipt", { revision: m.revision, receivedOn: str(f, "on"), receivedQuantity: Number(str(f, "quantity")), receipt: await readFile(f.get("receipt") as File), differenceNote: str(f, "note") });
          reload();
        }}>
          <div className="reg-fields">
            <label>{t("wst.receivedOn")}<input name="on" type="date" required min={m.dispatched_on} max={localToday()} defaultValue={localToday()} /></label>
            <label>{t("wst.receivedQuantity")} ({m.unit})<input name="quantity" type="number" min="0" step="any" required defaultValue={Number(m.quantity)} /></label>
            <label>{t("wst.receipt")}<input name="receipt" type="file" accept={FILES} required /></label>
            <label>{t("wst.differenceNote")}<input name="note" /></label>
          </div>
        </SaveForm>
      )}
      {m.canReconcile && (
        <SaveForm label={t("wst.acceptDifference")} testId="reconcile-form" onSave={async (f) => { await api.post(url + "/reconcile", { revision: m.revision, note: str(f, "note") }); reload(); }}>
          <label>{t("wst.acceptNote")}<input name="note" required /></label>
        </SaveForm>
      )}
    </li>
  );
}

function Streams({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const list = useLoad(() => api.get<{ streams: StreamRow[]; sites: string[]; officerSites: string[] }>("/waste"), [api]);
  const [all, setAll] = useState(false);
  const open = useLoad(() => api.get<{ manifests: Manifest[] }>("/waste/manifests", { status: all ? "all" : "open" }), [api, all]);
  const { sites, site, setSite } = useSites(api, list.data?.sites);
  const officer = !!site && !!list.data?.officerSites.includes(site);
  const setup = useLoad(() => (officer ? api.get<{ areas: { id: string; code: string; name_i18n: I18n }[] }>("/waste/setup/" + site) : Promise.resolve(null)), [api, site, officer]);
  const rows = (list.data?.streams || []).filter((s) => !site || s.site_id === site);
  const csv = (path: string, query: Record<string, string | boolean>, name: string) => api.download(path, query).then((b) => saveBlob(b, name)).catch((e) => list.setError(e.message));
  return (
    <main className="page sw-register">
      <h1>{t("nav.waste")}</h1>
      <p>{t("wst.intro")}</p>
      {(list.error || open.error) && <p role="alert">{list.error || open.error}</p>}
      <SitePick sites={sites} site={site} setSite={setSite} />
      {list.data && !rows.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {rows.map((s) => (
          <li key={s.id}>
            <Link to={"/waste/" + s.id}>{s.code} · {s.name}</Link>
            <b>{t("wst.cat." + s.category)}</b>
            <span>{s.site_code}{s.area_code ? " · " + s.area_code : ""} · {t("wst.stored", { quantity: qty(s.stored), unit: s.unit })}</span>
            {(s.awaiting_receipt > 0 || s.unreconciled > 0) && <span>{t("wst.flags", { waiting: s.awaiting_receipt, unreconciled: s.unreconciled })}</span>}
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => csv("/waste", { export: true }, "waste-register.csv")}>{t("reg.export")}</button>
      <section>
        <h2>{all ? t("wst.allManifests") : t("wst.openManifests")}</h2>
        {open.data && !open.data.manifests.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {open.data?.manifests.filter((m) => !site || rows.some((s) => s.id === m.stream_id)).map((m) => <ManifestItem key={m.id} api={api} m={m} reload={() => { open.reload(); list.reload(); }} onError={open.setError} />)}
        </ul>
        <button className="btn" onClick={() => setAll((v) => !v)}>{all ? t("fire.showOpen") : t("fire.showAll")}</button>
        <button className="btn" onClick={() => csv("/waste/manifests", { status: "all", export: true }, "waste-manifests.csv")}>{t("wst.exportManifests")}</button>
      </section>
      {officer && (
        <section>
          <h2>{t("wst.addStream")}</h2>
          <SaveForm label={t("common.save")} primary={false} testId="stream-form" onSave={async (f) => {
            await api.post("/waste/streams", { siteId: site, code: str(f, "code"), name: str(f, "name"), category: str(f, "category"), unit: str(f, "unit"), storageAreaId: str(f, "area") || null, authorisationRef: str(f, "ref") });
            list.reload();
          }}>
            <div className="reg-fields">
              <label>{t("wst.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
              <label>{t("wst.name")}<input name="name" required /></label>
              <label>{t("wst.category")}<select name="category" required defaultValue="">{[""].concat(CATEGORIES).map((c) => <option key={c} value={c}>{c ? t("wst.cat." + c) : ""}</option>)}</select></label>
              <label>{t("env.unit")}<select name="unit" defaultValue="kg"><option value="kg">kg</option><option value="L">L</option><option value="nos">{t("wst.nos")}</option></select></label>
              <label>{t("wst.storageArea")}<select name="area" defaultValue=""><option value="" />{setup.data?.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}</select></label>
              <label>{t("wst.authorisation")}<input name="ref" /></label>
            </div>
          </SaveForm>
        </section>
      )}
    </main>
  );
}

function StreamPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Stream>("/waste/streams/" + id), [api, id]);
  const s = res.data;
  if (!s) return <main className="page sw-register"><h1>{t("nav.waste")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to="/waste">{t("nav.waste")}</Link>
      <h1>{s.code} · {s.name}</h1>
      <p>
        <b>{t("wst.cat." + s.category)}</b> · {s.site_code}{s.area_code ? " · " + s.area_code : ""}{s.authorisation_ref ? " · " + t("wst.authorisation") + " " + s.authorisation_ref : ""}
        <br />
        <b data-testid="stored">{t("wst.stored", { quantity: qty(s.stored), unit: s.unit })}</b>
      </p>
      {res.error && <p role="alert">{res.error}</p>}
      {s.canEnter && (
        <section>
          <h2>{t("wst.addEntry")}</h2>
          <SaveForm label={t("common.save")} testId="entry-form" onSave={async (f) => { await api.post("/waste/streams/" + s.id + "/entries", { clientId: uuid(), generatedOn: str(f, "on"), quantity: Number(str(f, "quantity")), source: str(f, "source") }); res.reload(); }}>
            <div className="reg-fields">
              <label>{t("env.date")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
              <label>{t("chem.quantity")} ({s.unit})<input name="quantity" type="number" min="0.001" step="any" required /></label>
              <label>{t("wst.source")}<input name="source" /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {s.canDispatch && (
        <section>
          <h2>{t("wst.dispatch")}</h2>
          <p>{t("wst.dispatchHelp")}</p>
          <SaveForm label={t("wst.saveDispatch")} primary={false} testId="dispatch-form" onSave={async (f) => {
            await api.post("/waste/manifests", { clientId: uuid(), streamId: s.id, dispatchedOn: str(f, "on"), quantity: Number(str(f, "quantity")), transporter: str(f, "transporter"), vehicleNo: str(f, "vehicle"),
              facility: str(f, "facility"), route: str(f, "route"), manifestNo: str(f, "manifest"), document: await readFile(f.get("document") as File) });
            res.reload();
          }}>
            <div className="reg-fields">
              <label>{t("wst.dispatchedOn")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
              <label>{t("chem.quantity")} ({s.unit})<input name="quantity" type="number" min="0.001" step="any" required /></label>
              <label>{t("wst.transporter")}<input name="transporter" required /></label>
              <label>{t("wst.vehicle")}<input name="vehicle" /></label>
              <label>{t("wst.facility")}<input name="facility" required /></label>
              <label>{t("wst.routeOf")}<select name="route" required defaultValue="">{[""].concat(ROUTES).map((r) => <option key={r} value={r}>{r ? t("wst.route." + r) : ""}</option>)}</select></label>
              <label>{t("wst.manifestNo")}<input name="manifest" required /></label>
              <label>{t("wst.manifestCopy")}<input name="document" type="file" accept={FILES} required /></label>
            </div>
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("wst.manifests")}</h2>
        {!s.manifests.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">{s.manifests.map((m) => <ManifestItem key={m.id} api={api} m={m} reload={res.reload} onError={res.setError} />)}</ul>
      </section>
      <section>
        <h2>{t("wst.entries")}</h2>
        {!s.entries.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {s.entries.filter((e) => !e.voided_at).map((e) => (
            <li key={e.id}>
              <b>{e.generated_on} · {qty(e.quantity)} {s.unit}</b>
              <span>{[e.source, e.entered_by, when(e.entered_at)].filter(Boolean).join(" · ")}</span>
            </li>
          ))}
        </ul>
      </section>
      {s.entries.some((e) => e.voided_at) && (
        <section>
          <h2>{t("sus.voided")}</h2>
          <ul className="reg-list">
            {s.entries.filter((e) => e.voided_at).map((e) => (
              <li key={e.id}>
                <b>{e.generated_on} · {qty(e.quantity)} {s.unit}</b>
                <span>{[e.source, e.entered_by, e.void_reason].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
