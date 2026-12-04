/* Emergency drills: planned against an approved plan, recorded with attendance and headcount, reviewed, and closed by someone else. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { saveBlob } from "./Investigations";
import { SaveForm, nowLocal, numOrNull, str, useLoad, uuid, when, type Person } from "./envKit";
import { SitePick, useSites } from "./susKit";
import type { I18n } from "./types";
import "./registers.css";

type Row = { id: string; case_no: string; site_code: string; plan_code: string; plan_title: string; plan_revision: number; kind: string; scenario: string; planned_at: string; started_at: string | null; status: string; coordinator: string; mine: boolean; overdue: boolean; attended: number; gaps: number; i_attended: boolean; expected_count: number | null; accounted_count: number | null };
type Attendee = { user_id: string | null; name: string; employer: string };
type Finding = { id: string; number: number; kind: string; description: string; actions: { id: string; case_no: string; title: string; status: string }[] };
type Drill = Row & {
  site_id: string; plan_id: string; revision: number; ended_at: string | null; minutes_to_account: number | null; headcount_source: string; unaccounted_note: string; summary: string;
  debrief: string; closure_note: string; cancel_reason: string; closed_at: string | null; areas: { code: string; name_i18n: I18n }[]; iAttended: boolean; full: boolean;
  attendance: Attendee[]; findings: Finding[]; events: { kind: string; at: string; body: string; actor: string | null }[]; people?: Person[];
  canHold: boolean; canRecord: boolean; canCorrect: boolean; canAssign: boolean; canCancel: boolean; canClose: boolean;
};
type Setup = { plans: { id: string; code: string; title: string; revision: number | null }[]; areas: { id: string; code: string; name_i18n: I18n }[]; people: Person[] };

export default function Drills({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <DrillPage api={api} id={id} /> : <DrillList api={api} />;
}

/** People with a login are ticked; visitors and contract workers are written one per line as "name, employer". */
function People({ people, from }: { people: Person[]; from?: Attendee[] }) {
  const { t } = useI18n();
  const ticked = new Set((from || []).map((a) => a.user_id));
  return (
    <>
      <fieldset className="reg-fields">
        <legend>{t("drl.attendees")}</legend>
        {people.map((p) => (
          <label key={p.id} style={{ flexDirection: "row", alignItems: "center" }}>
            <input type="checkbox" name="attendee" value={p.id} defaultChecked={ticked.has(p.id)} /> {p.name}
          </label>
        ))}
      </fieldset>
      <label>{t("drl.others")}
        <textarea name="others" rows={3} defaultValue={(from || []).filter((a) => !a.user_id).map((a) => [a.name, a.employer].filter(Boolean).join(", ")).join("\n")} />
      </label>
    </>
  );
}

const attendees = (f: FormData) =>
  f.getAll("attendee").map((id) => ({ userId: String(id) })).concat(
    str(f, "others").split("\n").map((l) => l.split(",").map((x) => x.trim())).filter((c) => c[0]).map((c) => ({ name: c[0], employer: c[1] || "" })) as never[]);

function DrillList({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [all, setAll] = useState(false);
  const list = useLoad(() => api.get<{ drills: Row[]; sites: string[]; officerSites: string[] }>("/drills", { status: all ? "all" : "open" }), [api, all]);
  const { sites, site, setSite } = useSites(api, list.data?.officerSites);
  const setup = useLoad(() => (site ? api.get<Setup>("/drills/setup/" + site) : Promise.resolve(null)), [api, site]);
  const ready = setup.data?.plans.filter((p) => p.revision) || [];
  return (
    <main className="page sw-register">
      <h1>{t("nav.drills")}</h1>
      <p>{t("drl.intro")}</p>
      <p><Link className="btn" to="/emergency-plans">{t("nav.emergencyPlans")}</Link></p>
      {list.error && <p role="alert">{list.error}</p>}
      <h2>{all ? t("drl.all") : t("drl.open")}</h2>
      {list.data && !list.data.drills.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {list.data?.drills.map((g) => (
          <li key={g.id}>
            <Link to={"/drills/" + g.id}>{g.case_no}</Link>
            <b>{t("drl.status." + g.status)}{g.overdue ? " · " + t("drl.overdue") : ""}</b>
            <span>{g.site_code} · {t("drl.kind." + g.kind)} · {g.plan_code} {g.plan_title} · {when(g.started_at || g.planned_at)}</span>
            <span>{t("drl.coordinator")}: {g.coordinator}{g.mine ? " · " + t("drl.youCoordinate") : ""}{g.i_attended ? " · " + t("drl.youAttended") : ""}</span>
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => setAll((v) => !v)}>{all ? t("fire.showOpen") : t("fire.showAll")}</button>
      {sites.length > 0 && (
        <>
          <button className="btn" onClick={() => api.download("/drills", { status: "all", export: true }).then((b) => saveBlob(b, "drill-register.csv")).catch((e) => list.setError(e.message))}>{t("reg.export")}</button>
          <section>
            <h2>{t("drl.plan")}</h2>
            <p>{t("drl.planHelp")}</p>
            <SitePick sites={sites} site={site} setSite={setSite} />
            {site && setup.data && !ready.length && <p role="alert">{t("drl.noPlan")}</p>}
            {site && setup.data && ready.length > 0 && (
              <SaveForm label={t("drl.planSave")} testId="drill-form" onSave={async (f) => {
                await api.post("/drills", { clientId: uuid(), siteId: site, planId: str(f, "plan"), kind: str(f, "kind"), scenario: str(f, "scenario"), plannedAt: new Date(str(f, "at")).toISOString(),
                  areaIds: f.getAll("area").map(String), coordinatorUserId: str(f, "coordinator") });
                list.reload();
              }}>
                <div className="reg-fields">
                  <label>{t("drl.planOf")}<select name="plan" required defaultValue=""><option value="" />{ready.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title} · {t("reg.revision")} {p.revision}</option>)}</select></label>
                  <label>{t("drl.kindOf")}<select name="kind" defaultValue="evacuation">{["evacuation", "tabletop", "functional"].map((k) => <option key={k} value={k}>{t("drl.kind." + k)}</option>)}</select></label>
                  <label>{t("drl.plannedAt")}<input name="at" type="datetime-local" required defaultValue={nowLocal()} /></label>
                  <label>{t("drl.coordinator")}<select name="coordinator" required defaultValue=""><option value="" />{setup.data.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
                </div>
                <label>{t("drl.scenario")}<textarea name="scenario" required /></label>
                <fieldset className="reg-fields">
                  <legend>{t("drl.areas")}</legend>
                  {setup.data.areas.map((a) => <label key={a.id} style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" name="area" value={a.id} /> {a.code} · {pick(a.name_i18n)}</label>)}
                </fieldset>
              </SaveForm>
            )}
          </section>
        </>
      )}
    </main>
  );
}

function DrillPage({ api, id }: { api: Api; id: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Drill>("/drills/" + id), [api, id]);
  const g = res.data;
  if (!g) return <main className="page sw-register"><h1>{t("nav.drills")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/drills/" + g.id;
  const send = async (path: string, body: object) => { await api.post(url + path, { revision: g.revision, ...body }); res.reload(); };
  const done = g.status !== "planned" && g.status !== "cancelled";
  return (
    <main className="page sw-register">
      <Link to="/drills">{t("nav.drills")}</Link>
      <h1>{g.case_no}</h1>
      <p>
        <b data-testid="drill-status">{t("drl.status." + g.status)}</b> · {g.site_code} · {t("drl.kind." + g.kind)} · {when(g.started_at || g.planned_at)}
        <br />
        {t("drl.planOf")}: <Link to={"/emergency-plans/" + g.plan_id}>{g.plan_code} · {g.plan_title}</Link> · {t("reg.revision")} {g.plan_revision}
        <br />
        {t("drl.scenario")}: <b>{g.scenario}</b>
        <br />
        {t("drl.areas")}: {g.areas.length ? g.areas.map((a) => a.code + " " + pick(a.name_i18n)).join(", ") : t("drl.wholeSite")} · {t("drl.coordinator")}: {g.coordinator}
        {g.status === "cancelled" && <><br /><b>{g.cancel_reason}</b></>}
      </p>
      {res.error && <p role="alert">{res.error} <button className="btn" onClick={res.reload}>{t("reg.reload")}</button></p>}
      {done && (
        <section>
          <h2>{t("drl.headcount")}</h2>
          <p data-testid="headcount">
            <b>{t("drl.accounted", { accounted: g.accounted_count ?? 0, expected: g.expected_count ?? 0 })}</b>
            {g.minutes_to_account != null ? " · " + t("drl.minutes", { minutes: Number(g.minutes_to_account) }) : ""} · {t("drl.attended", { count: g.attended })}
          </p>
          <p data-testid="my-attendance">{g.iAttended ? t("drl.youAttended") : t("drl.youNotListed")}</p>
          <p>{g.summary}</p>
          {g.full && (
            <>
              <p>{t("drl.headcountSource")}: {g.headcount_source}{g.unaccounted_note ? <><br /><b>{t("drl.unaccounted")}:</b> {g.unaccounted_note}</> : null}</p>
              <details data-testid="attendance">
                <summary>{t("drl.attendanceList", { count: g.attendance.length })}</summary>
                <ul className="reg-list">{g.attendance.map((a, n) => <li key={n}><span>{a.name}{a.employer ? " · " + a.employer : ""}{a.user_id ? "" : " · " + t("drl.noLogin")}</span></li>)}</ul>
              </details>
            </>
          )}
        </section>
      )}
      {g.canHold && g.people && (
        <section>
          <h2>{t("drl.record")}</h2>
          <p>{t("drl.recordHelp")}</p>
          <SaveForm label={t("drl.recordSave")} testId="held-form" onSave={(f) => send("/held", {
            startedAt: new Date(str(f, "start")).toISOString(), endedAt: new Date(str(f, "end")).toISOString(), expectedCount: Number(str(f, "expected")), accountedCount: Number(str(f, "accounted")),
            minutesToAccount: numOrNull(f, "minutes"), headcountSource: str(f, "source"), unaccountedNote: str(f, "unaccounted"), summary: str(f, "summary"), attendees: attendees(f) })}>
            <div className="reg-fields">
              <label>{t("drl.startedAt")}<input name="start" type="datetime-local" required max={nowLocal()} /></label>
              <label>{t("drl.endedAt")}<input name="end" type="datetime-local" required max={nowLocal()} /></label>
              <label>{t("drl.expected")}<input name="expected" type="number" min="0" step="1" required /></label>
              <label>{t("drl.accountedFor")}<input name="accounted" type="number" min="0" step="1" required /></label>
              <label>{t("drl.minutesTo")}<input name="minutes" type="number" min="0" step="any" /></label>
              <label>{t("drl.headcountSource")}<input name="source" required /></label>
            </div>
            <label>{t("drl.unaccounted")}<textarea name="unaccounted" /></label>
            <label>{t("drl.summary")}<textarea name="summary" required /></label>
            <People people={g.people} />
          </SaveForm>
        </section>
      )}
      {g.full && done && (
        <section>
          <h2>{t("drl.findings")}</h2>
          {!g.findings.length && <p>{t("drl.noFindings")}</p>}
          <ul className="reg-list">
            {g.findings.map((f) => (
              <li key={f.id} data-testid={"finding-" + f.number}>
                <b>{f.number} · {t("drl.finding." + f.kind)}</b>
                <span>{f.description}</span>
                {f.actions.map((a) => <span key={a.id}>{a.case_no} · {a.title} · {t("action.status." + a.status)}</span>)}
                {f.kind === "gap" && !f.actions.length && <span>{t("drl.needsAction")}</span>}
                {g.canAssign && f.kind === "gap" && g.people && (
                  <SaveForm label={t("reg.assign")} primary={false} testId={"finding-action-" + f.number} onSave={async (x) => {
                    await api.post("/drills/findings/" + f.id + "/actions", { revision: g.revision, action: { clientUuid: uuid(), title: str(x, "title"), problem: f.description, actionType: "corrective",
                      controlLevel: "engineering", ownerUserId: str(x, "owner"), band: str(x, "band"), interimControl: str(x, "interim") } });
                    res.reload();
                  }}>
                    <div className="reg-fields">
                      <label>{t("reg.actionTitle")}<input name="title" required /></label>
                      <label>{t("env.actionOwner")}<select name="owner" required defaultValue=""><option value="" />{g.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
                      <label>{t("reg.band")}<select name="band" required defaultValue="moderate">{["low", "moderate", "high"].map((b) => <option key={b} value={b}>{t("band." + b)}</option>)}</select></label>
                      <label>{t("drl.interim")}<input name="interim" /></label>
                    </div>
                  </SaveForm>
                )}
              </li>
            ))}
          </ul>
          {g.canRecord && (
            <SaveForm label={t("drl.addFinding")} primary={false} testId="finding-form" onSave={(f) => send("/findings", { kind: str(f, "kind"), description: str(f, "description") })}>
              <div className="reg-fields">
                <label>{t("drl.findingKind")}<select name="kind" defaultValue="gap"><option value="gap">{t("drl.finding.gap")}</option><option value="worked_well">{t("drl.finding.worked_well")}</option></select></label>
                <label>{t("drl.findingText")}<textarea name="description" required /></label>
              </div>
            </SaveForm>
          )}
        </section>
      )}
      {g.canCorrect && g.people && (
        <section>
          <h2>{t("drl.correct")}</h2>
          <SaveForm label={t("drl.correctSave")} primary={false} keep testId="attendance-form" onSave={(f) => send("/attendance", { attendees: attendees(f), reason: str(f, "reason") })}>
            <People people={g.people} from={g.attendance} key={g.revision} />
            <label>{t("sus.reason")}<input name="reason" required /></label>
          </SaveForm>
        </section>
      )}
      {g.full && done && (
        <section>
          <h2>{t("drl.review")}</h2>
          <p>{g.debrief || t("drl.notReviewed")}</p>
          {g.canRecord && (
            <SaveForm label={t("drl.reviewSave")} testId="review-form" onSave={(f) => send("/review", { note: str(f, "note") })}>
              <label>{t("drl.debrief")}<textarea name="note" required /></label>
            </SaveForm>
          )}
          <h2>{t("env.closure")}</h2>
          <p>{g.closed_at ? t("aud.closedOn", { at: when(g.closed_at) }) + " · " + g.closure_note : t("drl.closureHelp")}</p>
          {g.canClose && (
            <SaveForm label={t("drl.close")} testId="close-form" onSave={(f) => send("/close", { note: str(f, "note") })}>
              <label>{t("env.closeNote")}<textarea name="note" required /></label>
            </SaveForm>
          )}
        </section>
      )}
      {g.canCancel && (
        <section>
          <h2>{t("drl.cancel")}</h2>
          <SaveForm label={t("drl.cancel")} primary={false} testId="cancel-form" onSave={(f) => send("/cancel", { note: str(f, "note") })}>
            <label>{t("sus.reason")}<input name="note" required /></label>
          </SaveForm>
        </section>
      )}
      {g.full && (
        <section>
          <h2>{t("reg.timeline")}</h2>
          <ul className="reg-list">{g.events.map((e, n) => <li key={n}><b>{t("drl.event." + e.kind)}</b><span>{when(e.at)} · {e.actor || t("common.system")}</span><span>{e.body}</span></li>)}</ul>
        </section>
      )}
    </main>
  );
}
