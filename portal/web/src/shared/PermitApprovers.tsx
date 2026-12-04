/* Who gives the first approval of a permit at this site or plant, named when the location or the department is set up.
   A construction site names its site in-charge or site manager; a plant names a head for each department. The plant or
   project head may always give this approval. After it, the permit goes to the safety officer. */
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { SaveForm, str, useLoad } from "./envKit";
import type { Named } from "./hierKit";
import type { I18n } from "./types";
import "./registers.css";

type Data = {
  establishmentType: string;
  approvers: { id: string; user_id: string; department_id: string | null; name: string; department_code: string | null; department_name: I18n | null }[];
  siteHeads: { id: string; name: string }[];
  candidates: { id: string; name: string; department_id: string | null; roles: string[] }[];
  departments: Named[];
  canAssign: boolean;
};

export default function PermitApprovers({ api, site }: { api: Api; site: string }) {
  const { t, pick } = useI18n();
  const res = useLoad(() => api.get<Data>("/permits/approvers/" + site), [api, site]);
  const d = res.data;
  if (!d) return res.error ? <p role="alert">{res.error}</p> : null;
  const whole = t(d.establishmentType === "construction_site" ? "pa.wholeSite" : "pa.wholePlant");
  return (
    <section data-testid="permit-approvers">
      <h2>{t("pa.title")}</h2>
      <p>{t(d.establishmentType === "construction_site" ? "pa.helpSite" : "pa.helpPlant")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      {!d.approvers.length && <p role="note" className="reg-emergency">{t("pa.none")}</p>}
      <ul className="reg-list" data-testid="approver-list">
        {d.approvers.map((a) => (
          <li key={a.id}>
            <b>{a.name}</b>
            <span>{a.department_id ? a.department_code + " · " + pick(a.department_name || undefined) : whole}</span>
            {d.canAssign && (
              <button className="btn" onClick={() => api.post("/permits/approvers/" + a.id + "/end").then(res.reload, (e) => res.setError(e.message))}>{t("pa.remove")}</button>
            )}
          </li>
        ))}
      </ul>
      <p>{t("pa.heads")}: {d.siteHeads.map((h) => h.name).join(", ") || "—"}</p>
      {d.canAssign && (
        <SaveForm label={t("pa.add")} primary={false} testId="approver-form" onSave={async (f) => {
          await api.post("/permits/approvers", { siteId: site, userId: str(f, "user"), departmentId: str(f, "department") || null });
          res.reload();
        }}>
          <div className="reg-fields">
            <label>{t("pa.person")}
              <select name="user" required defaultValue="">
                <option value="" />
                {d.candidates.map((c) => <option key={c.id} value={c.id}>{c.name} · {c.roles.map((r) => t("role." + r)).join(", ")}</option>)}
              </select>
            </label>
            <label>{t("pa.for")}
              <select name="department" defaultValue="">
                <option value="">{whole}</option>
                {d.departments.map((x) => <option key={x.id} value={x.id}>{x.code} · {pick(x.name_i18n)}</option>)}
              </select>
            </label>
          </div>
          {!d.candidates.length && <p>{t("pa.noCandidates")}</p>}
        </SaveForm>
      )}
    </section>
  );
}
