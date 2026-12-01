import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import "./registers.css";

type Asset = {
  id: string;
  tag_no: string;
  site_code: string;
  asset_class: string;
  status: string;
  next_exam_due: string | null;
  version: number;
  owner?: string;
};
type Detail = Asset & {
  canRecord: boolean;
  canApprove: boolean;
  policy: {
    id: string;
    revision: number;
    interval_days: number;
    procedure_ref: string;
    library_snapshot?: { sha256: string };
  } | null;
  history: {
    id: string;
    examined_on: string;
    next_due: string;
    condition: string;
    finding: string;
    examiner: string;
    certificate_reference: string;
    filename: string;
    sha256: string;
    policy_revision: number;
    procedure_ref: string;
    library_snapshot?: { sha256: string };
  }[];
};

export default function Examinations({ api }: { api: Api }) {
  const { id } = useParams();
  const { t } = useI18n();
  const [rows, setRows] = useState<Asset[]>([]);
  const [record, setRecord] = useState<Detail | null>(null);
  const [due, setDue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, refresh] = useState(0);
  useEffect(() => {
    let current = true;
    setError("");
    setRecord(null);
    (id
      ? api.get<Detail>("/equipment/" + id).then((v) => {
          if (current) setRecord(v);
        })
      : api
          .get<Asset[]>("/equipment", { dueBefore: due || undefined })
          .then((v) => {
            if (current) setRows(v);
          })
    ).catch((e) => {
      if (current) setError(e.message);
    });
    return () => {
      current = false;
    };
  }, [api, id, due, reload]);
  async function submit(form: HTMLFormElement, policy: boolean) {
    if (!record) return;
    setBusy(true);
    setError("");
    const f = new FormData(form);
    try {
      if (policy)
        await api.post("/equipment/" + id + "/policy", {
          previousRevision: record.policy?.revision || 0,
          intervalDays: Number(f.get("days")),
          procedureRef: f.get("procedure"),
          libraryProcedureId: f.get("library") || "",
        });
      else {
        const file = f.get("file") as File;
        await api.post("/equipment/" + id + "/examinations", {
          assetVersion: record.version,
          policyId: record.policy?.id,
          clientId: crypto.randomUUID(),
          examinedOn: f.get("date"),
          condition: f.get("condition"),
          finding: f.get("finding"),
          examiner: f.get("examiner"),
          certificateReference: f.get("cert"),
          certificate: await readFile(file),
        });
      }
      form.reset();
      refresh((n) => n + 1);
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="page sw-register">
      <h1>{t("nav.examinations")}</h1>
      {error && <p role="alert">{error}</p>}
      {!id ? (
        <>
          <div className="reg-tools">
            <label>
              {t("eq.dueBy")}
              <input
                type="date"
                value={due}
                onChange={(e) => setDue(e.target.value)}
              />
            </label>
            <button
              className="btn"
              onClick={() =>
                api
                  .download("/equipment", {
                    export: true,
                    dueBefore: due || undefined,
                  })
                  .then((b) => saveBlob(b, "equipment.csv"))
                  .catch((e) => setError(e.message))
              }
            >
              {t("reg.export")}
            </button>
          </div>
          <ul className="reg-list">
            {rows.map((a) => (
              <li key={a.id}>
                <Link to={"/examinations/" + a.id}>{a.tag_no}</Link>{" "}
                {a.site_code} · {t("eq." + a.status)} · {a.next_exam_due || "—"}{" "}
                {a.owner}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <Link to="/examinations">{t("nav.examinations")}</Link>
          {record && (
            <>
              <h2>{record.tag_no}</h2>
              <p>
                {record.site_code} · {t("eq." + record.status)} · {t("eq.next")}{" "}
                {record.next_exam_due || "—"}
              </p>
              <section>
                <h2>{t("eq.policy")}</h2>
                <p>
                  {record.policy
                    ? record.policy.procedure_ref +
                      " · " +
                      record.policy.interval_days +
                      " " +
                      t("eq.days") +
                      " · " +
                      t("reg.revision") +
                      " " +
                      record.policy.revision
                    : t("reg.requires_review")}
                </p>
                {record.canApprove && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void submit(e.currentTarget, true);
                    }}
                  >
                    <div className="reg-fields">
                      <label>
                        {t("eq.approvedRef")}
                        <input name="procedure" required />
                      </label>
                      <label>
                        {t("ptw.library")}
                        <input name="library" />
                      </label>
                      <label>
                        {t("eq.interval")}
                        <input
                          name="days"
                          type="number"
                          min={1}
                          max={36500}
                          required
                        />
                      </label>
                    </div>
                    <button className="btn" disabled={busy}>
                      {t("eq.approve")}
                    </button>
                  </form>
                )}
              </section>
              {record.canRecord && record.policy && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void submit(e.currentTarget, false);
                  }}
                >
                  <h2>{t("eq.renew")}</h2>
                  <div className="reg-fields">
                    <label>
                      {t("eq.date")}
                      <input type="date" name="date" required />
                    </label>
                    <label>
                      {t("eq.examiner")}
                      <input name="examiner" required />
                    </label>
                    <label>
                      {t("eq.condition")}
                      <select required name="condition" defaultValue="">
                        <option value="" />
                        <option value="serviceable">
                          {t("eq.in_service")}
                        </option>
                        <option value="out_of_service">
                          {t("eq.do_not_use")}
                        </option>
                      </select>
                    </label>
                    <label>
                      {t("eq.finding")}
                      <textarea required name="finding" />
                    </label>
                    <label>
                      {t("eq.certRef")}
                      <input required name="cert" />
                    </label>
                    <label>
                      {t("eq.certificate")}
                      <input
                        type="file"
                        accept="application/pdf,image/jpeg,image/png"
                        name="file"
                        required
                      />
                    </label>
                  </div>
                  <button className="btn primary" disabled={busy}>
                    {t("common.save")}
                  </button>
                </form>
              )}
              <section>
                <h2>{t("eq.history")}</h2>
                {record.history.map((h) => (
                  <article key={h.id}>
                    <h3>{h.certificate_reference}</h3>
                    <p>
                      {h.examined_on} · {h.examiner} · {h.finding}
                    </p>
                    <p>
                      {h.procedure_ref} {h.library_snapshot?.sha256} ·{" "}
                      {t("reg.revision")} {h.policy_revision} · {t("eq.next")}{" "}
                      {h.next_due}
                    </p>
                    <code>{h.sha256}</code>
                    <br />
                    <button
                      className="btn"
                      onClick={() =>
                        api
                          .download(
                            "/equipment/" +
                              id +
                              "/examinations/" +
                              h.id +
                              "/certificate",
                          )
                          .then((b) => saveBlob(b, h.filename))
                          .catch((e) => setError(e.message))
                      }
                    >
                      {t("eq.certificate")}
                    </button>
                  </article>
                ))}
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}
