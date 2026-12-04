/* Chemical register: what is kept where, its hazards and current approved SDS, stock movements and storage rules. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, str, useLoad, uuid, when } from "./envKit";
import type { I18n, Me } from "./types";
import "./registers.css";

export const HAZARDS = ["flammable", "oxidiser", "corrosive", "toxic", "health_hazard", "environmental", "gas_under_pressure", "explosive", "irritant"];
type Row = {
  id: string; site_id: string; site_code: string; code: string; name: string; cas_no: string; supplier: string; hazard_classes: string[]; unit: string;
  status: string; sds_revision: number | null; sds_review_due: string | null; stock: number; areas: string | null;
};
type Area = { id: string; code: string; name_i18n: I18n };
type Detail = Omit<Row, "stock"> & {
  sds: { revision: number; supplier_revision: string; issued_on: string; review_due: string | null; document_name: string; sha256: string } | null;
  stock: { area_id: string; code: string; name_i18n: I18n; quantity: number }[];
  sdsRevisions: { revision: number; supplier_revision: string; issued_on: string; approved_at: string | null; recorded_name: string }[];
  movements: { id: string; kind: string; quantity: number; sign: number; container: string; batch_no: string; expiry_on: string | null; reference: string; note: string; at: string; area: string; to_area: string | null; document_name: string | null; recorded_by: string; expired: boolean }[];
  canRecordSds: boolean; canApproveSds: boolean; canMove: boolean; canDispose: boolean; wide: boolean;
};
type Setup = { areas: Area[]; rules: { id: string; class_a: string; class_b: string; rule_ref: string; approved_at: string | null; author: string; author_id: string }[]; canPropose: boolean; canApprove: boolean };

export function HazardBoxes({ name = "hazard" }: { name?: string }) {
  const { t } = useI18n();
  return (
    <fieldset className="reg-fields">
      <legend>{t("chem.hazards")}</legend>
      {HAZARDS.map((h) => (
        <label key={h} style={{ flexDirection: "row", alignItems: "center" }}>
          <input type="checkbox" name={name} value={h} /> {t("chem.hz." + h)}
        </label>
      ))}
    </fieldset>
  );
}

export default function Chemicals({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <ChemicalPage api={api} id={id} /> : <Register api={api} />;
}

function Register({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ chemicals: Row[]; officerSites: string[]; storeSites: string[] }>("/chemicals"), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const officerSites = (me.data?.sites || []).filter((s) => list.data?.officerSites.includes(s.id));
  const storeSites = (me.data?.sites || []).filter((s) => list.data?.storeSites.includes(s.id));
  const [q, setQ] = useState("");
  const [site, setSite] = useState("");
  const setup = useLoad(() => (site ? api.get<Setup>("/chemicals/setup/" + site) : Promise.resolve(null)), [api, site]);
  const rows = (list.data?.chemicals || []).filter((c) => (c.name + " " + c.code + " " + c.cas_no).toLowerCase().includes(q.toLowerCase()));
  return (
    <main className="page sw-register">
      <h1>{t("nav.chemicals")}</h1>
      <p>{t("chem.intro")}</p>
      <p><Link className="btn" to="/spills">{t("nav.spills")}</Link> <Link className="btn" to="/changes">{t("nav.changes")}</Link></p>
      {list.error && <p role="alert">{list.error}</p>}
      <label>{t("chem.search")}<input value={q} onChange={(e) => setQ(e.target.value)} /></label>
      {list.data && !rows.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {rows.map((c) => (
          <li key={c.id}>
            <Link to={"/chemicals/" + c.id}>{c.name}</Link>
            <span>{c.site_code} · {c.code}{c.status === "proposed" ? " · " + t("chem.proposed") : ""}</span>
            <b>{c.hazard_classes.map((h) => t("chem.hz." + h)).join(", ") || t("chem.noHazard")}</b>
            <span>{t("chem.stock")}: {Number(c.stock)} {c.unit}{c.areas ? " · " + c.areas : ""}</span>
            <span>{c.sds_revision ? t("chem.sdsApproved", { rev: c.sds_revision }) : t("chem.noSds")}</span>
          </li>
        ))}
      </ul>
      {storeSites.length > 0 && (
        <button className="btn" onClick={() => api.download("/chemicals", { export: true }).then((b) => saveBlob(b, "chemical-register.csv")).catch((e) => list.setError(e.message))}>
          {t("reg.export")}
        </button>
      )}
      {officerSites.length > 0 && (
        <section>
          <h2>{t("chem.addExisting")}</h2>
          <p>{t("chem.addHelp")}</p>
          <SaveForm
            label={t("common.save")}
            primary={false}
            testId="chemical-form"
            onSave={async (f) => {
              await api.post("/chemicals", { siteId: str(f, "site"), code: str(f, "code"), name: str(f, "name"), casNo: str(f, "cas"), supplier: str(f, "supplier"), unit: str(f, "unit"), hazardClasses: f.getAll("hazard").map(String) });
              list.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.site")}
                <select name="site" required value={site} onChange={(e) => setSite(e.target.value)}>
                  <option value="" />
                  {officerSites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
                </select>
              </label>
              <label>{t("chem.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
              <label>{t("chem.name")}<input name="name" required /></label>
              <label>{t("chem.cas")}<input name="cas" /></label>
              <label>{t("chem.supplier")}<input name="supplier" /></label>
              <label>{t("chem.unit")}
                <select name="unit" required defaultValue="kg"><option value="kg">kg</option><option value="L">L</option></select>
              </label>
            </div>
            <HazardBoxes />
          </SaveForm>
        </section>
      )}
      {storeSites.length > 0 && (
        <section>
          <h2>{t("chem.rules")}</h2>
          <p>{t("chem.rulesHelp")}</p>
          <label>{t("env.site")}
            <select value={site} onChange={(e) => setSite(e.target.value)}>
              <option value="" />
              {storeSites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
            </select>
          </label>
          {setup.error && <p role="alert">{setup.error}</p>}
          <ul className="reg-list">
            {setup.data?.rules.map((r) => (
              <li key={r.id}>
                <b>{t("chem.hz." + r.class_a)} + {t("chem.hz." + r.class_b)}</b>
                <span>{r.rule_ref} · {r.author}</span>
                <span>{r.approved_at ? t("cns.confirmed") : t("chem.ruleWaiting")}</span>
                {setup.data?.canApprove && !r.approved_at && r.author_id !== me.data?.id && (
                  <button className="btn primary" data-testid={"approve-rule-" + r.class_a + "-" + r.class_b} onClick={() => api.post("/chemicals/rules/" + r.id + "/approve").then(setup.reload, (e) => setup.setError(e.message))}>
                    {t("chem.approveRule")}
                  </button>
                )}
              </li>
            ))}
          </ul>
          {setup.data?.canPropose && (
            <SaveForm label={t("chem.proposeRule")} primary={false} testId="rule-form" onSave={async (f) => { await api.post("/chemicals/rules", { siteId: site, classA: str(f, "a"), classB: str(f, "b"), ruleRef: str(f, "ref") }); setup.reload(); }}>
              <div className="reg-fields">
                <label>{t("chem.classA")}<select name="a" required defaultValue=""><option value="" />{HAZARDS.map((h) => <option key={h} value={h}>{t("chem.hz." + h)}</option>)}</select></label>
                <label>{t("chem.classB")}<select name="b" required defaultValue=""><option value="" />{HAZARDS.map((h) => <option key={h} value={h}>{t("chem.hz." + h)}</option>)}</select></label>
                <label>{t("chem.ruleRef")}<input name="ref" required /></label>
              </div>
            </SaveForm>
          )}
        </section>
      )}
    </main>
  );
}

function ChemicalPage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Detail>("/chemicals/" + id), [api, id]);
  const c = res.data;
  const setup = useLoad(() => (c?.canMove ? api.get<Setup>("/chemicals/setup/" + c.site_id) : Promise.resolve(null)), [api, c?.site_id, c?.canMove]);
  const [kind, setKind] = useState("receipt");
  if (!c) return <main className="page sw-register"><h1>{t("nav.chemicals")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/chemicals/" + c.id;
  const sdsFile = (rev: number, name: string) => api.download(url + "/sds/" + rev + "/document").then((b) => saveBlob(b, name)).catch((e) => res.setError(e.message));
  const latest = c.sdsRevisions[0];
  return (
    <main className="page sw-register">
      <Link to="/chemicals">{t("nav.chemicals")}</Link>
      <h1>{c.name}</h1>
      <p>
        {c.site_code} · {c.code}{c.cas_no ? " · CAS " + c.cas_no : ""}{c.supplier ? " · " + c.supplier : ""}
        <br />
        <b>{c.hazard_classes.map((h) => t("chem.hz." + h)).join(", ") || t("chem.noHazard")}</b>
        {c.status !== "approved" && <><br /><b>{t("chem.status." + c.status)}</b></>}
      </p>
      {res.error && <p role="alert">{res.error}</p>}
      <section>
        <h2>{t("chem.sds")}</h2>
        {c.sds ? (
          <p>
            <button className="btn primary" data-testid="open-sds" onClick={() => sdsFile(c.sds!.revision, c.sds!.document_name)}>{t("chem.openSds")}</button>{" "}
            {t("chem.sdsApproved", { rev: c.sds.revision })} · {c.sds.supplier_revision} · {c.sds.issued_on}{c.sds.review_due ? " · " + t("chem.reviewDue") + " " + c.sds.review_due : ""}
          </p>
        ) : (
          <p>{t("chem.noSds")}</p>
        )}
        <p>{t("chem.emergencyNote")}</p>
        {c.wide && c.sdsRevisions.length > 0 && (
          <ul className="reg-list">
            {c.sdsRevisions.map((d) => (
              <li key={d.revision}>
                <b>{t("reg.revision")} {d.revision}</b>
                <span>{d.supplier_revision} · {d.issued_on} · {d.recorded_name}</span>
                <span>{d.approved_at ? t("cns.confirmed") + " " + when(d.approved_at) : t("chem.sdsWaiting")}</span>
              </li>
            ))}
          </ul>
        )}
        {c.canApproveSds && latest && (
          <button className="btn primary" data-testid="approve-sds" onClick={() => api.post(url + "/sds/" + latest.revision + "/approve").then(res.reload, (e) => res.setError(e.message))}>
            {t("chem.approveSds")}
          </button>
        )}
        {c.canRecordSds && (
          <SaveForm
            label={t("chem.recordSds")}
            primary={false}
            testId="sds-form"
            onSave={async (f) => {
              await api.post(url + "/sds", { previousRevision: latest?.revision || 0, supplierRevision: str(f, "supplierRevision"), issuedOn: str(f, "issued"), reviewDue: str(f, "review") || null, document: await readFile(f.get("document") as File) });
              res.reload();
            }}
          >
            <p>{t("chem.sdsHelp")}</p>
            <div className="reg-fields">
              <label>{t("chem.supplierRevision")}<input name="supplierRevision" required /></label>
              <label>{t("chem.issuedOn")}<input name="issued" type="date" required max={localToday()} /></label>
              <label>{t("chem.reviewDue")}<input name="review" type="date" /></label>
              <label>{t("chem.sdsFile")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("chem.stock")}</h2>
        {!c.stock.length && <p>{t("chem.noStock")}</p>}
        <ul className="reg-list">
          {c.stock.map((s) => <li key={s.area_id}><b>{s.code} · {pick(s.name_i18n)}</b><span data-testid={"stock-" + s.code}>{Number(s.quantity)} {c.unit}</span></li>)}
        </ul>
        {c.canMove && setup.data && (
          <SaveForm
            label={t("chem.recordMove")}
            testId="movement-form"
            onSave={async (f) => {
              const file = f.get("document") as File | null;
              await api.post(url + "/movements", {
                clientId: uuid(), kind, areaId: str(f, "area"), toAreaId: kind === "transfer" ? str(f, "to") : null, quantity: Number(str(f, "quantity")),
                increase: str(f, "direction") !== "down", container: str(f, "container"), batchNo: str(f, "batch"), expiryOn: str(f, "expiry") || null,
                reference: str(f, "reference"), note: str(f, "note"), document: file && file.size ? await readFile(file) : null,
              });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("chem.moveKind")}
                <select name="kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                  {["receipt", "issue", "transfer"].concat(c.canDispose ? ["disposal", "adjustment"] : []).map((k) => <option key={k} value={k}>{t("chem.mv." + k)}</option>)}
                </select>
              </label>
              <label>{kind === "receipt" ? t("chem.intoArea") : t("chem.fromArea")}
                <select name="area" required defaultValue="">
                  <option value="" />
                  {setup.data.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}
                </select>
              </label>
              {kind === "transfer" && (
                <label>{t("chem.toArea")}
                  <select name="to" required defaultValue="">
                    <option value="" />
                    {setup.data.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}
                  </select>
                </label>
              )}
              <label>{t("chem.quantity")} ({c.unit})<input name="quantity" type="number" min="0.001" step="any" required /></label>
              {kind === "adjustment" && (
                <label>{t("chem.direction")}
                  <select name="direction"><option value="up">{t("chem.up")}</option><option value="down">{t("chem.down")}</option></select>
                </label>
              )}
              {kind === "receipt" && (
                <>
                  <label>{t("chem.container")}<input name="container" /></label>
                  <label>{t("chem.batch")}<input name="batch" /></label>
                  <label>{t("chem.expiry")}<input name="expiry" type="date" /></label>
                </>
              )}
              <label>{t("chem.reference")}<input name="reference" required={kind === "disposal"} /></label>
              {kind === "disposal" && <label>{t("chem.disposalReceipt")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>}
              <label>{t("env.note")}<input name="note" required={kind === "adjustment"} /></label>
            </div>
          </SaveForm>
        )}
      </section>
      {c.wide && (
        <section>
          <h2>{t("chem.movements")}</h2>
          {!c.movements.length && <p>{t("reg.noRecords")}</p>}
          <ul className="reg-list">
            {c.movements.map((m) => (
              <li key={m.id}>
                <b>{t("chem.mv." + m.kind)} {m.sign > 0 ? "+" : "−"}{Number(m.quantity)} {c.unit}</b>
                <span>{m.area}{m.to_area ? " → " + m.to_area : ""} · {when(m.at)} · {m.recorded_by}</span>
                <span>{[m.container, m.batch_no, m.expiry_on ? t("chem.expiry") + " " + m.expiry_on + (m.expired ? " (" + t("chem.expired") + ")" : "") : "", m.reference, m.note].filter(Boolean).join(" · ")}</span>
                {m.document_name && (
                  <button className="btn" onClick={() => api.download("/chemicals/movements/" + m.id + "/document").then((b) => saveBlob(b, m.document_name!)).catch((e) => res.setError(e.message))}>
                    {t("chem.disposalReceipt")}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
