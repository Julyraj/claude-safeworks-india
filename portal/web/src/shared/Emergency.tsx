import { useEffect, useState } from "react";
import { Api } from "./api";
import { useI18n, LANGS } from "./i18n";
import type { I18n, Me } from "./types";
import "./registers.css";
export type Instruction = {
  id?: string;
  instructions: I18n;
  procedure_ref: string;
  revision: number;
  approved_at?: string | null;
};
export function DangerInstructions({
  instructions,
}: {
  instructions?: Instruction | null;
}) {
  const { t, pick } = useI18n();
  return (
    <aside role="status">
      <strong>{t("em.instructions")}</strong>
      <p>
        {instructions ? pick(instructions.instructions) : t("em.noApproved")}
      </p>
      {instructions && (
        <small>
          {instructions.procedure_ref} · {t("reg.revision")}{" "}
          {instructions.revision}
        </small>
      )}
    </aside>
  );
}
export function FieldEmergency({
  api,
  site,
  fallback,
}: {
  api: Api;
  site: string;
  fallback?: Instruction | null;
}) {
  const [r, set] = useState<Instruction | null>(null);
  useEffect(() => {
    let current = true;
    set(null);
    if (site)
      api
        .get<{ approved: Instruction | null }>("/emergency/" + site)
        .then((v) => {
          if (current) set(v.approved);
        })
        .catch(() => {});
    return () => {
      current = false;
    };
  }, [site, api]);
  return <DangerInstructions instructions={r || fallback} />;
}
export default function Emergency({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const [me, set] = useState<Me | null>(null);
  const [site, select] = useState("");
  const [rows, list] = useState<Instruction[]>([]);
  const [n, refresh] = useState(0);
  const [error, err] = useState("");
  useEffect(() => {
    api
      .get<Me>("/me")
      .then((m) => {
        set(m);
        select(m.sites[0]?.id || "");
      })
      .catch((e) => err(e.message));
  }, [api]);
  useEffect(() => {
    let current = true;
    list([]);
    if (site)
      api
        .get<{ records: Instruction[] }>("/emergency/" + site)
        .then((r) => {
          if (current) list(r.records);
        })
        .catch((e) => {
          if (current) err(e.message);
        });
    return () => {
      current = false;
    };
  }, [api, site, n]);
  const head = me?.roles.some(
    (r) =>
      (!r.siteId || r.siteId === site) &&
      ["site_head", "hse_manager"].includes(r.role),
  );
  return (
    <main className="sw-register">
      <h1>{t("em.instructions")}</h1>
      {error && <p role="alert">{error}</p>}
      <label>
        {t("common.site")}
        <select value={site} onChange={(e) => select(e.target.value)}>
          {me?.sites.map((s) => (
            <option key={s.id} value={s.id}>
              {pick(s.name)}
            </option>
          ))}
        </select>
      </label>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const el = e.currentTarget;
          const f = new FormData(el);
          const instructions = Object.fromEntries(
            ["en", "hi", "ta", "kn"]
              .filter((l) => f.get(l))
              .map((l) => [l, f.get(l)]),
          );
          try {
            await api.post("/emergency", {
              siteId: site,
              procedureRef: f.get("ref"),
              instructions,
            });
            el.reset();
            refresh(n + 1);
          } catch (ex) {
            err((ex as Error).message);
          }
        }}
      >
        <label>
          {t("ptw.procedure")}
          <input name="ref" required />
        </label>
        {Object.entries({
          en: "English",
          hi: "हिन्दी",
          ta: "தமிழ்",
          kn: "ಕನ್ನಡ",
        }).filter(([k]) => (LANGS as string[]).includes(k)).map(([k, l]) => (
          <label key={k}>
            {l}
            <textarea name={k} required={k === "en"} />
          </label>
        ))}
        <button className="btn">{t("ptw.propose")}</button>
      </form>
      {rows.map((r) => (
        <section key={r.id}>
          <DangerInstructions instructions={r} />
          {r.approved_at ? (
            <p>{t("ptw.authorized")}</p>
          ) : (
            head && (
              <button
                className="btn"
                onClick={async () => {
                  try {
                    await api.post("/emergency/" + r.id + "/approve");
                    refresh(n + 1);
                  } catch (e) {
                    err((e as Error).message);
                  }
                }}
              >
                {t("ptw.approveTemplate")}
              </button>
            )
          )}
        </section>
      ))}
    </main>
  );
}
