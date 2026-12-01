import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import type { Me } from "./types";
import { readFile, saveBlob } from "./Investigations";
import "./registers.css";
const kinds = [
  "risk_assessment",
  "jsa",
  "audit",
  "contractor_induction",
  "training",
  "ppe_issue",
  "emergency_drill",
  "environmental_inspection",
  "spill",
  "waste",
  "monitoring",
  "sop",
  "sds",
];
const signerRoles = [
  "action_owner",
  "verifier",
  "site_safety_officer",
  "site_head",
  "hse_manager",
];
type F = {
  label: string;
  kind: "text" | "date" | "yes_no" | "number";
  required: boolean;
};
type T = {
  id: string;
  kind: string;
  title: string;
  procedure_ref: string;
  revision: number;
  fields: F[];
  signers: string[];
  approved_at?: string;
};
type Row = {
  id: string;
  kind: string;
  title: string;
  case_no: string;
  state: string;
  revision: number;
  procedure_ref: string;
  field?: string;
};
type Full = Row & {
  fields: F[];
  answers: Record<string, string>;
  created_at: string;
  filename: string;
  document_key?: string;
  document_revision?: number;
  currentDocumentRevision?: number;
  library_snapshot?: { sha256: string };
  sha256: string;
  canSign: boolean;
  signatures: { ordinal: number; signer: string; role: string; at: string }[];
};
export default function SiteForms({ api }: { api: Api }) {
  const { id } = useParams();
  const nav = useNavigate();
  const { t, pick } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [site, choose] = useState("");
  const [kind, which] = useState(kinds[0]);
  const [templates, config] = useState<T[]>([]);
  const [rows, list] = useState<Row[]>([]);
  const [record, set] = useState<Full | null>(null);
  const [n, refresh] = useState(0);
  const [err, error] = useState("");
  const [msg, success] = useState("");
  const [fields, define] = useState<F[]>([
    { label: "", kind: "text", required: true },
  ]);
  const [seq, order] = useState([signerRoles[2]]);
  const [client, reset] = useState(() => crypto.randomUUID());
  useEffect(() => {
    api
      .get<Me>("/me")
      .then((m) => {
        setMe(m);
        choose(m.sites[0]?.id || "");
      })
      .catch((e) => error(e.message));
  }, [api]);
  useEffect(() => {
    let live = true;
    error("");
    set(null);
    list([]);
    config([]);
    if (id)
      api
        .get<Full>("/site-forms/" + id)
        .then((r) => {
          if (live) set(r);
        })
        .catch((e) => {
          if (live) error(e.message);
        });
    else if (site)
      Promise.all([
        api.get<T[]>("/site-forms/templates/" + site),
        api.get<Row[]>("/site-forms", { siteId: site, kind }),
      ])
        .then(([a, b]) => {
          if (live) {
            config(a);
            list(b);
          }
        })
        .catch((e) => {
          if (live) error(e.message);
        });
    return () => {
      live = false;
    };
  }, [api, site, kind, id, n]);
  const approved = templates.find((a) => a.kind === kind && a.approved_at);
  const roles =
    me?.roles
      .filter((r) => !r.siteId || r.siteId === site)
      .map((r) => r.role) || [];
  const head = roles.some((r) => ["site_head", "hse_manager"].includes(r));
  const officer = head || roles.includes("site_safety_officer");
  const auditor = roles.includes("auditor");
  async function send(path: string, body?: unknown) {
    try {
      const r = await api.post<{ id: string }>(path, body);
      error("");
      success(t("reg.received"));
      return r;
    } catch (e) {
      error((e as Error).message);
      return null;
    }
  }
  const opt = signerRoles.map((r) => (
    <option key={r} value={r}>
      {t("role." + r)}
    </option>
  ));
  return (
    <main className="sw-register">
      <h1>{t("nav.forms")}</h1>
      {err && <p role="alert">{err}</p>}
      {msg && <p role="status">{msg}</p>}
      {id ? (
        record && (
          <>
            <Link to="/site-forms">{t("nav.forms")}</Link>
            <section className="reg-print">
              <h2>
                {record.case_no} · {record.title}
              </h2>
              <p>
                {record.procedure_ref} · {t("reg.revision")} {record.revision} ·{" "}
                {t("form." + record.state)}
              </p>
              {record.document_key && (
                <p>
                  {record.document_key} · {t("reg.revision")}{" "}
                  {record.document_revision} · {t("form.currentRevision")}{" "}
                  {record.currentDocumentRevision || "—"}
                </p>
              )}
              {record.library_snapshot && (
                <p>
                  {t("ptw.library")}{" "}
                  <code>{record.library_snapshot.sha256}</code>
                </p>
              )}
              <dl>
                {record.fields.map((f) => (
                  <div key={f.label}>
                    <dt>{f.label}</dt>
                    <dd>
                      {f.kind === "yes_no" && record.answers[f.label]
                        ? t("common." + record.answers[f.label])
                        : record.answers[f.label] || "—"}
                    </dd>
                  </div>
                ))}
              </dl>
              <ol>
                {record.signatures.map((s) => (
                  <li key={s.ordinal}>
                    {t("role." + s.role)} · {s.signer} ·{" "}
                    {new Date(s.at).toLocaleString()}
                  </li>
                ))}
              </ol>
              <p>
                {record.filename} <code>{record.sha256}</code>
              </p>
              {record.filename && (
                <button
                  className="btn"
                  onClick={async () => {
                    try {
                      saveBlob(
                        await api.download("/site-forms/" + id + "/attachment"),
                        record.filename,
                      );
                    } catch (e) {
                      error((e as Error).message);
                    }
                  }}
                >
                  {t("reg.attachment")}
                </button>
              )}
              <button className="btn" onClick={() => window.print()}>
                {t("reg.print")}
              </button>
            </section>
            {record.canSign && (
              <button
                className="btn primary"
                onClick={async () => {
                  if (await send("/site-forms/" + id + "/sign")) refresh(n + 1);
                }}
              >
                {t("form.sign")}
              </button>
            )}
          </>
        )
      ) : (
        <>
          <div className="reg-fields">
            <label>
              {t("common.site")}
              <select value={site} onChange={(e) => choose(e.target.value)}>
                {me?.sites.map((s) => (
                  <option key={s.id} value={s.id}>
                    {pick(s.name)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("form.kind")}
              <select
                aria-label={t("form.kind")}
                value={kind}
                onChange={(e) => which(e.target.value)}
              >
                {kinds.map((k) => (
                  <option key={k} value={k}>
                    {t("form." + k)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {officer && (
            <details>
              <summary>{t("form.configure")}</summary>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  if (
                    await send("/site-forms/templates", {
                      siteId: site,
                      kind,
                      title: f.get("title"),
                      procedureRef: f.get("ref"),
                      libraryProcedureId: f.get("library"),
                      fields,
                      signers: seq,
                    })
                  )
                    refresh(n + 1);
                }}
              >
                <label>
                  {t("ptw.title")}
                  <input required name="title" />
                </label>
                <label>
                  {t("ptw.procedure")}
                  <input required name="ref" />
                </label>
                <label>
                  {t("ptw.library")}
                  <input name="library" />
                </label>
                {fields.map((f, i) => (
                  <fieldset key={i}>
                    <legend>
                      {t("form.field")} {i + 1}
                    </legend>
                    <label>
                      {t("form.label")}
                      <input
                        required
                        value={f.label}
                        onChange={(e) =>
                          define(
                            fields.map((v, j) =>
                              i === j ? { ...v, label: e.target.value } : v,
                            ),
                          )
                        }
                      />
                    </label>
                    <label>
                      {t("form.kindField")}
                      <select
                        value={f.kind}
                        onChange={(e) =>
                          define(
                            fields.map((v, j) =>
                              i === j
                                ? { ...v, kind: e.target.value as F["kind"] }
                                : v,
                            ),
                          )
                        }
                      >
                        {["text", "date", "yes_no", "number"].map((k) => (
                          <option key={k} value={k}>
                            {t("form." + k)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="ptw-check">
                      <input
                        type="checkbox"
                        checked={f.required}
                        onChange={(e) =>
                          define(
                            fields.map((v, j) =>
                              i === j
                                ? { ...v, required: e.target.checked }
                                : v,
                            ),
                          )
                        }
                      />
                      {t("form.required")}
                    </label>
                    {fields.length > 1 && (
                      <button
                        type="button"
                        onClick={() => define(fields.filter((_, j) => j !== i))}
                      >
                        − {t("form.field")}
                      </button>
                    )}
                  </fieldset>
                ))}
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    define([
                      ...fields,
                      { label: "", kind: "text", required: true },
                    ])
                  }
                >
                  ＋ {t("form.field")}
                </button>
                <fieldset>
                  <legend>{t("ptw.sequence")}</legend>
                  {seq.map((v, i) => (
                    <select
                      aria-label={t("ptw.step") + " " + (i + 1)}
                      key={i}
                      value={v}
                      onChange={(e) =>
                        order(seq.map((r, j) => (i === j ? e.target.value : r)))
                      }
                    >
                      {opt}
                    </select>
                  ))}
                  <button
                    type="button"
                    onClick={() => order([...seq, "site_head"])}
                  >
                    ＋ {t("ptw.step")}
                  </button>
                  {seq.length > 1 && (
                    <button
                      type="button"
                      onClick={() => order(seq.slice(0, -1))}
                    >
                      − {t("ptw.step")}
                    </button>
                  )}
                </fieldset>
                <button className="btn">{t("ptw.propose")}</button>
              </form>
            </details>
          )}
          {templates
            .filter((x) => x.kind === kind && !x.approved_at)
            .map((x) => (
              <section key={x.id}>
                <strong>
                  {t("ptw.draft")} · {x.title} · {x.procedure_ref} ·{" "}
                  {t("reg.revision")} {x.revision}
                </strong>
                <ul>
                  {x.fields.map((f) => (
                    <li key={f.label}>
                      {f.label} · {t("form." + f.kind)} {f.required ? "*" : ""}
                    </li>
                  ))}
                </ul>
                <p>{x.signers.map((r) => t("role." + r)).join(" → ")}</p>
                {head && (
                  <button
                    className="btn"
                    onClick={async () => {
                      if (
                        await send("/site-forms/templates/" + x.id + "/approve")
                      )
                        refresh(n + 1);
                    }}
                  >
                    {t("ptw.approveTemplate")}
                  </button>
                )}
              </section>
            ))}
          {approved && !auditor ? (
            <form
              key={approved.id}
              onSubmit={async (e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                try {
                  const file = f.get("file") as File;
                  const r = await send("/site-forms", {
                    clientId: client,
                    templateId: approved.id,
                    documentKey: f.get("docRef"),
                    answers: Object.fromEntries(
                      approved.fields.map((v, i) => [
                        v.label,
                        f.get("f" + i) || "",
                      ]),
                    ),
                    evidence: file.size ? await readFile(file) : null,
                  });
                  if (r) {
                    reset(crypto.randomUUID());
                    nav("/site-forms/" + r.id);
                  }
                } catch (ex) {
                  error((ex as Error).message);
                }
              }}
            >
              <h2>{approved.title}</h2>
              <p>
                {approved.procedure_ref} · {t("reg.revision")}{" "}
                {approved.revision}
              </p>
              {["sop", "sds"].includes(kind) && (
                <label>
                  {t("form.docRef")}
                  <input name="docRef" required />
                </label>
              )}
              {approved.fields.map((v, i) => (
                <label key={v.label}>
                  {v.label}
                  {v.kind === "yes_no" ? (
                    <select name={"f" + i} required={v.required}>
                      <option />
                      <option value="yes">{t("common.yes")}</option>
                      <option value="no">{t("common.no")}</option>
                    </select>
                  ) : (
                    <input
                      required={v.required}
                      name={"f" + i}
                      type={v.kind}
                      step={v.kind === "number" ? "any" : undefined}
                    />
                  )}
                </label>
              ))}
              <label>
                {t("reg.attachment")}
                <input
                  name="file"
                  type="file"
                  accept="application/pdf,image/jpeg,image/png"
                  required={["sop", "sds"].includes(kind)}
                />
              </label>
              <button className="btn primary">{t("op.submit")}</button>
            </form>
          ) : (
            !approved && <p>{t("form.none")}</p>
          )}
          <section>
            <ul className="reg-list">
              {rows.map((r) => (
                <li key={r.id}>
                  <Link to={"/site-forms/" + r.id}>{r.case_no}</Link> {r.title}{" "}
                  · {t("form." + r.state)}
                </li>
              ))}
            </ul>
            {(officer || auditor) && (
              <button
                className="btn"
                onClick={async () => {
                  try {
                    saveBlob(
                      await api.download("/site-forms", {
                        siteId: site,
                        kind,
                        export: true,
                      }),
                      kind + ".csv",
                    );
                  } catch (ex) {
                    error((ex as Error).message);
                  }
                }}
              >
                {t("reg.export")}
              </button>
            )}
          </section>
        </>
      )}
    </main>
  );
}
