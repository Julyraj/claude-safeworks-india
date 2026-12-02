/* Site water meters and the water balance. Volumes are added up from the readings; nothing here is a typed total. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Api } from "./api";
import { useI18n } from "./i18n";
import { readFile, saveBlob } from "./Investigations";
import { SaveForm, localToday, numOrNull, str, useLoad, uuid, when } from "./envKit";
import { PeriodFields, SitePick, qty, usePeriod, useSites } from "./susKit";
import type { I18n } from "./types";
import "./registers.css";

type MeterRow = { id: string; site_id: string; site_code: string; code: string; name: string; role: string; water_type: string; kind: string; status: string; retired_on: string | null; area_code: string | null; last_on: string | null };
type Entry = { id: string; reading_on: string; kind: string; value: number | null; volume: number | null; flag: string; reason: string; reference: string; document_name: string | null; late: boolean; entered_by: string; entered_at: string };
type Part = { id: string; code: string; name: string; role: string; water_type: string; total: number; estimated: boolean; gaps: string[]; entries: Entry[] };
type Balance = {
  meters: Part[]; withdrawal: number; bySource: Record<string, number>; freshUse: number; recycledUse: number; reuse: number; totalUse: number; treated: number;
  toTreatment: number; discharge: number; unexplainedFresh: number | null; unexplainedRecycled: number | null; complete: boolean; estimated: boolean;
  storage: { opening: number | null; closing: number | null; change: number | null; gaps: string[] }; plantDays: Record<string, { missing: number; estimated: number; days: number }>;
};
type Meter = MeterRow & { rollover_at: number | null; entries: Entry[]; voided: { id: string; reading_on: string; kind: string; value: number | null; volume_kl: number | null; void_reason: string; voided_at: string; voided_by: string }[]; canEnter: boolean; canVoid: boolean; canRetire: boolean };
const ROLES = ["groundwater", "purchased", "rainwater", "consumption", "discharge", "storage"];
const ENTRY: Record<string, string[]> = { totaliser: ["reading", "baseline", "estimate"], volume: ["volume", "estimate"], level: ["level"] };

export default function Water({ api }: { api: Api }) {
  const { id } = useParams();
  return id ? <MeterPage api={api} id={id} /> : <Meters api={api} />;
}

function Meters({ api }: { api: Api }) {
  const { t, pick } = useI18n();
  const list = useLoad(() => api.get<{ meters: MeterRow[]; sites: string[]; officerSites: string[] }>("/water"), [api]);
  const { sites, site, setSite } = useSites(api, list.data?.sites);
  const officer = !!site && !!list.data?.officerSites.includes(site);
  const setup = useLoad(() => (officer ? api.get<{ areas: { id: string; code: string; name_i18n: I18n }[] }>("/water/setup/" + site) : Promise.resolve(null)), [api, site, officer]);
  const period = usePeriod();
  const [bal, setBal] = useState<Balance | null>(null);
  const [role, setRole] = useState("groundwater");
  const rows = (list.data?.meters || []).filter((m) => !site || m.site_id === site);
  return (
    <main className="page sw-register">
      <h1>{t("nav.water")}</h1>
      <p>{t("wat.intro")}</p>
      {list.error && <p role="alert">{list.error}</p>}
      <SitePick sites={sites} site={site} setSite={(s) => { setSite(s); setBal(null); }} />
      {list.data && !rows.length && <p>{t("reg.noRecords")}</p>}
      <ul className="reg-list">
        {rows.map((m) => (
          <li key={m.id}>
            <Link to={"/water/" + m.id}>{m.code} · {m.name}</Link>
            <b>{t("wat.role." + m.role)}{m.role === "consumption" ? " · " + t("wat.type." + m.water_type) : ""}</b>
            <span>{m.site_code}{m.area_code ? " · " + m.area_code : ""} · {t("wat.kind." + m.kind)}</span>
            <span>{m.retired_on ? t("wat.retiredOn", { on: m.retired_on }) : m.last_on ? t("wat.lastEntry", { on: m.last_on }) : t("wat.noEntry")}</span>
          </li>
        ))}
      </ul>
      {site && (
        <section>
          <h2>{t("wat.balance")}</h2>
          <p>{t("wat.balanceHelp")}</p>
          <SaveForm label={t("wat.showBalance")} keep testId="balance-form" onSave={async () => setBal(await api.get<Balance>("/water/balance/" + site, { start: period.start, end: period.end }))}>
            <PeriodFields {...period} />
          </SaveForm>
          {bal && (
            <div data-testid="balance">
              {!bal.complete && (
                <p role="alert" data-testid="bal-gaps">
                  {t("wat.incomplete")}{" "}
                  {bal.meters.filter((m) => m.gaps.length).map((m) => m.code + ": " + m.gaps.map((g) => t("wat.gap." + g)).join(", ")).concat(bal.storage.gaps.map((c) => c + ": " + t("wat.gap.no_level"))).join("; ")}
                </p>
              )}
              {bal.estimated && <p>{t("wat.hasEstimate")}</p>}
              <div className="reg-scroll">
                <table className="reg-table">
                  <tbody>
                    <tr><th>{t("wat.withdrawal")}</th><td data-testid="bal-withdrawal">{qty(bal.withdrawal)} kL</td></tr>
                    {Object.entries(bal.bySource).map(([k, v]) => <tr key={k}><td>{t("wat.role." + k)}</td><td>{qty(v)} kL</td></tr>)}
                    <tr><th>{t("wat.reuse")}</th><td data-testid="bal-reuse">{qty(bal.reuse)} kL</td></tr>
                    <tr><th>{t("wat.totalUse")}</th><td>{qty(bal.totalUse)} kL</td></tr>
                    <tr><td>{t("wat.freshUse")}</td><td>{qty(bal.freshUse)} kL</td></tr>
                    <tr><td>{t("wat.recycledUse")}</td><td>{qty(bal.recycledUse)} kL</td></tr>
                    <tr><td>{t("wat.toTreatment")}</td><td>{qty(bal.toTreatment)} kL</td></tr>
                    <tr><td>{t("wat.discharge")}</td><td>{qty(bal.discharge)} kL</td></tr>
                    <tr><td>{t("wat.storageChange")}</td><td>{bal.storage.change == null ? t("wat.notRecorded") : qty(bal.storage.change) + " kL"}</td></tr>
                    <tr><th>{t("wat.unexplained")}</th><td data-testid="bal-unexplained">{bal.unexplainedFresh == null ? t("wat.noUseMeters") : qty(bal.unexplainedFresh) + " kL"}</td></tr>
                  </tbody>
                </table>
              </div>
              <p>{t("wat.recycledNote")}</p>
              <h3>{t("wat.byMeter")}</h3>
              <ul className="reg-list">
                {bal.meters.map((m) => (
                  <li key={m.id}>
                    <Link to={"/water/" + m.id}>{m.code} · {m.name}</Link>
                    <b>{qty(m.total)} kL{m.estimated ? " · " + t("wat.flag.estimate") : ""}</b>
                    <span>{t("wat.role." + m.role)} · {t("wat.entries", { count: m.entries.length })}</span>
                  </li>
                ))}
              </ul>
              <button className="btn" onClick={() => api.download("/water/balance/" + site, { start: period.start, end: period.end, export: true }).then((b) => saveBlob(b, "water-balance.csv")).catch((e) => list.setError(e.message))}>
                {t("reg.export")}
              </button>
            </div>
          )}
        </section>
      )}
      {officer && (
        <section>
          <h2>{t("wat.addMeter")}</h2>
          <SaveForm
            label={t("common.save")}
            primary={false}
            testId="meter-form"
            onSave={async (f) => {
              await api.post("/water/meters", { siteId: site, code: str(f, "code"), name: str(f, "name"), role, waterType: str(f, "type") || "fresh", kind: role === "storage" ? "level" : str(f, "kind"), areaId: str(f, "area") || null, rolloverAt: numOrNull(f, "rollover") });
              list.reload();
            }}
          >
            <div className="reg-fields">
              <label>{t("wat.code")}<input name="code" required pattern="[A-Za-z0-9-]{2,16}" /></label>
              <label>{t("wat.name")}<input name="name" required /></label>
              <label>{t("wat.roleOf")}
                <select name="role" value={role} onChange={(e) => setRole(e.target.value)}>{ROLES.map((r) => <option key={r} value={r}>{t("wat.role." + r)}</option>)}</select>
              </label>
              {role !== "storage" && (
                <label>{t("wat.kindOf")}
                  <select name="kind" defaultValue="totaliser"><option value="totaliser">{t("wat.kind.totaliser")}</option><option value="volume">{t("wat.kind.volume")}</option></select>
                </label>
              )}
              {role === "consumption" && (
                <label>{t("wat.typeOf")}
                  <select name="type" defaultValue="fresh"><option value="fresh">{t("wat.type.fresh")}</option><option value="recycled">{t("wat.type.recycled")}</option></select>
                </label>
              )}
              <label>{t("wat.area")}
                <select name="area" defaultValue=""><option value="" />{setup.data?.areas.map((a) => <option key={a.id} value={a.id}>{a.code} · {pick(a.name_i18n)}</option>)}</select>
              </label>
              {role !== "storage" && <label>{t("wat.rollover")}<input name="rollover" type="number" min="1" step="any" /></label>}
            </div>
          </SaveForm>
        </section>
      )}
    </main>
  );
}

function MeterPage({ api, id }: { api: Api; id: string }) {
  const { t } = useI18n();
  const res = useLoad(() => api.get<Meter>("/water/meters/" + id), [api, id]);
  const m = res.data;
  const [kind, setKind] = useState("");
  if (!m) return <main className="page sw-register"><h1>{t("nav.water")}</h1>{res.error ? <p role="alert">{res.error}</p> : <p>{t("common.loading")}</p>}</main>;
  const kinds = ENTRY[m.kind];
  const chosen = kinds.includes(kind) ? kind : kinds[0];
  const register = ["reading", "baseline", "level"].includes(chosen);
  return (
    <main className="page sw-register">
      <Link to="/water">{t("nav.water")}</Link>
      <h1>{m.code} · {m.name}</h1>
      <p>
        <b>{t("wat.role." + m.role)}{m.role === "consumption" ? " · " + t("wat.type." + m.water_type) : ""}</b> · {m.site_code}{m.area_code ? " · " + m.area_code : ""} · {t("wat.kind." + m.kind)}
        {m.rollover_at ? " · " + t("wat.rollover") + " " + qty(m.rollover_at) : ""}
        {m.retired_on && <><br /><b data-testid="meter-retired">{t("wat.retiredOn", { on: m.retired_on })}</b></>}
      </p>
      {res.error && <p role="alert">{res.error}</p>}
      {m.canEnter && (
        <section>
          <h2>{t("wat.addEntry")}</h2>
          <p>{t("wat.entryHelp." + m.kind)}</p>
          <SaveForm
            label={t("common.save")}
            testId="reading-form"
            onSave={async (f) => {
              const file = f.get("document") as File | null;
              await api.post("/water/meters/" + m.id + "/readings", {
                clientId: uuid(), readingOn: str(f, "on"), kind: chosen, value: register ? Number(str(f, "value")) : null, volumeKl: register ? null : Number(str(f, "volume")),
                reason: str(f, "reason"), reference: str(f, "reference"), document: file && file.size ? await readFile(file) : null,
              });
              res.reload();
            }}
          >
            <div className="reg-fields">
              {kinds.length > 1 && (
                <label>{t("wat.entryKind")}
                  <select name="kind" value={chosen} onChange={(e) => setKind(e.target.value)}>{kinds.map((k) => <option key={k} value={k}>{t("wat.entry." + k)}</option>)}</select>
                </label>
              )}
              <label>{t("env.date")}<input name="on" type="date" required max={localToday()} defaultValue={localToday()} /></label>
              {register
                ? <label>{t(chosen === "level" ? "wat.level" : "wat.reading")}<input name="value" type="number" min="0" step="any" required /></label>
                : <label>{t("wat.volume")}<input name="volume" type="number" min="0" step="any" required /></label>}
              <label>{t("sus.reason")}<input name="reason" required={chosen === "estimate"} /></label>
              <label>{t("wat.reference")}<input name="reference" /></label>
              <label>{t("wat.document")}<input name="document" type="file" accept="application/pdf,image/jpeg,image/png" /></label>
            </div>
          </SaveForm>
        </section>
      )}
      <section>
        <h2>{t("wat.entriesTitle")}</h2>
        {!m.entries.length && <p>{t("reg.noRecords")}</p>}
        <ul className="reg-list">
          {m.entries.map((e) => (
            <li key={e.id}>
              <b>{e.reading_on} · {t("wat.entry." + e.kind)}{e.value != null ? " " + qty(e.value) : ""}</b>
              <span data-testid={"vol-" + e.reading_on}>{e.volume != null ? "+" + qty(e.volume) + " kL" : "—"}{e.flag ? " · " + t("wat.flag." + e.flag) : ""}{e.late ? " · " + t("wat.late") : ""}</span>
              <span>{[e.entered_by, when(e.entered_at), e.reference, e.reason].filter(Boolean).join(" · ")}</span>
              {e.document_name && <button className="btn" onClick={() => api.download("/water/readings/" + e.id + "/document").then((b) => saveBlob(b, e.document_name!)).catch((x) => res.setError(x.message))}>{t("wat.document")}</button>}
              {m.canVoid && (
                <SaveForm label={t("sus.void")} primary={false} testId="void-form" onSave={async (f) => { await api.post("/water/readings/" + e.id + "/void", { reason: str(f, "reason") }); res.reload(); }}>
                  <label>{t("sus.voidReason")}<input name="reason" required /></label>
                </SaveForm>
              )}
            </li>
          ))}
        </ul>
      </section>
      {m.canRetire && (
        <section>
          <h2>{t("wat.retire")}</h2>
          <p>{t("wat.retireHelp")}</p>
          <SaveForm label={t("wat.retire")} primary={false} testId="retire-form" onSave={async (f) => { await api.post("/water/meters/" + m.id + "/retire", { on: str(f, "on"), reason: str(f, "reason") }); res.reload(); }}>
            <div className="reg-fields">
              <label>{t("wat.lastDay")}<input name="on" type="date" required max={localToday()} defaultValue={m.entries[0]?.reading_on || localToday()} /></label>
              <label>{t("sus.reason")}<input name="reason" required /></label>
            </div>
          </SaveForm>
        </section>
      )}
      {m.voided.length > 0 && (
        <section>
          <h2>{t("sus.voided")}</h2>
          <ul className="reg-list">
            {m.voided.map((v) => <li key={v.id}><b>{v.reading_on} · {t("wat.entry." + v.kind)} {qty(v.value ?? v.volume_kl)}</b><span>{v.voided_by} · {when(v.voided_at)}</span><span>{v.void_reason}</span></li>)}
          </ul>
        </section>
      )}
    </main>
  );
}
