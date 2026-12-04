import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fmtDateTime } from "./format";
import { Api, serverBase } from "./api";
import { useI18n } from "./i18n";
import { getDraft, putDraft, offlineReady } from "../field/offline/db";
import { saveBlob } from "./Investigations";
import PermitEditor from "./PermitEditor";
import PermitSetup from "./PermitSetup";
import PermitApprovers from "./PermitApprovers";
import PermitLive, { ScanCode } from "./PermitLive";
import type { Permit, SessionMeta, Setup, Template } from "./PermitTypes";
import "./registers.css";
import { ImpairmentBanner } from "./Fire";
type Listed = Pick<
  Permit,
  "id" | "case_no" | "state" | "revision" | "handover_to"
> & { scope: string };
type Copy = {
  generatedAt: string;
  revision: number;
  payload: Permit["payload"];
  template_revision: number;
  procedure_ref: string;
  currentRevision: number;
  currentState: string;
  approvals: { approving_role: string; person_id: string; at: string }[];
  library_snapshot?: { sha256: string };
};
export default function Permits({
  api,
  field = false,
}: {
  api: Api;
  field?: boolean;
}) {
  const { t, pick, lang } = useI18n();
  const { id } = useParams();
  const nav = useNavigate();
  const [me, setMe] = useState<SessionMeta | null>(null);
  const [site, chooseSite] = useState("");
  const [setup, configure] = useState<Setup | null>(null);
  const [record, select] = useState<Permit | null>(null);
  const [rows, list] = useState<Listed[]>([]);
  const [tid, choose] = useState("");
  const [editor, edit] = useState(false);
  const [n, refresh] = useState(0);
  const [error, err] = useState("");
  const [reason, note] = useState("");
  const [incoming, to] = useState("");
  const [busy, working] = useState(false);
  const [online, connected] = useState(navigator.onLine);
  const [status, filter] = useState("");
  const [printCopy, copy] = useState<(Copy & { text: string }) | null>(null);
  useEffect(() => {
    const up = () => {
      connected(true);
      refresh((x) => x + 1);
    };
    const down = () => {
      connected(false);
    };
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
    };
  }, []);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        let m: SessionMeta;
        try {
          const data = await api.get<SessionMeta>("/me");
          m = { id: data.id, sites: data.sites, roles: data.roles };
          if (field && offlineReady()) await putDraft("permit-sites", m);
        } catch (e) {
          const local =
            field && offlineReady()
              ? await getDraft<SessionMeta>("permit-sites")
              : null;
          if (!local) throw e;
          m = local.value;
        }
        if (active) {
          setMe(m);
          chooseSite((s) => s || m.sites[0]?.id || "");
        }
      } catch (e) {
        if (active) err((e as Error).message);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [api, field]);
  useEffect(() => {
    if (!site) return;
    let active = true;
    configure(null);
    async function load() {
      try {
        let v: Setup;
        try {
          v = await api.get<Setup>("/permits/setup/" + site);
          if (field && offlineReady())
            await putDraft("permit-setup:" + site, v);
        } catch (e) {
          const local =
            field && offlineReady()
              ? await getDraft<Setup>("permit-setup:" + site)
              : null;
          if (!local) throw e;
          v = local.value;
        }
        if (active) configure(v);
      } catch (e) {
        if (active) err((e as Error).message);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [api, field, site, n]);
  useEffect(() => {
    let active = true;
    err("");
    copy(null);
    select(null);
    if (id)
      api
        .get<Permit>("/permits/" + id)
        .then((v) => {
          if (active) {
            select(v);
            if (v.site_id) chooseSite(v.site_id);
          }
        })
        .catch((e) => {
          if (active) err(e.message);
        });
    else if (site)
      api
        .get<Listed[]>("/permits", { siteId: site, status })
        .then((v) => {
          if (active) list(v);
        })
        .catch((e) => {
          if (active && navigator.onLine) err(e.message);
        });
    return () => {
      active = false;
    };
  }, [api, id, site, n, status]);
  const selected = setup?.templates.find(
    (x) => x.id === (record?.template_id || tid),
  );
  const roles =
    me?.roles
      .filter((r) => !r.siteId || r.siteId === site)
      .map((r) => r.role) || [];
  function reload() {
    edit(false);
    refresh(n + 1);
  }
  async function step(op: string) {
    if (!record || !online) return;
    working(true);
    err("");
    try {
      await api.post("/permits/" + id + "/transition/" + op, {
        version: record.version,
        reason,
        incomingId: incoming || null,
      });
      note("");
      reload();
    } catch (e) {
      err((e as Error).message);
    } finally {
      working(false);
    }
  }
  async function revision(rev: number) {
    try {
      const r = await api.get<Copy>("/permits/" + id + "/revisions/" + rev);
      copy({ text: JSON.stringify(r, null, 2), ...r });
    } catch (e) {
      err((e as Error).message);
    }
  }
  if (record?.publicOnly) return <PermitLive token={record.public_token} />;
  const editForm = selected && setup && me && (
    <PermitEditor
      key={(id || "new") + ":" + selected.id + ":" + (record?.version || 0)}
      api={api}
      template={selected}
      uid={me.id}
      site={site}
      setup={setup}
      record={record || undefined}
      field={field}
      saved={(v) => {
        edit(false);
        if (v === id) reload();
        else nav("/permits/" + v);
      }}
    />
  );
  return (
    <main className="sw-register">
      <h1>{t("nav.permits")}</h1>
      {online && site && <ImpairmentBanner api={api} site={site} />}
      <a href={serverBase() + "/library/#permits"}>{t("ptw.viewTemplate")}</a>
      {!online && <p role="alert">{t("ptw.unknown")}</p>}
      {error && (
        <p role="alert">
          {error}{" "}
          <button className="btn" onClick={reload}>
            {t("reg.reload")}
          </button>
        </p>
      )}
      {!id ? (
        <>
          <div className="reg-fields">
            <label>
              {t("common.site")}
              <select
                value={site}
                onChange={(e) => {
                  chooseSite(e.target.value);
                  choose("");
                  edit(false);
                  list([]);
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
              {t("common.status")}
              <select value={status} onChange={(e) => filter(e.target.value)}>
                <option value="">{t("common.all")}</option>
                {[
                  "draft",
                  "submitted",
                  "returned",
                  "authorized",
                  "accepted",
                  "active",
                  "suspended",
                  "expired",
                  "handed_back",
                  "closed",
                  "cancelled",
                ].map((s) => (
                  <option key={s} value={s}>
                    {t("ptw." + s)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {setup && (
            <>
              <section>
                <h2>{t("ptw.request")}</h2>
                <label>
                  {t("ptw.template")}
                  <select
                    value={tid}
                    onChange={(e) => {
                      choose(e.target.value);
                      edit(true);
                    }}
                  >
                    <option />
                    {setup.templates
                      .filter(
                        (x) =>
                          x.status === "approved" &&
                          x.config.performerRoles.some((r) =>
                            (roles as string[]).includes(r),
                          ),
                      )
                      .map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.title} · {x.revision}
                        </option>
                      ))}
                  </select>
                </label>
                {editor && editForm}
              </section>
              <PermitApprovers api={api} site={site} />
              {(setup.canConfigure ||
                setup.canApprove ||
                setup.canReadRegisters) && (
                <PermitSetup
                  api={api}
                  site={site}
                  setup={setup}
                  refresh={() => refresh(n + 1)}
                />
              )}
            </>
          )}
          <section>
            <h2>{t("ptw.register")}</h2>
            {online ? (
              <>
                <p>
                  {t("ptw.active")}{" "}
                  {rows.filter((x) => x.state === "active").length} ·{" "}
                  {t("ptw.handovers")}{" "}
                  {rows.filter((x) => x.handover_to).length}
                </p>
                <ul className="reg-list">
                  {rows.map((x) => (
                    <li key={x.id}>
                      <Link to={"/permits/" + x.id}>{x.case_no}</Link> {x.scope}{" "}
                      · {t("ptw." + x.state)} · {t("reg.revision")} {x.revision}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p>{t("ptw.unknown")}</p>
            )}
            {(setup?.canConfigure ||
              (roles as string[]).includes("auditor")) && (
              <button
                className="btn"
                onClick={async () => {
                  try {
                    saveBlob(
                      await api.download("/permits", {
                        siteId: site,
                        status,
                        export: true,
                      }),
                      "permits.csv",
                    );
                  } catch (e) {
                    err((e as Error).message);
                  }
                }}
              >
                {t("reg.export")}
              </button>
            )}
          </section>
        </>
      ) : (
        record && (
          <>
            <p>
              <Link to="/permits">{t("ptw.register")}</Link>
            </p>
            <h2>{record.case_no}</h2>
            <p>
              <strong>
                {online ? t("ptw." + record.state) : t("ptw.unknown")}
              </strong>{" "}
              · {t("reg.revision")} {record.revision} · {record.title}
            </p>
            <p>{record.payload.scope}</p>
            <p>
              {record.procedure_ref} · {t("ptw.risk")}{" "}
              {record.payload.riskFormId ? (
                <Link to={"/site-forms/" + record.payload.riskFormId}>
                  {record.payload.riskAssessment}
                </Link>
              ) : (
                record.payload.riskAssessment
              )}
            </p>
            <p>
              {new Date(record.valid_from).toLocaleString()} –{" "}
              {new Date(record.valid_until).toLocaleString()}
            </p>
            <p>{record.payload.publicConditions}</p>
            <ul>
              {record.config.controls.map((c) => (
                <li key={c}>
                  {c} · {record.payload.controls[c] ? "✓" : "—"}{" "}
                  {record.payload.evidenceRefs[c] && (
                    <button
                      className="btn"
                      onClick={async () => {
                        try {
                          saveBlob(
                            await api.download(
                              "/permits/" +
                                id +
                                "/evidence/" +
                                record.payload.evidenceRefs[c],
                            ),
                            c,
                          );
                        } catch (e) {
                          err((e as Error).message);
                        }
                      }}
                    >
                      {t("reg.attachment")}
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {record.isResponsible &&
              [
                "draft",
                "returned",
                "submitted",
                "authorized",
                "accepted",
              ].includes(record.state) && (
                <button className="btn" onClick={() => edit(!editor)}>
                  {t("ptw.edit")}
                </button>
              )}
            {editor && editForm}
            {record.approvalChain && record.approvalChain.length > 0 && (
              <p data-testid="approval-chain">
                {t("pa.chain")}: {record.approvalChain.map((r) => t("role." + r)).join(" → ")}
                {record.nextApproval ? (
                  <>
                    {" · "}
                    <b>
                      {t("pa.waitingFor", { role: t("role." + record.nextApproval) })}
                      {record.nextApproval === "line_approver" && record.lineApprovers?.length
                        ? ": " + record.lineApprovers.map((p) => record.names?.[p] || "").filter(Boolean).join(", ")
                        : ""}
                    </b>
                  </>
                ) : null}
              </p>
            )}
            {record.allowedOperations.length > 0 && (
              <section>
                <label>
                  {t("ptw.reason")}
                  <input
                    value={reason}
                    onChange={(e) => note(e.target.value)}
                  />
                </label>
                {record.allowedOperations.includes("handover") && (
                  <label>
                    {t("ptw.incoming")}
                    <select
                      value={incoming}
                      onChange={(e) => to(e.target.value)}
                    >
                      <option />
                      {setup?.people
                        .filter(
                          (p) =>
                            record.payload.crew.includes(p.id) &&
                            p.id !== me?.id,
                        )
                        .map((p) => (
                          <option value={p.id} key={p.id}>
                            {p.name}
                          </option>
                        ))}
                    </select>
                  </label>
                )}
                {record.allowedOperations.map((op) => (
                  <button
                    className="btn"
                    disabled={busy || !online}
                    key={op}
                    onClick={() => step(op)}
                  >
                    {t("op." + op)}
                  </button>
                ))}
              </section>
            )}
            <h3>{t("reg.timeline")}</h3>
            <ol>
              {record.events.map((e) => (
                <li key={e.version}>
                  {t("op." + e.operation)} · {new Date(e.at).toLocaleString()} ·{" "}
                  {setup?.people.find((p) => p.id === e.actor_id)?.name || record.names?.[e.actor_id || ""] || e.detail?.by || "—"}{" "}
                  · {t("reg.revision")} {e.revision}
                  {e.detail?.reason ? " · " + t("ptw.reason") + ": " + e.detail.reason : ""}
                </li>
              ))}
            </ol>
            <ScanCode
              url={
                new URL(
                  "/q/permit/" + record.public_token,
                  serverBase() || location.origin,
                ).href
              }
              label={t("ptw.live")}
            />
            {record.revisions.map((v) => (
              <button
                className="btn"
                key={v.revision}
                onClick={() => revision(v.revision)}
              >
                {t("reg.revision")} {v.revision}
              </button>
            ))}
            {printCopy && (
              <section className="reg-print">
                <h2>
                  {record.case_no} · {t("reg.revision")} {printCopy.revision}
                </h2>
                <p>
                  {t("ptw.generated")}{" "}
                  {fmtDateTime(printCopy.generatedAt, lang)}
                </p>
                <p>
                  {printCopy.procedure_ref} · {t("ptw.template")}{" "}
                  {printCopy.template_revision}
                </p>
                <p>
                  {t("ptw.scope")} · {printCopy.payload.scope}
                </p>
                <p>
                  {t("common.area")} ·{" "}
                  {pick(
                    setup?.areas.find((a) => a.id === printCopy.payload.areaId)
                      ?.name_i18n,
                  )}{" "}
                  · {t("ptw.risk")} · {printCopy.payload.riskAssessment}
                </p>
                <p>
                  {fmtDateTime(printCopy.payload.validFrom, lang)} –{" "}
                  {fmtDateTime(printCopy.payload.validUntil, lang)}
                </p>
                <p>{printCopy.payload.publicConditions}</p>
                <h3>{t("ptw.checks")}</h3>
                <ul>
                  {record.config.controls.map((c) => (
                    <li key={c}>
                      {c} ·{" "}
                      {t(
                        printCopy.payload.controls[c]
                          ? "common.yes"
                          : "common.no",
                      )}
                    </li>
                  ))}
                </ul>
                {printCopy.payload.gas.map((g) => (
                  <p key={g.name}>
                    {g.name} · {g.value} {g.unit} ·{" "}
                    {fmtDateTime(g.takenAt, lang)} ·{" "}
                    {setup?.people.find((p) => p.id === g.testerId)?.name} ·{" "}
                    {g.instrument}
                  </p>
                ))}
                <h3>{t("ptw.sequence")}</h3>
                <ol>
                  {printCopy.approvals.map((a) => (
                    <li key={a.person_id}>
                      {t("role." + a.approving_role)} ·{" "}
                      {setup?.people.find((p) => p.id === a.person_id)?.name ||
                        record.names?.[a.person_id] ||
                        a.person_id}{" "}
                      · {fmtDateTime(a.at, lang)}
                    </li>
                  ))}
                </ol>
                {printCopy.library_snapshot && (
                  <p>
                    {t("ptw.library")}{" "}
                    <code>{printCopy.library_snapshot.sha256}</code>
                  </p>
                )}
                <ScanCode
                  url={
                    new URL(
                      "/q/permit/" + record.public_token,
                      serverBase() || location.origin,
                    ).href
                  }
                  label={t("ptw.live")}
                />
                <button className="btn" onClick={() => window.print()}>
                  {t("reg.print")}
                </button>
                <button
                  className="btn"
                  onClick={() =>
                    saveBlob(
                      new Blob([printCopy.text], { type: "application/json" }),
                      record.case_no + "-r" + printCopy.revision + ".json",
                    )
                  }
                >
                  {t("ptw.copy")}
                </button>
              </section>
            )}
          </>
        )
      )}
    </main>
  );
}
