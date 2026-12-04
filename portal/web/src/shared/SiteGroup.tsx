/* The site group: what the safety officer has approved and posted for the people who run the site or plant.
   Nothing is changed here. The responsible person closes their action; a safety officer approves the closure. */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { day, useLoad } from "./envKit";
import { linkTo } from "./hierKit";
import type { I18n } from "./types";
import "./registers.css";

type Act = {
  id: string; caseNo: string; title: string; status: string; dueAt: string; ownerName: string; departmentId: string | null; completedAt: string | null;
  closureApprovedAt: string | null; closureApprovedBy: string | null; overdue: boolean; mine: boolean;
};
type Post = {
  id: string; caseNo: string; siteCode: string; areaName: I18n | null; type: string; description: string; riskBand: string | null; origin: string; originNote: string;
  postedAt: string; closedAt: string | null; approvedBy: string | null; actions: Act[]; state: "open" | "awaiting" | "closed";
};
type Data = {
  sites: { id: string; code: string; name: I18n; establishmentType: string; member: boolean }[];
  departments: { id: string; code: string; name: I18n }[];
  myDepartmentId: string | null;
  counts: Record<"open" | "awaiting" | "closed", number>;
  posts: Post[];
};
const STATES = ["open", "awaiting", "closed"] as const;

export default function SiteGroup({ api, field = false }: { api: Api; field?: boolean }) {
  const { t, pick } = useI18n();
  const [site, setSite] = useState("");
  const [department, setDepartment] = useState("");
  const [state, setState] = useState<(typeof STATES)[number]>("open");
  const [origin, setOrigin] = useState("");
  const res = useLoad(
    () => api.get<Data>("/site-group", { siteId: site || undefined, departmentId: department || undefined, state, origin: origin || undefined }),
    [api, site, department, state, origin],
  );
  const d = res.data;
  const dept = (id: string | null) => d?.departments.find((x) => x.id === id);
  return (
    <main className="page sw-register">
      <h1>{t("nav.siteGroup")}</h1>
      <p>{t("grp.intro")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      {d && !d.sites.length && <p role="note" className="reg-emergency">{t("grp.notMember")}</p>}
      {d && d.sites.length > 0 && (
        <>
          <div className="reg-tools">
            {d.sites.length > 1 && (
              <label>{t("common.site")}
                <select value={site} onChange={(e) => setSite(e.target.value)} data-testid="grp-site">
                  <option value="">{t("grp.allSites")}</option>
                  {d.sites.map((s) => <option key={s.id} value={s.id}>{s.code} · {pick(s.name)}</option>)}
                </select>
              </label>
            )}
            <label>{t("grp.department")}
              <select value={department} onChange={(e) => setDepartment(e.target.value)} data-testid="grp-department">
                <option value="">{t("grp.wholePlant")}</option>
                {d.departments.map((x) => <option key={x.id} value={x.id}>{x.code} · {pick(x.name)}{x.id === d.myDepartmentId ? " · " + t("grp.mine") : ""}</option>)}
              </select>
            </label>
            <label>{t("grp.origin")}
              <select value={origin} onChange={(e) => setOrigin(e.target.value)}>
                <option value="">{t("common.all")}</option>
                {["general", "safety_walk", "checklist"].map((o) => <option key={o} value={o}>{t("origin." + o)}</option>)}
              </select>
            </label>
          </div>
          <p>
            {STATES.map((s) => (
              <button key={s} className={s === state ? "btn primary" : "btn"} aria-pressed={s === state} onClick={() => setState(s)} data-testid={"grp-" + s}>
                {t("grp.state." + s)} ({d.counts[s]})
              </button>
            ))}
          </p>
          {!d.posts.length && <p>{t("reg.noRecords")}</p>}
          <ul className="reg-list" data-testid="grp-posts">
            {d.posts.map((p) => (
              <li key={p.id} data-state={p.state} style={{ flexDirection: "column", gap: "0.3rem" }}>
                <span>
                  <Link to={linkTo(field, "observation", p.id)}>{p.caseNo}</Link> · <b>{t("origin." + p.origin)}</b>
                  {p.originNote ? " · " + p.originNote : ""} · {p.siteCode}{p.areaName ? " · " + pick(p.areaName) : ""}
                  {p.riskBand ? " · " + t("band." + p.riskBand) : ""}
                </span>
                <span>{p.description}</span>
                <span>{t("grp.postedBy", { name: p.approvedBy || "—", on: day(p.postedAt) })}</span>
                {p.actions.filter((a) => a.status !== "cancelled").map((a) => (
                  <span key={a.id} data-testid="grp-action">
                    <Link to={linkTo(field, "action", a.id)}>{a.caseNo}</Link> · {t("grp.responsible")}: <b>{a.ownerName}</b>
                    {dept(a.departmentId) ? " · " + dept(a.departmentId)!.code : ""} · {t("common.dueDate")}: {day(a.dueAt)}
                    {a.overdue ? <b> · {t("grp.overdue")}</b> : null}
                    {" · "}
                    {a.status === "verified" ? t("grp.closureApproved", { name: a.closureApprovedBy || "—" }) : a.status === "completed" ? t("grp.awaitingApproval") : t("grp.notDone")}
                    {a.mine && a.status !== "verified" && a.status !== "completed" ? " · " + t("grp.yours") : ""}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}
