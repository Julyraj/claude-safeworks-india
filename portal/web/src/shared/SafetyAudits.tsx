/* Safety audits: the EHS Head sends a safety officer to audit one site or plant on one date.
   The auditor records the points of that audit only (kept apart from the common observations) and sends the whole set
   to the EHS Head, who reviews it once, names a responsible person and a due date for every point and shares it with
   the site. From then on each point is closed like an observation: the responsible person does the work and a safety
   officer approves the closure. The ISO-style internal audits are a different register. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { SaveForm, day, localToday, str, useLoad, uuid, when } from "./envKit";
import { readFile, saveBlob } from "./Investigations";
import { linkTo, type Named } from "./hierKit";
import type { I18n } from "./types";
import "./registers.css";

type Row = {
  id: string; case_no: string; site_code: string; title: string; audit_on: string; status: string; auditor_name: string;
  points: number | null; open_points: number | null; closed_points: number | null; mine: boolean;
};
type Point = {
  id: string; number: number; area_id: string | null; area_name: I18n | null; location: string; description: string; recommendation: string; band: string;
  status: "draft" | "dropped" | "open" | "closed"; drop_reason: string; photo_name: string | null; action_id: string | null; action_case_no: string | null;
  action_status: string | null; due_at: string | null; owner_name: string | null; department_id: string | null; closure_approved_by: string | null;
};
type Audit = {
  id: string; case_no: string; site_code: string; site_name: I18n; title: string; scope: string; audit_on: string; auditor_name: string; assigned_by_name: string;
  status: string; summary: string; return_note: string; review_note: string; cancel_reason: string; revision: number;
  points: Point[]; pointsHidden: boolean; counts: { points: number; open: number; closed: number };
  events: { kind: string; body: string; at: string; actor: string | null }[];
  canRecord: boolean; recordFrom: string | null; canSubmit: boolean; canReview: boolean; canCancel: boolean;
  areas: Named[]; people?: { id: string; name: string; department_id: string | null }[]; departments?: Named[];
};
type Setup = { canAssign: boolean; sites: Named[]; auditors: { id: string; name: string; sites: string[] }[] };
const BANDS = ["low", "moderate", "high", "extreme"];

export default function SafetyAudits({ api, field = false }: { api: Api; field?: boolean }) {
  const { id } = useParams();
  return id ? <One api={api} id={id} field={field} /> : <List api={api} />;
}

function List({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [status, setStatus] = useState("");
  const list = useLoad(() => api.get<{ audits: Row[]; canAssign: boolean }>("/safety-audits", { status: status || undefined }), [api, status]);
  const setup = useLoad(() => api.get<Setup>("/safety-audits/setup"), [api]);
  const [made, setMade] = useState("");
  return (
    <main className="page sw-register">
      <h1>{t("nav.safetyAudits")}</h1>
      <p>{t("sau.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      <div className="reg-tools">
        <label>{t("common.status")}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["assigned", "in_progress", "submitted", "returned", "shared", "closed", "cancelled"].map((s) => <option key={s} value={s}>{t("sau.status." + s)}</option>)}
          </select>
        </label>
      </div>
      {list.data && !list.data.audits.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list" data-testid="saudit-list">
        {list.data?.audits.map((a) => (
          <li key={a.id} data-status={a.status}>
            <Link to={"/safety-audits/" + a.id}>{a.case_no}</Link>
            <b>{t("sau.status." + a.status)}</b>
            <span>{a.site_code} · {a.title} · {a.audit_on}</span>
            <span>{t("sau.auditor")}: {a.auditor_name}{a.mine ? " · " + t("sau.yours") : ""}</span>
            <span>{a.points == null ? t("sau.pointsLater") : t("sau.pointCounts", { points: a.points, open: a.open_points ?? 0, closed: a.closed_points ?? 0 })}</span>
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => api.download("/safety-audits", { export: "csv" }).then((b) => saveBlob(b, "safety-audits.csv")).catch((e) => list.setError(e.message))}>{t("reg.export")}</button>
      {setup.data?.canAssign && (
        <section>
          <h2>{t("sau.assign")}</h2>
          <p>{t("sau.assignHelp")}</p>
          <SaveForm label={t("sau.assignSave")} testId="saudit-form" onSave={async (f) => {
            const a = await api.post<Audit>("/safety-audits", { clientId: uuid(), siteId: str(f, "site"), title: str(f, "title"), scope: str(f, "scope"), auditOn: str(f, "on"), auditorId: str(f, "auditor") });
            setMade(a.case_no);
            list.reload();
          }}>
            <div className="reg-fields">
              <label>{t("sau.site")}
                <select name="site" required defaultValue=""><option value="" />{setup.data.sites.map((s) => <option key={s.id} value={s.id}>{s.code} · {pick(s.name_i18n)}</option>)}</select>
              </label>
              <label>{t("sau.on")}<input name="on" type="date" required min={localToday()} defaultValue={localToday()} /></label>
              <label>{t("sau.auditor")}
                <select name="auditor" required defaultValue=""><option value="" />{setup.data.auditors.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.sites.join(", ")}</option>)}</select>
              </label>
            </div>
            <label>{t("sau.title")}<input name="title" required minLength={3} maxLength={200} /></label>
            <label>{t("sau.scope")}<textarea name="scope" maxLength={2000} /></label>
          </SaveForm>
          {made && <p role="status" data-testid="saudit-made">{t("sau.assigned", { caseNo: made })}</p>}
        </section>
      )}
    </main>
  );
}

function PointFields({ p, areas }: { p?: Point; areas: Named[] }) {
  const { t, pick } = useI18n();
  return (
    <>
      <label>{t("sau.point")}<textarea name="description" required minLength={3} maxLength={2000} defaultValue={p?.description} /></label>
      <label>{t("sau.recommendation")}<textarea name="recommendation" maxLength={2000} defaultValue={p?.recommendation} /></label>
      <div className="reg-fields">
        {areas.length > 0 && (
          <label>{t("common.area")}
            <select name="area" defaultValue={p?.area_id || ""}><option value="" />{areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}</select>
          </label>
        )}
        <label>{t("sau.location")}<input name="location" maxLength={200} defaultValue={p?.location} /></label>
        <label>{t("sau.band")}
          <select name="band" required defaultValue={p?.band || "moderate"}>{BANDS.map((b) => <option key={b} value={b}>{t("band." + b)}</option>)}</select>
        </label>
      </div>
    </>
  );
}
const pointBody = (f: FormData) => ({ areaId: str(f, "area") || null, location: str(f, "location"), description: str(f, "description"), recommendation: str(f, "recommendation"), band: str(f, "band") });

function One({ api, id, field }: { api: Api; id: string; field: boolean }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Audit>("/safety-audits/" + id), [api, id]);
  const a = res.data;
  const url = "/safety-audits/" + id;
  if (!a) return <main className="page sw-register">{res.error ? <p role="alert">{res.error}</p> : null}</main>;
  const drafts = a.points.filter((p) => p.status === "draft");
  const mayEdit = a.canSubmit || a.canReview; // the auditor before sending, the EHS Head during the review
  const act = (path: string, body: unknown) => api.post(url + path, body).then(res.reload);
  return (
    <main className="page sw-register">
      <p><Link to="/safety-audits">{t("nav.safetyAudits")}</Link></p>
      {res.error && <p role="alert">{res.error}</p>}
      <div className="reg-print" data-testid="saudit-report">
        <h1>{a.case_no} · {a.title}</h1>
        <p>
          <b data-testid="saudit-status">{t("sau.status." + a.status)}</b> · {a.site_code} · {pick(a.site_name)} · {t("sau.on")}: {a.audit_on}
        </p>
        <p>{t("sau.auditor")}: {a.auditor_name} · {t("sau.assignedBy")}: {a.assigned_by_name}</p>
        {a.scope && <p>{t("sau.scope")}: {a.scope}</p>}
        {a.summary && <p>{t("sau.summary")}: {a.summary}</p>}
        {a.return_note && a.status === "returned" && <p role="note" className="reg-emergency">{t("sau.returnedWith")}: {a.return_note}</p>}
        {a.review_note && <p>{t("sau.reviewNote")}: {a.review_note}</p>}
        {a.cancel_reason && <p>{t("sau.cancelReason")}: {a.cancel_reason}</p>}
        {a.recordFrom && <p role="note" className="reg-emergency">{t("sau.recordFrom", { on: a.recordFrom })}</p>}
        {a.pointsHidden ? (
          <p role="note">{t("sau.pointsLater")}</p>
        ) : (
          <>
            <h2>{t("sau.points")} ({a.counts.points})</h2>
            {(a.status === "shared" || a.status === "closed") && <p>{t("sau.progress", { open: a.counts.open, closed: a.counts.closed })}</p>}
            {!a.points.length && <p>{t("sau.noPoints")}</p>}
            <div className="reg-scroll">
              <table className="reg-table" data-testid="saudit-points">
                <thead>
                  <tr>
                    <th>#</th><th>{t("sau.point")}</th><th>{t("sau.band")}</th><th>{t("sau.where")}</th>
                    <th>{t("grp.responsible")}</th><th>{t("common.dueDate")}</th><th>{t("common.status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {a.points.map((p) => (
                    <tr key={p.id} data-status={p.status}>
                      <td>{p.number}</td>
                      <td>
                        {p.description}
                        {p.recommendation ? <><br /><i>{t("sau.recommendation")}: {p.recommendation}</i></> : null}
                        {p.photo_name ? <><br /><button className="btn" onClick={() => api.download(url + "/points/" + p.id + "/photo").then((b) => saveBlob(b, p.photo_name!)).catch((e) => res.setError(e.message))}>{t("sau.photo")}</button></> : null}
                      </td>
                      <td>{t("band." + p.band)}</td>
                      <td>{[p.area_name ? pick(p.area_name) : "", p.location].filter(Boolean).join(" · ") || "—"}</td>
                      <td>{p.owner_name || "—"}{p.department_id && a.departments ? " · " + (a.departments.find((x) => x.id === p.department_id)?.code || "") : ""}</td>
                      <td>{p.due_at ? day(p.due_at) : "—"}</td>
                      <td>
                        {p.status === "dropped" ? t("sau.dropped") + ": " + p.drop_reason : null}
                        {p.status === "draft" ? t("sau.pointDraft") : null}
                        {p.status === "open" ? (p.action_status === "completed" ? t("grp.awaitingApproval") : t("grp.notDone")) : null}
                        {p.status === "closed" ? t("grp.closureApproved", { name: p.closure_approved_by || "—" }) : null}
                        {p.action_id ? <> · <Link to={linkTo(field, "action", p.action_id)}>{p.action_case_no}</Link></> : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button className="btn" onClick={() => window.print()}>{t("common.print")}</button>
            <button className="btn" onClick={() => api.download(url + "/report.csv").then((b) => saveBlob(b, a.case_no + ".csv")).catch((e) => res.setError(e.message))}>{t("sau.csv")}</button>
          </>
        )}
      </div>

      {a.canRecord && (
        <section>
          <h2>{t("sau.addPoint")}</h2>
          <p>{t("sau.addPointHelp")}</p>
          <SaveForm label={t("sau.addPointSave")} testId="saudit-point-form" onSave={async (f) => {
            const file = f.get("photo") as File | null;
            await api.post(url + "/points", { clientId: uuid(), ...pointBody(f), photo: file && file.size ? await readFile(file) : null });
            res.reload();
          }}>
            <PointFields areas={a.areas} />
            <label>{t("sau.photo")}<input name="photo" type="file" accept="image/*" capture="environment" /></label>
          </SaveForm>
        </section>
      )}

      {mayEdit && drafts.length > 0 && (
        <section>
          <h2>{t("sau.correct")}</h2>
          {drafts.map((p) => (
            <details key={p.id}>
              <summary>{p.number} · {p.description.slice(0, 80)}</summary>
              <SaveForm label={t("common.save")} primary={false} keep testId={"saudit-edit-" + p.number} onSave={async (f) => { await api.put(url + "/points/" + p.id, pointBody(f)); res.reload(); }}>
                <PointFields p={p} areas={a.areas} />
              </SaveForm>
              <SaveForm label={t("sau.drop")} primary={false} testId={"saudit-drop-" + p.number} onSave={(f) => act("/points/" + p.id + "/drop", { revision: a.revision, reason: str(f, "reason") })}>
                <label>{t("sau.dropReason")}<input name="reason" required minLength={3} /></label>
              </SaveForm>
            </details>
          ))}
        </section>
      )}

      {a.canSubmit && (
        <section>
          <h2>{t("sau.submit")}</h2>
          <p>{t("sau.submitHelp")}</p>
          <SaveForm label={t("sau.submitSave")} testId="saudit-submit-form" onSave={(f) => act("/submit", { revision: a.revision, summary: str(f, "summary") })}>
            <label>{t("sau.summary")}<textarea name="summary" maxLength={2000} defaultValue={a.summary} /></label>
          </SaveForm>
        </section>
      )}

      {a.canReview && (
        <section>
          <h2>{t("sau.review")}</h2>
          <p>{t("sau.reviewHelp")}</p>
          <SaveForm label={t("sau.share")} testId="saudit-share-form" onSave={(f) => act("/share", {
            revision: a.revision, reviewNote: str(f, "note"),
            points: drafts.map((p) => ({ id: p.id, ownerUserId: str(f, "owner_" + p.id), departmentId: str(f, "dept_" + p.id) || null, dueOn: str(f, "due_" + p.id) })),
          })}>
            {drafts.map((p) => (
              <fieldset key={p.id}>
                <legend>{p.number} · {t("band." + p.band)} · {p.description.slice(0, 100)}</legend>
                <div className="reg-fields">
                  <label>{t("grp.responsible")}
                    <select name={"owner_" + p.id} required defaultValue=""><option value="" />{a.people?.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
                  </label>
                  <label>{t("grp.department")}
                    <select name={"dept_" + p.id} defaultValue=""><option value="">{t("sau.deptOfPerson")}</option>{a.departments?.map((x) => <option key={x.id} value={x.id}>{x.code} · {pick(x.name_i18n)}</option>)}</select>
                  </label>
                  <label>{t("common.dueDate")}<input name={"due_" + p.id} type="date" required min={localToday()} /></label>
                </div>
              </fieldset>
            ))}
            <label>{t("sau.reviewNote")}<textarea name="note" maxLength={2000} /></label>
          </SaveForm>
          <h3>{t("sau.return")}</h3>
          <SaveForm label={t("sau.returnSave")} primary={false} testId="saudit-return-form" onSave={(f) => act("/return", { revision: a.revision, reason: str(f, "reason") })}>
            <label>{t("sau.returnReason")}<input name="reason" required minLength={3} /></label>
          </SaveForm>
        </section>
      )}

      {a.canCancel && (
        <section>
          <h2>{t("sau.cancel")}</h2>
          <SaveForm label={t("sau.cancelSave")} primary={false} testId="saudit-cancel-form" onSave={(f) => act("/cancel", { revision: a.revision, reason: str(f, "reason") })}>
            <label>{t("sau.cancelReason")}<input name="reason" required minLength={3} /></label>
          </SaveForm>
        </section>
      )}

      {a.events.length > 0 && (
        <section>
          <h2>{t("reg.timeline")}</h2>
          <ol>
            {a.events.map((e, i) => <li key={i}>{t("sau.event." + e.kind)} · {when(e.at)} · {e.actor || "—"}{e.body ? " · " + e.body : ""}</li>)}
          </ol>
        </section>
      )}
    </main>
  );
}
