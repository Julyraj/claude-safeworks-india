import { useState } from "react";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { useDraft } from "../field/offline/store";
import { offlineReady, putDraft } from "../field/offline/db";
import { readFile } from "./Investigations";
import { Job, Setup, Template, Permit, localTime } from "./PermitTypes";

export default function PermitEditor({
  api,
  site,
  uid,
  template,
  setup,
  record,
  field,
  saved,
}: {
  api: Api;
  site: string;
  uid: string;
  template: Template;
  setup: Setup;
  record?: Permit;
  field: boolean;
  saved: (id: string) => void;
}) {
  const { t, pick } = useI18n();
  const [error, err] = useState("");
  const [msg, status] = useState("");
  const [busy, working] = useState(false);
  const k =
    "permit:" +
    uid +
    ":" +
    site +
    ":" +
    (record ? record.id + ":" + record.version : template.id);
  const blank: Job = {
    scope: "",
    areaId: "",
    assetIds: [],
    contractorId: "",
    crew: [uid],
    validFrom: "",
    validUntil: "",
    riskAssessment: "",
    controls: {},
    evidenceRefs: {},
    isolationIds: [],
    gas: [],
    publicConditions: "",
  };
  const draft = useDraft(
    k,
    { clientId: crypto.randomUUID(), job: record?.payload || blank },
    field,
  );
  const j = draft.value.job;
  const set = <K extends keyof Job>(key: K, v: Job[K]) =>
    draft.set((p) => ({ ...p, job: { ...p.job, [key]: v } }));
  const options = (items: { id: string; name: string }[]) =>
    items.map((i) => (
      <option key={i.id} value={i.id}>
        {i.name}
      </option>
    ));
  const many = (
    label: string,
    key: "crew" | "assetIds" | "isolationIds",
    items: { id: string; name: string }[],
  ) => (
    <fieldset>
      <legend>{t(label)}</legend>
      {items.map((i) => (
        <label className="ptw-check" key={i.id}>
          <input
            type="checkbox"
            checked={j[key].includes(i.id)}
            onChange={(e) =>
              set(
                key,
                e.target.checked
                  ? [...j[key], i.id]
                  : j[key].filter((x) => x !== i.id),
              )
            }
          />
          {i.name}
        </label>
      ))}
    </fieldset>
  );
  async function send() {
    working(true);
    err("");
    try {
      const body = {
        ...j,
        validFrom: new Date(j.validFrom).toISOString(),
        validUntil: new Date(j.validUntil).toISOString(),
      };
      const r = record
        ? await api.put<{ id?: string }>("/permits/" + record.id + "/job", {
            version: record.version,
            job: body,
          })
        : await api.post<{ id: string }>("/permits", {
            clientId: draft.value.clientId,
            templateId: template.id,
            job: body,
          });
      await draft.clear();
      saved(record?.id || r.id!);
    } catch (e) {
      err((e as Error).message);
    } finally {
      working(false);
    }
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <h2>{t("ptw.request")}</h2>
      <p>
        {template.title} · {t("reg.revision")} {template.revision} ·{" "}
        {template.procedure_ref}
      </p>
      <label>
        {t("ptw.scope")}
        <input
          required
          maxLength={220}
          value={j.scope}
          onChange={(e) => set("scope", e.target.value)}
        />
      </label>
      <div className="reg-fields">
        <label>
          {t("common.area")}
          <select
            aria-label={t("common.area")}
            required
            value={j.areaId}
            onChange={(e) => set("areaId", e.target.value)}
          >
            <option />
            {options(
              setup.areas.map((a) => ({ id: a.id, name: pick(a.name_i18n) })),
            )}
          </select>
        </label>
        <label>
          {t("ptw.contractor")}
          <select
            aria-label={t("ptw.contractor")}
            required
            value={j.contractorId}
            onChange={(e) => set("contractorId", e.target.value)}
          >
            <option />
            {options(setup.contractors)}
          </select>
        </label>
      </div>
      {!!setup.riskForms?.length && (
        <label>
          {t("ptw.linkRisk")}
          <select
            value={j.riskFormId || ""}
            onChange={(e) => {
              const ref = setup.riskForms?.find((x) => x.id === e.target.value);
              draft.set((p) => ({
                ...p,
                job: {
                  ...p.job,
                  riskFormId: ref?.id || null,
                  riskAssessment: ref
                    ? ref.case_no + " · " + ref.title + " r" + ref.revision
                    : p.job.riskAssessment,
                },
              }));
            }}
          >
            <option />
            {setup.riskForms.map((v) => (
              <option key={v.id} value={v.id}>
                {v.case_no} · {v.title} · {v.revision}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        {t("ptw.risk")}
        <input
          required
          maxLength={220}
          value={j.riskAssessment}
          onChange={(e) => set("riskAssessment", e.target.value)}
        />
      </label>
      <div className="reg-fields">
        {(["validFrom", "validUntil"] as const).map((key) => (
          <label key={key}>
            {t("ptw." + key)}
            <input
              required
              type="datetime-local"
              value={localTime(j[key])}
              onChange={(e) =>
                set(
                  key,
                  e.target.value ? new Date(e.target.value).toISOString() : "",
                )
              }
            />
          </label>
        ))}
      </div>
      {many("ptw.crew", "crew", setup.people)}
      {setup.assets.length > 0 &&
        many(
          "ptw.assets",
          "assetIds",
          setup.assets.map((a) => ({ id: a.id, name: a.tag_no })),
        )}
      {setup.isolations.length > 0 &&
        many(
          "ptw.isolations",
          "isolationIds",
          setup.isolations.map((a) => ({ id: a.id, name: a.tag })),
        )}
      <fieldset>
        <legend>{t("ptw.checks")}</legend>
        {template.config.controls.map((c) => (
          <div key={c}>
            <label className="ptw-check">
              <input
                type="checkbox"
                checked={!!j.controls[c]}
                onChange={(e) =>
                  set("controls", { ...j.controls, [c]: e.target.checked })
                }
              />
              {c}
            </label>
            {template.config.evidenceControls.includes(c) && (
              <label>
                {t("reg.attachment")} {j.evidenceRefs[c] ? "✓" : ""}
                <input
                  type="file"
                  accept="application/pdf,image/png,image/jpeg"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    working(true);
                    try {
                      const r = await api.post<{ id: string }>(
                        "/permits/evidence",
                        { siteId: site, file: await readFile(f) },
                      );
                      set("evidenceRefs", { ...j.evidenceRefs, [c]: r.id });
                    } catch (ex) {
                      err((ex as Error).message);
                    } finally {
                      working(false);
                    }
                  }}
                />
              </label>
            )}
          </div>
        ))}
      </fieldset>
      {template.config.gasTests.map((rule) => {
        const reading = j.gas.find((g) => g.name === rule.name);
        const update = (v: Partial<NonNullable<typeof reading>>) =>
          set("gas", [
            ...j.gas.filter((g) => g.name !== rule.name),
            {
              name: rule.name,
              unit: rule.unit,
              value: NaN,
              takenAt: "",
              testerId: "",
              instrument: "",
              ...reading,
              ...v,
            },
          ]);
        return (
          <fieldset key={rule.name}>
            <legend>
              {rule.name} ({rule.unit})
            </legend>
            <p>
              {[rule.minimum, rule.maximum].join(" – ")} ·{" "}
              {rule.intervalMinutes} min · {rule.testerSkill}
            </p>
            <label>
              {t("ptw.reading")}
              <input
                type="number"
                step="any"
                value={Number.isFinite(reading?.value) ? reading?.value : ""}
                onChange={(e) => update({ value: e.target.valueAsNumber })}
              />
            </label>
            <label>
              {t("reg.when")}
              <input
                type="datetime-local"
                value={localTime(reading?.takenAt || "")}
                onChange={(e) =>
                  update({
                    takenAt: e.target.value
                      ? new Date(e.target.value).toISOString()
                      : "",
                  })
                }
              />
            </label>
            <label>
              {t("ptw.tester")}
              <select
                value={reading?.testerId || ""}
                onChange={(e) => update({ testerId: e.target.value })}
              >
                <option />
                {options(setup.people)}
              </select>
            </label>
            <label>
              {t("ptw.instrument")}
              <input
                value={reading?.instrument || ""}
                onChange={(e) => update({ instrument: e.target.value })}
              />
            </label>
          </fieldset>
        );
      })}
      <label>
        {t("ptw.conditions")}
        <textarea
          value={j.publicConditions}
          maxLength={2000}
          onChange={(e) => set("publicConditions", e.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {msg && <p role="status">{msg}</p>}
      {field && offlineReady() && (
        <button
          type="button"
          className="btn"
          onClick={async () => {
            try {
              await putDraft(k, draft.value);
              status(t("ptw.device"));
            } catch (e) {
              err((e as Error).message);
            }
          }}
        >
          {t("ptw.saveDevice")}
        </button>
      )}
      <button
        disabled={busy || !navigator.onLine || !draft.ready}
        className="btn primary"
      >
        {t("ptw.saveServer")}
      </button>
    </form>
  );
}
