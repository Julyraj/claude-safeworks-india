/* Management of change: propose, review topic by topic, decide. A new chemical cannot arrive before approval. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { saveBlob } from "./Investigations";
import { HAZARDS } from "./Chemicals";
import { SaveForm, localToday, str, useLoad, uuid, when, type Person } from "./envKit";
import type { I18n, Me } from "./types";
import "./registers.css";

type Row = { id: string; case_no: string; site_code: string; kind: string; title: string; target_on: string; status: string; proposer: string; reviews: number; pending: number; waits_for_me: boolean };
type Review = { id: string; topic: string; reviewer: string; due_on: string; outcome: string; note: string; decided_at: string | null; overdue: boolean; canDecide: boolean };
type Change = Omit<Row, "reviews"> & {
  revision: number; description: string; decision_note: string; decided_at: string | null; reviews: Review[];
  chemical?: { id: string; code: string; name: string; supplier: string; hazard_classes: string[]; unit: string; status: string; sds: { revision: number } | null; sdsRecorded: number | null };
  planned_area?: { code: string; name_i18n: I18n };
  storageConflicts?: { code: string; name: string; rule_ref: string }[];
  context: { conditions: { id: string; reference_no: string; condition_no: string; summary: string }[]; permitCategories: { category: string; title: string }[]; skills: string[]; emergencyRevision: number | null };
  canApprove: boolean; canReject: boolean;
};
type Setup = { areas: { id: string; code: string; name_i18n: I18n }[]; people: Person[] };
const KINDS = ["chemical", "equipment", "process", "contractor", "plant_modification"];
const CHEMICAL_TOPICS = ["sds", "storage", "competence", "emergency_response", "environmental_conditions"];
const OTHER_TOPICS = ["permits", "risk_assessment"];

export default function Changes({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <ChangePage api={api} id={id} /> : <ChangeList api={api} />;
}

function ChangeList({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [all, setAll] = useState(false);
  const list = useLoad(() => api.get<{ changes: Row[]; proposerSites: string[] }>("/changes", { status: all ? "all" : "open" }), [api, all]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const mySites = (me.data?.sites || []).filter((s) => list.data?.proposerSites.includes(s.id));
  const [site, setSite] = useState("");
  const [kind, setKind] = useState("chemical");
  const setup = useLoad(() => (site ? api.get<Setup>("/changes/setup/" + site) : Promise.resolve(null)), [api, site]);
  const topics = kind === "chemical" ? CHEMICAL_TOPICS.concat(OTHER_TOPICS) : CHEMICAL_TOPICS.slice(1).concat(OTHER_TOPICS);
  return (
    <main className="page sw-register">
      <h1>{t("nav.changes")}</h1>
      <p>{t("moc.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && !list.data.changes.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {list.data?.changes.map((c) => (
          <li key={c.id}>
            <Link to={"/changes/" + c.id}>{c.case_no}</Link>
            <b>{t("moc.status." + c.status)}</b>
            <span>{c.site_code} · {t("moc.kind." + c.kind)} · {c.title}</span>
            <span>{t("moc.target")} {c.target_on} · {c.proposer} · {t("moc.reviewsLeft", { pending: c.pending, reviews: c.reviews })}{c.waits_for_me ? " · " + t("moc.waitsForMe") : ""}</span>
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => setAll((v) => !v)}>{all ? t("fire.showOpen") : t("fire.showAll")}</button>
      {mySites.length > 0 && (
        <>
          <button className="btn" onClick={() => api.download("/changes", { status: "all", export: true }).then((b) => saveBlob(b, "change-requests.csv")).catch((e) => list.setError(e.message))}>{t("reg.export")}</button>
          <section>
            <h2>{t("moc.propose")}</h2>
            <p>{t("moc.proposeHelp")}</p>
            <SaveForm
              label={t("moc.proposeSave")}
              testId="change-form"
              onSave={async (f) => {
                const reviews = topics.filter((x) => str(f, "reviewer-" + x)).map((x) => ({ topic: x, reviewerUserId: str(f, "reviewer-" + x), dueOn: str(f, "due") }));
                await api.post("/changes", {
                  clientId: uuid(), siteId: site, kind, title: str(f, "title"), description: str(f, "description"), targetOn: str(f, "target"), reviews,
                  chemical: kind === "chemical" ? { code: str(f, "code"), name: str(f, "name"), casNo: str(f, "cas"), supplier: str(f, "supplier"), unit: str(f, "unit"), plannedAreaId: str(f, "area"), hazardClasses: f.getAll("hazard").map(String) } : null,
                });
                list.reload();
              }}
            >
              <div className="reg-fields">
                <label>{t("env.site")}
                  <select name="site" required value={site} onChange={(e) => setSite(e.target.value)}>
                    <option value="" />
                    {mySites.map((s) => <option key={s.id} value={s.id}>{s.code}</option>)}
                  </select>
                </label>
                <label>{t("moc.kindOf")}
                  <select name="kind" value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k} value={k}>{t("moc.kind." + k)}</option>)}</select>
                </label>
                <label>{t("moc.title")}<input name="title" required /></label>
                <label>{t("moc.target")}<input name="target" type="date" required min={localToday()} /></label>
                <label>{t("moc.reviewsDue")}<input name="due" type="date" required min={localToday()} /></label>
                <label>{t("moc.description")}<textarea name="description" required /></label>
              </div>
              {kind === "chemical" && (
                <>
                  <h3>{t("moc.newChemical")}</h3>
                  <div className="reg-fields">
                    <label>{t("chem.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
                    <label>{t("chem.name")}<input name="name" required /></label>
                    <label>{t("chem.cas")}<input name="cas" /></label>
                    <label>{t("chem.supplier")}<input name="supplier" /></label>
                    <label>{t("chem.unit")}<select name="unit" required defaultValue="kg"><option value="kg">kg</option><option value="L">L</option></select></label>
                    <label>{t("moc.plannedArea")}
                      <select name="area" required defaultValue="">
                        <option value="" />
                        {setup.data?.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}
                      </select>
                    </label>
                  </div>
                  <fieldset className="reg-fields">
                    <legend>{t("chem.hazards")}</legend>
                    {HAZARDS.map((h) => <label key={h} style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" name="hazard" value={h} /> {t("chem.hz." + h)}</label>)}
                  </fieldset>
                </>
              )}
              <h3>{t("moc.reviewers")}</h3>
              <p>{kind === "chemical" ? t("moc.reviewersChemical") : t("moc.reviewersOther")}</p>
              <div className="reg-fields">
                {topics.map((x) => (
                  <label key={x}>{t("moc.topic." + x)}
                    <select name={"reviewer-" + x} required={kind === "chemical" && CHEMICAL_TOPICS.includes(x)} defaultValue="">
                      <option value="" />
                      {setup.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                ))}
              </div>
            </SaveForm>
          </section>
        </>
      )}
    </main>
  );
}

function ChangePage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Change>("/changes/" + id), [api, id]);
  const c = res.data;
  if (!c) return <main className="page sw-register"><h1>{t("nav.changes")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/changes/" + c.id;
  const x = c.context;
  return (
    <main className="page sw-register">
      <Link to="/changes">{t("nav.changes")}</Link>
      <h1>{c.case_no}</h1>
      <p>
        <b data-testid="change-status">{t("moc.status." + c.status)}</b> · {c.site_code} · {t("moc.kind." + c.kind)} · {t("moc.target")} {c.target_on}
        <br />
        <b>{c.title}</b> · {c.proposer}
        <br />
        {c.description}
      </p>
      {c.decided_at && <p>{when(c.decided_at)} · {c.decision_note}</p>}
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {c.chemical && (
        <section>
          <h2>{t("moc.newChemical")}</h2>
          <p>
            <Link to={"/chemicals/" + c.chemical.id}>{c.chemical.name} ({c.chemical.code})</Link> · {t("chem.status." + c.chemical.status)}
            <br />
            <b>{c.chemical.hazard_classes.map((h) => t("chem.hz." + h)).join(", ") || t("chem.noHazard")}</b>
            <br />
            {t("chem.sds")}: {c.chemical.sds ? t("chem.sdsApproved", { rev: c.chemical.sds.revision }) : c.chemical.sdsRecorded ? t("chem.sdsWaiting") : t("chem.noSds")}
            <br />
            {t("moc.plannedArea")}: {c.planned_area ? c.planned_area.code + " " + pick(c.planned_area.name_i18n) : "—"}
          </p>
          {c.storageConflicts && c.storageConflicts.length > 0 && (
            <p role="alert" data-testid="storage-conflict">
              {t("moc.storageConflict")} {c.storageConflicts.map((k) => k.name + " (" + k.code + "), " + k.rule_ref).join("; ")}
            </p>
          )}
        </section>
      )}
      <section>
        <h2>{t("moc.reviews")}</h2>
        <ul className="reg-list">
          {c.reviews.map((r) => (
            <li key={r.id}>
              <b>{t("moc.topic." + r.topic)}</b>
              <span>{r.reviewer} · {t("rnw.due")} {r.due_on}{r.overdue ? " · " + t("fire.overdue") : ""}</span>
              <span><b>{t("moc.outcome." + r.outcome)}</b>{r.note ? " · " + r.note : ""}</span>
              {r.canDecide && (
                <SaveForm label={t("moc.saveReview")} primary={false} testId={"review-" + r.topic} onSave={async (f) => { await api.post(url + "/reviews/" + r.id, { revision: c.revision, outcome: str(f, "outcome"), note: str(f, "note") }); res.reload(); }}>
                  <div className="reg-fields">
                    <label>{t("moc.outcomeOf")}
                      <select name="outcome" required defaultValue="">
                        <option value="" />
                        {["acceptable", "conditions", "not_acceptable"].map((o) => <option key={o} value={o}>{t("moc.outcome." + o)}</option>)}
                      </select>
                    </label>
                    <label>{t("moc.reviewNote")}<textarea name="note" required /></label>
                  </div>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>{t("moc.context")}</h2>
        <p>{t("moc.contextHelp")}</p>
        <p><b>{t("moc.ctx.conditions")}:</b> {x.conditions.length ? x.conditions.map((k) => k.reference_no + " " + k.condition_no + " (" + k.summary + ")").join("; ") : t("common.none")}</p>
        <p><b>{t("moc.ctx.permits")}:</b> {x.permitCategories.length ? x.permitCategories.map((k) => k.title).join("; ") : t("common.none")}</p>
        <p><b>{t("moc.ctx.skills")}:</b> {x.skills.length ? x.skills.join("; ") : t("common.none")}</p>
        <p><b>{t("moc.ctx.emergency")}:</b> {x.emergencyRevision ? t("reg.revision") + " " + x.emergencyRevision : t("common.none")}</p>
      </section>
      {(c.canApprove || c.canReject) && (
        <section>
          <h2>{t("moc.decision")}</h2>
          <p>{t("moc.decisionHelp")}</p>
          <SaveForm
            label={c.canApprove ? t("moc.saveDecision") : t("moc.reject")}
            testId="change-decision-form"
            onSave={async (f) => {
              await api.post(url + (str(f, "decision") === "reject" || !c.canApprove ? "/reject" : "/approve"), { revision: c.revision, note: str(f, "note") });
              res.reload();
            }}
          >
            <div className="reg-fields">
              {c.canApprove && (
                <label>{t("moc.decision")}
                  <select name="decision" defaultValue="approve"><option value="approve">{t("moc.approve")}</option><option value="reject">{t("moc.reject")}</option></select>
                </label>
              )}
              <label>{t("moc.decisionNote")}<textarea name="note" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
    </main>
  );
}
