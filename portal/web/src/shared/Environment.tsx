/* STP and ETP operation: plants, the operator's shift log, daily volumes, results, monthly report and plant set-up. */
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, day, lastMonth, nowLocal, numOrNull, str, thisMonth, useLoad, uuid, when, type Person } from "./envKit";
import type { Me } from "./types";
import "./registers.css";

type PlantRow = {
  id: string; site_id: string; site_code: string; kind: string; code: string; name: string; design_capacity_kld: number;
  owner: string; open_exceptions: number; awaiting_validation: number; plan_revision: number | null;
};
export type PlanItem = {
  key: string; pointCode: string; parameter: string; unit: string; source: string; frequency: string;
  conditionSeriesId: string | null; conditionNo: string; controlId: string | null;
};
type Plan = { id: string; revision: number; procedure_ref: string; items: PlanItem[]; approved_at: string | null };
type Plant = PlantRow & {
  points: { code: string; name: string; stage: string }[]; operators: Person[]; plan: Plan | null; proposed: Plan | null;
  planRevision: number; canOperate: boolean; canConfigure: boolean; canApprove: boolean; today: string;
};
type Setup = {
  people: Person[];
  conditions: { series_id: string; reference_no: string; revision: number; condition_no: string; summary: string; parameter: string; unit: string; limit_min: number | null; limit_max: number | null }[];
  controls: { id: string; clause_ref: string; process: string; standard: string; edition: string }[];
};
export type ExceptionRow = {
  id: string; case_no: string; kind: string; status: string; summary: string; detected_at: string; site_code: string;
  plant_code: string; owner: string; resample_passed: boolean; open_actions: number;
};
type ResultRow = {
  id: string; point_code: string; parameter: string; unit: string; value: number | null; qualifier: string; detection_limit: number | null;
  sampled_at: string; source: string; status: string; evaluation: string; exception_case: string | null; canValidate: boolean; recorded_name: string;
};
type LogRow = {
  id: string; log_date: string; shift: string; operator: string; operating_hours: number; downtime_minutes: number; downtime_reason: string;
  handover_notes: string; unresolved_issues: string; accepted_at: string | null; accepted_name: string | null; canAccept: boolean;
};
export type Monthly = {
  plant: { code: string; name: string; kind: string; siteCode: string }; period: string; generatedAt: string; planRevision: number | null; procedureRef: string;
  streams: Record<string, { totalKl: number; daysWithVolume: number; estimatedDays: number; lateEntries: number; missingDays: string[] }>;
  balance: {
    daysInPeriod: number; averageInletKld: number | null; designCapacityKld: number;
    treatment: { days: number; inletKl: number; outletKl: number; differenceKl: number };
    disposition: { days: number; outletKl: number; reuseKl: number; dischargeKl: number; unexplainedKl: number };
  };
  parameters: { pointCode: string; parameter: string; unit: string; results: number; min: number | null; max: number | null; mean: number | null; belowDetection: number; missing: number; awaitingValidation: number; exceeded: number; limit: string }[];
  results: { id: string; pointCode: string; parameter: string; sampledAt: string; value: string; source: string; status: string; evaluation: string; limit: string; resample: boolean; exceptionCase: string | null }[];
  logs: { logs: number; operating_hours: number; downtime_minutes: number; sludge_generated_kg: number; sludge_disposed_kg: number; handovers_not_accepted: number };
  exceptions: { id: string; case_no: string; kind: string; status: string; summary: string; detected_at: string; closed_at: string | null; reopen_count: number; resample_passed: boolean }[];
  revisions?: { id: string; revision: number; submitted_at: string; submitted_by: string }[]; canSubmit?: boolean;
};

export const STREAMS = ["inlet", "outlet", "reuse", "discharge"];
export function shown(r: { value: number | null; qualifier: string; detection_limit: number | null; unit: string }, t: (k: string) => string) {
  if (r.qualifier === "missing") return t("env.q.missing");
  if (r.qualifier === "below_detection") return "< " + r.detection_limit + " " + r.unit;
  return r.value + " " + r.unit + (r.qualifier === "estimated" ? " (" + t("env.q.estimated") + ")" : "");
}

export default function Environment({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <PlantPage api={api} id={id} /> : <Overview api={api} />;
}

/* ------------------------------------------------------------------ overview: what needs attention, then the plants */
function Overview({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ plants: PlantRow[]; officerSites: string[] }>("/environment/plants"), [api]);
  const open = useLoad(() => api.get<ExceptionRow[]>("/environment/exceptions", { status: "open" }), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const [site, setSite] = useState("");
  const setup = useLoad(() => (site ? api.get<Setup>("/environment/setup/" + site) : Promise.resolve(null)), [api, site]);
  const mySites = (me.data?.sites || []).filter((s) => list.data?.officerSites.includes(s.id));
  return (
    <main className="page sw-register">
      <h1>{t("nav.environment")}</h1>
      <p>{t("env.intro")}</p>
      {(list.error || open.error) && <p role="alert">{list.error || open.error}</p>}
      <section>
        <h2>{t("env.attention")}</h2>
        {open.data && !open.data.length && <p>{t("env.noExceptions")}</p>}
        <ul className="reg-list">
          {open.data?.map((x) => (
            <li key={x.id}>
              <Link to={"/environment/exceptions/" + x.id}>{x.case_no}</Link>
              <span>{t("env.kind." + x.kind)} · {t("env.status." + x.status)}</span>
              <span>{x.site_code} {x.plant_code} · {day(x.detected_at)} · {x.owner}</span>
              <span>{x.summary}</span>
            </li>
          ))}
        </ul>
        <button className="btn" onClick={() => api.download("/environment/exceptions", { export: true }).then((b) => saveBlob(b, "environmental-exceptions.csv")).catch((e) => list.setError(e.message))}>
          {t("reg.export")}
        </button>
      </section>
      <section>
        <h2>{t("env.plants")}</h2>
        {list.data && !list.data.plants.length && <p>{t("env.noPlants")}</p>}
        <ul className="reg-list">
          {list.data?.plants.map((p) => (
            <li key={p.id}>
              <Link to={"/environment/plants/" + p.id}>{p.site_code} · {p.code}</Link>
              <span>{t("env.kindOf." + p.kind)} · {p.name} · {p.design_capacity_kld} KLD</span>
              <span>{p.plan_revision ? t("env.plan") + " " + t("reg.revision") + " " + p.plan_revision : t("env.noPlan")}</span>
              <span>{t("env.openExceptions")}: {p.open_exceptions} · {t("env.awaiting")}: {p.awaiting_validation}</span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>{t("env.references")}</h2>
        <p><Link to="/environment/consents">{t("nav.consents")}</Link> · <Link to="/standards">{t("nav.standards")}</Link></p>
      </section>
      {mySites.length > 0 && (
        <section>
          <h2>{t("env.newPlant")}</h2>
          <SaveForm
            label={t("common.save")}
            testId="new-plant"
            onSave={async (f) => {
              await api.post("/environment/plants", {
                siteId: str(f, "site"), kind: str(f, "kind"), code: str(f, "code").toUpperCase(), name: str(f, "name"),
                designCapacityKld: Number(str(f, "capacity")), ownerUserId: str(f, "owner"),
                points: str(f, "points").split("\n").map((l) => l.split(",").map((x) => x.trim())).filter((p) => p[0])
                  .map(([code, name, stage]) => ({ code: code.toUpperCase(), name: name || code, stage: stage || "other" })),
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
              <label>{t("env.type")}
                <select name="kind" required defaultValue="">
                  <option value="" />
                  <option value="stp">{t("env.kindOf.stp")}</option>
                  <option value="etp">{t("env.kindOf.etp")}</option>
                </select>
              </label>
              <label>{t("env.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,12}" /></label>
              <label>{t("env.name")}<input name="name" required /></label>
              <label>{t("env.capacity")}<input name="capacity" type="number" min="0.001" step="any" required /></label>
              <label>{t("env.owner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {setup.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>{t("env.points")}
                <textarea name="points" required defaultValue={"IN, Inlet, inlet\nOUT, Treated outlet, outlet"} />
              </label>
            </div>
          </SaveForm>
        </section>
      )}
    </main>
  );
}

/* ------------------------------------------------------------------ one plant */
function PlantPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const [query] = useSearchParams();
  const resampleOf = query.get("resample") || "";
  const plant = useLoad(() => api.get<Plant>("/environment/plants/" + id), [api, id]);
  const [period, setPeriod] = useState(thisMonth());
  const results = useLoad(() => api.get<ResultRow[]>("/environment/results", { plantId: id, period }), [api, id, period]);
  const logs = useLoad(() => api.get<LogRow[]>("/environment/plants/" + id + "/logs", { period }), [api, id, period]);
  const [itemKey, setItemKey] = useState(query.get("item") || "");
  const [qualifier, setQualifier] = useState("measured");
  const [flowQ, setFlowQ] = useState("measured");
  const p = plant.data;
  if (!p) return <main className="page sw-register"><h1>{t("nav.environment")}</h1>{plant.error ? <p role="alert">{plant.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const items = p.plan?.items || [];
  const item = items.find((i) => i.key === itemKey);
  const base = "/environment/plants/" + id;
  return (
    <main className="page sw-register">
      <Link to="/environment">{t("nav.environment")}</Link>
      <h1>{p.site_code} · {p.code}</h1>
      <p>{t("env.kindOf." + p.kind)} · {p.name} · {p.design_capacity_kld} KLD · {t("env.owner")}: {p.owner}</p>
      <p>{p.plan ? t("env.plan") + ": " + p.plan.procedure_ref + " · " + t("reg.revision") + " " + p.plan.revision : t("env.noPlan")}</p>

      {p.canOperate && p.plan && (
        <section>
          <h2>{resampleOf ? t("env.recordResample") : t("env.recordResult")}</h2>
          <SaveForm
            label={t("common.save")}
            testId="result-form"
            onSave={async (f) => {
              const file = f.get("report") as File | null;
              await api.post(base + "/results", {
                clientId: uuid(), itemKey: str(f, "item"), sampledAt: new Date(str(f, "sampledAt")).toISOString(), qualifier: str(f, "qualifier"),
                value: numOrNull(f, "value"), detectionLimit: numOrNull(f, "detectionLimit"), note: str(f, "note"),
                sampleId: str(f, "sampleId"), collector: str(f, "collector"), custody: str(f, "custody"), method: str(f, "method"),
                laboratory: str(f, "laboratory"), report: file && file.size ? await readFile(file) : null,
                instrumentRef: str(f, "instrumentRef"), calibrationRef: str(f, "calibrationRef"), resampleOf: resampleOf || null,
              });
              setQualifier("measured");
              results.reload();
              plant.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.parameter")}
                <select name="item" required value={itemKey} onChange={(e) => setItemKey(e.target.value)}>
                  <option value="" />
                  {items.map((i) => <option key={i.key} value={i.key}>{i.pointCode} · {i.parameter} ({i.unit}) · {t("env.source." + i.source)}</option>)}
                </select>
              </label>
              <label>{t("env.sampledAt")}<input name="sampledAt" type="datetime-local" required defaultValue={nowLocal()} /></label>
              <label>{t("env.resultIs")}
                <select name="qualifier" value={qualifier} onChange={(e) => setQualifier(e.target.value)}>
                  {["measured", "estimated", "below_detection", "missing"].map((q) => <option key={q} value={q}>{t("env.q." + q)}</option>)}
                </select>
              </label>
              {(qualifier === "measured" || qualifier === "estimated") && (
                <label>{t("env.value")} {item ? "(" + item.unit + ")" : ""}<input name="value" type="number" step="any" required /></label>
              )}
              {qualifier === "below_detection" && (
                <label>{t("env.detectionLimit")} {item ? "(" + item.unit + ")" : ""}<input name="detectionLimit" type="number" step="any" required /></label>
              )}
              {item?.source === "laboratory" && qualifier !== "missing" && (
                <>
                  <label>{t("env.sampleId")}<input name="sampleId" required /></label>
                  <label>{t("env.collector")}<input name="collector" /></label>
                  <label>{t("env.custody")}<input name="custody" /></label>
                  <label>{t("env.method")}<input name="method" required /></label>
                  <label>{t("env.laboratory")}<input name="laboratory" required /></label>
                  <label>{t("env.labReport")}<input name="report" type="file" accept="application/pdf,image/jpeg,image/png" required /></label>
                </>
              )}
              {item?.source === "instrument" && qualifier !== "missing" && (
                <>
                  <label>{t("env.instrument")}<input name="instrumentRef" required /></label>
                  <label>{t("env.calibration")}<input name="calibrationRef" /></label>
                </>
              )}
              <label>{t("env.note")}<textarea name="note" required={qualifier === "estimated" || qualifier === "missing"} /></label>
            </div>
          </SaveForm>
        </section>
      )}

      {p.canOperate && (
        <section>
          <h2>{t("env.volumes")}</h2>
          <p>{t("env.volumesHelp")}</p>
          <SaveForm
            label={t("common.save")}
            testId="flow-form"
            onSave={async (f) => {
              await api.post(base + "/flows", { flowDate: str(f, "date"), stream: str(f, "stream"), qualifier: str(f, "qualifier"), volumeKl: numOrNull(f, "volume"), note: str(f, "note") });
              setFlowQ("measured");
            }}
          >
            <div className="reg-fields">
              <label>{t("env.date")}<input name="date" type="date" required max={p.today} defaultValue={p.today} /></label>
              <label>{t("env.stream")}
                <select name="stream" required>{STREAMS.map((s) => <option key={s} value={s}>{t("env.stream." + s)}</option>)}</select>
              </label>
              <label>{t("env.readingIs")}
                <select name="qualifier" value={flowQ} onChange={(e) => setFlowQ(e.target.value)}>
                  {["measured", "estimated", "missing"].map((q) => <option key={q} value={q}>{t("env.q." + q)}</option>)}
                </select>
              </label>
              {flowQ !== "missing" && <label>{t("env.volume")}<input name="volume" type="number" min="0" step="any" required /></label>}
              <label>{t("env.flowNote")}<input name="note" required={flowQ !== "measured"} /></label>
            </div>
          </SaveForm>
        </section>
      )}

      {p.canOperate && (
        <section>
          <h2>{t("env.shiftLog")}</h2>
          <SaveForm
            label={t("common.save")}
            testId="log-form"
            onSave={async (f) => {
              await api.post(base + "/logs", {
                clientId: uuid(), logDate: str(f, "date"), shift: str(f, "shift"), operatingHours: Number(str(f, "hours")),
                downtimeMinutes: Number(str(f, "downtime") || 0), downtimeReason: str(f, "reason"), maintenance: str(f, "maintenance"),
                sludgeGeneratedKg: numOrNull(f, "sludgeIn"), sludgeDisposedKg: numOrNull(f, "sludgeOut"), sludgeDisposalRef: str(f, "sludgeRef"),
                handoverNotes: str(f, "handover"), unresolvedIssues: str(f, "issues"),
              });
              logs.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.date")}<input name="date" type="date" required max={p.today} defaultValue={p.today} /></label>
              <label>{t("env.shift")}<input name="shift" required maxLength={20} /></label>
              <label>{t("env.hours")}<input name="hours" type="number" min="0" max="24" step="any" required /></label>
              <label>{t("env.downtime")}<input name="downtime" type="number" min="0" max="1440" /></label>
              <label>{t("env.downtimeReason")}<input name="reason" /></label>
              <label>{t("env.maintenance")}<textarea name="maintenance" /></label>
              <label>{t("env.sludgeIn")}<input name="sludgeIn" type="number" min="0" step="any" /></label>
              <label>{t("env.sludgeOut")}<input name="sludgeOut" type="number" min="0" step="any" /></label>
              <label>{t("env.sludgeRef")}<input name="sludgeRef" /></label>
              <label>{t("env.handover")}<textarea name="handover" /></label>
              <label>{t("env.issues")}<textarea name="issues" /></label>
            </div>
          </SaveForm>
        </section>
      )}

      <section>
        <h2>{t("env.records")}</h2>
        <label>{t("env.month")}<input type="month" value={period} onChange={(e) => e.target.value && setPeriod(e.target.value)} /></label>
        {(results.error || logs.error) && <p role="alert">{results.error || logs.error}</p>}
        <h3>{t("env.results")}</h3>
        {results.data && !results.data.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {results.data?.map((r) => (
            <li key={r.id}>
              <Link to={"/environment/results/" + r.id}>{r.point_code} · {r.parameter}</Link>
              <b>{shown(r, t)}</b>
              <span>{when(r.sampled_at)} · {t("env.source." + r.source)} · {r.recorded_name}</span>
              <span>{t("env.rs." + r.status)}{r.status === "validated" ? " · " + t("env.ev." + r.evaluation) : ""}{r.exception_case ? " · " + r.exception_case : ""}</span>
              {r.canValidate && <Link className="btn" to={"/environment/results/" + r.id}>{t("env.review")}</Link>}
            </li>
          ))}
        </ul>
        <h3>{t("env.shiftLogs")}</h3>
        {logs.data && !logs.data.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {logs.data?.map((l) => (
            <li key={l.id}>
              <b>{l.log_date} · {l.shift}</b>
              <span>{l.operator} · {l.operating_hours} h{l.downtime_minutes ? " · " + t("env.downtime") + " " + l.downtime_minutes + " (" + l.downtime_reason + ")" : ""}</span>
              {l.handover_notes && <span>{t("env.handover")}: {l.handover_notes}</span>}
              {l.unresolved_issues && <span>{t("env.issues")}: {l.unresolved_issues}</span>}
              <span>{l.accepted_at ? t("env.acceptedBy") + " " + l.accepted_name + " · " + when(l.accepted_at) : t("env.notAccepted")}</span>
              {l.canAccept && (
                <button className="btn" onClick={() => api.post("/environment/logs/" + l.id + "/accept").then(logs.reload, (e) => logs.setError(e.message))}>
                  {t("env.accept")}
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>

      <MonthlyReport api={api} id={id} />

      {p.canOperate && (
        <section>
          <h2>{t("env.raise")}</h2>
          <SaveForm
            label={t("env.raiseSave")}
            primary={false}
            testId="raise-form"
            onSave={async (f) => {
              await api.post(base + "/exceptions", { kind: str(f, "kind"), summary: str(f, "summary"), detectedAt: new Date(str(f, "at")).toISOString() });
              plant.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("env.event")}
                <select name="kind" required defaultValue="">
                  <option value="" />
                  {["bypass", "abnormal_discharge", "equipment_failure"].map((k) => <option key={k} value={k}>{t("env.kind." + k)}</option>)}
                </select>
              </label>
              <label>{t("env.noticedAt")}<input name="at" type="datetime-local" required defaultValue={nowLocal()} /></label>
              <label>{t("env.whatHappened")}<textarea name="summary" required /></label>
            </div>
          </SaveForm>
        </section>
      )}

      {(p.canConfigure || p.canApprove) && <SetupSection api={api} plant={p} reload={plant.reload} />}
    </main>
  );
}

/* ------------------------------------------------------------------ monthly report (live figures and frozen copies) */
export function ReportBody({ r }: { r: Monthly }) {
  const { t } = useI18n();
  return (
    <div className="reg-print">
      <h3>{r.plant.siteCode} · {r.plant.code} · {r.period}</h3>
      <p>{t("env.generated")} {when(r.generatedAt)} · {r.procedureRef} {r.planRevision ? "· " + t("reg.revision") + " " + r.planRevision : ""}</p>
      <h3>{t("env.volumes")}</h3>
      <div className="reg-scroll"><table className="reg-table">
        <thead><tr><th>{t("env.stream")}</th><th>{t("env.total")}</th><th>{t("env.daysRead")}</th><th>{t("env.q.estimated")}</th><th>{t("env.lateEntries")}</th><th>{t("env.missingDays")}</th></tr></thead>
        <tbody>
          {STREAMS.map((s) => (
            <tr key={s}>
              <td>{t("env.stream." + s)}</td><td>{r.streams[s].totalKl}</td><td>{r.streams[s].daysWithVolume} / {r.balance.daysInPeriod}</td>
              <td>{r.streams[s].estimatedDays}</td><td>{r.streams[s].lateEntries}</td>
              <td>
                {r.streams[s].missingDays.length ? (
                  <details>
                    <summary>{r.streams[s].missingDays.length}</summary>
                    {r.streams[s].missingDays.map((d) => d.slice(8)).join(", ")}
                  </details>
                ) : "0"}
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p>{t("env.balanceTreatment", { days: r.balance.treatment.days, inlet: r.balance.treatment.inletKl, outlet: r.balance.treatment.outletKl, diff: r.balance.treatment.differenceKl })}</p>
      <p>{t("env.balanceDisposition", { days: r.balance.disposition.days, outlet: r.balance.disposition.outletKl, reuse: r.balance.disposition.reuseKl, discharge: r.balance.disposition.dischargeKl, diff: r.balance.disposition.unexplainedKl })}</p>
      <p>{t("env.capacityUse", { avg: r.balance.averageInletKld ?? "—", cap: r.balance.designCapacityKld })}</p>
      <h3>{t("env.results")}</h3>
      <div className="reg-scroll"><table className="reg-table">
        <thead><tr><th>{t("env.parameter")}</th><th>{t("env.count")}</th><th>min</th><th>max</th><th>{t("env.mean")}</th><th>{t("env.ev.exceeded")}</th><th>{t("env.q.missing")}</th><th>{t("env.limit")}</th></tr></thead>
        <tbody>
          {r.parameters.map((p) => (
            <tr key={p.pointCode + p.parameter}>
              <td>{p.pointCode} · {p.parameter} ({p.unit})</td><td>{p.results}</td><td>{p.min ?? "—"}</td><td>{p.max ?? "—"}</td><td>{p.mean ?? "—"}</td>
              <td>{p.exceeded}</td><td>{p.missing}</td><td>{p.limit || t("env.noLimit")}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <h3>{t("env.exceptions")}</h3>
      {!r.exceptions.length && <p>{t("env.noExceptionsMonth")}</p>}
      <ul className="reg-list">
        {r.exceptions.map((x) => (
          <li key={x.id}>
            <Link to={"/environment/exceptions/" + x.id}>{x.case_no}</Link>
            <span>{t("env.kind." + x.kind)} · {day(x.detected_at)} · {t("env.status." + x.status)}{x.closed_at ? " " + day(x.closed_at) : ""}{x.resample_passed ? " · " + t("env.resamplePassed") : ""}</span>
            <span>{x.summary}</span>
          </li>
        ))}
      </ul>
      <p>{t("env.logSummary", { logs: r.logs.logs, hours: r.logs.operating_hours, down: r.logs.downtime_minutes, sludgeIn: r.logs.sludge_generated_kg, sludgeOut: r.logs.sludge_disposed_kg, open: r.logs.handovers_not_accepted })}</p>
    </div>
  );
}

function MonthlyReport({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const [period, setPeriod] = useState(lastMonth());
  const [show, setShow] = useState(false);
  const report = useLoad(() => (show ? api.get<Monthly>("/environment/plants/" + id + "/monthly", { period }) : Promise.resolve(null)), [api, id, period, show]);
  const r = report.data;
  return (
    <section>
      <h2>{t("env.monthly")}</h2>
      <div className="reg-tools">
        <label>{t("env.month")}<input type="month" value={period} onChange={(e) => e.target.value && setPeriod(e.target.value)} /></label>
        <button className="btn" onClick={() => (show ? report.reload() : setShow(true))}>{t("env.showReport")}</button>
      </div>
      {report.error && <p role="alert">{report.error}</p>}
      {r && (
        <>
          <ReportBody r={r} />
          <button className="btn" onClick={() => api.download("/environment/plants/" + id + "/monthly", { period, export: true }).then((b) => saveBlob(b, r.plant.code + "-" + period + ".csv")).catch((e) => report.setError(e.message))}>{t("reg.export")}</button>
          <button className="btn" onClick={() => window.print()}>{t("reg.print")}</button>
          {r.canSubmit && (
            <button className="btn primary" onClick={() => api.post("/environment/plants/" + id + "/monthly", { period, previousRevision: r.revisions?.[0]?.revision || 0 }).then(report.reload, (e) => report.setError(e.message))}>
              {t("env.submitReport")}
            </button>
          )}
          <h3>{t("env.submitted")}</h3>
          {!r.revisions?.length && <p>{t("env.notSubmitted")}</p>}
          <ul className="reg-list">
            {r.revisions?.map((v) => (
              <li key={v.id}><Link to={"/environment/reports/" + v.id}>{t("reg.revision")} {v.revision}</Link><span>{when(v.submitted_at)} · {v.submitted_by}</span></li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ set-up: operators and the monitoring plan */
const blank = (): PlanItem => ({ key: "", pointCode: "", parameter: "", unit: "", source: "operator", frequency: "daily", conditionSeriesId: null, conditionNo: "", controlId: null });

function SetupSection({ api, plant, reload }: { api: Api; plant: Plant; reload: () => void }) {
  const { t } = useI18n();
  const setup = useLoad(() => (plant.canConfigure ? api.get<Setup>("/environment/setup/" + plant.site_id) : Promise.resolve(null)), [api, plant.site_id, plant.canConfigure]);
  const [rows, setRows] = useState<PlanItem[]>(() => (plant.proposed || plant.plan)?.items.map((i) => ({ ...i })) || [blank()]);
  const [message, setMessage] = useState("");
  const set = (n: number, patch: Partial<PlanItem>) => setRows((all) => all.map((r, i) => (i === n ? { ...r, ...patch } : r)));
  const base = "/environment/plants/" + plant.id;
  return (
    <section>
      <h2>{t("env.setup")}</h2>
      {message && <p role="status">{message}</p>}
      {setup.error && <p role="alert">{setup.error}</p>}
      {plant.proposed && (
        <p>
          {t("env.proposed", { rev: plant.proposed.revision })}{" "}
          {plant.canApprove && (
            <button className="btn primary" onClick={() => api.post(base + "/plan/" + plant.proposed!.revision + "/approve").then(reload, (e) => setMessage(e.message))}>
              {t("env.approvePlan")}
            </button>
          )}
        </p>
      )}
      {plant.canConfigure && setup.data && (
        <>
          <h3>{t("env.operators")}</h3>
          <SaveForm
            label={t("common.save")}
            primary={false}
            keep
            testId="operators-form"
            onSave={async (f) => {
              await api.post(base + "/operators", { userIds: f.getAll("op").map(String) });
              reload();
            }}
          >
            <div className="reg-fields">
              {setup.data.people.map((u) => (
                <label key={u.id} style={{ flexDirection: "row", alignItems: "center" }}>
                  <input type="checkbox" name="op" value={u.id} defaultChecked={plant.operators.some((o) => o.id === u.id)} /> {u.name}
                </label>
              ))}
            </div>
          </SaveForm>
          <h3>{t("env.planEditor")}</h3>
          <p>{t("env.planHelp")}</p>
          <SaveForm
            label={t("env.proposePlan")}
            keep
            testId="plan-form"
            onSave={async (f) => {
              await api.post(base + "/plan", { previousRevision: plant.planRevision, procedureRef: str(f, "procedure"), items: rows });
              setMessage(t("env.planSent"));
              reload();
            }}
          >
            <label>{t("env.procedure")}<input name="procedure" required defaultValue={(plant.proposed || plant.plan)?.procedure_ref || ""} /></label>
            {rows.map((r, n) => (
              <fieldset key={n} className="reg-fields">
                <legend>{t("env.planLine")} {n + 1}</legend>
                <label>{t("env.lineKey")}<input required pattern="[a-z0-9_-]{1,40}" value={r.key} onChange={(e) => set(n, { key: e.target.value })} /></label>
                <label>{t("env.point")}
                  <select required value={r.pointCode} onChange={(e) => set(n, { pointCode: e.target.value })}>
                    <option value="" />
                    {plant.points.map((pt) => <option key={pt.code} value={pt.code}>{pt.code} · {pt.name}</option>)}
                  </select>
                </label>
                <label>{t("env.parameter")}<input required value={r.parameter} onChange={(e) => set(n, { parameter: e.target.value })} /></label>
                <label>{t("env.unit")}<input required value={r.unit} onChange={(e) => set(n, { unit: e.target.value })} /></label>
                <label>{t("env.sourceOf")}
                  <select value={r.source} onChange={(e) => set(n, { source: e.target.value })}>
                    {["operator", "instrument", "laboratory"].map((s) => <option key={s} value={s}>{t("env.source." + s)}</option>)}
                  </select>
                </label>
                <label>{t("env.frequency")}
                  <select value={r.frequency} onChange={(e) => set(n, { frequency: e.target.value })}>
                    {["shift", "daily", "weekly", "monthly", "as_required"].map((s) => <option key={s} value={s}>{t("env.freq." + s)}</option>)}
                  </select>
                </label>
                <label>{t("env.condition")}
                  <select
                    value={r.conditionSeriesId ? r.conditionSeriesId + "|" + r.conditionNo : ""}
                    onChange={(e) => {
                      const [series, no] = e.target.value.split("|");
                      set(n, { conditionSeriesId: series || null, conditionNo: no || "" });
                    }}
                  >
                    <option value="">{t("env.noLimit")}</option>
                    {setup.data!.conditions.map((c) => (
                      <option key={c.series_id + c.condition_no} value={c.series_id + "|" + c.condition_no}>
                        {c.reference_no} · {c.condition_no} · {c.parameter} {c.limit_min ?? ""}{c.limit_min != null && c.limit_max != null ? "–" : c.limit_max != null ? "≤ " : c.limit_min != null ? " ≤" : ""}{c.limit_max ?? ""} {c.unit}
                      </option>
                    ))}
                  </select>
                </label>
                <label>{t("env.control")}
                  <select value={r.controlId || ""} onChange={(e) => set(n, { controlId: e.target.value || null })}>
                    <option value="">{t("common.none")}</option>
                    {setup.data!.controls.map((c) => <option key={c.id} value={c.id}>{c.standard}:{c.edition} · {c.clause_ref} · {c.process}</option>)}
                  </select>
                </label>
                <button type="button" className="btn" onClick={() => setRows((all) => all.filter((_, i) => i !== n))} disabled={rows.length === 1}>{t("common.remove")}</button>
              </fieldset>
            ))}
            <button type="button" className="btn" onClick={() => setRows((all) => [...all, blank()])}>{t("env.addLine")}</button>
          </SaveForm>
          <h3>{t("env.missed")}</h3>
          <p>{t("env.missedHelp")}</p>
          <button className="btn" onClick={() => api.post<{ opened: string[] }>(base + "/missed-check").then((r) => setMessage(t("env.missedDone", { count: r.opened.length })), (e) => setMessage(e.message))}>
            {t("env.missedCheck")}
          </button>
        </>
      )}
    </section>
  );
}
