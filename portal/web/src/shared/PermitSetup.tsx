import { saveBlob } from "./Investigations";
import { useState } from "react";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import type { GasRule, Setup } from "./PermitTypes";
const roles = [
  "action_owner",
  "verifier",
  "site_incharge",
  "department_head",
  "site_safety_officer",
  "site_head",
  "hse_manager",
];
const lines = (x: FormDataEntryValue | null) =>
  String(x || "")
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
export default function PermitSetup({
  api,
  site,
  setup,
  refresh,
}: {
  api: Api;
  site: string;
  setup: Setup;
  refresh: () => void;
}) {
  const [register, show] = useState<{
    columns: string[];
    rows: Record<string, string | null>[];
  } | null>(null);
  const { t } = useI18n();
  const [error, err] = useState("");
  const [gas, setGas] = useState<GasRule[]>([]);
  const [steps, sequence] = useState(["site_safety_officer"]);
  const [msg, saved] = useState("");
  async function post(path: string, body: unknown) {
    try {
      await api.post(path, body);
      err("");
      saved(t("reg.received"));
      refresh();
      return true;
    } catch (e) {
      err((e as Error).message);
      return false;
    }
  }
  const roleOpts = roles.map((r) => (
    <option key={r} value={r}>
      {t("role." + r)}
    </option>
  ));
  const text = (key: string, required = true) => (
    <label>
      {t("ptw." + key)}
      <input name={key} required={required} />
    </label>
  );
  return (
    <section>
      <details>
        <summary>{t("ptw.setup")}</summary>
        {setup.canReadRegisters && (
          <section>
            {["competencies", "isolations"].map((kind) => (
              <div key={kind}>
                <button
                  className="btn"
                  onClick={async () => {
                    try {
                      show(
                        await api.get(
                          "/permits/site-registry/" + site + "/" + kind,
                        ),
                      );
                    } catch (e) {
                      err((e as Error).message);
                    }
                  }}
                >
                  {t(
                    kind === "competencies"
                      ? "ptw.competency"
                      : "ptw.isolations",
                  )}
                </button>
                <button
                  className="btn"
                  onClick={async () => {
                    try {
                      saveBlob(
                        await api.download(
                          "/permits/site-registry/" + site + "/" + kind,
                          { export: true },
                        ),
                        kind + ".csv",
                      );
                    } catch (e) {
                      err((e as Error).message);
                    }
                  }}
                >
                  {t("reg.export")} ·{" "}
                  {t(
                    kind === "competencies"
                      ? "ptw.competency"
                      : "ptw.isolations",
                  )}
                </button>
              </div>
            ))}
            {register && (
              <ul className="reg-list">
                {register.rows.map((r, i) => (
                  <li key={i}>
                    {register.columns.map((k) => (
                      <span key={k}>{r[k] || "—"}</span>
                    ))}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
        {error && <p role="alert">{error}</p>}
        {msg && <p role="status">{msg}</p>}
        {setup.canConfigure && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              await post("/permits/templates", {
                siteId: site,
                category: f.get("category"),
                title: f.get("title"),
                procedureRef: f.get("procedure"),
                libraryProcedureId: f.get("library") || "",
                config: {
                  controls: lines(f.get("controls")),
                  evidenceControls: lines(f.get("evidenceControls")),
                  requiredSkills: lines(f.get("requiredSkills")),
                  gasTests: gas,
                  isolationRequired: f.has("isolationRequired"),
                  approvalRoles: steps,
                  performerRoles: f.getAll("performer"),
                  activationRoles: f.getAll("activation"),
                  incompatibleCategories: lines(f.get("incompatible")),
                  blockedByFireImpairment: f.has("blockedByFire"),
                },
              });
            }}
          >
            <h3>{t("ptw.propose")}</h3>
            {text("category")}
            {text("title")}
            {text("procedure")}
            {text("library", false)}
            {[
              "controls",
              "evidenceControls",
              "requiredSkills",
              "incompatible",
            ].map((k) => (
              <label key={k}>
                {t("ptw." + k)}
                <textarea name={k} required={k === "controls"} />
              </label>
            ))}
            <label className="ptw-check">
              <input type="checkbox" name="isolationRequired" />
              {t("ptw.requireIsolation")}
            </label>
            <label className="ptw-check">
              <input type="checkbox" name="blockedByFire" />
              {t("ptw.blockedByFire")}
            </label>
            <label>
              {t("ptw.performer")}
              <select
                name="performer"
                multiple
                defaultValue={["action_owner"]}
                required
              >
                {roleOpts}
              </select>
            </label>
            <label>
              {t("ptw.activation")}
              <select
                name="activation"
                multiple
                defaultValue={["site_safety_officer"]}
                required
              >
                {roleOpts}
              </select>
            </label>
            <fieldset>
              <legend>{t("ptw.sequence")}</legend>
              {steps.map((v, i) => (
                <label key={i}>
                  {i + 1}
                  <select
                    value={v}
                    onChange={(e) =>
                      sequence(
                        steps.map((x, j) => (i === j ? e.target.value : x)),
                      )
                    }
                  >
                    {roleOpts}
                  </select>
                </label>
              ))}
              <button
                type="button"
                className="btn"
                disabled={steps.length >= 8}
                onClick={() => sequence([...steps, "site_head"])}
              >
                ＋ {t("ptw.step")}
              </button>
              {steps.length > 1 && (
                <button
                  type="button"
                  className="btn"
                  onClick={() => sequence(steps.slice(0, -1))}
                >
                  − {t("ptw.step")}
                </button>
              )}
            </fieldset>
            <fieldset>
              <legend>{t("ptw.gas")}</legend>
              {gas.map((g, i) => (
                <div key={i} className="reg-fields">
                  {(
                    [
                      "name",
                      "unit",
                      "testerSkill",
                      "intervalMinutes",
                      "minimum",
                      "maximum",
                    ] as const
                  ).map((k) => (
                    <label key={k}>
                      {t("ptw." + k)}
                      <input
                        required={k !== "minimum" && k !== "maximum"}
                        type={
                          ["minimum", "maximum", "intervalMinutes"].includes(k)
                            ? "number"
                            : "text"
                        }
                        step={k === "intervalMinutes" ? "1" : "any"}
                        value={g[k] ?? ""}
                        onChange={(e) =>
                          setGas(
                            gas.map((item, n) =>
                              n !== i
                                ? item
                                : {
                                    ...item,
                                    [k]:
                                      e.target.type === "number"
                                        ? e.target.value === ""
                                          ? null
                                          : Number(e.target.value)
                                        : e.target.value,
                                  },
                            ),
                          )
                        }
                      />
                    </label>
                  ))}
                  <button
                    type="button"
                    onClick={() => setGas(gas.filter((_, n) => n !== i))}
                  >
                    − {t("ptw.gas")}
                  </button>
                </div>
              ))}
              <button
                type="button"
                className="btn"
                onClick={() =>
                  setGas([
                    ...gas,
                    { name: "", unit: "", testerSkill: "", intervalMinutes: 0 },
                  ])
                }
              >
                ＋ {t("ptw.gas")}
              </button>
            </fieldset>
            <button className="btn">{t("ptw.propose")}</button>
          </form>
        )}
        {setup.canApprove &&
          setup.templates
            .filter((x) => x.status === "draft")
            .map((x) => (
              <div key={x.id}>
                <p>
                  {x.title} · {x.procedure_ref} · {t("reg.revision")}{" "}
                  {x.revision}
                </p>
                <pre>{JSON.stringify(x.config, null, 2)}</pre>
                <button
                  className="btn"
                  onClick={() =>
                    post("/permits/templates/" + x.id + "/approve", {})
                  }
                >
                  {t("ptw.approveTemplate")}
                </button>
              </div>
            ))}
        {setup.canConfigure && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void post("/permits/isolations", {
                siteId: site,
                tag: f.get("tag"),
                record: f.get("reason"),
              });
            }}
          >
            <h3>{t("ptw.isolations")}</h3>
            {text("tag")}
            {text("reason")}
            <button className="btn">{t("ptw.applyIsolation")}</button>
          </form>
        )}
        {setup.canApprove && (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void post("/permits/isolations/" + f.get("iso") + "/release", {
                  record: f.get("reason"),
                });
              }}
            >
              <label>
                {t("ptw.isolations")}
                <select name="iso" required>
                  <option />
                  {setup.isolations.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.tag}
                    </option>
                  ))}
                </select>
              </label>
              {text("reason")}
              <button className="btn">{t("ptw.release")}</button>
            </form>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void post("/permits/competencies", {
                  siteId: site,
                  personId: f.get("person"),
                  skill: f.get("skill"),
                  evidenceRef: f.get("ref"),
                  validUntil: f.get("until"),
                });
              }}
            >
              <h3>{t("ptw.competency")}</h3>
              <label>
                {t("ptw.person")}
                <select name="person" required>
                  <option />
                  {setup.people.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </label>
              {text("skill")}
              {text("ref")}
              <label>
                {t("ptw.validUntil")}
                <input name="until" type="date" required />
              </label>
              <button className="btn">{t("common.save")}</button>
            </form>
          </>
        )}
      </details>
    </section>
  );
}
