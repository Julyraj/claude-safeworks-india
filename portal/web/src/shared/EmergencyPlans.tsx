/* Emergency plans and the site's emergency contacts. Everyone sees the approved revision; officers write, a site head approves. */
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, day, localToday, str, useLoad, when } from "./envKit";
import { SitePick, useSites } from "./susKit";
import "./registers.css";

type PlanRow = { id: string; site_id: string; site_code: string; code: string; title: string; scenario: string; revision: number | null; summary: string | null; assembly_point: string | null; review_due: string | null; review_overdue: boolean; waiting: boolean; last_drill_at: string | null };
type Contact = { role: string; name: string; phone: string; kind: string };
type ContactList = { id: string; site_id: string; site_code: string; revision: number; contacts: Contact[]; author?: string; canApprove?: boolean };
type Revision = { revision: number; summary: string; roles: string; assembly_point: string; procedure_ref: string; review_due: string | null; document_name: string | null; approved_at: string | null };
type Plan = PlanRow & {
  approved: Revision | null; revisions: { revision: number; recorded_at: string; approved_at: string | null; author: string; document_name: string | null; summary: string }[];
  drills: { id: string; case_no: string; kind: string; planned_at: string; started_at: string | null; status: string; plan_revision: number }[];
  canRevise: boolean; canApprove: boolean; wide: boolean;
};
const SCENARIOS = ["fire", "evacuation", "chemical_release", "medical", "electrical", "structural", "gas_release", "flood", "other"];
const FILES = "application/pdf,image/jpeg,image/png";

export default function EmergencyPlans({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <PlanPage api={api} id={id} /> : <Plans api={api} />;
}

function ContentFields({ from }: { from?: Revision | null }) {
  const { t } = useI18n();
  return (
    <>
      <label>{t("epl.summary")}<textarea name="summary" required rows={4} defaultValue={from?.summary || ""} /></label>
      <label>{t("epl.roles")}<textarea name="roles" defaultValue={from?.roles || ""} /></label>
      <div className="reg-fields">
        <label>{t("epl.assembly")}<input name="assembly" defaultValue={from?.assembly_point || ""} /></label>
        <label>{t("epl.procedure")}<input name="procedure" defaultValue={from?.procedure_ref || ""} /></label>
        <label>{t("epl.reviewDue")}<input name="review" type="date" min={localToday()} /></label>
        <label>{t("epl.document")}<input name="document" type="file" accept={FILES} /></label>
      </div>
    </>
  );
}

async function content(f: FormData) {
  const file = f.get("document") as File | null;
  return { summary: str(f, "summary"), roles: str(f, "roles"), assemblyPoint: str(f, "assembly"), procedureRef: str(f, "procedure"), reviewDue: str(f, "review") || null, document: file && file.size ? await readFile(file) : null };
}

function ContactRows({ list }: { list: ContactList }) {
  const { t } = useI18n();
  return (
    <ul className="reg-list" data-testid={"contacts-" + list.site_code}>
      {list.contacts.map((k, n) => (
        <li key={n}>
          <b>{k.role}</b>
          <span>{k.name} · {t("epl.kind." + k.kind)}</span>
          <a href={"tel:" + k.phone.replace(/[^0-9+]/g, "")}>{k.phone}</a>
        </li>
      ))}
    </ul>
  );
}

function Plans({ api }: { api: Api }) {
  const { t } = useI18n();
  const list = useLoad(() => api.get<{ plans: PlanRow[]; contacts: ContactList[]; waitingContacts: ContactList[]; sites: string[]; officerSites: string[] }>("/emergency-plans"), [api]);
  const { sites, site, setSite } = useSites(api, list.data?.officerSites);
  const current = list.data?.contacts.find((c) => c.site_id === site);
  const latest = Math.max(0, ...(list.data ? list.data.contacts.concat(list.data.waitingContacts) : []).filter((c) => c.site_id === site).map((c) => c.revision));
  return (
    <main className="page sw-register">
      <h1>{t("nav.emergencyPlans")}</h1>
      <p role="note" className="reg-emergency"><b>{t("epl.emergency")}</b></p>
      {list.error && <p role="alert">{list.error}</p>}
      <section>
        <h2>{t("epl.contacts")}</h2>
        {list.data && !list.data.contacts.length && <p>{t("epl.noContacts")}</p>}
        {list.data?.contacts.map((c) => (
          <div key={c.id}>
            <p><b>{c.site_code}</b> · {t("reg.revision")} {c.revision}</p>
            <ContactRows list={c} />
          </div>
        ))}
        {list.data?.waitingContacts.map((c) => (
          <div key={c.id}>
            <p><b>{c.site_code} · {t("reg.revision")} {c.revision} · {t("epl.waiting")}</b> · {c.author}</p>
            <ContactRows list={c} />
            {c.canApprove && (
              <button className="btn primary" data-testid="approve-contacts" onClick={() => api.post("/emergency-plans/contacts/" + c.id + "/approve").then(list.reload, (e) => list.setError(e.message))}>{t("epl.approveContacts")}</button>
            )}
          </div>
        ))}
      </section>
      <section>
        <h2>{t("epl.plans")}</h2>
        {list.data && !list.data.plans.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {list.data?.plans.map((p) => (
            <li key={p.id}>
              <Link to={"/emergency-plans/" + p.id}>{p.code} · {p.title}</Link>
              <b>{t("epl.scenario." + p.scenario)}{p.revision ? " · " + t("reg.revision") + " " + p.revision : " · " + t("epl.notApproved")}{p.waiting ? " · " + t("epl.waiting") : ""}</b>
              <span>{p.site_code}{p.assembly_point ? " · " + t("epl.assembly") + ": " + p.assembly_point : ""}</span>
              <span>
                {p.last_drill_at ? t("epl.lastDrill", { on: day(p.last_drill_at) }) : t("epl.noDrill")}
                {p.review_due ? " · " + t("epl.reviewDue") + " " + p.review_due + (p.review_overdue ? " (" + t("fire.overdue") + ")" : "") : ""}
              </span>
            </li>
          ))}
        </ul>
        <p><Link className="btn" to="/drills">{t("nav.drills")}</Link></p>
      </section>
      {sites.length > 0 && (
        <>
          <SitePick sites={sites} site={site} setSite={setSite} />
          {site && (
            <>
              <section>
                <h2>{t("epl.add")}</h2>
                <p>{t("epl.addHelp")}</p>
                <SaveForm label={t("epl.addSave")} primary={false} testId="plan-form" onSave={async (f) => { await api.post("/emergency-plans", { siteId: site, code: str(f, "code"), title: str(f, "title"), scenario: str(f, "scenario"), ...(await content(f)) }); list.reload(); }}>
                  <div className="reg-fields">
                    <label>{t("epl.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
                    <label>{t("epl.title")}<input name="title" required /></label>
                    <label>{t("epl.scenarioOf")}<select name="scenario" required defaultValue="">{[""].concat(SCENARIOS).map((s) => <option key={s} value={s}>{s ? t("epl.scenario." + s) : ""}</option>)}</select></label>
                  </div>
                  <ContentFields />
                </SaveForm>
              </section>
              <section>
                <h2>{t("epl.proposeContacts")}</h2>
                <p>{t("epl.contactsHelp")}</p>
                <SaveForm label={t("epl.contactsSave")} primary={false} keep testId="contacts-form" onSave={async (f) => {
                  const rows = str(f, "rows").split("\n").map((l) => l.split(",").map((x) => x.trim())).filter((c) => c[0]);
                  // the last word is "internal" or "external", in English or as this language shows it; anything else is refused, never guessed
                  const words: Record<string, string> = { internal: "internal", external: "external", [t("epl.kind.internal").toLowerCase()]: "internal", [t("epl.kind.external").toLowerCase()]: "external" };
                  if (rows.some((c) => !words[(c[3] || "").toLowerCase()])) throw new Error(t("epl.contactsHelp"));
                  await api.post("/emergency-plans/contacts", { siteId: site, previousRevision: latest, contacts: rows.map((c) => ({ role: c[0], name: c[1] || "", phone: c[2] || "", kind: words[c[3].toLowerCase()] })) });
                  list.reload();
                }}>
                  <label>{t("epl.contactRows")}
                    <textarea name="rows" required rows={6} key={site + latest} defaultValue={(current?.contacts || []).map((k) => [k.role, k.name, k.phone, k.kind].join(", ")).join("\n")} placeholder="Site emergency controller, Name, +91 00000 00000, internal" />
                  </label>
                </SaveForm>
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}

function PlanPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Plan>("/emergency-plans/" + id), [api, id]);
  const p = res.data;
  if (!p) return <main className="page sw-register"><h1>{t("nav.emergencyPlans")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const url = "/emergency-plans/" + p.id;
  const file = (rev: number, name: string) => api.download(url + "/revisions/" + rev + "/document").then((b) => saveBlob(b, name)).catch((e) => res.setError(e.message));
  const a = p.approved, latest = p.revisions[0];
  return (
    <main className="page sw-register reg-print">
      <Link to="/emergency-plans">{t("nav.emergencyPlans")}</Link>
      <h1>{p.code} · {p.title}</h1>
      <p><b>{t("epl.scenario." + p.scenario)}</b> · {p.site_code} · {a ? t("epl.approvedRevision", { rev: a.revision }) : t("epl.notApproved")}{a?.procedure_ref ? " · " + a.procedure_ref : ""}</p>
      <p role="note" className="reg-emergency"><b>{t("epl.emergency")}</b></p>
      {res.error && <p role="alert">{res.error}</p>}
      {a && (
        <section data-testid="approved-plan">
          <h2>{t("epl.summary")}</h2>
          <p style={{ whiteSpace: "pre-wrap" }}>{a.summary}</p>
          {a.assembly_point && <p><b>{t("epl.assembly")}:</b> {a.assembly_point}</p>}
          {a.roles && <><h2>{t("epl.roles")}</h2><p style={{ whiteSpace: "pre-wrap" }}>{a.roles}</p></>}
          {a.review_due && <p>{t("epl.reviewDue")} {a.review_due}</p>}
          {a.document_name && <button className="btn" data-testid="open-plan" onClick={() => file(a.revision, a.document_name!)}>{t("epl.document")}</button>}
        </section>
      )}
      {p.wide && (
        <section>
          <h2>{t("epl.revisions")}</h2>
          <ul className="reg-list">
            {p.revisions.map((d) => (
              <li key={d.revision}>
                <b>{t("reg.revision")} {d.revision}</b>
                <span>{d.author} · {when(d.recorded_at)}</span>
                <span>{d.approved_at ? t("cns.confirmed") + " " + when(d.approved_at) : t("epl.waiting")}</span>
                {!d.approved_at && <span style={{ whiteSpace: "pre-wrap" }}>{d.summary}</span>}
                {d.document_name && <button className="btn" onClick={() => file(d.revision, d.document_name!)}>{t("epl.document")}</button>}
              </li>
            ))}
          </ul>
          {p.canApprove && latest && (
            <button className="btn primary" data-testid="approve-plan" onClick={() => api.post(url + "/revisions/" + latest.revision + "/approve").then(res.reload, (e) => res.setError(e.message))}>{t("epl.approve")}</button>
          )}
        </section>
      )}
      {p.canRevise && (
        <section>
          <h2>{t("epl.revise")}</h2>
          <p>{t("epl.reviseHelp")}</p>
          <SaveForm label={t("epl.reviseSave")} primary={false} testId="revision-form" onSave={async (f) => { await api.post(url + "/revisions", { previousRevision: latest?.revision || 0, ...(await content(f)) }); res.reload(); }}>
            <ContentFields from={a} />
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("nav.drills")}</h2>
        {!p.drills.length && <p>{t("epl.noDrill")}</p>}
        <ul className="reg-list">
          {p.drills.map((g) => (
            <li key={g.id}>
              <Link to={"/drills/" + g.id}>{g.case_no}</Link>
              <b>{t("drl.status." + g.status)}</b>
              <span>{t("drl.kind." + g.kind)} · {when(g.started_at || g.planned_at)} · {t("reg.revision")} {g.plan_revision}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
