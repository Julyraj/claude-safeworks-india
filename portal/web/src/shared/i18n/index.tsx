/* Translation layer for every SafeWorks web app.
   - Packs are flat JSON maps: key → string, with `{name}` placeholders and a tiny plural form
     `{count, plural, one {# item} other {# items}}` (# is replaced by the number).
   - `shared.<lang>.json` holds the kit's strings; each app adds its own pack (field.<lang>.json, admin.<lang>.json).
   - Missing strings fall back to English, then to the key itself, and are reported once to `onMissing`
     so the admin "language packs" screen can list them.
   - Company overrides (from the server's translations table) are layered on top at runtime. */
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { I18n, Lang } from "../types";
import sharedEn from "./shared.en.json";
import sharedHi from "./shared.hi.json";
import sharedTa from "./shared.ta.json";
import sharedKn from "./shared.kn.json";
import envEn from "./env.en.json";
import envHi from "./env.hi.json";
import envTa from "./env.ta.json";
import envKn from "./env.kn.json";
import fireEn from "./fire.en.json";
import fireHi from "./fire.hi.json";
import fireTa from "./fire.ta.json";
import fireKn from "./fire.kn.json";
import rnwEn from "./renewals.en.json";
import rnwHi from "./renewals.hi.json";
import rnwTa from "./renewals.ta.json";
import rnwKn from "./renewals.kn.json";
import audEn from "./audits.en.json";
import audHi from "./audits.hi.json";
import audTa from "./audits.ta.json";
import audKn from "./audits.kn.json";
import chemEn from "./chemicals.en.json";
import chemHi from "./chemicals.hi.json";
import chemTa from "./chemicals.ta.json";
import chemKn from "./chemicals.kn.json";
import susEn from "./sustain.en.json";
import susHi from "./sustain.hi.json";
import susTa from "./sustain.ta.json";
import susKn from "./sustain.kn.json";
import drlEn from "./drills.en.json";
import drlHi from "./drills.hi.json";
import drlTa from "./drills.ta.json";
import drlKn from "./drills.kn.json";
import hltEn from "./health.en.json";
import hltHi from "./health.hi.json";
import hltTa from "./health.ta.json";
import hltKn from "./health.kn.json";
import dueEn from "./due.en.json";
import dueHi from "./due.hi.json";
import dueTa from "./due.ta.json";
import dueKn from "./due.kn.json";
import hierEn from "./hier.en.json";
import hierHi from "./hier.hi.json";
import hierTa from "./hier.ta.json";
import hierKn from "./hier.kn.json";

export type Pack = Record<string, string>;
export type Packs = Record<Lang, Pack>;

/** Every language with a pack in the repository. */
export const ALL_LANGS: Lang[] = ["en", "hi", "ta", "kn"];
/** The languages people are offered. English only for now (owner decision, 4 December 2026): the Hindi, Tamil and
 *  Kannada packs stay in the build and are not offered. Building with VITE_LANGUAGES=en,hi,ta,kn (the LANGUAGES
 *  setting of the Docker build, which the server reads too) offers them again. Every picker and every per-language
 *  editor is drawn from this list. */
const OFFERED = String(import.meta.env.VITE_LANGUAGES || "en").split(",").map((x) => x.trim().toLowerCase());
export const LANGS: Lang[] = ALL_LANGS.filter((l) => l === "en" || OFFERED.includes(l));
/** False while English is the only language: pickers are then not shown at all. */
export const MULTI_LANG = LANGS.length > 1;
/** A saved or requested language that is not offered is shown as English. */
export function offered(l: Lang | null | undefined): Lang { return l && LANGS.includes(l) ? l : "en"; }
export const LANG_NAMES: Record<Lang, string> = { en: "English", hi: "हिन्दी", ta: "தமிழ்", kn: "ಕನ್ನಡ" };
/** Picker labels: the language's own name plus its English name, so anyone can find it. */
export const LANG_LABELS: Record<Lang, string> = { en: "English", hi: "हिन्दी · Hindi", ta: "தமிழ் · Tamil", kn: "ಕನ್ನಡ · Kannada" };
export const LANG_KEY = "sw.lang";

// env.<lang>.json: STP/ETP, consents and the standards register (kept apart so each pack stays reviewable)
// fire.<lang>.json: fire equipment and impairments
// hier.<lang>.json: the company hierarchy (role names), site group, permit approvers, safety audits and dashboards; merged last so its role names win
const SHARED: Packs = {
  en: { ...sharedEn, ...envEn, ...fireEn, ...rnwEn, ...audEn, ...chemEn, ...susEn, ...drlEn, ...hltEn, ...dueEn, ...hierEn }, hi: { ...sharedHi, ...envHi, ...fireHi, ...rnwHi, ...audHi, ...chemHi, ...susHi, ...drlHi, ...hltHi, ...dueHi, ...hierHi },
  ta: { ...sharedTa, ...envTa, ...fireTa, ...rnwTa, ...audTa, ...chemTa, ...susTa, ...drlTa, ...hltTa, ...dueTa, ...hierTa }, kn: { ...sharedKn, ...envKn, ...fireKn, ...rnwKn, ...audKn, ...chemKn, ...susKn, ...drlKn, ...hltKn, ...dueKn, ...hierKn },
};

const missing = new Set<string>();
let onMissing: ((key: string, lang: Lang) => void) | null = null;
export function setMissingReporter(fn: ((key: string, lang: Lang) => void) | null) { onMissing = fn; }
export function missingKeys(): string[] { return [...missing]; }

const PLURAL_RE = /\{(\w+),\s*plural,\s*one\s*\{([^}]*)\}\s*other\s*\{([^}]*)\}\}/g;

export function format(template: string, vars?: Record<string, string | number | null | undefined>): string {
  let out = template;
  if (vars) {
    out = out.replace(PLURAL_RE, (_m, name: string, one: string, other: string) => {
      const n = Number(vars[name] ?? 0);
      return (n === 1 ? one : other).replace(/#/g, String(n));
    });
    out = out.replace(/\{(\w+)\}/g, (_m, name: string) => {
      const v = vars[name];
      return v === null || v === undefined ? "" : String(v);
    });
  }
  return out;
}

export function makeT(lang: Lang, packs: Packs, overrides?: Partial<Record<Lang, Pack>>) {
  return (key: string, vars?: Record<string, string | number | null | undefined>): string => {
    const s = overrides?.[lang]?.[key] ?? packs[lang]?.[key] ?? overrides?.en?.[key] ?? packs.en[key];
    if (s === undefined) {
      if (!missing.has(`${lang}:${key}`)) {
        missing.add(`${lang}:${key}`);
        onMissing?.(key, lang);
      }
      return key;
    }
    if (lang !== "en" && packs[lang]?.[key] === undefined && overrides?.[lang]?.[key] === undefined && !missing.has(`${lang}:${key}`)) {
      missing.add(`${lang}:${key}`);
      onMissing?.(key, lang);
    }
    return format(s, vars);
  };
}

export type TFn = ReturnType<typeof makeT>;

/** Picks the right text out of a `{en, hi, ta, kn}` object, falling back to English. */
export function pick(obj: I18n | Record<string, string> | string | null | undefined, lang: Lang): string {
  if (!obj) return "";
  if (typeof obj === "string") return obj;
  return (obj as Record<string, string>)[lang] || obj.en || Object.values(obj).find(Boolean) || "";
}

export function mergePacks(...sets: Partial<Packs>[]): Packs {
  const out: Packs = { en: {}, hi: {}, ta: {}, kn: {} };
  for (const set of sets) for (const l of ALL_LANGS) Object.assign(out[l], set[l] ?? {});
  return out;
}

export function readSavedLang(fallback: Lang = "en"): Lang {
  try {
    const v = localStorage.getItem(LANG_KEY) as Lang | null;
    if (v && LANGS.includes(v)) return v;
  } catch { /* storage unavailable */ }
  // English until the person picks another language (Settings, or their account's saved language after sign-in).
  return fallback;
}

export function saveLang(lang: Lang) {
  try { localStorage.setItem(LANG_KEY, lang); } catch { /* storage unavailable */ }
  document.documentElement.lang = lang === "en" ? "en-IN" : `${lang}-IN`;
}

interface Ctx {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: TFn;
  pick: (obj: I18n | Record<string, string> | string | null | undefined) => string;
  setOverrides: (o: Partial<Record<Lang, Pack>>) => void;
}

const I18nCtx = createContext<Ctx | null>(null);

export function I18nProvider({ packs, initial, children }: { packs: Partial<Packs>; initial?: Lang; children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(offered(initial ?? readSavedLang()));
  const [overrides, setOverrides] = useState<Partial<Record<Lang, Pack>>>({});
  const merged = useMemo(() => mergePacks(SHARED, packs), [packs]);
  const t = useMemo(() => makeT(lang, merged, overrides), [lang, merged, overrides]);
  const setLang = useCallback((l: Lang) => { const on = offered(l); saveLang(on); setLangState(on); }, []);
  useEffect(() => { saveLang(lang); }, [lang]);
  const value = useMemo<Ctx>(() => ({ lang, setLang, t, pick: (o) => pick(o, lang), setOverrides }), [lang, setLang, t]);
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useI18n(): Ctx {
  const c = useContext(I18nCtx);
  if (!c) throw new Error("useI18n must be used inside <I18nProvider>");
  return c;
}

export const useT = () => useI18n().t;
