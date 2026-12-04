import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Api, serverBase } from "./api";
import { useI18n } from "./i18n";
import type { Me } from "./types";
import { ScanCode } from "./PermitLive";
import { saveBlob } from "./Investigations";
import "./registers.css";
type Talk = {
  id: string;
  site_id: string;
  title: string;
  location: string;
  starts_at: string;
  ends_at: string;
  version_hash: string;
  attendance: number;
  token?: string;
  procedure?: { pts: string[] };
  attendees?: {
    employee_code: string;
    person_id: string;
    present: boolean;
    first_seen: string;
  }[];
  canCorrect?: boolean;
  corrections?: {
    person_id: string;
    present: boolean;
    reason: string;
    at: string;
  }[];
};
export default function Toolbox({ api }: { api: Api }) {
  const { id, token } = useParams();
  const { t, pick } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [rows, list] = useState<Talk[]>([]);
  const [record, set] = useState<Talk | null>(null);
  const [topics, refs] = useState<string[]>([]);
  const [error, err] = useState("");
  const [msg, info] = useState("");
  const [n, refresh] = useState(0);
  const [people, roster] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    let active = true;
    err("");
    info("");
    set(null);
    (async () => {
      const m = await api.get<Me>("/me");
      if (!active) return;
      setMe(m);
      if (token) return;
      if (id) {
        const row = await api.get<Talk>("/toolbox/" + id);
        if (active) set(row);
        if (row.canCorrect) {
          const p = await api.get<{ people: { id: string; name: string }[] }>(
            "/permits/setup/" + row.site_id,
          );
          if (active) roster(p.people);
        }
      } else {
        const [a, b] = await Promise.all([
          api.get<Talk[]>("/toolbox"),
          api.get<string[]>("/toolbox/topics"),
        ]);
        if (active) {
          list(a);
          refs(b);
        }
      }
    })().catch((e) => {
      if (active) err(e.message);
    });
    return () => {
      active = false;
    };
  }, [api, id, token, n]);
  const allowed =
    me?.sites.filter((s) =>
      me.roles.some(
        (r) =>
          (!r.siteId || r.siteId === s.id) &&
          ["site_head", "hse_manager", "site_safety_officer"].includes(r.role),
      ),
    ) || [];
  return (
    <main className="sw-register">
      <h1>{t("nav.toolbox")}</h1>
      {error && <p role="alert">{error}</p>}
      {msg && <p role="status">{msg}</p>}
      {token ? (
        <button
          className="btn primary"
          onClick={async () => {
            try {
              const r = await api.post<{
                present: boolean;
                alreadyRecorded: boolean;
              }>("/toolbox/attend/" + token);
              info(
                t(
                  r.present
                    ? r.alreadyRecorded
                      ? "tb.already"
                      : "tb.present"
                    : "tb.absent",
                ),
              );
            } catch (e) {
              err((e as Error).message);
            }
          }}
        >
          {t("tb.attend")}
        </button>
      ) : record ? (
        <>
          <Link to="/toolbox">{t("nav.toolbox")}</Link>
          <section className="reg-print">
            <h2>{record.title}</h2>
            <p>
              {record.location} · {new Date(record.starts_at).toLocaleString()}{" "}
              – {new Date(record.ends_at).toLocaleString()}
            </p>
            <ul>
              {record.procedure?.pts.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
            <p>
              {t("reg.revision")} <code>{record.version_hash}</code>
            </p>
            {record.token && (
              <ScanCode
                url={
                  new URL(
                    "/toolbox/attend/" + record.token,
                    serverBase() || location.origin,
                  ).href
                }
                label={t("tb.attend")}
              />
            )}
            <h3>{t("tb.register")}</h3>
            <ul>
              {record.attendees?.map((a) => (
                <li key={a.person_id}>
                  {a.employee_code} ·{" "}
                  {t(a.present ? "tb.present" : "tb.absent")} ·{" "}
                  {new Date(a.first_seen).toLocaleString()}
                </li>
              ))}
            </ul>
            {record.corrections?.map((a, i) => (
              <p key={i}>
                {new Date(a.at).toLocaleString()} · {a.reason}
              </p>
            ))}
            <button className="btn" onClick={() => window.print()}>
              {t("reg.print")}
            </button>
          </section>
          {record.token && (
            <button
              className="btn"
              onClick={async () => {
                try {
                  saveBlob(
                    await api.download("/toolbox/" + id, { export: true }),
                    "toolbox-attendance.csv",
                  );
                } catch (e) {
                  err((e as Error).message);
                }
              }}
            >
              {t("reg.export")}
            </button>
          )}
          {record.canCorrect && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                try {
                  await api.post("/toolbox/" + id + "/correct", {
                    personId: f.get("person"),
                    present: f.get("present") === "true",
                    reason: f.get("reason"),
                  });
                  refresh(n + 1);
                } catch (ex) {
                  err((ex as Error).message);
                }
              }}
            >
              <h3>{t("tb.correct")}</h3>
              <label>
                {t("ptw.person")}
                <select aria-label={t("ptw.person")} name="person" required>
                  <option />
                  {people.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t("common.status")}
                <select aria-label={t("common.status")} name="present">
                  <option value="true">{t("tb.present")}</option>
                  <option value="false">{t("tb.absent")}</option>
                </select>
              </label>
              <label>
                {t("ptw.reason")}
                <input name="reason" required />
              </label>
              <button className="btn">{t("tb.correct")}</button>
            </form>
          )}
        </>
      ) : (
        !id && (
          <>
            {allowed.length > 0 && (
              <details>
                <summary>{t("tb.create")}</summary>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const el = e.currentTarget;
                    const f = new FormData(el);
                    try {
                      await api.post("/toolbox", {
                        siteId: f.get("site"),
                        talk: f.get("talk"),
                        location: f.get("location"),
                        startsAt: new Date(
                          String(f.get("start")),
                        ).toISOString(),
                        endsAt: new Date(String(f.get("end"))).toISOString(),
                      });
                      el.reset();
                      refresh(n + 1);
                    } catch (ex) {
                      err((ex as Error).message);
                    }
                  }}
                >
                  <label>
                    {t("common.site")}
                    <select name="site">
                      {allowed.map((s) => (
                        <option value={s.id} key={s.id}>
                          {pick(s.name)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("tb.topic")}
                    <select name="talk" required>
                      <option />
                      {topics.map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("common.area")}
                    <input name="location" required />
                  </label>
                  <div className="reg-fields">
                    <label>
                      {t("ptw.validFrom")}
                      <input type="datetime-local" name="start" required />
                    </label>
                    <label>
                      {t("ptw.validUntil")}
                      <input type="datetime-local" name="end" required />
                    </label>
                  </div>
                  <button className="btn">{t("tb.create")}</button>
                </form>
              </details>
            )}
            <ul className="reg-list">
              {rows.map((r) => (
                <li key={r.id}>
                  <Link to={"/toolbox/" + r.id}>{r.title}</Link> {r.location} ·{" "}
                  {new Date(r.starts_at).toLocaleDateString()} ·{" "}
                  {t("tb.present")} {r.attendance}
                </li>
              ))}
            </ul>
          </>
        )
      )}
    </main>
  );
}
