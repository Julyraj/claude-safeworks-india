/* Integrated management system: the standards register, what a site adopted, and the clause-to-evidence register. */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { saveBlob } from "./Investigations";
import { SaveForm, day, localToday, str, useLoad, type Person } from "./envKit";
import type { Me } from "./types";
import "./registers.css";

type Edition = {
  id: string; edition: string; amendment: string; publication_status: string; published_on: string | null; official_ref: string;
  verification: string; verification_note: string; reviewer_name: string; reviewed_on: string | null;
};
type Standard = { id: string; code: string; title: string; category: string; publisher: string; editions: Edition[] };
type Adoption = { id: string; edition_id: string; state: string; basis: string; reason: string; adopted_on: string; retired_on: string | null; reference: string; title: string; decided_by: string };
type ControlRow = {
  id: string; site_id: string; edition_id: string; clause_ref: string; summary: string; process: string; control: string; expected_evidence: string;
  owner: string; owner_user_id: string; reviewer_user_id: string | null; reference: string; evidence: number; latest_evidence: string | null;
  conclusion: string | null; reviewed_on: string | null; next_review: string | null; adoption: string | null; current: boolean; applicable: boolean; version: number;
};
type System = { adoptions: Adoption[]; controls: ControlRow[]; metric: { applicable: number; current: number }; canAdopt: boolean; canWrite: boolean };
type ControlDetail = ControlRow & {
  links: { id: string; record_type: string; record_id: string; label: string; record_date: string; origin: string; note: string }[];
  reviews: { conclusion: string; note: string; reviewed_on: string; next_review: string; reviewer: string }[];
  canWrite: boolean; canLink: boolean; canReview: boolean;
};
const label = (s: Standard, e: Edition) => s.code + ":" + e.edition + (e.amendment ? " + " + e.amendment : "");
const today = localToday;
const BY_CASE = ["observation", "action", "incident", "inspection_run", "permit", "site_form", "env_exception", "audit", "management_review", "spill", "change_request", "waste_manifest", "esg_period", "drill"];
type GapRow = { id: string; case_no: string; status: string; due_on: string; from_reference: string; to_reference: string; lines: number; pending: number };

/** Where a linked record opens. Opening it runs that record's own permission check. */
function recordPath(type: string, id: string, admin: boolean): string | null {
  const paths: Record<string, string | null> = {
    observation: admin ? "/observations/" + id : "/o/" + id,
    action: admin ? null : "/a/" + id,
    incident: "/investigations/" + id,
    inspection_run: admin ? null : "/inspections/runs/" + id,
    permit: "/permits/" + id,
    site_form: "/site-forms/" + id,
    env_result: "/environment/results/" + id,
    env_exception: "/environment/exceptions/" + id,
    plant_report: "/environment/reports/" + id,
    audit: "/audits/" + id,
    management_review: "/management-reviews/" + id,
    spill: "/spills/" + id,
    change_request: "/changes/" + id,
    waste_manifest: "/waste",
    esg_period: "/esg/" + id,
    drill: "/drills/" + id,
  };
  return paths[type] ?? null;
}

export default function Standards({ api, admin = false }: { api: Api; admin?: boolean }) {
  const { id } = useParams();
  return id ? <ControlPage api={api} id={id} admin={admin} /> : <Register api={api} />;
}

function Register({ api }: { api: Api }) {
  const { t } = useI18n();
  const cat = useLoad(() => api.get<{ standards: Standard[]; canEdit: boolean; sites: string[] }>("/ims/standards"), [api]);
  const me = useLoad(() => api.get<Me>("/me"), [api]);
  const sites = (me.data?.sites || []).filter((s) => cat.data?.sites.includes(s.id));
  const [site, setSite] = useState("");
  useEffect(() => {
    if (!site && sites.length) setSite(sites[0].id);
  }, [site, sites]);
  const sys = useLoad(() => (site ? api.get<System>("/ims/sites/" + site) : Promise.resolve(null)), [api, site]);
  const people = useLoad(() => (site && sys.data?.canWrite ? api.get<{ people: Person[] }>("/environment/setup/" + site) : Promise.resolve(null)), [api, site, sys.data?.canWrite]);
  const gaps = useLoad(() => (site ? api.get<GapRow[]>("/ims/sites/" + site + "/gap-reviews") : Promise.resolve(null)), [api, site, sys.data]);
  const [verify, setVerify] = useState("");
  const s = sys.data;
  const openEditions = s ? s.adoptions.filter((a) => a.state !== "retired") : [];
  return (
    <main className="page sw-register">
      <h1>{t("nav.standards")}</h1>
      <p>{t("ims.intro")}</p>
      {(cat.error || sys.error) && <p role="alert">{cat.error || sys.error}</p>}

      <section>
        <h2>{t("ims.siteSystem")}</h2>
        <label>{t("env.site")}
          <select value={site} onChange={(e) => setSite(e.target.value)}>
            {sites.map((x) => <option key={x.id} value={x.id}>{x.code}</option>)}
          </select>
        </label>
        {s && (
          <>
            <p data-testid="ims-metric"><b>{t("ims.metric", { current: s.metric.current, applicable: s.metric.applicable })}</b></p>
            <button className="btn" onClick={() => api.download("/ims/sites/" + site, { export: true }).then((b) => saveBlob(b, "evidence-index.csv")).catch((e) => sys.setError(e.message))}>
              {t("ims.exportIndex")}
            </button>
            <button className="btn" data-testid="evidence-pack" onClick={() => api.download("/ims/sites/" + site + "/evidence-pack").then((b) => saveBlob(b, "evidence-pack.html")).catch((e) => sys.setError(e.message))}>
              {t("ims.evidencePack")}
            </button>
            <p><Link to="/audits">{t("nav.audits")}</Link> · <Link to="/management-reviews">{t("nav.reviews")}</Link></p>
            {gaps.data && gaps.data.length > 0 && (
              <>
                <h3>{t("gap.title")}</h3>
                <ul className="reg-list">
                  {gaps.data.map((g) => (
                    <li key={g.id}>
                      <Link to={"/standards/gap-reviews/" + g.id}>{g.case_no}</Link>
                      <b>{t("gap.status." + g.status)}</b>
                      <span>{t("gap.fromTo", { from: g.from_reference, to: g.to_reference })} · {t("rnw.due")} {g.due_on}</span>
                      <span>{t("gap.pending", { pending: g.pending, lines: g.lines })}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
            <h3>{t("ims.adopted")}</h3>
            {!s.adoptions.length && <p>{t("ims.noAdoptions")}</p>}
            <ul className="reg-list">
              {s.adoptions.map((a) => (
                <li key={a.id}>
                  <b>{a.reference}</b>
                  <span>{t("ims.state." + a.state)} · {t("ims.basis." + a.basis)} · {a.adopted_on}{a.retired_on ? " – " + a.retired_on : ""} · {a.decided_by}</span>
                  <span>{a.reason}</span>
                  {s.canAdopt && a.state !== "retired" && (
                    <SaveForm
                      label={t("ims.retire")}
                      primary={false}
                      testId={"retire-" + a.reference}
                      onSave={async (f) => {
                        await api.post("/ims/adoptions/" + a.id + "/retire", { retiredOn: today(), reason: str(f, "reason") });
                        sys.reload();
                      }}
                    >
                      <label>{t("ims.retireReason")}<input name="reason" required /></label>
                    </SaveForm>
                  )}
                </li>
              ))}
            </ul>
            {s.canAdopt && (
              <SaveForm
                label={t("ims.recordDecision")}
                testId="adopt-form"
                onSave={async (f) => {
                  await api.post("/ims/sites/" + site + "/adoptions", { editionId: str(f, "edition"), state: str(f, "state"), basis: str(f, "basis"), reason: str(f, "reason"), adoptedOn: str(f, "on"), gapDueOn: str(f, "gapDue") || null });
                  sys.reload();
                }}
              >
                <div className="reg-fields">
                  <label>{t("ims.edition")}
                    <select name="edition" required defaultValue="">
                      <option value="" />
                      {cat.data?.standards.flatMap((st) => st.editions.map((e) => (
                        <option key={e.id} value={e.id}>{label(st, e)} · {t("ims.pub." + e.publication_status)} · {t("ims.ver." + e.verification)}</option>
                      )))}
                    </select>
                  </label>
                  <label>{t("ims.decision")}
                    <select name="state" required defaultValue="adopted">
                      <option value="adopted">{t("ims.state.adopted")}</option>
                      <option value="transition_review">{t("ims.state.transition_review")}</option>
                    </select>
                  </label>
                  <label>{t("ims.basisOf")}
                    <select name="basis" required defaultValue="">
                      <option value="" />
                      {["legal", "contractual", "organisational", "guidance"].map((b) => <option key={b} value={b}>{t("ims.basis." + b)}</option>)}
                    </select>
                  </label>
                  <label>{t("ims.decidedOn")}<input name="on" type="date" required max={today()} defaultValue={today()} /></label>
                  <label>{t("gap.dueLabel")}<input name="gapDue" type="date" min={today()} /></label>
                  <label>{t("ims.why")}<textarea name="reason" required /></label>
                </div>
              </SaveForm>
            )}
            <h3>{t("ims.controls")}</h3>
            {!s.controls.length && <p>{t("ims.noControls")}</p>}
            <ul className="reg-list">
              {s.controls.map((k) => (
                <li key={k.id}>
                  <Link to={"/standards/controls/" + k.id}>{k.reference} · {k.clause_ref}</Link>
                  <span>{k.process} · {k.owner}</span>
                  <span>{t("ims.evidenceCount", { count: k.evidence })}{k.latest_evidence ? " · " + t("ims.latest") + " " + k.latest_evidence : ""}</span>
                  <span>{k.current ? t("ims.current") : k.conclusion === "gap" ? t("ims.gap") : k.conclusion ? t("ims.reviewDue") : t("ims.notReviewed")}{k.applicable ? "" : " · " + t("ims.notApplicable")}</span>
                </li>
              ))}
            </ul>
            {s.canWrite && openEditions.length > 0 && people.data && (
              <SaveForm
                label={t("ims.addControl")}
                testId="control-form"
                onSave={async (f) => {
                  await api.post("/ims/controls", {
                    siteId: site, editionId: str(f, "edition"), clauseRef: str(f, "clause"), summary: str(f, "summary"), process: str(f, "process"),
                    control: str(f, "control"), expectedEvidence: str(f, "evidence"), ownerUserId: str(f, "owner"), reviewerUserId: str(f, "reviewer") || null,
                  });
                  sys.reload();
                }}
              >
                <p>{t("ims.controlHelp")}</p>
                <div className="reg-fields">
                  <label>{t("ims.edition")}
                    <select name="edition" required defaultValue="">
                      <option value="" />
                      {openEditions.map((a) => <option key={a.id} value={a.edition_id}>{a.reference}</option>)}
                    </select>
                  </label>
                  <label>{t("ims.clause")}<input name="clause" required /></label>
                  <label>{t("ims.summary")}<input name="summary" required maxLength={400} /></label>
                  <label>{t("ims.process")}<input name="process" required /></label>
                  <label>{t("ims.control")}<textarea name="control" required /></label>
                  <label>{t("ims.expected")}<textarea name="evidence" required /></label>
                  <label>{t("env.owner")}
                    <select name="owner" required defaultValue="">
                      <option value="" />
                      {people.data.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                  <label>{t("ims.reviewer")}
                    <select name="reviewer" defaultValue="">
                      <option value="" />
                      {people.data.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                </div>
              </SaveForm>
            )}
          </>
        )}
      </section>

      <section>
        <h2>{t("ims.catalogue")}</h2>
        <p>{t("ims.catalogueHelp")}</p>
        <ul className="reg-list">
          {cat.data?.standards.map((st) => (
            <li key={st.id}>
              <b>{st.code}</b>
              <span>{st.title} · {t("ims.cat." + st.category)}</span>
              {st.editions.map((e) => (
                <span key={e.id} style={{ flexBasis: "100%" }}>
                  {label(st, e)} · {t("ims.pub." + e.publication_status)} · <b>{t("ims.ver." + e.verification)}</b>
                  {e.reviewer_name ? " · " + e.reviewer_name + " " + day(e.reviewed_on) : ""}
                  {e.official_ref && <> · <a href={e.official_ref} target="_blank" rel="noreferrer">{t("ims.officialRef")}</a></>}
                  {cat.data?.canEdit && <> <button className="btn" onClick={() => setVerify(verify === e.id ? "" : e.id)}>{t("ims.verify")}</button></>}
                  {verify === e.id && (
                    <SaveForm
                      label={t("ims.saveVerification")}
                      testId="verify-form"
                      onSave={async (f) => {
                        await api.put("/ims/editions/" + e.id + "/verification", {
                          publicationStatus: str(f, "status"), publishedOn: str(f, "published") || null, officialRef: str(f, "ref"), verification: str(f, "verification"),
                          verificationNote: str(f, "note"), reviewerName: str(f, "reviewer"), reviewedOn: str(f, "on"),
                        });
                        setVerify("");
                        cat.reload();
                      }}
                    >
                      <div className="reg-fields">
                        <label>{t("ims.pubStatus")}
                          <select name="status" defaultValue={e.publication_status}>
                            {["published", "draft", "withdrawn"].map((p) => <option key={p} value={p}>{t("ims.pub." + p)}</option>)}
                          </select>
                        </label>
                        <label>{t("ims.publishedOn")}<input name="published" type="date" defaultValue={e.published_on || ""} /></label>
                        <label>{t("ims.officialRef")}<input name="ref" type="url" required defaultValue={e.official_ref} /></label>
                        <label>{t("ims.checkedAgainst")}
                          <select name="verification" required defaultValue="">
                            <option value="" />
                            <option value="verified_official">{t("ims.ver.verified_official")}</option>
                            <option value="verified_secondary">{t("ims.ver.verified_secondary")}</option>
                          </select>
                        </label>
                        <label>{t("ims.reviewerName")}<input name="reviewer" required /></label>
                        <label>{t("ims.reviewedOn")}<input name="on" type="date" required max={today()} defaultValue={today()} /></label>
                        <label>{t("env.note")}<input name="note" defaultValue={e.verification_note} /></label>
                      </div>
                    </SaveForm>
                  )}
                </span>
              ))}
            </li>
          ))}
        </ul>
        {cat.data?.canEdit && (
          <SaveForm
            label={t("ims.addReference")}
            primary={false}
            testId="standard-form"
            onSave={async (f) => {
              const made = await api.post<{ id: string }>("/ims/standards", { code: str(f, "code"), title: str(f, "title"), category: str(f, "category"), publisher: str(f, "publisher") });
              await api.post("/ims/standards/" + made.id + "/editions", { edition: str(f, "edition"), amendment: str(f, "amendment"), publicationStatus: str(f, "status"), officialRef: str(f, "ref") });
              cat.reload();
            }}
          >
            <p>{t("ims.addHelp")}</p>
            <div className="reg-fields">
              <label>{t("ims.code")}<input name="code" required /></label>
              <label>{t("ims.title")}<input name="title" required /></label>
              <label>{t("ims.category")}
                <select name="category" required defaultValue="standard">
                  {["standard", "guidance", "legislation", "contract", "organisational"].map((c) => <option key={c} value={c}>{t("ims.cat." + c)}</option>)}
                </select>
              </label>
              <label>{t("ims.publisher")}<input name="publisher" /></label>
              <label>{t("ims.editionOf")}<input name="edition" required /></label>
              <label>{t("ims.amendment")}<input name="amendment" /></label>
              <label>{t("ims.pubStatus")}
                <select name="status" defaultValue="published">
                  {["published", "draft", "withdrawn"].map((p) => <option key={p} value={p}>{t("ims.pub." + p)}</option>)}
                </select>
              </label>
              <label>{t("ims.officialRef")}<input name="ref" type="url" /></label>
            </div>
          </SaveForm>
        )}
      </section>
    </main>
  );
}

function ControlPage({ api, id, admin }: { api: Api; id: string; admin: boolean }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<ControlDetail>("/ims/controls/" + id), [api, id]);
  const k = res.data;
  if (!k) return <main className="page sw-register"><h1>{t("nav.standards")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  return (
    <main className="page sw-register">
      <Link to="/standards">{t("nav.standards")}</Link>
      <h1>{k.reference} · {k.clause_ref}</h1>
      <p>
        <b>{k.summary}</b>
        <br />
        {t("ims.process")}: {k.process} · {t("env.owner")}: {k.owner}
        <br />
        {t("ims.control")}: {k.control}
        <br />
        {t("ims.expected")}: {k.expected_evidence}
      </p>
      <p>
        <b>{k.current ? t("ims.current") : k.conclusion === "gap" ? t("ims.gap") : k.conclusion ? t("ims.reviewDue") : t("ims.notReviewed")}</b>
        {k.adoption ? " · " + t("ims.state." + k.adoption) : ""}{k.next_review ? " · " + t("ims.nextReview") + " " + k.next_review : ""}
      </p>
      {res.error && <p role="alert">{res.error}</p>}
      <section>
        <h2>{t("ims.evidence")}</h2>
        <p>{t("ims.evidenceHelp")}</p>
        {!k.links.length && <p>{t("ims.noEvidence")}</p>}
        <ul className="reg-list">
          {k.links.map((l) => {
            const to = recordPath(l.record_type, l.record_id, admin);
            return (
              <li key={l.id}>
                {to ? <Link to={to}>{l.label}</Link> : <b>{l.label}</b>}
                <span>{t("ims.type." + l.record_type)} · {l.record_date} · {t("ims.origin." + l.origin)}</span>
                {l.note && <span>{l.note}</span>}
              </li>
            );
          })}
        </ul>
        {k.canLink && (
          <SaveForm
            label={t("ims.link")}
            primary={false}
            testId="link-form"
            onSave={async (f) => {
              await api.post("/ims/controls/" + k.id + "/evidence", { recordType: str(f, "type"), caseNo: str(f, "caseNo"), note: str(f, "note") });
              res.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("ims.recordType")}
                <select name="type" required defaultValue="">
                  <option value="" />
                  {BY_CASE.map((x) => <option key={x} value={x}>{t("ims.type." + x)}</option>)}
                </select>
              </label>
              <label>{t("ims.caseNo")}<input name="caseNo" required /></label>
              <label>{t("env.note")}<input name="note" /></label>
            </div>
          </SaveForm>
        )}
      </section>
      <section>
        <h2>{t("ims.reviews")}</h2>
        {!k.reviews.length && <p>{t("ims.notReviewed")}</p>}
        <ul className="reg-list">
          {k.reviews.map((r, n) => (
            <li key={n}>
              <b>{r.conclusion === "current" ? t("ims.current") : t("ims.gap")}</b>
              <span>{r.reviewed_on} · {r.reviewer} · {t("ims.nextReview")} {r.next_review}</span>
              <span>{r.note}</span>
            </li>
          ))}
        </ul>
        {k.canReview && (
          <SaveForm
            label={t("ims.saveReview")}
            testId="review-form"
            onSave={async (f) => {
              await api.post("/ims/controls/" + k.id + "/reviews", { conclusion: str(f, "conclusion"), note: str(f, "note"), reviewedOn: today(), nextReview: str(f, "next") });
              res.reload();
            }}
          >
            <p>{t("ims.reviewHelp")}</p>
            <div className="reg-fields">
              <label>{t("ims.conclusion")}
                <select name="conclusion" required defaultValue="">
                  <option value="" />
                  <option value="current">{t("ims.current")}</option>
                  <option value="gap">{t("ims.gap")}</option>
                </select>
              </label>
              <label>{t("ims.nextReview")}<input name="next" type="date" required min={today()} /></label>
              <label>{t("ims.reviewNote")}<textarea name="note" required /></label>
            </div>
          </SaveForm>
        )}
      </section>
    </main>
  );
}
