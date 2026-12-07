import PermitLive from "../shared/PermitLive";
import {DangerInstructions} from "../shared/Emergency";
/* The no-login report form behind an area or asset QR poster (brief §5.1, §15.2, §8.9): language first, site and area
   pre-filled, type → categories → up to 3 photos (blur available) → describe → fixed on the spot → danger now →
   anonymous (or optional name + phone) → Submit. Honeypot field for bots. Works once loaded even when the network
   drops: the report is queued in IndexedDB and sent when the browser is online again.

   A report leaves the phone only when the server has it and every photo, or when the person removes it:
   - "too many reports" (429): kept, and sent again when the server says it can be (the screen shows the time);
   - a refusal that waiting will not change (the poster was withdrawn, the form was not accepted): kept and shown as
     not sent, so nobody walks away believing it arrived;
   - photos: the upload links are kept with the report, so photos go up after a failed try or a closed page; a link
     that has run out is asked for again. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Lang, ObservationType, PublicStatus, QrInfo, QrObservationCreate, QrObservationResponse } from "../shared/types";
import { useI18n, LANG_NAMES, LANGS, MULTI_LANG } from "../shared/i18n";
import { Button, Card, Chip, ErrorCard, Field, Input, Pill, Progress, Skeleton, SuccessMark, Textarea, Timeline, Toggle, useToast } from "../shared/ui";
import { IconThumbUp, IconHand, IconHazard, IconNearMiss, IconMapPin, IconStop, IconEyeOff, IconCopy, IconWifiOff, IconLanguage, IconCheck, IconAlert } from "../shared/icons";
import { createApi, ApiError, errorKey } from "../shared/api";
import { useGeo, useBeforeUnload } from "../shared/hooks";
import { copyText, uuid, safeGet } from "../shared/storage";
import { fmtDateTime, fmtTime, relative } from "../shared/format";
import { PhotoStrip, photoBytes, type PhotoDraft } from "../field/components/media";
import { TYPE_CLASS } from "../field/lib";
import { cacheInfo, cachedInfo, enqueueReport, queued, removeReport, updateReport, type QueuedReport } from "./db";

const api = createApi("sw.qr.token");
const LANG_CHOSEN = "sw.qr.langChosen";

/** How long the server asked this phone to wait before the same report is sent again. An answer that names no time
    (an older server, or a limit set in front of the server) waits five minutes. */
function waitMs(e: ApiError): number {
  const s = Number((e.details as { retryAfterSeconds?: unknown } | null | undefined)?.retryAfterSeconds);
  return Math.min(2 * 3600, Math.max(30, Number.isFinite(s) && s > 0 ? s : 300)) * 1000;
}
/** "Wait and send again": the server is taking no more for now (429) or gave up waiting for the request (408). */
const mustWait = (e: unknown): e is ApiError => e instanceof ApiError && (e.status === 429 || e.status === 408);
/** A refusal that waiting will not change: the report is kept and shown as not sent. */
const isRefusal = (e: unknown): e is ApiError => e instanceof ApiError && !e.isNetwork && e.status >= 400 && e.status < 500 && !mustWait(e);
/** The time of the next try, while it is still ahead. */
const waitingUntil = (r: QueuedReport): string | null => (!r.refused && r.nextAttemptAt && Date.parse(r.nextAttemptAt) > Date.now() ? r.nextAttemptAt : null);

function route(): { kind: "form"; token: string } | { kind: "status"; caseNo: string; s: string } | { kind: "none" } {
  const p = location.pathname;
  const st = p.match(/^\/q\/status\/([^/]+)/);
  if (st) return { kind: "status", caseNo: decodeURIComponent(st[1]), s: new URLSearchParams(location.search).get("s") ?? "" };
  const f = p.match(/^\/q\/([^/]+)/);
  if (f) return { kind: "form", token: decodeURIComponent(f[1]) };
  return { kind: "none" };
}

export function QrApp() {
  const { t, lang, setLang } = useI18n();
  const r = useMemo(route, []);
  const [chosen, setChosen] = useState(() => !MULTI_LANG || !!safeGet(LANG_CHOSEN)); // nothing to choose while English is the only language
  if (!chosen) {
    return (
      <div className="login-wrap">
        <Card className="login-card">
          <div className="login-brand"><span className="mark">SW</span><div><h1 style={{ fontSize: 22, margin: 0 }}>{t("qr.chooseLanguage")}</h1><div className="small muted">{t("qr.chooseLanguageSub")}</div></div></div>
          <div className="lang-grid">
            {LANGS.map((l) => <button key={l} type="button" lang={l} aria-pressed={lang === l} onClick={() => { setLang(l); try { localStorage.setItem(LANG_CHOSEN, "1"); } catch { /* ok */ } setChosen(true); }} data-testid={`lang-${l}`}>{LANG_NAMES[l]}</button>)}
          </div>
        </Card>
      </div>
    );
  }
  const permit=location.pathname.match(/^\/q\/permit\/([^/]+)\/?$/);
  if(permit)return <><Header title={t("app.name")}/><PermitLive token={permit[1]}/></>;
  if (r.kind === "status") return <StatusPage caseNo={r.caseNo} s={r.s} />;
  if (r.kind === "form") return <FormPage token={r.token} />;
  return <div className="login-wrap"><Card className="login-card"><h1 style={{ fontSize: 22 }}>{t("app.name")}</h1><p>{t("qr.noToken")}</p></Card></div>;
}

function Header({ title, sub }: { title: string; sub?: string }) {
  const { t, lang, setLang } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <header className="topbar">
      <div className="brand grow"><span className="mark">SW</span><div style={{ minWidth: 0 }}><h1 className="truncate">{title}</h1>{sub ? <div className="sub truncate">{sub}</div> : null}</div></div>
      {MULTI_LANG ? <div style={{ position: "relative" }}>
        <Button variant="ghost" onClick={() => setOpen((o) => !o)} aria-label={t("common.language")} aria-expanded={open}><IconLanguage size={18} /> <span lang={lang}>{LANG_NAMES[lang]}</span></Button>
        {open ? (
          <div className="card" style={{ position: "absolute", right: 0, top: "100%", zIndex: 50, minWidth: 160, padding: 6, color: "var(--ink)" }} role="menu">
            {LANGS.map((l) => <button key={l} type="button" role="menuitem" lang={l} className="btn ghost block" style={{ justifyContent: "flex-start" }} aria-pressed={lang === l} onClick={() => { setLang(l); setOpen(false); }}>{LANG_NAMES[l]}</button>)}
          </div>
        ) : null}
      </div> : null}
    </header>
  );
}

/* ---------------------------------------------------------------- the form */
function FormPage({ token }: { token: string }) {
  const { t, lang, pick } = useI18n();
  const toast = useToast();
  const [info, setInfo] = useState<QrInfo | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const [online, setOnline] = useState(navigator.onLine);
  const [done, setDone] = useState<QueuedReport | null>(null);
  const [held, setHeld] = useState<QueuedReport[]>([]); // every report this phone still holds for this poster
  const flushing = useRef(false), again = useRef(false);
  useEffect(() => {
    const up = () => setOnline(true), down = () => setOnline(false);
    window.addEventListener("online", up); window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); };
  }, []);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const cached = await cachedInfo(token);
      if (cached && !cancelled) setInfo(cached);
      try {
        const fresh = await api.get<QrInfo>(`/public/qr/${encodeURIComponent(token)}`);
        if (cancelled) return;
        setInfo(fresh); setError(null); void cacheInfo(token, fresh);
      } catch (e) { if (!cancelled && !cached) setError(e); }
    })();
    return () => { cancelled = true; };
  }, [token, n]);

  // send what this phone holds whenever we are online; one round at a time (a second call waits for the first to end)
  const flush = useCallback(async () => {
    if (flushing.current) { again.current = true; return; }
    flushing.current = true;
    try {
      const items = await queued(token);
      setHeld(items);
      if (!navigator.onLine) return;
      for (const item of items) {
        if (item.refused) continue; // waits for the person, not for the network
        if (waitingUntil(item)) continue; // the server asked this phone to wait
        // every step is written to the phone's store first and then shown, so a closed page loses nothing
        const note = async (patch: Partial<QueuedReport>) => {
          Object.assign(item, patch);
          await updateReport(item.clientUuid, patch);
          setDone((d) => (d && d.clientUuid === item.clientUuid ? { ...d, ...patch } : d));
        };
        const left = () => item.blobs.filter((b) => !item.uploaded.includes(b.ref.clientUuid));
        const linkFor = (id: string) => item.uploads?.find((u) => u.clientUuid === id)?.url;
        try {
          for (let round = 0; ; round++) {
            // Ask the server: the first send, or again for upload links when a photo has none (they ran out, or the
            // answer that carried them was lost). The server knows the report by its id and never makes a second one.
            if (!item.caseNo || left().some((b) => !linkFor(b.ref.clientUuid))) {
              const res = await api.post<QrObservationResponse>(`/public/qr/${encodeURIComponent(token)}/observations`, item.payload);
              // the server names a link for every photo it still waits for: a photo without one has already arrived
              const arrived = left().map((b) => b.ref.clientUuid).filter((id) => !res.uploads.some((u) => u.clientUuid === id));
              await note({ caseNo: res.caseNo, statusUrl: res.statusUrl, uploads: res.uploads, uploaded: [...item.uploaded, ...arrived], lastError: null, nextAttemptAt: null });
            }
            try {
              for (const b of left()) {
                await api.putBytes(linkFor(b.ref.clientUuid)!, b.blob, b.ref.mime);
                await note({ uploaded: [...item.uploaded, b.ref.clientUuid], lastError: null });
              }
              break;
            } catch (e) {
              // an upload link lasts an hour (403 after that): ask once for new ones and go on
              if (round === 0 && e instanceof ApiError && e.status === 403) { await note({ uploads: [] }); continue; }
              throw e;
            }
          }
          await removeReport(item.clientUuid); // the server has the report and every photo
        } catch (e) {
          const msg = e instanceof Error ? e.message : String(e);
          const tried = { attempts: item.attempts + 1, lastError: msg };
          if (isRefusal(e)) { await note({ ...tried, refused: { status: e.status, message: msg } }); continue; } // concerns this report only
          await note(mustWait(e) ? { ...tried, nextAttemptAt: new Date(Date.now() + waitMs(e)).toISOString() } : tried);
          break; // the connection or the server is in trouble: the rest waits for the next round
        }
      }
    } finally {
      setHeld(await queued(token));
      flushing.current = false;
      if (again.current) { again.current = false; void flush(); }
    }
  }, [token]);
  const remove = async (r: QueuedReport) => { await removeReport(r.clientUuid); setDone(null); setHeld(await queued(token)); };
  useEffect(() => { void flush(); const id = setInterval(() => { if (navigator.onLine) void flush(); }, 30_000); window.addEventListener("online", flush); return () => { clearInterval(id); window.removeEventListener("online", flush); }; }, [flush]);

  if (error && !info) return <div className="page" style={{ paddingTop: 40 }}><ErrorCard error={error instanceof ApiError && error.status === 404 ? new Error(t("qr.badToken")) : error} onRetry={() => setN((x) => x + 1)} /></div>;
  if (!info) return <><Header title={t("qr.title")} /><div className="page"><Skeleton lines={8} /></div></>;
  const sub = `${info.site.code} · ${pick(info.site.name)}${info.area ? ` · ${pick(info.area.name)}` : ""}${info.asset ? ` · ${info.asset.tagNo}` : ""}`;
  if (done) return <><Header title={t("qr.title")} sub={sub} /><Done r={done} info={info} online={online} onAnother={() => setDone(null)} onRemove={remove} /></>;
  const unsent = held.filter((i) => !i.caseNo && !i.refused), refused = held.filter((i) => i.refused);
  const nextTry = unsent.map(waitingUntil).filter(Boolean).sort().pop();
  return (
    <>
      <Header title={t("qr.title")} sub={sub} />
      <div className="page" style={{ maxWidth: 640 }}>
        {!online ? <div className="banner offline" style={{ marginBottom: 10 }}><IconWifiOff size={16} /><span>{t("qr.offline")}</span></div> : null}
        {unsent.length ? <div className="banner info" style={{ marginBottom: 10 }} data-testid="queued-banner"><span>{t("qr.queued", { count: unsent.length })}{nextTry ? <> {t("qr.nextTry", { time: fmtTime(nextTry, lang) })}</> : null}</span></div> : null}
        {refused.length ? <div className="banner warn" style={{ marginBottom: 10 }} data-testid="refused-banner"><IconAlert size={18} /><span>{t("qr.refusedBanner", { count: refused.length })}</span><Button size="sm" onClick={() => setDone(refused[0])} data-testid="show-refused">{t("qr.refusedShow")}</Button></div> : null}
        <ReportForm info={info} token={token} lang={lang} onSubmitted={(r) => { setDone(r); void flush(); }} toastErr={(m) => toast.error(m)} />
      </div>
    </>
  );
}

function ReportForm({ info, token, lang, onSubmitted, toastErr }: { info: QrInfo; token: string; lang: Lang; onSubmitted: (r: QueuedReport) => void; toastErr: (m: string) => void }) {
  const { t, pick } = useI18n();
  const geo = useGeo(true);
  const [type, setType] = useState<ObservationType | null>(null);
  const [cats, setCats] = useState<string[]>([]);
  const [more, setMore] = useState(false);
  const [photos, setPhotos] = useState<PhotoDraft[]>([]);
  const [desc, setDesc] = useState("");
  const [fixed, setFixed] = useState(false);
  const [immediate, setImmediate] = useState("");
  const [danger, setDanger] = useState(false);
  const [anon, setAnon] = useState(true);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [employer, setEmployer] = useState("");
  const [hp, setHp] = useState("");
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [capturedAt] = useState(() => new Date().toISOString());
  const [showNotice, setShowNotice] = useState(false);
  const dirty = !!type || photos.length > 0 || !!desc;
  useBeforeUnload(dirty);
  const all = info.categories.filter((c) => c.active && (!type || !c.appliesTo.types?.length || c.appliesTo.types.includes(type))).sort((a, b) => a.sort - b.sort);
  const visible = more ? all : [...all.slice(0, 6), ...all.slice(6).filter((c) => cats.includes(c.code))];
  const chooseType = (ty: ObservationType) => { setType(ty); const allowed = info.categories.filter((c) => c.active && (!c.appliesTo.types?.length || c.appliesTo.types.includes(ty))).sort((a, b) => a.sort - b.sort); setCats((cc) => { const kept = cc.filter((c) => allowed.some((a) => a.code === c)); return kept.length ? kept : allowed[0] ? [allowed[0].code] : []; }); };
  const canSubmit = !!type && cats.length > 0 && (photos.length > 0 || desc.trim().length > 0);
  const maxPhotos = Math.min(3, info.maxPhotos || 3);

  const submit = async () => {
    const e: Record<string, string> = {};
    if (!type) e.type = t("report.needType");
    if (cats.length === 0) e.cats = t("report.needCategory");
    if (photos.length === 0 && !desc.trim()) e.desc = t("report.needPhotoOrText");
    if (fixed && !immediate.trim()) e.immediate = t("report.needWhatYouDid");
    if (!anon && phone && !/^[+\d][\d\s-]{6,}$/.test(phone)) e.phone = t("qr.badPhone");
    setErrs(e);
    if (Object.keys(e).length) { toastErr(t("error.validation")); return; }
    setBusy(true);
    try {
      const payload: QrObservationCreate = {
        clientUuid: uuid(), type: type!, categoryCodes: cats, description: desc.trim(), descriptionLang: lang, fixedOnSpot: fixed, immediateAction: fixed ? immediate.trim() : undefined, imminentDanger: danger,
        anonymous: anon, name: anon ? undefined : name.trim() || undefined, phone: anon ? undefined : phone.trim() || undefined, reporterType: anon ? "visitor" : employer ? "contractor" : "employee", employerName: anon ? undefined : employer.trim() || undefined,
        lat: geo.lat, lng: geo.lng, accuracyM: geo.accuracyM, capturedAt, media: photos.map((p) => p.ref), honeypot: hp || undefined,
      };
      const item: QueuedReport = { clientUuid: payload.clientUuid, token, payload, blobs: photos.map(photoBytes), createdAt: new Date().toISOString(), attempts: 0, lastError: null, caseNo: null, statusUrl: null, uploaded: [] };
      await enqueueReport(item);
      onSubmitted(item);
    } catch (e) { toastErr(errorKey(e).message); } finally { setBusy(false); }
  };

  return (
    <div>
      <div className="loc-chip" style={{ cursor: "default" }} aria-label={t("common.area")}>
        <IconMapPin />
        <span className="txt"><b>{info.site.code} · {pick(info.site.name)}</b><small>{info.area ? pick(info.area.name) : info.asset ? info.asset.tagNo : t("qr.wholeSite")}</small></span>
      </div>
      <div className="locked" style={{ margin: "8px 0 14px" }}>
        <Pill>{fmtDateTime(capturedAt, lang)}</Pill>
        <Pill tone={geo.state === "ok" ? "green" : "grey"}>{geo.state === "ok" ? `${t("common.gps")} ${t("common.gpsAcc", { m: geo.accuracyM })}` : geo.state === "locating" ? t("report.locating") : t("common.gpsNone")}</Pill>
      </div>
      <div className="label" style={{ marginBottom: 6 }}>{t("report.type")}<span className="req" aria-hidden>*</span></div>
      <div className="type-grid" role="group" aria-label={t("report.type")}>
        {([["good_practice", <IconThumbUp key="g" />], ["unsafe_act", <IconHand key="a" />], ["unsafe_condition", <IconHazard key="c" />], ["near_miss", <IconNearMiss key="n" />], ...(["accident", "injury", "occupational_illness", "property_damage", "environmental_event", "unclassified"] as const).map(ty => [ty, <IconHazard key={ty} />])] as [ObservationType, JSX.Element][]).map(([ty, icon]) => (
          <button key={ty} type="button" className={`type-btn ${TYPE_CLASS[ty]}`} aria-pressed={type === ty} onClick={() => chooseType(ty)} data-testid={`type-${ty}`}><span className="ico">{icon}</span><span>{t(`type.${ty}`)}</span></button>
        ))}
      </div>
      {errs.type ? <div className="small" role="alert" style={{ color: "var(--red)", fontWeight: 600, marginTop: 4 }}>{errs.type}</div> : null}
      <div className="label" style={{ margin: "14px 0 6px" }}>{t("common.categories")}<span className="req" aria-hidden>*</span></div>
      <div className="cat-chips" role="group">
        {visible.map((c) => <Chip key={c.code} size="lg" on={cats.includes(c.code)} onClick={() => setCats((cc) => (cc.includes(c.code) ? cc.filter((x) => x !== c.code) : [...cc, c.code]))} data-testid={`cat-${c.code}`}>{pick(c.name)}</Chip>)}
        {all.length > 6 ? <Chip size="lg" onClick={() => setMore((m) => !m)}>{more ? t("common.less") : t("common.more")} ›</Chip> : null}
      </div>
      {errs.cats ? <div className="small" role="alert" style={{ color: "var(--red)", fontWeight: 600, marginTop: 4 }}>{errs.cats}</div> : null}
      <div style={{ marginTop: 14 }}><PhotoStrip photos={photos} onChange={setPhotos} max={maxPhotos} purpose="before" geo={geo} big label={t("report.photos")} /></div>
      <div style={{ marginTop: 14 }}>
        <Field label={t("report.describe")} hint={t("report.describeHint")} error={errs.desc}>
          <Textarea rows={2} maxLength={500} value={desc} onChange={(e) => setDesc(e.target.value)} placeholder={t("report.describePlaceholder")} data-testid="description" />
        </Field>
      </div>
      <Toggle label={t("report.fixedOnSpot")} hint={t("report.fixedHint")} checked={fixed} onChange={setFixed} />
      {fixed ? <Field label={t("report.whatDidYouDo")} required error={errs.immediate}><Textarea rows={2} maxLength={300} value={immediate} onChange={(e) => setImmediate(e.target.value)} /></Field> : null}
      {danger&&<DangerInstructions instructions={info.emergency}/>}
      <div className={danger ? "danger-toggle" : undefined}><Toggle danger label={<span className="row" style={{ gap: 6 }}><IconStop size={18} /> {t("report.dangerNow")}</span>} hint={t("report.dangerHint")} checked={danger} onChange={setDanger} /></div>
      <Toggle label={<span className="row" style={{ gap: 6 }}><IconEyeOff size={18} /> {t("report.anonymous")}</span>} hint={t("qr.anonymousHint")} checked={anon} onChange={setAnon} />
      {!anon ? (
        <div className="card flat" style={{ marginBottom: 10 }}>
          <Field label={t("qr.name")} optional><Input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} /></Field>
          <Field label={t("qr.phone")} optional error={errs.phone} hint={t("qr.phoneHint")}><Input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" autoComplete="tel" maxLength={20} /></Field>
          <Field label={t("common.employer")} optional><Input value={employer} onChange={(e) => setEmployer(e.target.value)} maxLength={80} /></Field>
        </div>
      ) : null}
      {/* honeypot: real people never see or fill this */}
      <div style={{ position: "absolute", left: -9999, top: -9999, height: 0, overflow: "hidden" }} aria-hidden>
        <label>Website<input type="text" name="website" tabIndex={-1} autoComplete="off" value={hp} onChange={(e) => setHp(e.target.value)} /></label>
      </div>
      <p className="small muted" style={{ marginTop: 8 }}>{t("qr.privacyLine", { org: info.orgName })} <button type="button" className="btn ghost sm" onClick={() => setShowNotice((s) => !s)}>{t("privacy.title")}</button></p>
      {showNotice ? <div className="hint-box" style={{ whiteSpace: "pre-wrap", marginBottom: 10 }}>{info.privacyNotice?.[lang] ?? info.privacyNotice?.en ?? ""}</div> : null}
      <div className="submit-bar" style={{ bottom: 0 }}>
        <Button variant="primary" block size="lg" disabled={!canSubmit} loading={busy} onClick={submit} data-testid="submit">{t("report.submit")}</Button>
        {!canSubmit ? <p className="small muted" style={{ textAlign: "center", margin: "6px 0 0" }}>{t("report.submitHint")}</p> : null}
      </div>
    </div>
  );
}

function Done({ r, info, online, onAnother, onRemove }: { r: QueuedReport; info: QrInfo; online: boolean; onAnother: () => void; onRemove: (r: QueuedReport) => void }) {
  const { t, lang } = useI18n();
  const toast = useToast();
  const statusLink = r.statusUrl ? (r.statusUrl.startsWith("http") ? r.statusUrl : `${location.origin}${r.statusUrl}`) : "";
  const up = r.uploaded.length, total = r.blobs.length;
  const retryAt = r.caseNo ? null : waitingUntil(r);
  // "Danger now" alerts the site head and the safety officer only once the server has the report. Until then the person
  // is told that nobody has been alerted, with the site's emergency instructions.
  const unsentDanger = r.payload.imminentDanger && !r.caseNo ? (
    <>
      <div className="banner critical" role="alert" data-testid="danger-not-sent"><IconStop size={18} /><span>{t("qr.dangerNotSent")}</span></div>
      <DangerInstructions instructions={info.emergency} />
    </>
  ) : null;
  // the server will not take it: say so plainly, show what was written, and leave it here until the person removes it
  if (r.refused && !r.caseNo) return (
    <div className="page" style={{ maxWidth: 640 }}>
      <div className="success-screen" data-testid="not-sent">
        <div style={{ color: "var(--red)", display: "grid", placeItems: "center" }}><IconAlert size={56} /></div>
        <h1 style={{ fontSize: 24 }}>{t("qr.notSentTitle")}</h1>
        <p>{t("qr.notSentBody")}</p>
        {unsentDanger}
        <div className="banner warn" role="alert"><span>{r.refused.message}</span></div>
        {r.payload.description ? <div className="card flat" style={{ width: "100%", textAlign: "left" }}><div className="small muted">{t("qr.youWrote")}</div><div style={{ whiteSpace: "pre-wrap" }}>{r.payload.description}</div></div> : null}
        <p className="muted">{t("qr.notSentWhat")}</p>
        <Button variant="primary" size="lg" onClick={onAnother}>{t("report.another")}</Button>
        <Button onClick={() => onRemove(r)} data-testid="remove-report">{t("qr.removeFromPhone")}</Button>
        <p className="small muted">{info.orgName}</p>
      </div>
    </div>
  );
  return (
    <div className="page" style={{ maxWidth: 640 }}>
      <div className="success-screen" data-testid="submitted">
        <SuccessMark />
        <h1 style={{ fontSize: 24 }}>{r.caseNo ? t("report.savedTitle") : t("qr.savedOnPhone")}</h1>
        <div className={`case${r.caseNo ? "" : " pending"}`} data-testid="case-no">{r.caseNo || t("common.pendingNumber")}</div>
        {r.caseNo ? <p className="muted">{t("report.willTell")}</p> : retryAt ? <p className="muted" data-testid="retry-at">{t("qr.retryAt", { time: fmtTime(retryAt, lang) })}</p> : <p className="muted">{online ? t("qr.sending") : t("qr.willSend")}</p>}
        {unsentDanger}
        {r.refused ? <div className="banner warn" role="alert"><span>{t("qr.photosNotSent")} {r.refused.message}</span><Button size="sm" onClick={() => onRemove(r)} data-testid="remove-report">{t("qr.removeFromPhone")}</Button></div>
          : r.lastError && (!r.caseNo || up < total) ? <div className="banner warn"><span>{r.lastError}</span></div> : null}
        {total > 0 ? <div style={{ width: "100%", maxWidth: 320 }}><Progress value={up} max={total} /><div className="small muted" style={{ marginTop: 4 }}>{up >= total ? t("qr.photosDone", { count: total }) : t("sync.photosUploading", { done: up, total })}</div></div> : null}
        {statusLink ? (
          <div className="card flat" style={{ width: "100%", textAlign: "left" }}>
            <div className="small muted">{t("qr.statusLink")}</div>
            <div className="row nowrap"><a href={statusLink} className="truncate grow" style={{ fontSize: 14 }}>{statusLink}</a><Button size="sm" icon aria-label={t("common.copy")} onClick={async () => { if (await copyText(statusLink)) toast.success(t("common.copied")); }} data-testid="copy-link"><IconCopy size={16} /></Button></div>
            <p className="small muted" style={{ margin: "6px 0 0" }}>{t("qr.statusHint")}</p>
          </div>
        ) : null}
        <Button variant="primary" size="lg" onClick={onAnother}><IconCheck size={18} /> {t("report.another")}</Button>
        <p className="small muted">{info.orgName}</p>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- status page */
function StatusPage({ caseNo, s }: { caseNo: string; s: string }) {
  const { t, lang } = useI18n();
  const [st, setSt] = useState<PublicStatus | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setError(null);
    api.get<PublicStatus>(`/public/status/${encodeURIComponent(caseNo)}`, { s }).then((x) => { if (!cancelled) setSt(x); }, (e) => { if (!cancelled) setError(e); });
    return () => { cancelled = true; };
  }, [caseNo, s, n]);
  return (
    <>
      <Header title={t("qr.statusTitle")} sub={caseNo} />
      <div className="page" style={{ maxWidth: 640 }}>
        {error ? <ErrorCard error={error instanceof ApiError && (error.status === 404 || error.status === 403) ? new Error(t("qr.statusNotFound")) : error} onRetry={() => setN((x) => x + 1)} /> : !st ? <Skeleton lines={6} /> : (
          <Card>
            <div className="row between"><h2 style={{ fontSize: 20, margin: 0 }} className="mono">{st.caseNo}</h2><Pill tone={st.status === "closed" ? "green" : st.status === "action_assigned" ? "blue" : st.status === "discarded" ? "grey" : "hivis"}>{t(`obs.status.${st.status}`)}</Pill></div>
            <p className="small muted">{t(`type.${st.type}`)} · {t("qr.receivedAt", { time: fmtDateTime(st.receivedAt, lang) })}</p>
            <Timeline items={st.timeline.slice().reverse().map((e, i) => ({ key: i, tone: i === 0 ? "blue" : "grey", who: relative(e.at, t, lang), when: fmtDateTime(e.at, lang), text: e.text }))} />
            {st.closureSummary ? <div className="banner synced"><span><b>{t("obs.closureSummary")}:</b> {st.closureSummary}</span></div> : null}
            <p className="small muted" style={{ marginTop: 10 }}>{t("qr.statusPrivacy")}</p>
          </Card>
        )}
      </div>
    </>
  );
}

