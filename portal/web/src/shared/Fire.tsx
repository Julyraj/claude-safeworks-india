/* Fire assets and fire-system impairments: what is out of service, the authorised interim measures, the jobs it
   touches, the restoration test and the authorised return to service. */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, nowLocal, str, useLoad, uuid, when, type Person } from "./envKit";
import type { I18n, Me } from "./types";
import "./registers.css";

type Row = {
  id: string; case_no: string; site_id: string; site_code: string; system: string; whole_site: boolean; planned: boolean; status: string;
  started_at: string; expected_restore_at: string | null; returned_at: string | null; interim_measures: string; responsible: string; areas: string | null;
};
type Detail = Omit<Row, "areas"> & {
  reason: string; revision: number; responsible_name: string; reported_name: string; reported_at: string; authorised_name: string | null;
  authorised_at: string | null; authorisation_note: string; restoration_test: string; tested_name: string | null; tested_at: string | null;
  returned_name: string | null; return_note: string; evidence_name: string | null;
  areas: { id: string; code: string; name_i18n: I18n }[];
  assets: { id: string; tag_no: string; asset_class: string; status: string }[];
  permits: { id: string; case_no: string; state: string; category: string; title: string; blocked: boolean; valid_until: string }[];
  events: { kind: string; at: string; body: string; actor: string | null }[];
  canAuthorise: boolean; canTest: boolean; canReturn: boolean;
};
type Setup = {
  areas: { id: string; code: string; name_i18n: I18n }[];
  assets: { id: string; tag_no: string; asset_class: string; status: string }[];
  people: Person[];
};
type Asset = {
  id: string; tag_no: string; asset_class: string; status: string; status_reason: string; next_exam_due: string | null; site_code: string;
  area_code: string | null; overdue: boolean; last_examined: string | null;
};

/** Open impairments at a site, shown where work is planned and issued. Renders nothing when there are none. */
export function ImpairmentBanner({ api, site }: { api: Api; site: string }) {
  const { t } = useI18n();
  const [rows, setRows] = useState<Row[]>([]);
  useEffect(() => {
    let live = true;
    if (site) api.get<{ impairments: Row[] }>("/fire/impairments", { siteId: site, status: "open" }).then((v) => live && setRows(v.impairments), () => live && setRows([]));
    return () => {
      live = false;
    };
  }, [api, site]);
  if (!rows.length) return null;
  return (
    <div role="alert" data-testid="impairment-banner">
      <b>{t("fire.bannerTitle")}</b>
      <ul className="reg-list">
        {rows.map((r) => (
          <li key={r.id}>
            <Link to={"/fire/" + r.id}>{r.case_no}</Link>
            <span>{r.system} · {r.whole_site ? t("fire.wholeSite") : r.areas}</span>
            <span>{t("fire.interim")}: {r.interim_measures}</span>
          </li>
        ))}
      </ul>
      <p>{t("fire.bannerHelp")}</p>
    </div>
  );
}

export default function Fire({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <ImpairmentPage api={api} id={id} /> : <Register api={api} />;
}

function Register({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [closed, setClosed] = useState(false);
  const list = useLoad(() => api.get<{ impairments: Row[]; officerSites: string[] }>("/fire/impairments", { status: closed ? "all" : "open" }), [api, closed]);
  const assets = useLoad(() => api.get<Asset[]>("/fire/assets").catch(() => [] as Asset[]), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const mySites = (me.data?.sites || []).filter((s) => list.data?.officerSites.includes(s.id));
  const [site, setSite] = useState("");
  const [whole, setWhole] = useState(false);
  const setup = useLoad(() => (site ? api.get<Setup>("/fire/setup/" + site) : Promise.resolve(null)), [api, site]);
  return (
    <main className="page sw-register">
      <h1>{t("nav.fire")}</h1>
      <p>{t("fire.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      <section>
        <h2>{closed ? t("fire.all") : t("fire.open")}</h2>
        {list.data && !list.data.impairments.length && <p>{t("fire.none")}</p>}
        <ul className="reg-list">
          {list.data?.impairments.map((r) => (
            <li key={r.id}>
              <Link to={"/fire/" + r.id}>{r.case_no}</Link>
              <b>{t("fire.status." + r.status)}</b>
              <span>{r.site_code} · {r.system} · {r.whole_site ? t("fire.wholeSite") : r.areas}</span>
              <span>{t("fire.since")} {when(r.started_at)}{r.returned_at ? " – " + when(r.returned_at) : r.expected_restore_at ? " · " + t("fire.expected") + " " + when(r.expected_restore_at) : ""} · {r.responsible}</span>
              {r.status !== "closed" && <span>{t("fire.interim")}: {r.interim_measures}</span>}
            </li>
          ))}
        </ul>
        <button className="btn" onClick={() => setClosed((v) => !v)}>{closed ? t("fire.showOpen") : t("fire.showAll")}</button>
        {assets.data && assets.data.length > 0 && (
          <button className="btn" onClick={() => api.download("/fire/impairments", { status: "all", export: true }).then((b) => saveBlob(b, "fire-impairments.csv")).catch((e) => list.setError(e.message))}>
            {t("reg.export")}
          </button>
        )}
      </section>

      {mySites.length > 0 && (
        <section>
          <h2>{t("fire.report")}</h2>
          <p>{t("fire.reportHelp")}</p>
          <SaveForm
            label={t("fire.reportSave")}
            testId="impairment-form"
            onSave={async (f) => {
              const end = str(f, "expected");
              await api.post("/fire/impairments", {
                clientId: uuid(), siteId: str(f, "site"), system: str(f, "system"), wholeSite: whole, areaIds: whole ? [] : f.getAll("area").map(String),
                assetIds: f.getAll("asset").map(String), reason: str(f, "reason"), planned: str(f, "planned") === "yes",
                startedAt: new Date(str(f, "started")).toISOString(), expectedRestoreAt: end ? new Date(end).toISOString() : null,
                interimMeasures: str(f, "interim"), responsibleUserId: str(f, "responsible"),
              });
              setWhole(false);
              list.reload();
              assets.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.site")}
                <select name="site" required value={site} onChange={(e) => setSite(e.target.value)}>
                  <option value="" />
                  {mySites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
                </select>
              </label>
              <label>{t("fire.system")}<input name="system" required maxLength={200} /></label>
              <label>{t("fire.kind")}
                <select name="planned" required defaultValue="">
                  <option value="" />
                  <option value="no">{t("fire.unplanned")}</option>
                  <option value="yes">{t("fire.planned")}</option>
                </select>
              </label>
              <label>{t("fire.started")}<input name="started" type="datetime-local" required defaultValue={nowLocal()} /></label>
              <label>{t("fire.expected")}<input name="expected" type="datetime-local" /></label>
              <label>{t("fire.responsible")}
                <select name="responsible" required defaultValue="">
                  <option value="" />
                  {setup.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("fire.reason")}<textarea name="reason" required /></label>
              <label>{t("fire.interim")}<textarea name="interim" required /></label>
            </div>
            <label style={{ flexDirection: "row", alignItems: "center" }}>
              <input type="checkbox" checked={whole} onChange={(e) => setWhole(e.target.checked)} /> {t("fire.wholeSite")}
            </label>
            {!whole && setup.data && (
              <fieldset className="reg-fields">
                <legend>{t("fire.areas")}</legend>
                {setup.data.areas.map((a) => (
                  <label key={a.id} style={{ flexDirection: "row", alignItems: "center" }}>
                    <input type="checkbox" name="area" value={a.id} /> {a.code} · {pick(a.name_i18n)}
                  </label>
                ))}
              </fieldset>
            )}
            {setup.data && setup.data.assets.length > 0 && (
              <fieldset className="reg-fields">
                <legend>{t("fire.assetsOut")}</legend>
                {setup.data.assets.map((a) => (
                  <label key={a.id} style={{ flexDirection: "row", alignItems: "center" }}>
                    <input type="checkbox" name="asset" value={a.id} /> {a.tag_no} · {t("fire.class." + a.asset_class)}
                  </label>
                ))}
              </fieldset>
            )}
          </SaveForm>
        </section>
      )}

      {assets.data && assets.data.length > 0 && (
        <section>
          <h2>{t("fire.assets")}</h2>
          <p>{t("fire.assetsHelp")}</p>
          <div className="reg-scroll">
            <table className="reg-table">
              <thead><tr><th>{t("fire.tag")}</th><th>{t("fire.type")}</th><th>{t("fire.area")}</th><th>{t("fire.availability")}</th><th>{t("fire.lastExam")}</th><th>{t("fire.nextExam")}</th></tr></thead>
              <tbody>
                {assets.data.map((a) => (
                  <tr key={a.id}>
                    <td><Link to={"/examinations/" + a.id}>{a.site_code} · {a.tag_no}</Link></td>
                    <td>{t("fire.class." + a.asset_class)}</td>
                    <td>{a.area_code || "—"}</td>
                    <td>{t("eq." + a.status)}{a.status_reason ? " · " + a.status_reason : ""}</td>
                    <td>{a.last_examined || "—"}</td>
                    <td>{a.next_exam_due || "—"}{a.overdue ? " · " + t("fire.overdue") : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button className="btn" onClick={() => api.download("/fire/assets", { export: true }).then((b) => saveBlob(b, "fire-assets.csv")).catch((e) => list.setError(e.message))}>
            {t("reg.export")}
          </button>
        </section>
      )}
    </main>
  );
}

function ImpairmentPage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Detail>("/fire/impairments/" + id), [api, id]);
  const d = res.data;
  if (!d) return <main className="page sw-register"><h1>{t("nav.fire")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/fire/impairments/" + d.id;
  return (
    <main className="page sw-register">
      <Link to="/fire">{t("nav.fire")}</Link>
      <h1>{d.case_no}</h1>
      <p>
        <b>{t("fire.status." + d.status)}</b> · {d.site_code} · {d.planned ? t("fire.planned") : t("fire.unplanned")}
        <br />
        <b>{d.system}</b> · {d.whole_site ? t("fire.wholeSite") : d.areas.map((a) => a.code + " " + pick(a.name_i18n)).join(", ")}
        <br />
        {t("fire.since")} {when(d.started_at)}{d.expected_restore_at ? " · " + t("fire.expected") + " " + when(d.expected_restore_at) : ""}
        <br />
        {t("fire.responsible")}: {d.responsible_name} · {t("fire.reportedBy")} {d.reported_name}
      </p>
      <p>{t("fire.reason")}: {d.reason}</p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      <section>
        <h2>{t("fire.interim")}</h2>
        <p style={{ fontSize: "1.1rem" }}>{d.interim_measures}</p>
        <p>{d.authorised_at ? t("fire.authorisedBy", { name: d.authorised_name || "", at: when(d.authorised_at) }) + (d.authorisation_note ? " · " + d.authorisation_note : "") : t("fire.notAuthorised")}</p>
        {d.canAuthorise && (
          <SaveForm label={t("fire.authorise")} testId="authorise-form" onSave={async (f) => { await api.post(url + "/authorise", { revision: d.revision, note: str(f, "note") }); res.reload(); }}>
            <label>{t("fire.authoriseNote")}<textarea name="note" required /></label>
          </SaveForm>
        )}
      </section>
      {d.permits.length > 0 && (
        <section>
          <h2>{t("fire.jobs")}</h2>
          <p>{t("fire.jobsHelp")}</p>
          <ul className="reg-list">
            {d.permits.map((p) => (
              <li key={p.id}>
                <Link to={"/permits/" + p.id}>{p.case_no}</Link>
                <span>{p.title} · {t("ptw." + p.state)}</span>
                <b>{p.blocked ? t("fire.blocked") : t("fire.notBlocked")}</b>
              </li>
            ))}
          </ul>
        </section>
      )}
      {d.assets.length > 0 && (
        <section>
          <h2>{t("fire.assetsOut")}</h2>
          <ul className="reg-list">
            {d.assets.map((a) => <li key={a.id}><Link to={"/examinations/" + a.id}>{a.tag_no}</Link><span>{t("fire.class." + a.asset_class)} · {t("eq." + a.status)}</span></li>)}
          </ul>
        </section>
      )}
      <section>
        <h2>{t("fire.restoration")}</h2>
        {d.tested_at ? (
          <p>
            {d.restoration_test}
            <br />
            {t("fire.testedBy", { name: d.tested_name || "", at: when(d.tested_at) })}{" "}
            {d.evidence_name && (
              <button className="btn" onClick={() => api.download(url + "/evidence").then((b) => saveBlob(b, d.evidence_name!)).catch((e) => res.setError(e.message))}>
                {t("fire.testEvidence")}
              </button>
            )}
          </p>
        ) : (
          <p>{t("fire.notTested")}</p>
        )}
        {d.canTest && (
          <SaveForm
            label={t("fire.saveTest")}
            testId="test-form"
            onSave={async (f) => {
              await api.post(url + "/test", { revision: d.revision, test: str(f, "test"), evidence: await readFile(f.get("evidence") as File) });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("fire.test")}<textarea name="test" required /></label>
              <label>{t("fire.testEvidence")}<input name="evidence" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("fire.return")}</h2>
        <p>{d.returned_at ? t("fire.returnedBy", { name: d.returned_name || "", at: when(d.returned_at) }) + " · " + d.return_note : t("fire.returnHelp")}</p>
        {d.canReturn && (
          <SaveForm label={t("fire.returnSave")} testId="return-form" onSave={async (f) => { await api.post(url + "/return", { revision: d.revision, note: str(f, "note") }); res.reload(); }}>
            <label>{t("fire.returnNote")}<textarea name="note" required /></label>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("reg.timeline")}</h2>
        <ul className="reg-list">
          {d.events.map((e, n) => <li key={n}><b>{t("fire.event." + e.kind)}</b><span>{when(e.at)} · {e.actor || t("common.system")}</span><span>{e.body}</span></li>)}
        </ul>
      </section>
    </main>
  );
}
