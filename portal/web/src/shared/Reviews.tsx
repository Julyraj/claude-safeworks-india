/* Management reviews (inputs from the records, decisions with owners) and the gap review for a new standard edition. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { SaveForm, lastMonth, str, useLoad, uuid, when, type Person } from "./envKit";
import type { Me } from "./types";
import "./registers.css";

type ReviewRow = { id: string; case_no: string; site_id: string; site_code: string; period_from: string; period_to: string; held_on: string; status: string; chair: string; decisions: number; open_decisions: number };
type Inputs = {
  period: { from: string; to: string };
  workerFeedback: { reportsByType: Record<string, number>; anonymousReports: number; closedWithFeedbackToReporter: number };
  incidents: { byClass: Record<string, number>; highPotential: number; openInvestigations: number };
  environment: { resultsValidated: number; exceptions: { case_no: string; kind: string; status: string; resample_passed: boolean }[] };
  fire: { impairments: number; open: number };
  approvals: { renewalsPending: number };
  audits: { held: { case_no: string; title: string; status: string }[]; findings: { ref: string; kind: string; status: string; reference: string; clause_ref: string }[] };
  actions: { open: number; overdue: number; verified_in_period: number; failed_verification: number };
  controls: { applicable: number; current: number };
  earlierDecisions: { id: string; case_no: string; decision: string; due_on: string; owner: string; overdue: boolean }[];
  notRecordedHere: string[];
};
type Decision = { id: string; decision: string; owner: string; due_on: string; done_at: string | null; follow_up: string; canFollowUp: boolean };
type Review = Omit<ReviewRow, "decisions"> & {
  revision: number; attendees: string; resource_needs: string; approved_at: string | null; inputs: Inputs;
  decisions: Decision[];
  canEdit: boolean; canApprove: boolean; people?: Person[];
};
const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);
const today = () => {
  const d = new Date();
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
};

export default function Reviews({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <ReviewPage api={api} id={id} /> : <ReviewList api={api} />;
}

function ReviewList({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ reviews: ReviewRow[]; officerSites: string[]; people: Record<string, Person[]> }>("/management-reviews"), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const mySites = (me.data?.sites || []).filter((s) => list.data?.officerSites.includes(s.id));
  const [site, setSite] = useState("");
  const month = lastMonth();
  const last = new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0).getDate();
  return (
    <main className="page sw-register">
      <h1>{t("nav.reviews")}</h1>
      <p>{t("mrv.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      {list.data && !list.data.reviews.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {list.data?.reviews.map((r) => (
          <li key={r.id}>
            <Link to={"/management-reviews/" + r.id}>{r.case_no}</Link>
            <b>{t("mrv.status." + r.status)}</b>
            <span>{r.site_code} · {r.period_from} – {r.period_to} · {t("mrv.heldOn")} {r.held_on} · {r.chair}</span>
            <span>{t("mrv.decisionCount", { count: r.decisions, open: r.open_decisions })}</span>
          </li>
        ))}
      </ul>
      {mySites.length > 0 && (
        <section>
          <h2>{t("mrv.new")}</h2>
          <p>{t("mrv.newHelp")}</p>
          <SaveForm
            label={t("mrv.newSave")}
            testId="review-form"
            onSave={async (f) => {
              await api.post("/management-reviews", { clientId: uuid(), siteId: str(f, "site"), periodFrom: str(f, "from"), periodTo: str(f, "to"), heldOn: str(f, "held"), chairId: str(f, "chair"), attendees: str(f, "attendees") });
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
              <label>{t("mrv.from")}<input name="from" type="date" required defaultValue={month + "-01"} /></label>
              <label>{t("mrv.to")}<input name="to" type="date" required max={today()} defaultValue={month + "-" + String(last).padStart(2, "0")} /></label>
              <label>{t("mrv.heldOn")}<input name="held" type="date" required max={today()} defaultValue={today()} /></label>
              <label>{t("mrv.chair")}
                <select name="chair" required defaultValue="">
                  <option value="" />
                  {(list.data?.people[site] || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("mrv.attendees")}<textarea name="attendees" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
    </main>
  );
}

function ReviewPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Review>("/management-reviews/" + id), [api, id]);
  const r = res.data;
  if (!r) return <main className="page sw-register"><h1>{t("nav.reviews")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/management-reviews/" + r.id;
  const i = r.inputs;
  const decisions = r.decisions;
  const pairs = (o: Record<string, number>, prefix: string) => Object.entries(o).map(([k, n]) => t(prefix + k) + " " + n).join(" · ") || "0";
  return (
    <main className="page sw-register">
      <Link to="/management-reviews">{t("nav.reviews")}</Link>
      <div className="reg-print">
        <h1>{r.case_no}</h1>
        <p>
          <b data-testid="review-status">{t("mrv.status." + r.status)}</b> · {r.site_code} · {r.period_from} – {r.period_to}
          <br />
          {t("mrv.heldOn")} {r.held_on} · {t("mrv.chair")}: {r.chair}
          <br />
          {t("mrv.attendees")}: {r.attendees}
        </p>
        <p>{r.status === "approved" ? t("mrv.frozen", { at: when(r.approved_at) }) : t("mrv.live")}</p>
        <h2>{t("mrv.inputs")}</h2>
        <div className="reg-scroll">
          <table className="reg-table">
            <tbody>
              <tr><th>{t("mrv.in.feedback")}</th><td>{pairs(i.workerFeedback.reportsByType, "type.")} · {t("mrv.in.anonymous")} {i.workerFeedback.anonymousReports} · {t("mrv.in.fedBack")} {i.workerFeedback.closedWithFeedbackToReporter}</td></tr>
              <tr><th>{t("mrv.in.incidents")}</th><td>{sum(i.incidents.byClass)} · {t("mrv.in.highPotential")} {i.incidents.highPotential} · {t("mrv.in.openInvestigations")} {i.incidents.openInvestigations}</td></tr>
              <tr><th>{t("mrv.in.environment")}</th><td>{t("mrv.in.results")} {i.environment.resultsValidated} · {t("mrv.in.exceptions")} {i.environment.exceptions.length}{i.environment.exceptions.length ? ": " + i.environment.exceptions.map((x) => x.case_no + " (" + t("env.kind." + x.kind) + ", " + t("env.status." + x.status) + ")").join("; ") : ""}</td></tr>
              <tr><th>{t("mrv.in.fire")}</th><td>{i.fire.impairments} · {t("mrv.in.stillOpen")} {i.fire.open} · {t("mrv.in.renewals")} {i.approvals.renewalsPending}</td></tr>
              <tr><th>{t("mrv.in.audits")}</th><td>{i.audits.held.map((a) => a.case_no).join(", ") || "0"} · {t("aud.findings")} {i.audits.findings.length}{i.audits.findings.length ? ": " + i.audits.findings.map((f) => f.ref + " (" + t("aud.kind." + f.kind) + ", " + t("aud.fstatus." + f.status) + ")").join("; ") : ""}</td></tr>
              <tr><th>{t("mrv.in.actions")}</th><td>{t("mrv.in.open")} {i.actions.open} · {t("mrv.in.overdue")} {i.actions.overdue} · {t("mrv.in.verified")} {i.actions.verified_in_period} · {t("mrv.in.failed")} {i.actions.failed_verification}</td></tr>
              <tr><th>{t("mrv.in.controls")}</th><td>{t("ims.metric", { current: i.controls.current, applicable: i.controls.applicable })}</td></tr>
              <tr><th>{t("mrv.in.earlier")}</th><td>{i.earlierDecisions.length ? i.earlierDecisions.map((d) => d.case_no + ": " + d.decision + " (" + d.owner + ", " + d.due_on + (d.overdue ? ", " + t("fire.overdue") : "") + ")").join("; ") : t("mrv.in.none")}</td></tr>
              <tr><th>{t("mrv.in.notHere")}</th><td>{t("mrv.in.notHereList")}</td></tr>
            </tbody>
          </table>
        </div>
        <h2>{t("mrv.resources")}</h2>
        <p>{r.resource_needs || "—"}</p>
        <h2>{t("mrv.decisions")}</h2>
        {!decisions.length && <p>{t("mrv.noDecisions")}</p>}
        <ul className="reg-list">
          {decisions.map((d) => (
            <li key={d.id}>
              <b>{d.decision}</b>
              <span>{d.owner} · {t("rnw.due")} {d.due_on}</span>
              <span>{d.done_at ? t("mrv.followedUp", { at: when(d.done_at) }) + " · " + d.follow_up : t("mrv.open")}</span>
              {d.canFollowUp && (
                <SaveForm label={t("mrv.recordFollowUp")} primary={false} testId="followup-form" onSave={async (f) => { await api.post("/management-reviews/decisions/" + d.id + "/done", { followUp: str(f, "followUp") }); res.reload(); }}>
                  <label>{t("mrv.followUp")}<input name="followUp" required /></label>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </div>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {r.canEdit && r.people && (
        <section>
          <h2>{t("mrv.addDecision")}</h2>
          <SaveForm label={t("mrv.addDecision")} testId="decision-form" onSave={async (f) => { await api.post(url + "/decisions", { revision: r.revision, decision: str(f, "decision"), ownerUserId: str(f, "owner"), dueOn: str(f, "due") }); res.reload(); }}>
            <div className="reg-fields">
              <label>{t("mrv.decision")}<textarea name="decision" required /></label>
              <label>{t("env.owner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {r.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("rnw.due")}<input name="due" type="date" required min={r.held_on} /></label>
            </div>
          </SaveForm>
          <SaveForm label={t("mrv.saveResources")} primary={false} keep testId="needs-form" onSave={async (f) => { await api.post(url + "/needs", { revision: r.revision, resourceNeeds: str(f, "needs") }); res.reload(); }}>
            <label>{t("mrv.resources")}<textarea name="needs" required defaultValue={r.resource_needs} /></label>
          </SaveForm>
        </section>
      )}
      {r.canApprove && (
        <p>
          {t("mrv.approveHelp")}{" "}
          <button className="btn primary" data-testid="approve-review" onClick={() => api.post(url + "/approve", { revision: r.revision }).then(res.reload, (e) => res.setError(e.message))}>
            {t("mrv.approve")}
          </button>
        </p>
      )}
      <button className="btn" onClick={() => window.print()}>{t("reg.print")}</button>
    </main>
  );
}

/* ------------------------------------------------------------------ gap review for a new edition of a standard */
type GapItem = { id: string; control_id: string | null; clause_ref: string; summary: string; owner: string; due_on: string; outcome: string; note: string; new_control_id: string | null; overdue: boolean; canResolve: boolean };
type Gap = { id: string; case_no: string; site_code: string; status: string; due_on: string; from_reference: string; to_reference: string; items: GapItem[]; canAdd: boolean; canClose: boolean; people?: Person[] };

export function GapReview({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<Gap>("/ims/gap-reviews/" + id), [api, id]);
  const g = res.data;
  if (!g) return <main className="page sw-register"><h1>{t("gap.title")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to="/standards">{t("nav.standards")}</Link>
      <h1>{g.case_no}</h1>
      <p>
        <b data-testid="gap-status">{t("gap.status." + g.status)}</b> · {g.site_code}
        <br />
        {t("gap.fromTo", { from: g.from_reference, to: g.to_reference })} · {t("rnw.due")} {g.due_on}
      </p>
      <p>{t("gap.help")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      <ul className="reg-list">
        {g.items.map((i) => (
          <li key={i.id}>
            <b>{i.clause_ref}</b>
            <span>{i.summary}</span>
            <span>{i.owner} · {t("rnw.due")} {i.due_on}{i.overdue ? " · " + t("fire.overdue") : ""}</span>
            <span>
              <b>{t("gap.outcome." + i.outcome)}</b>{i.note ? " · " + i.note : ""}{" "}
              {i.new_control_id && <Link to={"/standards/controls/" + i.new_control_id}>{t("gap.newControl")}</Link>}
            </span>
            {i.canResolve && (
              <SaveForm
                label={t("gap.decide")}
                primary={false}
                testId={"gap-" + i.clause_ref}
                onSave={async (f) => {
                  await api.post("/ims/gap-reviews/items/" + i.id + "/resolve", { outcome: str(f, "outcome"), note: str(f, "note"), clauseRef: str(f, "clause"), control: str(f, "control") });
                  res.reload();
                }}
              >
                <div className="reg-fields">
                  <label>{t("gap.outcomeOf")}
                    <select name="outcome" required defaultValue="">
                      <option value="" />
                      {i.control_id && <option value="carried_over">{t("gap.outcome.carried_over")}</option>}
                      <option value="revised">{i.control_id ? t("gap.outcome.revised") : t("gap.outcome.new_control")}</option>
                      <option value="not_applicable">{t("gap.outcome.not_applicable")}</option>
                    </select>
                  </label>
                  <label>{t("gap.newClause")}<input name="clause" /></label>
                  <label>{t("gap.newWording")}<textarea name="control" /></label>
                  <label>{t("gap.note")}<input name="note" required /></label>
                </div>
              </SaveForm>
            )}
          </li>
        ))}
      </ul>
      {g.canAdd && g.people && (
        <section>
          <h2>{t("gap.addLine")}</h2>
          <SaveForm label={t("gap.addLine")} primary={false} testId="gap-add-form" onSave={async (f) => { await api.post("/ims/gap-reviews/" + g.id + "/items", { clauseRef: str(f, "clause"), summary: str(f, "summary"), ownerUserId: str(f, "owner"), dueOn: str(f, "due") }); res.reload(); }}>
            <p>{t("gap.addHelp")}</p>
            <div className="reg-fields">
              <label>{t("ims.clause")}<input name="clause" required /></label>
              <label>{t("ims.summary")}<input name="summary" required maxLength={400} /></label>
              <label>{t("env.owner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {g.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("rnw.due")}<input name="due" type="date" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {g.canClose && (
        <button className="btn primary" data-testid="close-gap" onClick={() => api.post("/ims/gap-reviews/" + g.id + "/close").then(res.reload, (e) => res.setError(e.message))}>
          {t("gap.close")}
        </button>
      )}
    </main>
  );
}
