/* Fetch wrapper shared by the field app, the QR form and the admin console.
   - Bearer token from storage; `Accept-Language` from the chosen language so server messages come back translated.
   - Errors are `ApiError` with the server's `code`; a network failure is code "network" (status 0).
   - GET requests retry once on a network error; writes never retry (the sync outbox owns that).
   - In the Android app (Capacitor) the pages are bundled, so API calls go to the server address saved on the device. */
import type { ApiError as ApiErrorBody } from "./types";
import { safeGet, safeSet } from "./storage";
import { readSavedLang } from "./i18n";

export const isNative = typeof window !== "undefined" && !!(window as any).Capacitor?.isNativePlatform?.();
const SERVER_KEY = "sw.server";
export const API_PREFIX = "/api/v1";

export function serverBase(): string {
  if (!isNative) return "";
  return (safeGet(SERVER_KEY) || "").replace(/\/+$/, "");
}
export function setServerBase(url: string) {
  safeSet(SERVER_KEY, url.trim().replace(/\/+$/, ""));
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public code = "error", public details?: unknown) {
    super(message);
    this.name = "ApiError";
  }
  get isNetwork() { return this.status === 0; }
  get isAuth() { return this.status === 401; }
}

export type Query = Record<string, string | number | boolean | undefined | null>;
/** `timeoutMs`: give the request up when nothing has come from the server for this long: no answer at all, or an answer
    that stops half-way. A request can hang without ever failing (a dead spot in the signal); with a limit it fails like a
    lost connection (status 0, code "timeout") and the caller decides what happens next. The limit counts silence, not
    the whole request, so a long answer on a slow line is not cut off while it is still arriving. */
export interface RequestOptions { timeoutMs?: number }

export interface Api {
  get<T = unknown>(path: string, query?: Query, opts?: RequestOptions): Promise<T>;
  post<T = unknown>(path: string, body?: unknown, opts?: RequestOptions): Promise<T>;
  put<T = unknown>(path: string, body?: unknown): Promise<T>;
  del<T = unknown>(path: string, body?: unknown): Promise<T>;
  /** Raw bytes upload (PUT /media/{clientUuid} and public upload tickets). `url` may be absolute. */
  putBytes<T = unknown>(url: string, data: Blob | ArrayBuffer, contentType: string): Promise<T>;
  /** Downloads a file (CSV export, HTML report) as a Blob. */
  download(path: string, query?: Query): Promise<Blob>;
  /** Resolves a server file/report URL for <img src> or <a href>. */
  file(url: string | null | undefined): string;
  token(): string | null;
  setToken(t: string | null): void;
  onUnauthorized(fn: () => void): void;
}

export function qs(query?: Query): string {
  if (!query) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

function networkError(): ApiError {
  return new ApiError(0, "No connection to the SafeWorks server.", "network");
}
function timeoutError(): ApiError {
  return new ApiError(0, "The SafeWorks server took too long to answer.", "timeout");
}
/** The body of an answer as text, read piece by piece; `onPiece` is told about every piece that arrives. */
async function bodyText(res: Response, onPiece: () => void): Promise<string> {
  const reader = res.body?.getReader();
  if (!reader) return res.text();
  const decoder = new TextDecoder();
  let text = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    text += decoder.decode(value, { stream: true });
    onPiece();
  }
  return text + decoder.decode();
}

export function createApi(tokenKey: string): Api {
  let unauthorized: (() => void) | null = null;
  const getToken = () => safeGet(tokenKey);

  async function request<T>(method: string, url: string, body?: unknown, opts: { raw?: boolean; bytes?: { data: Blob | ArrayBuffer; type: string }; retry?: boolean; timeoutMs?: number } = {}): Promise<T> {
    const headers: Record<string, string> = { "Accept-Language": readSavedLang() };
    const t = getToken();
    if (t) headers.Authorization = `Bearer ${t}`;
    let payload: BodyInit | undefined;
    if (opts.bytes) {
      headers["Content-Type"] = opts.bytes.type;
      payload = opts.bytes.data;
    } else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    const full = url.startsWith("http") ? url : serverBase() + url;
    // the time limit runs while nothing comes from the server: it starts with the request and starts again with every
    // piece of the answer that arrives
    const limit = opts.timeoutMs && typeof AbortController !== "undefined" ? new AbortController() : null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const heard = () => { if (limit) { clearTimeout(timer); timer = setTimeout(() => limit.abort(), opts.timeoutMs); } };
    heard();
    const init: RequestInit = { method, headers, body: payload, credentials: "omit", ...(limit ? { signal: limit.signal } : {}) };
    try {
      let res: Response;
      try {
        res = await fetch(full, init);
      } catch {
        if (limit?.signal.aborted) throw timeoutError();
        if (opts.retry) {
          await new Promise((r) => setTimeout(r, 400));
          try {
            res = await fetch(full, init);
          } catch {
            throw limit?.signal.aborted ? timeoutError() : networkError();
          }
        } else throw networkError();
      }
      if (opts.raw && res.ok) {
        try { return (await res.blob()) as T; } catch (e) { if (limit?.signal.aborted) throw timeoutError(); throw e; }
      }
      let data: (ApiErrorBody & Record<string, unknown>) | null = null;
      const ct = res.headers.get("content-type") || "";
      if (ct.includes("application/json")) {
        if (limit) {
          heard(); // the answer has begun
          data = await bodyText(res, heard).then((text) => JSON.parse(text)).catch(() => null);
        } else data = await res.json().catch(() => null);
      }
      if (limit?.signal.aborted) throw timeoutError(); // cut off while the answer was being read: there is no answer
      if (!res.ok) {
        if (res.status === 401 && unauthorized) unauthorized();
        const code = data?.code || (res.status === 429 ? "rate_limited" : res.status === 413 ? "too_large" : res.status === 404 ? "not_found" : "error");
        throw new ApiError(res.status, data?.error || `Request failed (${res.status}).`, code, data?.details);
      }
      return data as T;
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    get: (p, q, o) => request("GET", API_PREFIX + p + qs(q), undefined, { retry: true, timeoutMs: o?.timeoutMs }),
    post: (p, b, o) => request("POST", API_PREFIX + p, b ?? {}, { timeoutMs: o?.timeoutMs }),
    put: (p, b) => request("PUT", API_PREFIX + p, b ?? {}),
    del: (p, b) => request("DELETE", API_PREFIX + p, b),
    putBytes: (url, data, type) => request("PUT", url.startsWith("/api") || url.startsWith("http") ? url : API_PREFIX + url, undefined, { bytes: { data, type } }),
    download: (p, q) => request("GET", API_PREFIX + p + qs(q), undefined, { raw: true, retry: true }),
    file: (u) => (u ? (u.startsWith("http") ? u : serverBase() + u) : ""),
    token: getToken,
    setToken: (t) => safeSet(tokenKey, t),
    onUnauthorized: (fn) => { unauthorized = fn; },
  };
}

/** Opens a server page (QR poster, inspection report) in a new tab through a short-lived signed link.
    A new tab cannot send the bearer header and a token must never go into a URL, so the page asks the server for a
    5-minute link bound to the record and the user (`POST …/poster-link`, `POST …/report-link`) and opens that.
    The tab is opened inside the click (popup blockers allow it) and pointed at the link when it arrives. */
export async function openSignedPage(api: Api, linkPath: string, body: unknown = {}): Promise<void> {
  const tab = isNative ? null : window.open("", "_blank");
  try {
    const r = await api.post<{ url: string; expiresAt: string }>(linkPath, body);
    const url = api.file(r.url);
    if (tab) {
      tab.opener = null;
      tab.location.replace(url);
    } else {
      window.open(url, "_blank", "noopener");
    }
  } catch (e) {
    tab?.close();
    throw e;
  }
}

/** Maps an error to a translation key the UI can show (plus the server message when there is one). */
export function errorKey(e: unknown): { key: string; message: string } {
  if (e instanceof ApiError) {
    if (e.isNetwork) return { key: "error.network", message: e.message };
    if (e.status === 401) return { key: "error.unauthorized", message: e.message };
    if (e.status === 403) return { key: "error.forbidden", message: e.message };
    if (e.status === 404) return { key: "error.notFound", message: e.message };
    if (e.status === 429) return { key: "error.rateLimited", message: e.message };
    if (e.status === 413) return { key: "error.tooLarge", message: e.message };
    return { key: "error.generic", message: e.message };
  }
  return { key: "error.generic", message: e instanceof Error ? e.message : String(e) };
}
