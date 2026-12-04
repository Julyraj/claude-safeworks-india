/* Internal audits: the programme, one audit with its sampled controls and findings, the approved report, and a finding. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { saveBlob } from "./Investigations";
import { SaveForm, day, str, useLoad, uuid, when, type Person } from "./envKit";
import type { Me } from "./types";
import "./registers.css";

type Edition = { editionId: string; reference: string };
type AuditRow = { id: string; case_no: string; site_id: string; site_code: string; title: string; planned_on: string; status: string; editions: Edition[]; lead_auditor: string; findings: number; open_findings: number };
type FindingRow = {
  id: string; audit_id: string; audit_case?: string; number: number; kind: string; reference: string; clause_ref: string; requirement: string;
  objective_evidence: string; status: string; owner: string; revision: number; correction: string; cause: string; closure_note: string;
  closed_at: string | null; reopen_count: number; open_actions: number;
};
type Audit = Omit<AuditRow, "findings"> & {
  revision: number; scope: string; criteria: string; team: string; meeting_on: string | null; meeting_attendees: string; meeting_summary: string;
  controls: { control_id: string; reference: string; clause_ref: string; process: string; sampled: string }[];
  findings: FindingRow[]; reports: { revision: number; approved_at: string; approved_by: string }[];
  canStart: boolean; canRecord: boolean; canApprove: boolean; people?: Person[];
};
type Finding = FindingRow & {
  site_id: string; actions: { id: string; case_no: string; title: string; status: string }[];
  canAnswer: boolean; canAssign: boolean; canClose: boolean; canReopen: boolean; people?: Person[];
};
type ControlOption = { id: string; reference: string; clause_ref: string; process: string };
const KINDS = ["major_nonconformity", "minor_nonconformity", "observation", "opportunity"];

export default function Audits({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <AuditPage api={api} id={id} /> : <Programme api={api} />;
}

function Programme({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ audits: AuditRow[]; officerSites: string[] }>("/audits"), [api]);
  const open = useLoad(() => api.get<FindingRow[]>("/audits/findings"), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const mySites = (me.data?.sites || []).filter((s) => list.data?.officerSites.includes(s.id));
  const [site, setSite] = useState("");
  const people = useLoad(() => (site ? api.get<{ people: Person[] }>("/environment/setup/" + site) : Promise.resolve(null)), [api, site]);
  const controls = useLoad(() => (site ? api.get<{ controls: ControlOption[] }>("/ims/sites/" + site) : Promise.resolve(null)), [api, site]);
  return (
    <main className="page sw-register">
      <h1>{t("nav.audits")}</h1>
      <p>{t("aud.intro")}</p>
      {(list.error || open.error) && <p role="alert">{list.error || open.error}</p>}
      <section>
        <h2>{t("aud.openFindings")}</h2>
        {open.data && !open.data.length && <p>{t("aud.noFindings")}</p>}
        <ul className="reg-list">
          {open.data?.map((f) => (
            <li key={f.id}>
              <Link to={"/audits/findings/" + f.id}>{f.audit_case} / {f.number}</Link>
              <b>{t("aud.kind." + f.kind)}</b>
              <span>{f.reference} · {f.clause_ref} · {f.owner} · {t("aud.fstatus." + f.status)}</span>
              <span>{f.requirement}</span>
            </li>
          ))}
        </ul>
        <button className="btn" onClick={() => api.download("/audits/findings", { status: "all", export: true }).then((b) => saveBlob(b, "audit-findings.csv")).catch((e) => open.setError(e.message))}>
          {t("aud.exportFindings")}
        </button>
      </section>
      <section>
        <h2>{t("aud.programme")}</h2>
        {list.data && !list.data.audits.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {list.data?.audits.map((a) => (
            <li key={a.id}>
              <Link to={"/audits/" + a.id}>{a.case_no}</Link>
              <b>{t("aud.status." + a.status)}</b>
              <span>{a.site_code} · {a.title} · {a.planned_on} · {a.lead_auditor}</span>
              <span>{a.editions.map((e) => e.reference).join(", ")} · {t("aud.findingCount", { count: a.findings, open: a.open_findings })}</span>
            </li>
          ))}
        </ul>
        <button className="btn" onClick={() => api.download("/audits", { export: true }).then((b) => saveBlob(b, "audit-programme.csv")).catch((e) => list.setError(e.message))}>
          {t("reg.export")}
        </button>
      </section>
      {mySites.length > 0 && (
        <section>
          <h2>{t("aud.plan")}</h2>
          <p>{t("aud.planHelp")}</p>
          <SaveForm
            label={t("aud.planSave")}
            testId="audit-form"
            onSave={async (f) => {
              await api.post("/audits", {
                clientId: uuid(), siteId: str(f, "site"), title: str(f, "title"), scope: str(f, "scope"), criteria: str(f, "criteria"), plannedOn: str(f, "on"),
                leadAuditorId: str(f, "lead"), team: str(f, "team"), controlIds: f.getAll("control").map(String),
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
              <label>{t("aud.title")}<input name="title" required /></label>
              <label>{t("aud.plannedOn")}<input name="on" type="date" required /></label>
              <label>{t("aud.lead")}
                <select name="lead" required defaultValue="">
                  <option value="" />
                  {people.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("aud.team")}<input name="team" /></label>
              <label>{t("aud.scope")}<textarea name="scope" required /></label>
              <label>{t("aud.criteria")}<textarea name="criteria" required /></label>
            </div>
            {controls.data && (
              <fieldset className="reg-fields">
                <legend>{t("aud.controls")}</legend>
                {!controls.data.controls.length && <p>{t("ims.noControls")}</p>}
                {controls.data.controls.map((k) => (
                  <label key={k.id} style={{ flexDirection: "row", alignItems: "center" }}>
                    <input type="checkbox" name="control" value={k.id} /> {k.reference} · {k.clause_ref} · {k.process}
                  </label>
                ))}
              </fieldset>
            )}
          </SaveForm>
        </section>
      )}
    </main>
  );
}

function FindingLine({ f }: { f: FindingRow }) {
  const { t } = useI18n();
  return (
    <li>
      <Link to={"/audits/findings/" + f.id}>{f.number}. {t("aud.kind." + f.kind)}</Link>
      <span>{f.reference} · {f.clause_ref} · {f.owner} · {t("aud.fstatus." + f.status)}</span>
      <span>{f.requirement}</span>
      <span>{t("aud.evidence")}: {f.objective_evidence}</span>
    </li>
  );
}

function AuditPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Audit>("/audits/" + id), [api, id]);
  const a = res.data;
  if (!a) return <main className="page sw-register"><h1>{t("nav.audits")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/audits/" + a.id;
  const findings = a.findings;
  const act = (path: string, body: object = {}) => api.post(url + path, { revision: a.revision, ...body }).then(res.reload, (e) => res.setError(e.message));
  return (
    <main className="page sw-register">
      <Link to="/audits">{t("nav.audits")}</Link>
      <h1>{a.case_no}</h1>
      <p>
        <b data-testid="audit-status">{t("aud.status." + a.status)}</b> · {a.site_code} · {a.planned_on}
        <br />
        <b>{a.title}</b> · {t("aud.lead")}: {a.lead_auditor}{a.team ? " · " + a.team : ""}
        <br />
        {t("aud.against")}: <span data-testid="audit-editions">{a.editions.map((e) => e.reference).join(", ")}</span>
      </p>
      <p>{t("aud.scope")}: {a.scope}<br />{t("aud.criteria")}: {a.criteria}</p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {a.canStart && <button className="btn primary" data-testid="start-audit" onClick={() => act("/start")}>{t("aud.start")}</button>}

      <section>
        <h2>{t("aud.sampled")}</h2>
        <ul className="reg-list">
          {a.controls.map((k) => (
            <li key={k.control_id}>
              <Link to={"/standards/controls/" + k.control_id}>{k.reference} · {k.clause_ref}</Link>
              <span>{k.process}</span>
              <span>{k.sampled || t("aud.notSampled")}</span>
              {a.canRecord && (
                <SaveForm label={t("aud.saveSample")} primary={false} keep testId={"sample-" + k.clause_ref} onSave={(f) => act("/samples", { controlId: k.control_id, sampled: str(f, "sampled") })}>
                  <label>{t("aud.whatSampled")}<input name="sampled" required defaultValue={k.sampled} /></label>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>{t("aud.findings")}</h2>
        {!findings.length && <p>{t("aud.noFindingsYet")}</p>}
        <ul className="reg-list">{findings.map((f) => <FindingLine key={f.id} f={f} />)}</ul>
        {a.canRecord && a.people && (
          <SaveForm
            label={t("aud.raise")}
            testId="finding-form"
            onSave={(f) => act("/findings", { clientId: uuid(), kind: str(f, "kind"), controlId: str(f, "control"), requirement: str(f, "requirement"), objectiveEvidence: str(f, "evidence"), ownerUserId: str(f, "owner") })}
          >
            <p>{t("aud.raiseHelp")}</p>
            <div className="reg-fields">
              <label>{t("aud.kindOf")}
                <select name="kind" required defaultValue="">
                  <option value="" />
                  {KINDS.map((k) => <option key={k} value={k}>{t("aud.kind." + k)}</option>)}
                </select>
              </label>
              <label>{t("aud.control")}
                <select name="control" required defaultValue="">
                  <option value="" />
                  {a.controls.map((k) => <option key={k.control_id} value={k.control_id}>{k.reference} · {k.clause_ref} · {k.process}</option>)}
                </select>
              </label>
              <label>{t("aud.owner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {a.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("aud.requirement")}<textarea name="requirement" required /></label>
              <label>{t("aud.evidence")}<textarea name="evidence" required /></label>
            </div>
          </SaveForm>
        )}
      </section>

      <section>
        <h2>{t("aud.meeting")}</h2>
        {a.meeting_on ? <p>{a.meeting_on} · {a.meeting_attendees}<br />{a.meeting_summary}</p> : <p>{t("aud.noMeeting")}</p>}
        {a.canRecord && (
          <SaveForm label={t("aud.saveMeeting")} primary={false} keep testId="meeting-form" onSave={(f) => act("/meeting", { meetingOn: str(f, "on"), attendees: str(f, "attendees"), summary: str(f, "summary") })}>
            <div className="reg-fields">
              <label>{t("aud.meetingOn")}<input name="on" type="date" required defaultValue={a.meeting_on || ""} /></label>
              <label>{t("aud.attendees")}<input name="attendees" required defaultValue={a.meeting_attendees} /></label>
              <label>{t("aud.summary")}<textarea name="summary" required defaultValue={a.meeting_summary} /></label>
            </div>
          </SaveForm>
        )}
      </section>

      <section>
        <h2>{t("aud.report")}</h2>
        <p>{t("aud.reportHelp")}</p>
        {a.canApprove && <button className="btn primary" data-testid="approve-report" onClick={() => act("/report")}>{t("aud.approve")}</button>}
        <ul className="reg-list">
          {a.reports.map((r) => (
            <li key={r.revision}>
              <Link to={"/audits/" + a.id + "/report/" + r.revision}>{t("reg.revision")} {r.revision}</Link>
              <span>{t("aud.approvedBy", { name: r.approved_by, at: when(r.approved_at) })}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}

export function AuditReport({ api }: { api: Api }) {
  const { id, revision } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<{ revision: number; approved_at: string; approved_by: string; snapshot: Audit }>("/audits/" + id + "/report/" + revision), [api, id, revision]);
  const r = res.data;
  if (!r) return <main className="page sw-register"><h1>{t("aud.report")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const s = r.snapshot;
  const findings = s.findings;
  return (
    <main className="page sw-register">
      <Link to={"/audits/" + id}>{s.case_no}</Link>
      <div className="reg-print">
        <h1>{t("aud.report")} · {s.case_no}</h1>
        <p>{t("aud.frozen", { rev: r.revision, name: r.approved_by, at: when(r.approved_at) })}</p>
        <p>
          <b>{s.title}</b> · {s.site_code} · {day(s.planned_on)}
          <br />
          {t("aud.lead")}: {s.lead_auditor}{s.team ? " · " + s.team : ""}
          <br />
          {t("aud.against")}: {s.editions.map((e) => e.reference).join(", ")}
        </p>
        <p>{t("aud.scope")}: {s.scope}<br />{t("aud.criteria")}: {s.criteria}</p>
        <h2>{t("aud.sampled")}</h2>
        <ul className="reg-list">{s.controls.map((k) => <li key={k.control_id}><b>{k.reference} · {k.clause_ref}</b><span>{k.process}</span><span>{k.sampled}</span></li>)}</ul>
        <h2>{t("aud.findings")}</h2>
        {!findings.length && <p>{t("aud.noFindingsYet")}</p>}
        <ul className="reg-list">
          {findings.map((f) => (
            <li key={f.id}>
              <b>{f.number}. {t("aud.kind." + f.kind)}</b>
              <span>{f.reference} · {f.clause_ref} · {f.owner} · {t("aud.fstatus." + f.status)}</span>
              <span>{f.requirement}</span>
              <span>{t("aud.evidence")}: {f.objective_evidence}</span>
            </li>
          ))}
        </ul>
        <h2>{t("aud.meeting")}</h2>
        <p>{day(s.meeting_on)} · {s.meeting_attendees}<br />{s.meeting_summary}</p>
      </div>
      <button className="btn" onClick={() => window.print()}>{t("reg.print")}</button>
    </main>
  );
}

export function AuditFinding({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<Finding>("/audits/findings/" + id), [api, id]);
  const f = res.data;
  if (!f) return <main className="page sw-register"><h1>{t("aud.finding")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/audits/findings/" + f.id;
  return (
    <main className="page sw-register">
      <Link to={"/audits/" + f.audit_id}>{f.audit_case}</Link>
      <h1>{f.audit_case} / {f.number}</h1>
      <p>
        <b>{t("aud.kind." + f.kind)}</b> · <span data-testid="finding-status">{t("aud.fstatus." + f.status)}</span>
        <br />
        {f.reference} · {f.clause_ref} · {t("aud.owner")}: {f.owner}{f.reopen_count ? " · " + t("env.reopened", { count: f.reopen_count }) : ""}
      </p>
      <p><b>{t("aud.requirement")}:</b> {f.requirement}<br /><b>{t("aud.evidence")}:</b> {f.objective_evidence}</p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      <section>
        <h2>{t("aud.answer")}</h2>
        {f.correction ? <p><b>{t("aud.correction")}:</b> {f.correction}<br /><b>{t("env.cause")}:</b> {f.cause || "—"}</p> : <p>{t("aud.notAnswered")}</p>}
        {f.canAnswer && (
          <SaveForm label={t("aud.saveAnswer")} keep testId="answer-form" onSave={async (x) => { await api.post(url + "/answer", { revision: f.revision, correction: str(x, "correction"), cause: str(x, "cause") }); res.reload(); }}>
            <div className="reg-fields">
              <label>{t("aud.correction")}<textarea name="correction" required defaultValue={f.correction} /></label>
              <label>{t("aud.causeAnalysis")}<textarea name="cause" defaultValue={f.cause} /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("reg.actions")}</h2>
        {!f.actions.length && <p>{t("env.noActions")}</p>}
        <ul className="reg-list">{f.actions.map((x) => <li key={x.id}><b>{x.case_no}</b><span>{x.title}</span><span>{t("action.status." + x.status)}</span></li>)}</ul>
        {f.canAssign && f.people && (
          <SaveForm
            label={t("reg.assign")}
            primary={false}
            testId="finding-action-form"
            onSave={async (x) => {
              await api.post(url + "/actions", { revision: f.revision, action: { clientUuid: uuid(), title: str(x, "title"), problem: f.objective_evidence.slice(0, 1900), actionType: "corrective", controlLevel: "administrative", ownerUserId: str(x, "owner"), band: str(x, "band") } });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("reg.actionTitle")}<input name="title" required /></label>
              <label>{t("env.actionOwner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {f.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("reg.band")}
                <select name="band" required defaultValue="moderate">{["low", "moderate", "high"].map((b) => <option key={b} value={b}>{t("band." + b)}</option>)}</select>
              </label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("aud.closure")}</h2>
        <p>{f.closed_at ? t("aud.closedOn", { at: when(f.closed_at) }) + " · " + f.closure_note : t("aud.closureHelp")}</p>
        {(f.canClose || f.canReopen) && (
          <SaveForm label={f.canClose ? t("aud.close") : t("aud.reopen")} testId="finding-decision-form" onSave={async (x) => { await api.post(url + (f.canClose ? "/close" : "/reopen"), { revision: f.revision, note: str(x, "note") }); res.reload(); }}>
            <label>{f.canClose ? t("env.closeNote") : t("env.reopenNote")}<textarea name="note" required /></label>
          </SaveForm>
        )}
      </section>
    </main>
  );
}
