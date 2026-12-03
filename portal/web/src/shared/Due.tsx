/* What is due: one list worked out from the registers, and the organisation's reminder rules. */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { SaveForm, str, useLoad } from "./envKit";
import "./registers.css";

type Item = { kind: string; site_code: string; record_id: string; label: string; due_on: string; days: number; stage: string; link: string; mine: boolean };
type Rule = { kind: string; lead_days: number; repeat_days: number; enabled: boolean; waits: boolean; default_lead_days: number; default_repeat_days: number };

export default function Due({ api }: { api: Api }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<{ items: Item[]; rules: Rule[]; canEdit: boolean }>("/reminders"), [api]);
  const [sent, setSent] = useState<number | null>(null);
  const d = res.data;
  const when = (i: Item) =>
    i.days === -1 ? t("due.overdueOne") : i.days < 0 ? t("due.overdue", { days: -i.days }) : i.days === 0 ? t("due.today") : i.days === 1 ? t("due.tomorrow") : t("due.soon", { days: i.days });
  const list = (items: Item[], testId: string) => (
    <ul className="reg-list" data-testid={testId}>
      {items.map((i) => (
        <li key={i.kind + i.record_id} data-stage={i.stage}>
          <Link to={i.link}>{i.label}</Link>
          <b>{t("due.kind." + i.kind)}</b>
          <span>{i.site_code} · {t("due.dueOn")} {i.due_on} · <b>{when(i)}</b></span>
        </li>
      ))}
    </ul>
  );
  const mine = d?.items.filter((i) => i.mine) || [];
  const others = d?.items.filter((i) => !i.mine) || [];
  return (
    <main className="page sw-register">
      <h1>{t("nav.due")}</h1>
      <p>{t("due.intro")}</p>
      {res.error && <p role="alert">{res.error}</p>}
      <section>
        <h2>{t("due.mine")}</h2>
        {d && !mine.length && <p>{t("due.none")}</p>}
        {list(mine, "due-mine")}
      </section>
      {others.length > 0 && (
        <section>
          <h2>{t("due.sites")}</h2>
          {list(others, "due-sites")}
        </section>
      )}
      {d && d.rules.length > 0 && (
        <section>
          <h2>{t("due.rules")}</h2>
          <p>{t("due.rulesHelp")}</p>
          <p role="note" className="reg-emergency"><b>{t("due.notLegal")}</b></p>
          {d.canEdit && (
            <p>
              <button className="btn" data-testid="send-now" onClick={() => api.post<{ sent: number }>("/reminders/run").then((r) => { setSent(r.sent); res.reload(); }, (e) => res.setError(e.message))}>{t("due.sendNow")}</button>
              {sent != null && <span data-testid="sent-count"> {t("due.sent", { count: sent })}</span>}
            </p>
          )}
          <ul className="reg-list">
            {d.rules.map((r) => (
              <li key={r.kind} data-testid={"rule-row-" + r.kind}>
                <b>{t("due.kind." + r.kind)}</b>
                <span>
                  {r.enabled ? t(r.waits ? "due.waitDays" : "due.leadDays", { days: r.lead_days }) : t("due.off")}
                  {r.enabled ? " · " + (r.repeat_days ? t("due.repeatDays", { days: r.repeat_days }) : t("due.once")) : ""}
                  {r.lead_days !== r.default_lead_days || r.repeat_days !== r.default_repeat_days ? " · " + t("due.changed", { lead: r.default_lead_days, repeat: r.default_repeat_days }) : ""}
                </span>
                {d.canEdit && (
                  <SaveForm label={t("due.saveRule")} primary={false} keep testId={"rule-" + r.kind} onSave={async (f) => {
                    await api.put("/reminders/rules/" + r.kind, { leadDays: Number(str(f, "lead")), repeatDays: Number(str(f, "repeat")), enabled: str(f, "enabled") === "on" });
                    res.reload();
                  }}>
                    <div className="reg-fields">
                      <label>{t(r.waits ? "due.wait" : "due.lead")}<input name="lead" type="number" min="0" max="365" step="1" required defaultValue={r.lead_days} /></label>
                      <label>{t("due.repeat")}<input name="repeat" type="number" min="0" max="90" step="1" required defaultValue={r.repeat_days} /></label>
                      <label>{t("due.enabled")}<select name="enabled" defaultValue={r.enabled ? "on" : "off"}><option value="on">{t("due.on")}</option><option value="off">{t("due.off")}</option></select></label>
                    </div>
                  </SaveForm>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
