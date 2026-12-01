/* One renewal of a regulatory approval: preparation steps, submission, acknowledgement, and the grant or refusal. */
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, day, str, useLoad, when } from "./envKit";
import "./registers.css";

export type RenewalRow = {
  id: string; case_no: string; site_code: string; status: string; reference_no: string; from_revision: number; expires_on: string | null;
  submit_by: string; submitted_on: string | null; responsible: string; late_milestones?: number;
};
type Renewal = RenewalRow & {
  site_id: string; from_instrument_id: string; revision: number; notes: string; started_at: string; submission_ref: string; submission_name: string | null;
  acknowledged_on: string | null; acknowledgement_ref: string; acknowledgement_name: string | null; decided_on: string | null; decision_note: string;
  decision_name: string | null; kind: string; authority: string; effective_from: string; today: string;
  milestones: { id: string; title: string; due_on: string; done_at: string | null; note: string; done_by: string | null }[];
  events: { kind: string; at: string; body: string; actor: string | null }[];
  laterRevisions: { id: string; revision: number; reference_no: string; effective_from: string; expires_on: string | null; confirmed_at: string | null }[];
  granted: { id: string; revision: number; effective_from: string; expires_on: string | null } | null;
  canPrepare: boolean; canSubmit: boolean; canAcknowledge: boolean; canDecide: boolean; canWithdraw: boolean;
};
const STEPS = ["preparing", "submitted", "acknowledged", "granted"];

export default function Renewals({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<Renewal>("/regulatory/renewals/" + id), [api, id]);
  const r = res.data;
  if (!r) return <main className="page sw-register"><h1>{t("rnw.title")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/regulatory/renewals/" + r.id;
  const doc = (kind: string, name: string | null) =>
    name && (
      <button className="btn" onClick={() => api.download(url + "/documents/" + kind).then((b) => saveBlob(b, name)).catch((e) => res.setError(e.message))}>
        {t("rnw.document")}
      </button>
    );
  const proof = (path: string, testId: string, label: string, dateLabel: string, refLabel: string, fileLabel: string) => (
    <SaveForm
      label={label}
      testId={testId}
      onSave={async (f) => {
        await api.post(url + path, { revision: r.revision, on: str(f, "on"), reference: str(f, "reference"), document: await readFile(f.get("document") as File) });
        res.reload();
      }}
    >
      <div className="reg-fields">
        <label>{dateLabel}<input name="on" type="date" required max={r.today} defaultValue={r.today} /></label>
        <label>{refLabel}<input name="reference" required /></label>
        <label>{fileLabel}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
      </div>
    </SaveForm>
  );
  const decided = ["granted", "refused", "withdrawn"].includes(r.status);
  return (
    <main className="page sw-register">
      <Link to={"/environment/consents/" + r.from_instrument_id}>{r.site_code} · {r.reference_no}</Link>
      <h1>{r.case_no}</h1>
      <p>
        <b data-testid="renewal-status">{t("rnw.status." + r.status)}</b>
        <br />
        {t("cns.kind." + r.kind)} · {r.authority} · {t("reg.revision")} {r.from_revision} · {t("env.inForce")} {r.effective_from} – {r.expires_on || "…"}
        <br />
        {t("rnw.responsible")}: {r.responsible} · {t("rnw.submitBy")} {r.submit_by}
      </p>
      {!decided && <p>{t("rnw.pendingHelp")}</p>}
      <ol className="reg-list">
        {STEPS.map((s) => (
          <li key={s}>
            <b>{t("rnw.step." + s)}</b>
            <span>
              {s === "preparing" ? day(r.started_at)
                : s === "submitted" ? (r.submitted_on ? r.submitted_on + " · " + r.submission_ref : "—")
                : s === "acknowledged" ? (r.acknowledged_on ? r.acknowledged_on + " · " + r.acknowledgement_ref : "—")
                : r.granted ? t("reg.revision") + " " + r.granted.revision + " · " + r.granted.effective_from + " – " + (r.granted.expires_on || "…") : "—"}
            </span>
            {s === "submitted" && doc("submission", r.submission_name)}
            {s === "acknowledged" && doc("acknowledgement", r.acknowledgement_name)}
            {s === "granted" && r.granted && <Link to={"/environment/consents/" + r.granted.id}>{t("rnw.openGranted")}</Link>}
          </li>
        ))}
      </ol>
      {(r.status === "refused" || r.status === "withdrawn") && (
        <p>{r.decided_on} · {r.decision_note} {doc("decision", r.decision_name)}</p>
      )}
      {r.notes && <p>{r.notes}</p>}
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}

      <section>
        <h2>{t("rnw.preparation")}</h2>
        {!r.milestones.length && <p>{t("rnw.noSteps")}</p>}
        <ul className="reg-list">
          {r.milestones.map((m) => (
            <li key={m.id}>
              <b>{m.title}</b>
              <span>{t("rnw.due")} {m.due_on}{!m.done_at && m.due_on < r.today ? " · " + t("fire.overdue") : ""}</span>
              <span>{m.done_at ? t("rnw.doneBy", { name: m.done_by || "", at: when(m.done_at) }) + (m.note ? " · " + m.note : "") : t("rnw.notDone")}</span>
              {!m.done_at && r.status === "preparing" && (
                <button className="btn" data-testid={"done-" + m.title} onClick={() => api.post(url + "/milestones/" + m.id + "/done", { revision: r.revision, note: "" }).then(res.reload, (e) => res.setError(e.message))}>
                  {t("rnw.markDone")}
                </button>
              )}
            </li>
          ))}
        </ul>
        {r.canPrepare && (
          <SaveForm
            label={t("rnw.addStep")}
            primary={false}
            testId="milestone-form"
            onSave={async (f) => {
              await api.post(url + "/milestones", { revision: r.revision, title: str(f, "title"), dueOn: str(f, "due") });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("rnw.stepTitle")}<input name="title" required /></label>
              <label>{t("rnw.due")}<input name="due" type="date" required /></label>
            </div>
          </SaveForm>
        )}
      </section>

      {r.canSubmit && (
        <section>
          <h2>{t("rnw.recordSubmission")}</h2>
          <p>{t("rnw.submissionHelp")}</p>
          {proof("/submit", "submit-form", t("rnw.recordSubmission"), t("rnw.submittedOn"), t("rnw.submissionRef"), t("rnw.submissionCopy"))}
        </section>
      )}
      {r.canAcknowledge && (
        <section>
          <h2>{t("rnw.recordAck")}</h2>
          {proof("/acknowledge", "acknowledge-form", t("rnw.recordAck"), t("rnw.ackOn"), t("rnw.ackRef"), t("rnw.ackCopy"))}
        </section>
      )}
      {r.canDecide && (
        <section>
          <h2>{t("rnw.decision")}</h2>
          <p>{t("rnw.grantHelp")}</p>
          <p><Link className="btn" to={"/environment/consents/" + r.from_instrument_id}>{t("rnw.recordGranted")}</Link></p>
          <ul className="reg-list">
            {r.laterRevisions.map((v) => (
              <li key={v.id}>
                <Link to={"/environment/consents/" + v.id}>{v.reference_no} · {t("reg.revision")} {v.revision}</Link>
                <span>{v.effective_from} – {v.expires_on || "…"} · {v.confirmed_at ? t("cns.confirmed") : t("cns.awaiting")}</span>
                <button
                  className="btn primary"
                  data-testid={"grant-" + v.revision}
                  disabled={!v.confirmed_at}
                  onClick={() => api.post(url + "/grant", { revision: r.revision, instrumentId: v.id }).then(res.reload, (e) => res.setError(e.message))}
                >
                  {t("rnw.recordGrant")}
                </button>
              </li>
            ))}
          </ul>
          <h3>{t("rnw.refused")}</h3>
          <SaveForm
            label={t("rnw.recordRefusal")}
            primary={false}
            testId="refuse-form"
            onSave={async (f) => {
              await api.post(url + "/refuse", { revision: r.revision, on: str(f, "on"), note: str(f, "note"), document: await readFile(f.get("document") as File) });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("rnw.decidedOn")}<input name="on" type="date" required max={r.today} defaultValue={r.today} /></label>
              <label>{t("rnw.refusalNote")}<textarea name="note" required /></label>
              <label>{t("rnw.refusalCopy")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {r.canWithdraw && (
        <section>
          <h2>{t("rnw.withdraw")}</h2>
          <SaveForm
            label={t("rnw.withdraw")}
            primary={false}
            testId="withdraw-form"
            onSave={async (f) => {
              await api.post(url + "/withdraw", { revision: r.revision, note: str(f, "note") });
              res.reload();
            }}
          >
            <label>{t("rnw.withdrawNote")}<input name="note" required /></label>
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("reg.timeline")}</h2>
        <ul className="reg-list">
          {r.events.map((e, n) => <li key={n}><b>{t("rnw.event." + e.kind)}</b><span>{when(e.at)} · {e.actor || t("common.system")}</span><span>{e.body}</span></li>)}
        </ul>
      </section>
    </main>
  );
}
