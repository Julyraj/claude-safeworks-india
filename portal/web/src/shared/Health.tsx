/* Occupational-health records. What each person sees is decided by the server: the fitness register, their own record, or a person's file for the custodian. */
import { Link, useNavigate, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, str, useLoad, uuid, type Person } from "./envKit";
import { SitePick, qty, useSites } from "./susKit";
import "./registers.css";

type Row = { enrolment_id: string; user_id: string; name: string; programme_id: string; code: string; programme: string; site_id: string; site_code: string; reason: string; exam_id: string | null; exam_on: string | null; outcome: string | null; restrictions: string | null; next_due: string | null; overdue: boolean };
type Programme = { id: string; site_id: string; site_code: string; code: string; name: string; hazard: string; interval_months: number; basis: string; status: string; author_id: string; author: string; enrolled: number };
type Overview = { sites: string[]; registerSites: string[]; custodianSites: string[]; headSites: string[]; officerSites: string[]; custodians: { id: string; site_id: string; site_code: string; user_id: string; name: string }[]; programmes: Programme[]; register: Row[]; mine: Row[] };
type ExamRow = { id: string; code: string; programme: string; site_code?: string; exam_on: string; examiner: string; outcome: string; restrictions: string; next_due: string; document_name: string; superseded?: boolean; superseded_by?: string | null; correction_reason?: string };
type ExposureRow = { id: string; site_code?: string; agent: string; measured_on: string; value: string; unit: string; duration: string; method: string; sampled_by: string; reference_value: string; note: string; document_name: string; voided_at?: string | null; void_reason?: string };
type Exam = ExamRow & { site_id: string; programme_id: string; user_id: string; name: string; examiner_reg: string; clinical: { findings: string; advice: string } | null; canCorrect: boolean; corrects_id: string | null };
const OUTCOMES = ["fit", "fit_with_restrictions", "temporarily_unfit", "unfit_for_task"];
const FILES = "application/pdf,image/jpeg,image/png";

export default function Health({ api }: { api: Api }) {
  const { view, id, site } = useParams();
  if (view === "mine") return <Mine api={api} />;
  if (view === "exam" && id) return <ExamPage api={api} id={id} />;
  if (view === "person" && id && site) return <PersonFile api={api} id={id} site={site} />;
  return <Home api={api} />;
}

function Fitness({ r }: { r: { outcome: string | null; restrictions: string | null; next_due: string | null; overdue?: boolean; exam_on: string | null } }) {
  const { t } = useI18n();
  if (!r.outcome) return <><b>{t("hlt.noExam")}</b> · {t("hlt.due")}</>;
  return (
    <>
      <b>{t("hlt.outcome." + r.outcome)}</b>{r.restrictions ? " · " + r.restrictions : ""} · {t("hlt.examOn")} {r.exam_on} · {t("hlt.nextDue")} {r.next_due}{r.overdue ? " · " + t("hlt.overdue") : ""}
    </>
  );
}

function Notice() {
  const { t } = useI18n();
  return <p role="note" className="reg-emergency"><b>{t("hlt.notice")}</b></p>;
}

function ExamFields({ from }: { from?: Exam }) {
  const { t } = useI18n();
  return (
    <>
      <div className="reg-fields">
        <label>{t("hlt.examOn")}<input name="on" type="date" required max={localToday()} defaultValue={from?.exam_on || localToday()} /></label>
        <label>{t("hlt.examiner")}<input name="examiner" required defaultValue={from?.examiner || ""} /></label>
        <label>{t("hlt.examinerReg")}<input name="reg" defaultValue={from?.examiner_reg || ""} /></label>
        <label>{t("hlt.outcomeOf")}<select name="outcome" required defaultValue={from?.outcome || ""}><option value="" />{OUTCOMES.map((o) => <option key={o} value={o}>{t("hlt.outcome." + o)}</option>)}</select></label>
        <label>{t("hlt.nextDue")}<input name="due" type="date" required min={localToday()} defaultValue={from?.next_due || ""} /></label>
        <label>{t("hlt.report")}<input name="document" type="file" accept={FILES} /></label>
      </div>
      <label>{t("hlt.restrictions")}<textarea name="restrictions" defaultValue={from?.restrictions || ""} /></label>
      <label>{t("hlt.findings")}<textarea name="findings" defaultValue={from?.clinical?.findings || ""} /></label>
      <label>{t("hlt.advice")}<textarea name="advice" defaultValue={from?.clinical?.advice || ""} /></label>
    </>
  );
}

async function examBody(f: FormData) {
  const file = f.get("document") as File | null;
  return { clientId: uuid(), examOn: str(f, "on"), examiner: str(f, "examiner"), examinerReg: str(f, "reg"), outcome: str(f, "outcome"), restrictions: str(f, "restrictions"), nextDue: str(f, "due"),
    findings: str(f, "findings"), advice: str(f, "advice"), document: file && file.size ? await readFile(file) : null };
}

function Home({ api }: { api: Api }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Overview>("/health-records"), [api]);
  const d = res.data;
  const manage = useSites(api, d ? [...new Set(d.officerSites.concat(d.headSites))] : undefined);
  const site = manage.site;
  const setup = useLoad(() => (site && d?.officerSites.includes(site) ? api.get<{ people: Person[] }>("/health-records/setup/" + site) : Promise.resolve(null)), [api, site, d?.officerSites.join()]);
  const meId = manage.me?.id;
  const people = <>{setup.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</>;
  const post = (path: string, body?: object) => api.post("/health-records" + path, body).then(res.reload);
  return (
    <main className="page sw-register">
      <h1>{t("nav.healthRecords")}</h1>
      <Notice />
      {res.error && <p role="alert">{res.error}</p>}
      <section>
        <h2>{t("hlt.mine")}</h2>
        {d && !d.mine.length && <p>{t("hlt.mineNone")}</p>}
        <ul className="reg-list" data-testid="my-programmes">
          {d?.mine.map((r) => <li key={r.enrolment_id}><b>{r.code} · {r.programme}</b><span><Fitness r={r} /></span></li>)}
        </ul>
        <p><Link className="btn" to="/health-records/mine">{t("hlt.openMine")}</Link></p>
        <h3>{t("hlt.custodians")}</h3>
        <p>{t("hlt.custodiansHelp")}</p>
        {d && !d.custodians.length && <p>{t("hlt.noCustodian")}</p>}
        <ul className="reg-list" data-testid="custodians">
          {d?.custodians.map((k) => (
            <li key={k.id}>
              <b>{k.name}</b><span>{k.site_code}</span>
              {d.headSites.includes(k.site_id) && (
                <SaveForm label={t("hlt.endCustodian")} primary={false} testId="end-custodian-form" onSave={(f) => post("/custodians/" + k.id + "/end", { reason: str(f, "reason") })}>
                  <label>{t("sus.reason")}<input name="reason" required /></label>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </section>
      {d && d.registerSites.length > 0 && (
        <section>
          <h2>{t("hlt.register")}</h2>
          <p>{t("hlt.registerHelp")}</p>
          {!d.register.length && <p>{t("reg.noRecords")}</p>}
          <ul className="reg-list" data-testid="register">
            {d.register.map((r) => (
              <li key={r.enrolment_id} data-testid={"row-" + r.code + "-" + r.user_id}>
                {d.custodianSites.includes(r.site_id) ? <Link to={"/health-records/person/" + r.user_id + "/" + r.site_id}>{r.name}</Link> : <b>{r.name}</b>}
                <span>{r.site_code} · {r.code} {r.programme}{r.reason ? " · " + r.reason : ""}</span>
                <span><Fitness r={r} /></span>
              </li>
            ))}
          </ul>
          <button className="btn" onClick={() => api.download("/health-records", { export: true }).then((b) => saveBlob(b, "fitness-register.csv")).catch((e) => res.setError(e.message))}>{t("reg.export")}</button>
        </section>
      )}
      <section>
        <h2>{t("hlt.programmes")}</h2>
        {d && !d.programmes.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {d?.programmes.map((g) => (
            <li key={g.id}>
              <b>{g.code} · {g.name}</b>
              <span>{g.site_code} · {g.hazard} · {t("hlt.every", { months: g.interval_months })}{g.basis ? " · " + g.basis : ""}</span>
              <span>{g.status === "approved" ? t("hlt.enrolled", { count: g.enrolled }) : t("hlt.programmeWaiting") + " · " + g.author}</span>
              {g.status === "proposed" && d.headSites.includes(g.site_id) && g.author_id !== meId && (
                <button className="btn primary" data-testid={"approve-programme-" + g.code} onClick={() => post("/programmes/" + g.id + "/approve").catch((e) => res.setError(e.message))}>{t("hlt.approveProgramme")}</button>
              )}
            </li>
          ))}
        </ul>
      </section>
      {manage.sites.length > 0 && d && (
        <>
          <SitePick sites={manage.sites} site={site} setSite={manage.setSite} />
          {site && d.headSites.includes(site) && (
            <section>
              <h2>{t("hlt.appoint")}</h2>
              <p>{t("hlt.appointHelp")}</p>
              <SaveForm label={t("hlt.appointSave")} primary={false} testId="custodian-form" onSave={(f) => post("/custodians", { siteId: site, userId: str(f, "user"), reason: str(f, "reason") })}>
                <div className="reg-fields">
                  <label>{t("hlt.person")}<select name="user" required defaultValue=""><option value="" />{people}</select></label>
                  <label>{t("sus.reason")}<input name="reason" required /></label>
                </div>
              </SaveForm>
            </section>
          )}
          {site && d.officerSites.includes(site) && (
            <>
              <section>
                <h2>{t("hlt.addProgramme")}</h2>
                <p>{t("hlt.programmeHelp")}</p>
                <SaveForm label={t("hlt.programmeSave")} primary={false} testId="programme-form" onSave={(f) => post("/programmes", { siteId: site, code: str(f, "code"), name: str(f, "name"), hazard: str(f, "hazard"), intervalMonths: Number(str(f, "months")), basis: str(f, "basis") })}>
                  <div className="reg-fields">
                    <label>{t("hlt.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
                    <label>{t("hlt.name")}<input name="name" required /></label>
                    <label>{t("hlt.interval")}<input name="months" type="number" min="1" max="120" step="1" required /></label>
                    <label>{t("hlt.basis")}<input name="basis" /></label>
                  </div>
                  <label>{t("hlt.hazard")}<textarea name="hazard" required /></label>
                </SaveForm>
              </section>
              <section>
                <h2>{t("hlt.enrol")}</h2>
                <SaveForm label={t("hlt.enrolSave")} primary={false} testId="enrol-form" onSave={(f) => post("/programmes/" + str(f, "programme") + "/enrolments", { userId: str(f, "user"), reason: str(f, "reason") })}>
                  <div className="reg-fields">
                    <label>{t("hlt.programme")}<select name="programme" required defaultValue=""><option value="" />{d.programmes.filter((g) => g.site_id === site && g.status === "approved").map((g) => <option key={g.id} value={g.id}>{g.code} · {g.name}</option>)}</select></label>
                    <label>{t("hlt.person")}<select name="user" required defaultValue=""><option value="" />{people}</select></label>
                    <label>{t("hlt.enrolReason")}<input name="reason" /></label>
                  </div>
                </SaveForm>
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}

function ExamList({ api, exams, link }: { api: Api; exams: ExamRow[]; link: boolean }) {
  const { t } = useI18n();
  return (
    <ul className="reg-list" data-testid="exams">
      {exams.map((e) => (
        <li key={e.id}>
          {link ? <Link to={"/health-records/exam/" + e.id}>{e.code} · {e.exam_on}</Link> : <b>{e.code} · {e.programme} · {e.exam_on}</b>}
          <span><b>{t("hlt.outcome." + e.outcome)}</b>{e.restrictions ? " · " + e.restrictions : ""} · {t("hlt.nextDue")} {e.next_due}{e.superseded || e.superseded_by ? " · " + t("hlt.corrected") : ""}</span>
          <span>{e.examiner}{e.correction_reason ? " · " + e.correction_reason : ""}</span>
          {e.document_name && <button className="btn" data-testid="open-report" onClick={() => api.download("/health-records/exams/" + e.id + "/document").then((b) => saveBlob(b, e.document_name))}>{t("hlt.report")}</button>}
        </li>
      ))}
    </ul>
  );
}

function ExposureList({ api, rows, onVoid }: { api: Api; rows: ExposureRow[]; onVoid?: (id: string, reason: string) => Promise<unknown> }) {
  const { t } = useI18n();
  return (
    <ul className="reg-list" data-testid="exposures">
      {rows.map((x) => (
        <li key={x.id}>
          <b>{x.agent} · {x.measured_on} · {qty(x.value)} {x.unit}{x.voided_at ? " · " + t("hlt.voided") : ""}</b>
          <span>{[x.duration, x.method, x.sampled_by, x.reference_value ? t("hlt.reference") + ": " + x.reference_value : "", x.note, x.void_reason].filter(Boolean).join(" · ")}</span>
          {x.document_name && <button className="btn" onClick={() => api.download("/health-records/exposures/" + x.id + "/document").then((b) => saveBlob(b, x.document_name))}>{t("hlt.exposureReport")}</button>}
          {onVoid && !x.voided_at && (
            <SaveForm label={t("sus.void")} primary={false} testId="void-exposure-form" onSave={(f) => onVoid(x.id, str(f, "reason"))}>
              <label>{t("sus.voidReason")}<input name="reason" required /></label>
            </SaveForm>
          )}
        </li>
      ))}
    </ul>
  );
}

function Mine({ api }: { api: Api }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<{ exams: ExamRow[]; exposures: ExposureRow[] }>("/health-records/mine"), [api]);
  return (
    <main className="page sw-register">
      <Link to="/health-records">{t("nav.healthRecords")}</Link>
      <h1>{t("hlt.mine")}</h1>
      <p>{t("hlt.mineHelp")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      <h2>{t("hlt.exams")}</h2>
      {res.data && !res.data.exams.length && <p>{t("reg.noRecords")}</p>}
      <ExamList api={api} exams={res.data?.exams || []} link={false} />
      <h2>{t("hlt.exposures")}</h2>
      {res.data && !res.data.exposures.length && <p>{t("reg.noRecords")}</p>}
      <ExposureList api={api} rows={res.data?.exposures || []} />
    </main>
  );
}

function PersonFile({ api, id, site }: { api: Api; id: string; site: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<{ person: Person; exams: ExamRow[]; exposures: ExposureRow[]; canRecord: boolean }>("/health-records/people/" + id, { siteId: site }), [api, id, site]);
  const over = useLoad(() => api.get<Overview>("/health-records", { siteId: site }), [api, site]);
  const d = res.data;
  if (!d) return <main className="page sw-register"><h1>{t("nav.healthRecords")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const programmes = (over.data?.register || []).filter((r) => r.user_id === id);
  return (
    <main className="page sw-register">
      <Link to="/health-records">{t("nav.healthRecords")}</Link>
      <h1>{d.person.name}</h1>
      <p role="note" className="reg-emergency"><b>{t("hlt.fileNotice")}</b></p>
      {res.error && <p role="alert">{res.error}</p>}
      <section>
        <h2>{t("hlt.exams")}</h2>
        {!d.exams.length && <p>{t("reg.noRecords")}</p>}
        <ExamList api={api} exams={d.exams} link />
        {d.canRecord && programmes.length > 0 && (
          <SaveForm label={t("hlt.examSave")} testId="exam-form" onSave={async (f) => { await api.post("/health-records/exams", { ...(await examBody(f)), programmeId: str(f, "programme"), userId: id }); res.reload(); }}>
            <h3>{t("hlt.recordExam")}</h3>
            <p>{t("hlt.examHelp")}</p>
            <label>{t("hlt.programme")}<select name="programme" required defaultValue={programmes.length === 1 ? programmes[0].programme_id : ""}><option value="" />{programmes.map((r) => <option key={r.programme_id} value={r.programme_id}>{r.code} · {r.programme}</option>)}</select></label>
            <ExamFields />
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("hlt.exposures")}</h2>
        {!d.exposures.length && <p>{t("reg.noRecords")}</p>}
        <ExposureList api={api} rows={d.exposures} onVoid={d.canRecord ? async (x, reason) => { await api.post("/health-records/exposures/" + x + "/void", { reason }); res.reload(); } : undefined} />
        {d.canRecord && (
          <SaveForm label={t("hlt.exposureSave")} primary={false} testId="exposure-form" onSave={async (f) => {
            const file = f.get("document") as File | null;
            await api.post("/health-records/exposures", { clientId: uuid(), siteId: site, userId: id, agent: str(f, "agent"), measuredOn: str(f, "on"), value: Number(str(f, "value")), unit: str(f, "unit"), duration: str(f, "duration"),
              method: str(f, "method"), sampledBy: str(f, "sampler"), referenceValue: str(f, "reference"), note: str(f, "note"), document: file && file.size ? await readFile(file) : null });
            res.reload();
          }}>
            <h3>{t("hlt.recordExposure")}</h3>
            <div className="reg-fields">
              <label>{t("hlt.agent")}<input name="agent" required /></label>
              <label>{t("env.date")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
              <label>{t("env.value")}<input name="value" type="number" min="0" step="any" required /></label>
              <label>{t("env.unit")}<input name="unit" required /></label>
              <label>{t("hlt.duration")}<input name="duration" /></label>
              <label>{t("hlt.method")}<input name="method" /></label>
              <label>{t("hlt.sampler")}<input name="sampler" required /></label>
              <label>{t("hlt.reference")}<input name="reference" /></label>
              <label>{t("env.note")}<input name="note" /></label>
              <label>{t("hlt.exposureReport")}<input name="document" type="file" accept={FILES} /></label>
            </div>
          </SaveForm>
        )}
      </section>
    </main>
  );
}

function ExamPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const res = useLoad(() => api.get<Exam>("/health-records/exams/" + id), [api, id]);
  const e = res.data;
  if (!e) return <main className="page sw-register"><h1>{t("nav.healthRecords")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to={e.clinical ? "/health-records/person/" + e.user_id + "/" + e.site_id : "/health-records/mine"}>{e.clinical ? e.name : t("hlt.mine")}</Link>
      <h1>{e.name} · {e.code}</h1>
      <p>
        <b data-testid="exam-outcome">{t("hlt.outcome." + e.outcome)}</b>{e.restrictions ? " · " + e.restrictions : ""}
        <br />
        {e.programme} · {t("hlt.examOn")} {e.exam_on} · {t("hlt.nextDue")} {e.next_due} · {e.examiner}{e.examiner_reg ? " (" + e.examiner_reg + ")" : ""}
        {e.superseded_by && <><br /><b>{t("hlt.corrected")}</b> <Link to={"/health-records/exam/" + e.superseded_by}>{t("hlt.currentRecord")}</Link></>}
        {e.correction_reason && <><br />{t("hlt.correctionReason")}: {e.correction_reason}</>}
      </p>
      {res.error && <p role="alert">{res.error}</p>}
      {e.document_name && <button className="btn" data-testid="open-report" onClick={() => api.download("/health-records/exams/" + e.id + "/document").then((b) => saveBlob(b, e.document_name)).catch((x) => res.setError(x.message))}>{t("hlt.report")}</button>}
      {e.clinical ? (
        <section data-testid="clinical">
          <h2>{t("hlt.clinical")}</h2>
          <p role="note" className="reg-emergency"><b>{t("hlt.fileNotice")}</b></p>
          <p><b>{t("hlt.findings")}:</b> {e.clinical.findings || "—"}</p>
          <p><b>{t("hlt.advice")}:</b> {e.clinical.advice || "—"}</p>
        </section>
      ) : (
        <p>{t("hlt.mineHelp")}</p>
      )}
      {e.canCorrect && (
        <section>
          <h2>{t("hlt.correct")}</h2>
          <p>{t("hlt.correctHelp")}</p>
          <SaveForm label={t("hlt.correctSave")} primary={false} testId="correction-form" onSave={async (f) => {
            const made = await api.post<{ id: string }>("/health-records/exams", { ...(await examBody(f)), programmeId: e.programme_id, userId: e.user_id, correctsId: e.id, correctionReason: str(f, "reason") });
            navigate("/health-records/exam/" + made.id); // the correction is the current record now
          }}>
            <ExamFields from={e} />
            <label>{t("hlt.correctionReason")}<input name="reason" required /></label>
          </SaveForm>
        </section>
      )}
    </main>
  );
}
