/* One environmental result, one exception, or one submitted monthly report. */
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { saveBlob } from "./Investigations";
import { ReportBody, shown, type Monthly } from "./Environment";
import { SaveForm, str, useLoad, uuid, when, type Person } from "./envKit";
import "./registers.css";

type Limit = {
  reason: string;
  control: { id: string; clause_ref: string; process: string; standard: string; edition: string; amendment: string } | null;
  condition: { instrumentId: string; revision: number; authority: string; referenceNo: string; conditionNo: string; summary: string; limitMin: number | null; limitMax: number | null; unit: string; effectiveFrom: string; expiresOn: string | null } | null;
};
type Result = {
  id: string; plant_id: string; plant_code: string; site_code: string; plan_revision: number; item_key: string; point_code: string; parameter: string; unit: string;
  source: string; sampled_at: string; value: number | null; qualifier: string; detection_limit: number | null; sample_id: string; collector: string;
  custody: string; method: string; laboratory: string; report_name: string | null; report_sha256: string | null; instrument_ref: string; calibration_ref: string;
  note: string; resample_of: string | null; status: string; validated_at: string | null; validation_note: string; evaluation: string; recorded_name: string;
  recorded_at: string; exception_id: string | null; exception_case: string | null; limit: Limit | null; limitText: string; canValidate: boolean;
  resamples: { id: string; sampled_at: string; value: number | null; qualifier: string; detection_limit: number | null; unit: string; status: string; evaluation: string }[];
};

function LimitBlock({ limit }: { limit: Limit | null }) {
  const { t } = useI18n();
  if (!limit) return null;
  const c = limit.condition;
  return (
    <section>
      <h2>{t("env.whyAndLimit")}</h2>
      {c ? (
        <p>
          <b>{t("env.limit")}:</b>{" "}
          {c.limitMin != null && c.limitMax != null ? c.limitMin + "–" + c.limitMax : c.limitMax != null ? "≤ " + c.limitMax : c.limitMin != null ? "≥ " + c.limitMin : "—"} {c.unit}
          <br />
          <b>{t("env.limitSource")}:</b> <Link to={"/environment/consents/" + c.instrumentId}>{c.referenceNo}</Link> · {t("reg.revision")} {c.revision} · {c.conditionNo} · {c.authority}
          <br />
          {c.summary} · {t("env.inForce")} {c.effectiveFrom}{c.expiresOn ? " – " + c.expiresOn : ""}
        </p>
      ) : (
        <p>{t("env.reason." + (limit.reason || "no_condition"))}</p>
      )}
      {c && limit.reason && <p role="alert">{t("env.reason." + limit.reason)}</p>}
      {limit.control ? (
        <p>
          <b>{t("env.whyMonitored")}:</b>{" "}
          <Link to={"/standards/controls/" + limit.control.id}>
            {limit.control.standard}:{limit.control.edition}{limit.control.amendment ? " + " + limit.control.amendment : ""} · {limit.control.clause_ref}
          </Link>{" "}
          · {limit.control.process}
        </p>
      ) : (
        <p>{t("env.noControl")}</p>
      )}
    </section>
  );
}

export function EnvResult({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<Result>("/environment/results/" + id), [api, id]);
  const r = res.data;
  if (!r) return <main className="page sw-register"><h1>{t("env.result")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to={"/environment/plants/" + r.plant_id}>{r.site_code} · {r.plant_code}</Link>
      <h1>{r.point_code} · {r.parameter}</h1>
      <p style={{ fontSize: "1.4rem" }}><b>{shown(r, t)}</b></p>
      <p>
        {t("env.rs." + r.status)}{r.status === "validated" ? " · " + t("env.ev." + r.evaluation) : ""}
        {r.exception_id && <> · <Link to={"/environment/exceptions/" + r.exception_id}>{r.exception_case}</Link></>}
      </p>
      <p>
        {t("env.sampledAt")}: {when(r.sampled_at)} · {t("env.source." + r.source)} · {t("env.plan")} {t("reg.revision")} {r.plan_revision}
        <br />
        {t("env.recordedBy")} {r.recorded_name} · {when(r.recorded_at)}
        {r.resample_of && <><br /><Link to={"/environment/results/" + r.resample_of}>{t("env.resampleOf")}</Link></>}
      </p>
      {r.note && <p>{t("env.note")}: {r.note}</p>}
      {r.source === "laboratory" && (
        <p>
          {t("env.sampleId")}: {r.sample_id || "—"} · {t("env.collector")}: {r.collector || "—"} · {t("env.custody")}: {r.custody || "—"}
          <br />
          {t("env.method")}: {r.method || "—"} · {t("env.laboratory")}: {r.laboratory || "—"}
        </p>
      )}
      {r.source === "instrument" && <p>{t("env.instrument")}: {r.instrument_ref || "—"} · {t("env.calibration")}: {r.calibration_ref || "—"}</p>}
      {r.report_name && (
        <p>
          <button className="btn" onClick={() => api.download("/environment/results/" + r.id + "/report").then((b) => saveBlob(b, r.report_name!)).catch((e) => res.setError(e.message))}>
            {t("env.labReport")}
          </button>{" "}
          <code>{r.report_sha256}</code>
        </p>
      )}
      <LimitBlock limit={r.limit} />
      {r.validated_at && <p>{t("env.reviewedAt")} {when(r.validated_at)}{r.validation_note ? " · " + r.validation_note : ""}</p>}
      {res.error && <p role="alert">{res.error}</p>}
      {r.canValidate && (
        <section>
          <h2>{t("env.review")}</h2>
          <p>{t("env.reviewHelp")}</p>
          <SaveForm
            label={t("env.saveReview")}
            testId="validate-form"
            onSave={async (f) => {
              await api.post("/environment/results/" + r.id + "/validate", { decision: str(f, "decision"), note: str(f, "note") });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.decision")}
                <select name="decision" required defaultValue="">
                  <option value="" />
                  <option value="validated">{t("env.rs.validated")}</option>
                  <option value="rejected">{t("env.rs.rejected")}</option>
                </select>
              </label>
              <label>{t("env.reviewNote")}<textarea name="note" /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {r.resamples.length > 0 && (
        <section>
          <h2>{t("env.resamples")}</h2>
          <ul className="reg-list">
            {r.resamples.map((x) => (
              <li key={x.id}>
                <Link to={"/environment/results/" + x.id}>{when(x.sampled_at)}</Link>
                <b>{shown(x, t)}</b>
                <span>{t("env.rs." + x.status)}{x.status === "validated" ? " · " + t("env.ev." + x.evaluation) : ""}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

type Mini = { id: string; point_code: string; parameter: string; unit: string; value: number | null; qualifier: string; detection_limit: number | null; sampled_at: string; status: string; evaluation: string };
type Exception = {
  id: string; case_no: string; kind: string; status: string; summary: string; detected_at: string; site_code: string; plant_id: string; plant_code: string;
  owner: string; revision: number; cause: string; containment: string; closure_note: string; closed_at: string | null; reopen_count: number;
  result: (Mini & { item_key?: string }) | null; resample: Mini | null; limitText?: string;
  events: { kind: string; at: string; body: string; actor: string | null }[];
  actions: { id: string; case_no: string; title: string; status: string }[];
  controls: { id: string; clause_ref: string; process: string; standard: string; edition: string; amendment: string }[];
  canInvestigate: boolean; canAssign: boolean; canClose: boolean; canReopen: boolean; people?: Person[];
};

export function EnvException({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<Exception>("/environment/exceptions/" + id), [api, id]);
  const x = res.data;
  if (!x) return <main className="page sw-register"><h1>{t("env.exception")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/environment/exceptions/" + x.id;
  return (
    <main className="page sw-register">
      <Link to="/environment">{t("nav.environment")}</Link>
      <h1>{x.case_no}</h1>
      <p>
        <b>{t("env.kind." + x.kind)}</b> · {t("env.status." + x.status)} · <Link to={"/environment/plants/" + x.plant_id}>{x.site_code} {x.plant_code}</Link>
        <br />
        {t("env.detected")} {when(x.detected_at)} · {t("env.owner")}: {x.owner}{x.reopen_count ? " · " + t("env.reopened", { count: x.reopen_count }) : ""}
      </p>
      <p>{x.summary}</p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {x.result && (
        <section>
          <h2>{t("env.original")}</h2>
          <p>
            <Link to={"/environment/results/" + x.result.id}>{x.result.point_code} · {x.result.parameter}</Link> · <b>{shown(x.result, t)}</b> · {when(x.result.sampled_at)}
            <br />
            {t("env.limit")}: {x.limitText || t("env.noLimit")}
          </p>
          {x.controls.map((k) => (
            <p key={k.id}>
              {t("env.whyMonitored")}: <Link to={"/standards/controls/" + k.id}>{k.standard}:{k.edition}{k.amendment ? " + " + k.amendment : ""} · {k.clause_ref}</Link> · {k.process}
            </p>
          ))}
          <h3>{t("env.resample")}</h3>
          {x.resample ? (
            <p><Link to={"/environment/results/" + x.resample.id}>{when(x.resample.sampled_at)}</Link> · <b>{shown(x.resample, t)}</b> · {t("env.ev." + x.resample.evaluation)}</p>
          ) : (
            <p>
              {t("env.noResample")}{" "}
              {x.status !== "closed" && x.kind === "exceedance" && (
                <Link className="btn" to={"/environment/plants/" + x.plant_id + "?resample=" + x.result.id + "&item=" + (x.result.item_key || "")}>{t("env.recordResample")}</Link>
              )}
            </p>
          )}
        </section>
      )}
      <section>
        <h2>{t("env.investigation")}</h2>
        {x.cause ? (
          <p><b>{t("env.cause")}:</b> {x.cause}<br /><b>{t("env.containment")}:</b> {x.containment}</p>
        ) : (
          <p>{t("env.notInvestigated")}</p>
        )}
        {x.canInvestigate && (
          <SaveForm
            label={t("env.saveInvestigation")}
            keep
            testId="investigation-form"
            onSave={async (f) => {
              await api.post(url + "/investigation", { revision: x.revision, cause: str(f, "cause"), containment: str(f, "containment") });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.cause")}<textarea name="cause" required defaultValue={x.cause} /></label>
              <label>{t("env.containment")}<textarea name="containment" required defaultValue={x.containment} /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("reg.actions")}</h2>
        {!x.actions.length && <p>{t("env.noActions")}</p>}
        <ul className="reg-list">
          {x.actions.map((a) => <li key={a.id}><b>{a.case_no}</b><span>{a.title}</span><span>{t("action.status." + a.status)}</span></li>)}
        </ul>
        {x.canAssign && x.people && (
          <SaveForm
            label={t("reg.assign")}
            primary={false}
            testId="action-form"
            onSave={async (f) => {
              await api.post(url + "/actions", {
                revision: x.revision,
                action: { clientUuid: uuid(), title: str(f, "title"), problem: x.summary.slice(0, 1900), actionType: "corrective", controlLevel: str(f, "level"), ownerUserId: str(f, "owner"), band: str(f, "band") },
              });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("reg.actionTitle")}<input name="title" required /></label>
              <label>{t("env.actionOwner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {x.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("reg.band")}
                <select name="band" required defaultValue="moderate">
                  {["low", "moderate", "high"].map((b) => <option key={b} value={b}>{t("band." + b)}</option>)}
                </select>
              </label>
              <label>{t("env.controlLevel")}
                <select name="level" defaultValue="engineering">
                  {["elimination", "substitution", "engineering", "administrative", "ppe"].map((b) => <option key={b} value={b}>{t("env.level." + b)}</option>)}
                </select>
              </label>
            </div>
          </SaveForm>
        )}
      </section>
      {(x.canClose || x.canReopen || x.status === "investigated") && (
        <section>
          <h2>{t("env.closure")}</h2>
          <p>{t("env.closureHelp")}</p>
          {x.closure_note && <p>{t("env.closedNote")}: {x.closure_note} · {when(x.closed_at)}</p>}
          {(x.canClose || x.canReopen) && (
            <SaveForm
              label={x.canClose ? t("env.close") : t("env.reopen")}
              testId="decision-form"
              onSave={async (f) => {
                await api.post(url + (x.canClose ? "/close" : "/reopen"), { revision: x.revision, note: str(f, "note") });
                res.reload();
              }}
            >
              <label>{x.canClose ? t("env.closeNote") : t("env.reopenNote")}<textarea name="note" required /></label>
            </SaveForm>
          )}
        </section>
      )}
      <section>
        <h2>{t("reg.timeline")}</h2>
        <ul className="reg-list">
          {x.events.map((e, n) => <li key={n}><b>{t("env.event." + e.kind)}</b><span>{when(e.at)} · {e.actor || t("common.system")}</span><span>{e.body}</span></li>)}
        </ul>
      </section>
    </main>
  );
}

export function EnvReport({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const res = useLoad(() => api.get<{ id: string; plant_id: string; period: string; revision: number; snapshot: Monthly; submitted_at: string; submitted_by: string }>("/environment/reports/" + id), [api, id]);
  const r = res.data;
  if (!r) return <main className="page sw-register"><h1>{t("env.monthly")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to={"/environment/plants/" + r.plant_id}>{r.snapshot.plant.siteCode} · {r.snapshot.plant.code}</Link>
      <h1>{t("env.monthly")} · {r.period}</h1>
      <p>{t("env.frozen", { rev: r.revision, by: r.submitted_by, at: when(r.submitted_at) })}</p>
      <ReportBody r={r.snapshot} />
      <button className="btn" onClick={() => window.print()}>{t("reg.print")}</button>
    </main>
  );
}
