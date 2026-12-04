/* Tree register: every tree with its tag, batch and history; stock reconciliation and survival by planting batch. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, numOrNull, str, useLoad, uuid, when } from "./envKit";
import { PeriodFields, SitePick, usePeriod, useSites } from "./susKit";
import type { I18n } from "./types";
import "./registers.css";

type Row = { id: string; site_id: string; site_code: string; tag: string; species: string; area_code: string; location_note: string; cohort_code: string; cohort_kind: string; registered_on: string; status: string; status_on: string | null; condition: string; last_inspected_on: string | null; removal_state: string | null; replaces_tag: string | null };
type Area = { id: string; code: string; name_i18n: I18n };
type Setup = { areas: Area[]; cohorts: { id: string; code: string; name: string; kind: string; planted_on: string | null }[] };
type Stock = { opening: number; planted: number; replacements: number; registered: number; deaths: number; removals: number; transfers: number; closing: number; balanced: boolean };
type CohortLine = { id: string; code: string; name: string; kind: string; planted_on: string | null; planted: number; alive: number; dead: number; removed: number; transferred: number; survival: number | null; replacements_planted: number; inspected: number; last_inspected_on: string | null };
type Tree = Row & {
  area_id: string; area_name: I18n; cohort_name: string; age_years: number | null; responsible: string; photo_name: string | null;
  events: { id: number; kind: string; on_date: string; condition: string | null; note: string; from_area: string | null; to_area: string | null; photo_name: string | null; at: string; actor: string }[];
  replaces: { id: string; tag: string; status: string; status_on: string } | null; replacedBy: { id: string; tag: string; registered_on: string } | null;
  canCare: boolean; canManage: boolean; canDecideRemoval: boolean; canReplace: boolean;
};
const CONDITIONS = ["good", "fair", "poor"];
const PHOTO = "image/jpeg,image/png";

export default function Trees({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <TreePage api={api} id={id} /> : <Register api={api} />;
}

function Condition({ required = false }: { required?: boolean }) {
  const { t } = useI18n();
  return (
    <label>{t("tree.condition")}
      <select name="condition" required={required} defaultValue={required ? "good" : ""}>
        {!required && <option value="" />}
        {CONDITIONS.map((c) => <option key={c} value={c}>{t("tree.cond." + c)}</option>)}
      </select>
    </label>
  );
}

function TreeFields({ areas, min }: { areas: Area[]; min?: string }) {
  const { t, pick } = useI18n();
  return (
    <div className="reg-fields">
      <label>{t("tree.tag")}<input name="tag" required pattern="[A-Za-z0-9-]{1,16}" /></label>
      <label>{t("tree.species")}<input name="species" required /></label>
      <label>{t("tree.area")}<select name="area" required defaultValue=""><option value="" />{areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}</select></label>
      <label>{t("tree.location")}<input name="location" /></label>
      <label>{t("tree.plantedOn")}<input name="on" type="date" required min={min} max={localToday()} defaultValue={localToday()} /></label>
      <label>{t("tree.age")}<input name="age" type="number" min="0" step="any" /></label>
      <Condition required />
      <label>{t("tree.responsible")}<input name="responsible" /></label>
      <label>{t("tree.photo")}<input name="photo" type="file" accept={PHOTO} /></label>
    </div>
  );
}

async function treeBody(f: FormData) {
  const photo = f.get("photo") as File | null;
  return { clientId: uuid(), tag: str(f, "tag"), species: str(f, "species"), areaId: str(f, "area"), locationNote: str(f, "location"), registeredOn: str(f, "on"), ageYears: numOrNull(f, "age"),
    condition: str(f, "condition"), responsible: str(f, "responsible"), photo: photo && photo.size ? await readFile(photo) : null };
}

function Register({ api }: { api: Api }) {
  const { t } = useI18n();
  const [all, setAll] = useState(false);
  const list = useLoad(() => api.get<{ trees: Row[]; sites: string[]; wideSites: string[]; officerSites: string[] }>("/trees", { status: all ? "all" : "alive" }), [api, all]);
  const { sites, site, setSite } = useSites(api, list.data?.sites);
  const officer = !!site && !!list.data?.officerSites.includes(site);
  const wide = !!site && !!list.data?.wideSites.includes(site);
  const setup = useLoad(() => (site ? api.get<Setup>("/trees/setup/" + site) : Promise.resolve(null)), [api, site]);
  const period = usePeriod();
  const [rec, setRec] = useState<{ stock: Stock; cohorts: CohortLine[] } | null>(null);
  const [q, setQ] = useState("");
  const rows = (list.data?.trees || []).filter((r) => (!site || r.site_id === site) && (r.tag + " " + r.species + " " + r.area_code).toLowerCase().includes(q.toLowerCase()));
  const reload = () => { list.reload(); setup.reload(); };
  return (
    <main className="page sw-register">
      <h1>{t("nav.trees")}</h1>
      <p>{t("tree.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      <SitePick sites={sites} site={site} setSite={(s) => { setSite(s); setRec(null); }} />
      <label>{t("tree.search")}<input value={q} onChange={(e) => setQ(e.target.value)} /></label>
      <p data-testid="tree-count">{t("tree.count", { count: rows.length })}</p>
      <ul className="reg-list">
        {rows.slice(0, 300).map((r) => (
          <li key={r.id}>
            <Link to={"/trees/" + r.id}>{r.tag} · {r.species}</Link>
            <b>{t("tree.status." + r.status)}{r.status === "alive" ? " · " + t("tree.cond." + r.condition) : " · " + r.status_on}</b>
            <span>{r.site_code} · {r.area_code}{r.location_note ? " · " + r.location_note : ""} · {r.cohort_code}{r.replaces_tag ? " · " + t("tree.replaces", { tag: r.replaces_tag }) : ""}</span>
            <span>{r.last_inspected_on ? t("tree.inspectedOn", { on: r.last_inspected_on }) : t("tree.notInspected")}{r.removal_state ? " · " + t("tree.removal." + r.removal_state) : ""}</span>
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => setAll((v) => !v)}>{all ? t("tree.showAlive") : t("tree.showAll")}</button>
      {wide && <button className="btn" onClick={() => api.download("/trees", { status: "all", export: true }).then((b) => saveBlob(b, "tree-register.csv")).catch((e) => list.setError(e.message))}>{t("reg.export")}</button>}
      {wide && (
        <section>
          <h2>{t("tree.reconciliation")}</h2>
          <p>{t("tree.reconciliationHelp")}</p>
          <SaveForm label={t("tree.showReconciliation")} keep testId="reconciliation-form" onSave={async () => setRec(await api.get("/trees/reconciliation/" + site, { start: period.start, end: period.end }))}>
            <PeriodFields {...period} />
          </SaveForm>
          {rec && (
            <div data-testid="reconciliation">
              <div className="reg-scroll">
                <table className="reg-table">
                  <tbody>
                    <tr><th>{t("tree.opening")}</th><td>{rec.stock.opening}</td></tr>
                    <tr><td>+ {t("tree.planted")}</td><td>{rec.stock.planted}</td></tr>
                    <tr><td>+ {t("tree.replacementsPlanted")}</td><td>{rec.stock.replacements}</td></tr>
                    <tr><td>+ {t("tree.registeredExisting")}</td><td>{rec.stock.registered}</td></tr>
                    <tr><td>− {t("tree.deaths")}</td><td>{rec.stock.deaths}</td></tr>
                    <tr><td>− {t("tree.removals")}</td><td>{rec.stock.removals}</td></tr>
                    <tr><td>− {t("tree.transfers")}</td><td>{rec.stock.transfers}</td></tr>
                    <tr><th>{t("tree.closing")}</th><td data-testid="closing-stock">{rec.stock.closing}</td></tr>
                  </tbody>
                </table>
              </div>
              <h3>{t("tree.survival")}</h3>
              <p>{t("tree.survivalHelp")}</p>
              <div className="reg-scroll">
                <table className="reg-table">
                  <thead><tr><th>{t("tree.cohort")}</th><th>{t("tree.planted")}</th><th>{t("tree.alive")}</th><th>{t("tree.lost")}</th><th>{t("tree.survivalRate")}</th><th>{t("tree.replacementsPlanted")}</th><th>{t("tree.inspected")}</th></tr></thead>
                  <tbody>
                    {rec.cohorts.map((k) => (
                      <tr key={k.id} data-testid={"cohort-" + k.code}>
                        <td>{k.code} · {t("tree.kind." + k.kind)}{k.planted_on ? " · " + k.planted_on : ""}</td>
                        <td>{k.planted}</td><td>{k.alive}</td><td>{k.dead + k.removed + k.transferred}</td>
                        <td>{k.survival == null ? "—" : Number(k.survival) + "%"}</td>
                        <td>{k.kind === "replacement" ? "—" : k.replacements_planted}</td>
                        <td>{k.inspected}{k.last_inspected_on ? " · " + k.last_inspected_on : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <button className="btn" onClick={() => api.download("/trees/reconciliation/" + site, { start: period.start, end: period.end, export: true }).then((b) => saveBlob(b, "tree-survival.csv")).catch((e) => list.setError(e.message))}>{t("reg.export")}</button>
            </div>
          )}
        </section>
      )}
      {officer && setup.data && (
        <>
          <section>
            <h2>{t("tree.addCohort")}</h2>
            <p>{t("tree.cohortHelp")}</p>
            <SaveForm label={t("common.save")} primary={false} testId="cohort-form" onSave={async (f) => { await api.post("/trees/cohorts", { siteId: site, code: str(f, "code"), name: str(f, "name"), kind: str(f, "kind"), plantedOn: str(f, "on") || null }); reload(); }}>
              <div className="reg-fields">
                <label>{t("tree.cohortCode")}<input name="code" required pattern="[A-Za-z0-9-]{2,24}" /></label>
                <label>{t("tree.cohortName")}<input name="name" required /></label>
                <label>{t("tree.cohortKind")}<select name="kind" defaultValue="planting"><option value="planting">{t("tree.kind.planting")}</option><option value="existing">{t("tree.kind.existing")}</option></select></label>
                <label>{t("tree.plantedOn")}<input name="on" type="date" max={localToday()} /></label>
              </div>
            </SaveForm>
          </section>
          <section>
            <h2>{t("tree.add")}</h2>
            <SaveForm label={t("common.save")} primary={false} testId="tree-form" onSave={async (f) => { await api.post("/trees", { ...(await treeBody(f)), siteId: site, cohortId: str(f, "cohort") }); reload(); }}>
              <label>{t("tree.cohort")}<select name="cohort" required defaultValue=""><option value="" />{setup.data.cohorts.filter((k) => k.kind !== "replacement").map((k) => <option key={k.id} value={k.id}>{k.code} · {k.name}</option>)}</select></label>
              <TreeFields areas={setup.data.areas} />
            </SaveForm>
          </section>
          <section>
            <h2>{t("tree.import")}</h2>
            <p>{t("tree.importHelp")}</p>
            <SaveForm label={t("tree.importSave")} primary={false} testId="import-form" onSave={async (f) => {
              const rows = str(f, "rows").split("\n").map((l) => l.split(",").map((x) => x.trim())).filter((c) => c[0]).map((c) => ({ tag: c[0], species: c[1] || "", areaCode: c[2] || "", locationNote: c[3] || "" }));
              await api.post("/trees/import", { siteId: site, cohortId: str(f, "cohort"), registeredOn: str(f, "on"), rows });
              reload();
            }}>
              <div className="reg-fields">
                <label>{t("tree.cohort")}<select name="cohort" required defaultValue=""><option value="" />{setup.data.cohorts.filter((k) => k.kind !== "replacement").map((k) => <option key={k.id} value={k.id}>{k.code} · {k.name}</option>)}</select></label>
                <label>{t("tree.plantedOn")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
              </div>
              <label>{t("tree.importRows")}<textarea name="rows" required rows={5} placeholder={"T-001, Neem, " + (setup.data.areas[0]?.code || "AREA") + ", Gate 2 verge"} /></label>
            </SaveForm>
          </section>
        </>
      )}
    </main>
  );
}

function TreePage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Tree>("/trees/" + id), [api, id]);
  const x = res.data;
  const setup = useLoad(() => (x && (x.canManage || x.canReplace) ? api.get<Setup>("/trees/setup/" + x.site_id) : Promise.resolve(null)), [api, x?.site_id, x?.canManage, x?.canReplace]);
  const [leave, setLeave] = useState("death");
  if (!x) return <main className="page sw-register"><h1>{t("nav.trees")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/trees/" + x.id;
  const post = async (path: string, body: object) => { await api.post(url + path, { clientId: uuid(), ...body }); res.reload(); };
  const photo = (event: number | null, name: string) => api.download(url + "/photo", event ? { event } : undefined).then((b) => saveBlob(b, name)).catch((e) => res.setError(e.message));
  const today = <label>{t("env.date")}<input name="on" type="date" required min={x.registered_on} max={localToday()} defaultValue={localToday()} /></label>;
  return (
    <main className="page sw-register">
      <Link to="/trees">{t("nav.trees")}</Link>
      <h1>{x.tag} · {x.species}</h1>
      <p>
        <b data-testid="tree-status">{t("tree.status." + x.status)}</b>{x.status_on ? " · " + x.status_on : " · " + t("tree.cond." + x.condition)} · {x.site_code} · {x.area_code} {pick(x.area_name)}{x.location_note ? " · " + x.location_note : ""}
        <br />
        {t("tree.cohort")}: <b>{x.cohort_code}</b> {x.cohort_name} · {t("tree.kind." + x.cohort_kind)} · {t("tree.plantedOn")} {x.registered_on}{x.age_years != null ? " · " + t("tree.age") + " " + Number(x.age_years) : ""}{x.responsible ? " · " + x.responsible : ""}
        {x.replaces && <><br />{t("tree.replacesTree")} <Link to={"/trees/" + x.replaces.id}>{x.replaces.tag}</Link> ({t("tree.status." + x.replaces.status)} {x.replaces.status_on})</>}
        {x.replacedBy && <><br />{t("tree.replacedBy")} <Link to={"/trees/" + x.replacedBy.id}>{x.replacedBy.tag}</Link> ({x.replacedBy.registered_on}). {t("tree.replacedNote")}</>}
        {x.removal_state && <><br /><b>{t("tree.removal." + x.removal_state)}</b></>}
      </p>
      {x.photo_name && <button className="btn" onClick={() => photo(null, x.photo_name!)}>{t("tree.photo")}</button>}
      {res.error && <p role="alert">{res.error}</p>}
      {x.canCare && (
        <section>
          <h2>{t("tree.care")}</h2>
          <SaveForm label={t("common.save")} testId="care-form" onSave={async (f) => { const p = f.get("photo") as File | null; await post("/events", { kind: str(f, "kind"), onDate: str(f, "on"), condition: str(f, "condition") || null, note: str(f, "note"), photo: p && p.size ? await readFile(p) : null }); }}>
            <div className="reg-fields">
              <label>{t("tree.careKind")}<select name="kind" defaultValue="inspection">{["inspection", "watering", "maintenance", "damage", "disease"].map((k) => <option key={k} value={k}>{t("tree.event." + k)}</option>)}</select></label>
              {today}
              <Condition />
              <label>{t("env.note")}<input name="note" /></label>
              <label>{t("tree.photo")}<input name="photo" type="file" accept={PHOTO} /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {x.canManage && setup.data && (
        <section>
          <h2>{t("tree.manage")}</h2>
          <SaveForm label={t("tree.relocate")} primary={false} testId="relocate-form" onSave={(f) => post("/relocate", { onDate: str(f, "on"), toAreaId: str(f, "area"), locationNote: str(f, "location"), note: str(f, "note") })}>
            <div className="reg-fields">
              <label>{t("tree.toArea")}<select name="area" required defaultValue=""><option value="" />{setup.data.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}</select></label>
              <label>{t("tree.location")}<input name="location" /></label>
              {today}
              <label>{t("sus.reason")}<input name="note" required /></label>
            </div>
          </SaveForm>
          <SaveForm label={t("tree.leaveSave")} primary={false} testId="leave-form" onSave={(f) => post(leave === "death" ? "/death" : leave === "removed" ? "/removed" : "/transfer", { onDate: str(f, "on"), note: str(f, "note") })}>
            <div className="reg-fields">
              <label>{t("tree.leaveKind")}
                <select name="leave" value={leave} onChange={(e) => setLeave(e.target.value)}>
                  <option value="death">{t("tree.event.death")}</option>
                  {x.removal_state === "approved" && <option value="removed">{t("tree.event.removed")}</option>}
                  <option value="transfer">{t("tree.event.transferred")}</option>
                </select>
              </label>
              {today}
              <label>{t("tree.leaveNote")}<input name="note" required /></label>
            </div>
          </SaveForm>
          {!x.removal_state && (
            <SaveForm label={t("tree.requestRemoval")} primary={false} testId="removal-form" onSave={(f) => post("/removal", { reason: str(f, "reason") })}>
              <label>{t("tree.removalReason")}<input name="reason" required /></label>
            </SaveForm>
          )}
        </section>
      )}
      {x.canDecideRemoval && (
        <section>
          <h2>{t("tree.decideRemoval")}</h2>
          <SaveForm label={t("common.save")} testId="removal-decision-form" onSave={(f) => post("/removal/decide", { approve: str(f, "decision") === "approve", note: str(f, "note") })}>
            <div className="reg-fields">
              <label>{t("moc.decision")}<select name="decision" defaultValue="approve"><option value="approve">{t("tree.approveRemoval")}</option><option value="refuse">{t("tree.refuseRemoval")}</option></select></label>
              <label>{t("sus.reason")}<input name="note" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {x.canReplace && setup.data && (
        <section>
          <h2>{t("tree.replacement")}</h2>
          <p>{t("tree.replacementHelp")}</p>
          <SaveForm label={t("tree.replacementSave")} testId="replacement-form" onSave={async (f) => { await api.post(url + "/replacement", await treeBody(f)); res.reload(); }}>
            <TreeFields areas={setup.data.areas} min={x.status_on || undefined} />
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("tree.history")}</h2>
        <ul className="reg-list">
          {x.events.map((e) => (
            <li key={e.id}>
              <b>{e.on_date} · {t("tree.event." + e.kind)}{e.condition ? " · " + t("tree.cond." + e.condition) : ""}</b>
              <span>{[e.from_area && e.to_area ? e.from_area + " → " + e.to_area : "", e.note, e.actor, when(e.at)].filter(Boolean).join(" · ")}</span>
              {e.photo_name && <button className="btn" onClick={() => photo(e.id, e.photo_name!)}>{t("tree.photo")}</button>}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
