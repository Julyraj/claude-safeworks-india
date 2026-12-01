import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import type { Me, I18n } from "./types";
import { fmtDateTime } from "./format";
import { saveBlob } from "./Investigations";
import "./registers.css";
type Row = {
  metric: string;
  id: string;
  label: string;
  state: string;
  kind: string;
  at: string;
};
type Saved = {
  id: string;
  series_id: string;
  revision: number;
  submitted_at: string;
};
type Data = {
  items: Row[];
  generatedAt: string;
  filters: {
    start: string;
    end: string;
    siteId: string;
    contractorId?: string;
    departmentId?: string;
  };
};
const measures = [
  "triage",
  "verify",
  "investigations",
  "high",
  "permits",
  "handovers",
  "due",
  "overdue",
  "failed",
  "equipment",
  "recurring",
];
function times(period: string) {
  if (period === "shift") return ["", ""];
  const indiaDate = new Date(Date.now() + 330 * 60000)
    .toISOString()
    .slice(0, 10);
  const start = new Date(indiaDate + "T00:00:00Z");
  const end = new Date(start);
  if (period === "week") {
    start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
    end.setTime(+start);
    end.setUTCDate(start.getUTCDate() + 7);
  } else if (period === "month") {
    start.setUTCDate(1);
    end.setUTCMonth(start.getUTCMonth() + 1, 1);
  } else end.setUTCDate(start.getUTCDate() + 1);
  return [start.toISOString().slice(0, 16), end.toISOString().slice(0, 16)];
}
export default function ShiftReports({
  api,
  admin = false,
}: {
  api: Api;
  admin?: boolean;
}) {
  const { t, pick, lang } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [site, siteTo] = useState("");
  const [period, preset] = useState("day");
  const [range, dates] = useState(times("day"));
  const [co, contractor] = useState("");
  const [dep, department] = useState("");
  const [refs, setRefs] = useState<{
    contractors: { id: string; name: string }[];
    departments: { id: string; name_i18n: I18n }[];
    saved: Saved[];
  }>({ contractors: [], departments: [], saved: [] });
  const [data, display] = useState<Data | null>(null);
  const [saved, select] = useState<Saved | null>(null);
  const [err, error] = useState("");
  const [n, refresh] = useState(0);
  const [metric, choose] = useState("");
  const [permitState, filter] = useState("");
  useEffect(() => {
    api
      .get<Me>("/me")
      .then((m) => {
        setMe(m);
        siteTo(m.sites[0]?.id || "");
      })
      .catch((e) => error(e.message));
  }, [api]);
  useEffect(() => {
    let live = true;
    if (site)
      api
        .get<typeof refs>("/shift-reports/options/" + site)
        .then((r) => {
          if (live) setRefs(r);
        })
        .catch((e) => {
          if (live) error(e.message);
        });
    return () => {
      live = false;
    };
  }, [api, site, n]);
  const head = me?.roles.some(
    (r) =>
      (!r.siteId || r.siteId === site) &&
      ["site_head", "hse_manager", "site_safety_officer"].includes(r.role),
  );
  const criteria = () => ({
    siteId: site,
    start: new Date(range[0] + "+05:30").toISOString(),
    end: new Date(range[1] + "+05:30").toISOString(),
    contractorId: co || null,
    departmentId: dep || null,
  });
  useEffect(() => {
    let live = true;
    select(null);
    display(null);
    error("");
    if (site && range[0] && range[1])
      api
        .post<Data>("/shift-reports/preview", criteria())
        .then((d) => {
          if (live) display(d);
        })
        .catch((e) => {
          if (live) error(e.message);
        });
    return () => {
      live = false;
    };
  }, [api, site, co, dep, range]);
  async function open(id: string) {
    try {
      const v = await api.get<Saved & { snapshot: Data }>(
        "/shift-reports/" + id,
      );
      select(v);
      display(v.snapshot);
      error("");
    } catch (e) {
      error((e as Error).message);
    }
  }
  async function submit() {
    try {
      const v = await api.post<Saved>("/shift-reports", {
        ...(saved && data ? data.filters : criteria()),
        seriesId: saved?.series_id,
        previousRevision: saved?.revision || 0,
      });
      refresh(n + 1);
      await open(v.id);
    } catch (e) {
      error((e as Error).message);
    }
  }
  const link = (r: Row) =>
    admin
      ? "/" + r.kind + "/" + r.id
      : (r.kind === "observations"
          ? "/o/"
          : r.kind === "actions"
            ? "/a/"
            : r.kind === "inspections"
              ? "/inspections/runs/"
              : "/" + r.kind + "/") + r.id;
  return (
    <main className="sw-register">
      <h1>{t("nav.shifts")}</h1>
      {err && <p role="alert">{err}</p>}
      <div className="reg-fields">
        <label>
          {t("common.site")}
          <select
            value={site}
            onChange={(e) => {
              siteTo(e.target.value);
              contractor("");
              department("");
            }}
          >
            {me?.sites.map((s) => (
              <option key={s.id} value={s.id}>
                {pick(s.name)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("rep.period")}
          <select
            value={period}
            onChange={(e) => {
              preset(e.target.value);
              if (e.target.value !== "range") dates(times(e.target.value));
            }}
          >
            {["shift", "day", "week", "month", "range"].map((v) => (
              <option key={v} value={v}>
                {t("rep." + v)}
              </option>
            ))}
          </select>
        </label>
        {range.map((v, i) => (
          <label key={i}>
            {t(i ? "ptw.validUntil" : "ptw.validFrom")}
            <input
              type="datetime-local"
              value={v}
              onChange={(e) => {
                if (period !== "shift") preset("range");
                dates(range.map((x, j) => (i === j ? e.target.value : x)));
              }}
            />
          </label>
        ))}
        <label>
          {t("ptw.contractor")}
          <select value={co} onChange={(e) => contractor(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {refs.contractors.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("rep.dept")}
          <select value={dep} onChange={(e) => department(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {refs.departments.map((x) => (
              <option key={x.id} value={x.id}>
                {pick(x.name_i18n)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        {t("reg.finalReports")}
        <select
          value={saved?.id || ""}
          onChange={(e) => {
            if (e.target.value) void open(e.target.value);
            else {
              select(null);
              dates([...range]);
            }
          }}
        >
          <option value="">{t("rep.current")}</option>
          {refs.saved.map((r) => (
            <option key={r.id} value={r.id}>
              {new Date(r.submitted_at).toLocaleString()} · {t("reg.revision")}{" "}
              {r.revision}
            </option>
          ))}
        </select>
      </label>
      {data && (
        <>
          <section className="reg-print">
            <h2>
              {saved
                ? t("reg.revision") + " " + saved.revision
                : t("rep.current")}
            </h2>
            <p>
              {pick(me?.sites.find((s) => s.id === data.filters.siteId)?.name)}{" "}
              ·{" "}
              {refs.contractors.find((c) => c.id === data.filters.contractorId)
                ?.name || t("common.all")}{" "}
              ·{" "}
              {pick(
                refs.departments.find((d) => d.id === data.filters.departmentId)
                  ?.name_i18n,
              ) || t("common.all")}
            </p>
            <p>
              {fmtDateTime(data.filters.start, lang)} –{" "}
              {fmtDateTime(data.filters.end, lang)}
            </p>
            <p>
              {t("ptw.generated")} {fmtDateTime(data.generatedAt, lang)}
            </p>
            <div className="reg-tools">
              {measures.map((k) => (
                <button
                  className="btn"
                  key={k}
                  onClick={() => {
                    choose(metric === k ? "" : k);
                    filter("");
                  }}
                >
                  {t("rep." + k)} ·{" "}
                  {data.items.filter((x) => x.metric === k).length}
                </button>
              ))}
            </div>
            {metric === "permits" && (
              <label>
                {t("common.status")}
                <select
                  value={permitState}
                  onChange={(e) => filter(e.target.value)}
                >
                  <option value="">{t("common.all")}</option>
                  {[
                    ...new Set(
                      data.items
                        .filter((x) => x.metric === "permits")
                        .map((x) => x.state),
                    ),
                  ].map((s) => (
                    <option value={s} key={s}>
                      {t("ptw." + s)} ·{" "}
                      {
                        data.items.filter(
                          (x) => x.metric === "permits" && x.state === s,
                        ).length
                      }
                    </option>
                  ))}
                </select>
              </label>
            )}
            <ul className="reg-list">
              {data.items
                .filter(
                  (x) =>
                    !metric ||
                    (metric === x.metric &&
                      (!permitState || x.state === permitState)),
                )
                .map((r) => (
                  <li key={r.metric + r.id}>
                    <Link to={link(r)}>{r.label}</Link> {t("rep." + r.metric)} ·{" "}
                    {t(
                      (
                        {
                          permits: "ptw.",
                          investigations: "reg.",
                          actions: "action.status.",
                          observations: "obs.status.",
                          inspections: "run.status.",
                          examinations: "eq.state.",
                        } as Record<string, string>
                      )[r.kind] + r.state,
                    )}
                  </li>
                ))}
            </ul>
            <div className="print-summary">
              {measures.map((k) => (
                <p key={k}>
                  {t("rep." + k)} ·{" "}
                  {data.items.filter((x) => x.metric === k).length}
                </p>
              ))}
            </div>
          </section>
          <button className="btn" onClick={() => window.print()}>
            {t("reg.print")}
          </button>
          {head && (
            <button className="btn" onClick={submit}>
              {t("rep.submit")}
            </button>
          )}
          {saved && (
            <button
              className="btn"
              onClick={async () => {
                try {
                  saveBlob(
                    await api.download("/shift-reports/" + saved.id, {
                      export: true,
                    }),
                    "shift-report-r" + saved.revision + ".csv",
                  );
                } catch (e) {
                  error((e as Error).message);
                }
              }}
            >
              {t("reg.export")}
            </button>
          )}
        </>
      )}
    </main>
  );
}
