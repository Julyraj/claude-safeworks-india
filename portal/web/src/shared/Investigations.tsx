import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import "./registers.css";

type Item = {
  id: string;
  case_no: string;
  status: string;
  event_class: string;
  revision: number;
  requires_review?: boolean;
};
type Person = { id: string; name: string; investigator: boolean };
type Finding = {
  id: string;
  at: string;
  body: string;
  attachment?: { name: string; sha256: string };
};
type Notice = {
  id: string;
  state: string;
  revision: number;
  due_at: string | null;
  rule_snapshot: { source?: string; reviewer?: string; form?: string };
};
type Timer = {
  id: string;
  form_code: string;
  source_note: string;
  status: string;
  trigger: { conditions: string[] };
  deadline_basis: string;
};
type Case = Item & {
  description: string;
  observation_id: string;
  actual_consequence: string;
  immediate_measures: string;
  investigator_id: string | null;
  potential_severity: number | null;
  high_potential: boolean;
  root_causes: string;
  contributing_causes: string;
  canEdit: boolean;
  privateKinds: string[];
  actions: { id: string; case_no: string; title: string; status: string }[];
  events: {
    revision: number;
    kind: string;
    body: string;
    actor: string;
    happened_at: string;
  }[];
  evidence: {
    id: string;
    hash_match: boolean;
    upload_status: string;
    sha256_server: string;
  }[];
  reports: { revision: number; created_at: string }[];
  notices: Notice[];
};
const classes = [
  "near_miss",
  "accident",
  "injury",
  "occupational_illness",
  "property_damage",
  "environmental_event",
  "dangerous_occurrence",
  "other",
];

export function saveBlob(blob: Blob, name: string) {
  const u = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = u;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(u), 10000);
}
export async function readFile(file: File | null) {
  if (!file) return null;
  if (file.size > 4 * 1024 * 1024)
    throw new Error("Maximum file size is 4 MB.");
  const url = await new Promise<string>((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => fail(r.error);
    r.readAsDataURL(file);
  });
  return { name: file.name, content: url.slice(url.indexOf(",") + 1) };
}

export default function Investigations({
  api,
  admin = false,
}: {
  api: Api;
  admin?: boolean;
}) {
  const { id } = useParams();
  return id ? (
    <CasePage key={id} api={api} id={id} admin={admin} />
  ) : (
    <Register api={api} />
  );
}
function Register({ api }: { api: Api }) {
  const { t } = useI18n();
  const [q, search] = useState("");
  const [rows, setRows] = useState<Item[]>([]);
  const [error, setError] = useState("");
  const [review, setReview] = useState(false);
  useEffect(() => {
    let active = true;
    api.get<Item[]>("/incidents", { q }).then(
      (x) => {
        if (active) {
          setRows(x);
          setError("");
        }
      },
      (e) => {
        if (active) setError(e.message);
      },
    );
    return () => {
      active = false;
    };
  }, [q, api]);
  return (
    <main className="page sw-register">
      <h1>{t("nav.investigations")}</h1>
      <div className="reg-tools">
        <label>
          {t("reg.caseSearch")}
          <input value={q} onChange={(e) => search(e.target.value)} />
        </label>
        <label>
          <input
            type="checkbox"
            checked={review}
            onChange={(e) => setReview(e.target.checked)}
          />{" "}
          {t("reg.requires_review")}
        </label>
        <button
          className="btn"
          onClick={() =>
            api
              .download("/incidents", {
                q,
                export: true,
                requiresReview: review || undefined,
              })
              .then((b) => saveBlob(b, "investigations.csv"))
              .catch((e) => setError(e.message))
          }
        >
          {t("reg.export")}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <ul className="reg-list">
        {rows
          .filter((r) => !review || r.requires_review)
          .map((r) => (
            <li key={r.id}>
              <Link to={"/investigations/" + r.id}>{r.case_no}</Link>
              <span>
                {t("type." + r.event_class)} · {t("reg." + r.status)}
                {r.requires_review ? " · " + t("reg.requires_review") : ""}
              </span>
            </li>
          ))}
      </ul>
      {!rows.some((r) => !review || r.requires_review) && !error && (
        <p>{t("reg.noRecords")}</p>
      )}
    </main>
  );
}

function CasePage({
  api,
  id,
  admin,
}: {
  api: Api;
  id: string;
  admin: boolean;
}) {
  const { t } = useI18n();
  const [data, setData] = useState<Case | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [snapshot, setSnapshot] = useState<Case | null>(null);
  const url = "/incidents/" + id;
  const reload = useCallback(async () => {
    const next = await api.get<Case>(url);
    setData(next);
    if (next.canEdit) setPeople(await api.get<Person[]>(url + "/people"));
  }, [api, url]);
  useEffect(() => {
    void reload().catch((e) => setError(e.message));
  }, [reload]);
  async function send(path: string, body: object, put = false) {
    setBusy(true);
    setError("");
    try {
      if (put) await api.put(path, body);
      else await api.post(path, body);
      await reload();
      return true;
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  if (!data)
    return (
      <main className="page">
        <Link to="/investigations">{t("nav.investigations")}</Link>
        <p role="status">{error || t("common.loading")}</p>
      </main>
    );
  const c = data;
  const editable = c.canEdit && c.status !== "closed";
  return (
    <main className="page sw-register">
      <Link to="/investigations">{t("nav.investigations")}</Link>
      <h1>{c.case_no}</h1>
      <p>
        {t("type." + c.event_class)} · {t("reg." + c.status)} ·{" "}
        {t("reg.revision")} {c.revision}
      </p>
      <p>{c.description}</p>
      <a
        href={
          admin
            ? "/admin/observations?q=" + encodeURIComponent(c.case_no)
            : "/o/" + c.observation_id
        }
      >
        {t("reg.original")}
      </a>
      {error && (
        <p role="alert">
          {error}{" "}
          <button
            className="btn"
            onClick={() =>
              void reload()
                .then(() => setError(""))
                .catch((e) => setError(e.message))
            }
          >
            {t("reg.reload")}
          </button>
        </p>
      )}
      <section>
        <h2>{t("reg.evidence")}</h2>
        {c.evidence.length ? (
          c.evidence.map((e) => (
            <p key={e.id}>
              {t("reg." + e.upload_status)} · <code>{e.sha256_server}</code>
            </p>
          ))
        ) : (
          <p>{t("reg.noRecords")}</p>
        )}
      </section>
      {editable ? (
        <form
          key={"assessment" + c.revision}
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            await send(
              url + "/assessment",
              {
                revision: c.revision,
                eventClass: f.get("eventClass"),
                investigatorId: f.get("investigator"),
                actualConsequence: f.get("actual"),
                highPotential: f.has("highPotential"),
                potentialSeverity: Number(f.get("potential")),
                immediateMeasures: f.get("measures"),
                contributingCauses: f.get("contributing"),
                rootCauses: f.get("root"),
              },
              true,
            );
          }}
        >
          <h2>{t("reg.assessment")}</h2>
          <div className="reg-fields">
            <label>
              {t("reg.classification")}
              <select name="eventClass" defaultValue={c.event_class}>
                {classes.map((v) => (
                  <option key={v} value={v}>
                    {t("type." + v)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("reg.investigator")}
              <select
                name="investigator"
                required
                defaultValue={c.investigator_id || ""}
              >
                <option value="" />
                {people
                  .filter((p) => p.investigator)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                name="highPotential"
                defaultChecked={c.high_potential}
              />
              {t("rep.high")}
            </label>
            <label>
              {t("reg.potential")}
              <select
                name="potential"
                required
                defaultValue={c.potential_severity || ""}
              >
                <option value="" />
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            {(
              [
                ["actual", "actual_consequence"],
                ["measures", "immediate_measures"],
                ["contributing", "contributing_causes"],
                ["root", "root_causes"],
              ] as const
            ).map(([name, key]) => (
              <label key={name}>
                {t("reg." + name)}
                <textarea
                  name={name}
                  defaultValue={c[key]}
                  required={name === "actual" || name === "measures"}
                  maxLength={2000}
                />
              </label>
            ))}
          </div>
          <button className="btn primary" disabled={busy}>
            {t("common.save")}
          </button>
        </form>
      ) : (
        <p>
          {c.actual_consequence} {c.immediate_measures}
        </p>
      )}
      <section>
        <h2>{t("reg.actions")}</h2>
        <ul>
          {c.actions.map((a) => (
            <li key={a.id}>
              <a
                href={
                  admin
                    ? "/admin/actions?q=" + encodeURIComponent(a.case_no)
                    : "/a/" + a.id
                }
              >
                {a.case_no} · {a.title}
              </a>{" "}
              · {t("action.status." + a.status)}
            </li>
          ))}
        </ul>
        {editable && c.status === "investigating" && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const f = new FormData(form);
              if (
                await send(url + "/actions", {
                  revision: c.revision,
                  action: {
                    clientUuid: crypto.randomUUID(),
                    title: f.get("title"),
                    ownerUserId: f.get("owner"),
                    band: f.get("band"),
                    interimControl: f.get("interim"),
                  },
                })
              )
                form.reset();
            }}
          >
            <div className="reg-fields">
              <label>
                {t("reg.actionTitle")}
                <input name="title" required />
              </label>
              <label>
                {t("common.owner")}
                <select name="owner" required defaultValue="">
                  <option value="" />
                  {people.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t("reg.band")}
                <select name="band" required defaultValue="">
                  <option value="" />
                  {["low", "moderate", "high", "extreme"].map((b) => (
                    <option key={b} value={b}>
                      {t("band." + b)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t("reg.interim")}
                <input name="interim" />
              </label>
            </div>
            <button className="btn" disabled={busy}>
              {t("reg.assign")}
            </button>
          </form>
        )}
      </section>
      <section>
        <h2>{t("reg.timeline")}</h2>
        <ol>
          {c.events.map((e) => (
            <li key={e.revision}>
              {new Date(e.happened_at).toLocaleString()} · {e.actor} ·{" "}
              {t("reg." + e.kind)} {e.body}
            </li>
          ))}
        </ol>
        {editable && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const f = new FormData(form);
              if (
                await send(url + "/timeline", {
                  revision: c.revision,
                  body: f.get("body"),
                  happenedAt: new Date(String(f.get("time"))).toISOString(),
                })
              )
                form.reset();
            }}
          >
            <label>
              {t("reg.when")}
              <input required type="datetime-local" name="time" />
            </label>
            <label>
              {t("reg.entry")}
              <textarea required name="body" />
            </label>
            <button className="btn" disabled={busy}>
              {t("reg.add")}
            </button>
          </form>
        )}
      </section>
      {c.privateKinds.length > 0 && (
        <PrivateNotes api={api} c={c} url={url} reload={reload} />
      )}
      <Notices api={api} c={c} send={send} />
      {c.canEdit && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            await send(
              url + "/" + (c.status === "closed" ? "reopen" : "close"),
              { revision: c.revision, reason: f.get("reason") },
            );
          }}
        >
          <label>
            {t("reg.closureReason")}
            <textarea name="reason" required />
          </label>
          <button className="btn" disabled={busy}>
            {t("reg." + (c.status === "closed" ? "reopen" : "close"))}
          </button>
        </form>
      )}
      <section>
        <h2>{t("reg.finalReports")}</h2>
        {c.reports.map((r) => (
          <button
            className="btn"
            key={r.revision}
            onClick={() =>
              api
                .get<Case>(url + "/reports/" + r.revision)
                .then(setSnapshot)
                .catch((e) => setError(e.message))
            }
          >
            {t("reg.revision")} {r.revision}
          </button>
        ))}
        {snapshot && (
          <article className="reg-print">
            <h2>
              {snapshot.case_no} · {t("reg.revision")} {snapshot.revision}
            </h2>
            <p>{snapshot.description}</p>
            <p>
              {t("reg.actual")} · {snapshot.actual_consequence}
            </p>
            <p>
              {t("reg.potential")} · {snapshot.potential_severity}
            </p>
            <p>
              {t("reg.root")} · {snapshot.root_causes}
            </p>
            <ul>
              {snapshot.actions.map((a) => (
                <li key={a.id}>
                  {a.case_no} · {a.title} · {t("action.status." + a.status)}
                </li>
              ))}
            </ul>
            <ol>
              {snapshot.events.map((e) => (
                <li key={e.revision}>
                  {e.actor} · {e.happened_at} · {t("reg." + e.kind)} {e.body}
                </li>
              ))}
            </ol>
            {snapshot.evidence.map((e) => (
              <p key={e.id}>
                <code>{e.sha256_server}</code>
              </p>
            ))}
            <button className="btn" onClick={() => window.print()}>
              {t("reg.print")}
            </button>
          </article>
        )}
      </section>
    </main>
  );
}

function PrivateNotes({
  api,
  c,
  url,
  reload,
}: {
  api: Api;
  c: Case;
  url: string;
  reload: () => Promise<void>;
}) {
  const { t } = useI18n();
  const [kind, setKind] = useState(c.privateKinds[0]);
  const [items, show] = useState<Finding[]>([]);
  const [error, setError] = useState("");
  const read = () =>
    api
      .get<Finding[]>(url + "/private/" + kind)
      .then(show)
      .catch((e) => setError(e.message));
  return (
    <section>
      <h2>{t("reg.restricted")}</h2>
      <select
        aria-label={t("reg.restricted")}
        value={kind}
        onChange={(e) => {
          setKind(e.target.value);
          show([]);
        }}
      >
        {c.privateKinds.map((k) => (
          <option key={k} value={k}>
            {t("reg." + k)}
          </option>
        ))}
      </select>
      <button className="btn" onClick={read}>
        {t("reg.retrieve")}
      </button>
      {error && <p role="alert">{error}</p>}
      {items.map((n) => (
        <p key={n.id}>
          {n.body}{" "}
          {n.attachment && (
            <button
              className="btn"
              onClick={() =>
                api
                  .download(url + "/private-files/" + n.id)
                  .then((b) => saveBlob(b, n.attachment!.name))
                  .catch((e) => setError(e.message))
              }
            >
              {n.attachment.name}
            </button>
          )}
        </p>
      ))}
      {c.status !== "closed" && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const f = new FormData(form);
            const file = f.get("file") as File;
            try {
              await api.post(url + "/private", {
                revision: c.revision,
                kind,
                body: f.get("note"),
                attachment: await readFile(file?.size ? file : null),
              });
              form.reset();
              await reload();
              await read();
            } catch (err) {
              setError(String(err));
            }
          }}
        >
          <label>
            {t("reg.entry")}
            <textarea name="note" required />
          </label>
          <label>
            {t("reg.attachment")}
            <input
              name="file"
              type="file"
              accept="application/pdf,image/jpeg,image/png"
            />
          </label>
          <button className="btn">{t("common.save")}</button>
        </form>
      )}
    </section>
  );
}

function Notices({
  api,
  c,
  send,
}: {
  api: Api;
  c: Case;
  send: (path: string, body: object) => Promise<boolean>;
}) {
  const { t } = useI18n();
  const [rules, setRules] = useState<Timer[]>([]);
  const [which, setWhich] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    setWhich("");
    setRules([]);
    if (c.canEdit)
      api
        .get<Timer[]>("/incident-notices/" + c.id + "/rules")
        .then(setRules)
        .catch((e) => setError(e.message));
  }, [c.id, c.event_class, c.canEdit, api]);
  const rule = rules.find((x) => x.id === which);
  return (
    <section>
      <h2>{t("reg.notices")}</h2>
      {error && <p role="alert">{error}</p>}
      {c.notices.map((n) => (
        <div key={n.id}>
          <strong>{t("reg." + n.state)}</strong> {n.rule_snapshot.form} ·{" "}
          {n.due_at ? new Date(n.due_at).toLocaleString() : t("reg.clockOff")}
          {["submitted", "acknowledged"].includes(n.state) && (
            <button
              className="btn"
              onClick={async () => {
                try {
                  saveBlob(
                    await api.download(
                      "/incident-notices/" + n.id + "/receipt/submit",
                    ),
                    "submission-receipt",
                  );
                } catch (e) {
                  setError((e as Error).message);
                }
              }}
            >
              {t("reg.receipt")}
            </button>
          )}
          <p>
            {n.rule_snapshot.source} {n.rule_snapshot.reviewer}
          </p>
          {["submitted", "acknowledged"].includes(n.state) &&
            (n.state === "acknowledged"
              ? ["submit", "acknowledge"]
              : ["submit"]
            ).map((stage) => (
              <button
                key={stage}
                className="btn"
                onClick={async () => {
                  try {
                    saveBlob(
                      await api.download(
                        "/incident-notices/" + n.id + "/receipt/" + stage,
                      ),
                      stage + "-receipt",
                    );
                  } catch (e) {
                    setError((e as Error).message);
                  }
                }}
              >
                {t("reg.receipt")} · {t("reg." + stage)}
              </button>
            ))}
          {c.canEdit &&
            ["draft", "authorized", "submitted"].includes(n.state) && (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const op = (
                    {
                      draft: "authorize",
                      authorized: "submit",
                      submitted: "acknowledge",
                    } as Record<string, string>
                  )[n.state];
                  await send("/incident-notices/" + n.id + "/state/" + op, {
                    revision: n.revision,
                    evidence:
                      new FormData(e.currentTarget).get("evidence") || "",
                    document:
                      op === "authorize"
                        ? null
                        : await readFile(
                            new FormData(e.currentTarget).get(
                              "document",
                            ) as File,
                          ),
                  });
                }}
              >
                {n.state !== "draft" && (
                  <label>
                    {t("reg.receipt")}
                    <input name="evidence" required />
                    <input
                      aria-label={t("reg.attachment")}
                      name="document"
                      type="file"
                      accept="application/pdf,image/png,image/jpeg"
                      required
                    />
                  </label>
                )}
                <button className="btn">
                  {t(
                    "reg." +
                      (
                        {
                          draft: "authorize",
                          authorized: "submit",
                          submitted: "acknowledge",
                        } as Record<string, string>
                      )[n.state],
                  )}
                </button>
              </form>
            )}
        </div>
      ))}
      {c.canEdit && rules.length > 0 && c.status !== "closed" && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!rule) return;
            const f = new FormData(e.currentTarget);
            const time = f.get("when");
            await send("/incident-notices/" + c.id + "/draft", {
              incidentRevision: c.revision,
              ruleId: rule.id,
              confirmedConditions: f.getAll("condition"),
              conditionMetAt: time
                ? new Date(String(time)).toISOString()
                : null,
            });
          }}
        >
          <label>
            {t("reg.rule")}
            <select
              required
              value={which}
              onChange={(e) => setWhich(e.target.value)}
            >
              <option value="" />
              {rules.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.form_code} · {r.source_note}
                </option>
              ))}
            </select>
          </label>
          {rule?.trigger.conditions.map((v) => (
            <label key={v}>
              <input type="checkbox" required name="condition" value={v} /> {v}
            </label>
          ))}
          {rule?.deadline_basis === "from_condition_met" && (
            <label>
              {t("reg.when")}
              <input type="datetime-local" name="when" required />
            </label>
          )}
          <button className="btn">{t("reg.draft")}</button>
        </form>
      )}
    </section>
  );
}
