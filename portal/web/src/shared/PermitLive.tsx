import { useEffect, useState } from "react";
import { fmtDateTime } from "./format";
import { serverBase } from "./api";
import type { I18n } from "./types";
import { useI18n } from "./i18n";
import { encodeQr, qrPath } from "../admin/qr";
import "./registers.css";
export function ScanCode({ url, label }: { url: string; label: string }) {
  const m = encodeQr(url);
  return (
    <div>
      <a href={url}>
        <svg
          role="img"
          aria-label={label}
          width="156"
          height="156"
          viewBox={[-4, -4, m.size + 8, m.size + 8].join(" ")}
        >
          <rect
            x="-4"
            y="-4"
            width={m.size + 8}
            height={m.size + 8}
            fill="white"
          />
          <path d={qrPath(m)} fill="black" />
        </svg>
      </a>
      <p>
        <a href={url}>{label}</a>
      </p>
    </div>
  );
}
type Live = {
  case_no: string;
  revision: number;
  valid_from: string;
  valid_until: string;
  state: string;
  location: I18n;
  conditions: string;
  checkedAt: string;
};
export default function PermitLive({ token }: { token: string }) {
  const { t, pick, lang } = useI18n();
  const [row, set] = useState<Live | null>(null);
  const [n, again] = useState(0);
  useEffect(() => {
    let alive = true;
    let sequence = 0;
    const clear = () => {
      sequence++;
      set(null);
    };
    async function refresh() {
      const seq = ++sequence;
      if (!navigator.onLine || document.hidden) {
        set(null);
        return;
      }
      try {
        const r = await fetch(
          serverBase() +
            "/api/v1/public/permit-status/" +
            encodeURIComponent(token),
          {
            cache: "no-store",
            credentials: "omit",
            signal: AbortSignal.timeout(7000),
          },
        );
        if (!r.ok) throw Error();
        const data: Live = await r.json();
        if (alive && seq === sequence) set(data);
      } catch {
        if (alive && seq === sequence) set(null);
      }
    }
    void refresh();
    const timer = setInterval(refresh, 10000);
    window.addEventListener("offline", clear);
    window.addEventListener("online", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      alive = false;
      clearInterval(timer);
      window.removeEventListener("offline", clear);
      window.removeEventListener("online", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [token, n]);
  return (
    <main className="sw-register">
      <h1>{t("nav.permits")}</h1>
      {row ? (
        <section aria-live="polite">
          <h2>{row.case_no}</h2>
          <strong>{t("ptw." + row.state)}</strong>
          <p>
            {pick(row.location)} · {t("reg.revision")} {row.revision}
          </p>
          <p>
            {fmtDateTime(row.valid_from, lang)} –{" "}
            {fmtDateTime(row.valid_until, lang)}
          </p>
          <p>{row.conditions}</p>
          <small>
            {t("ptw.checked")} {fmtDateTime(row.checkedAt, lang)}
          </small>
        </section>
      ) : (
        <p role="alert">{t("ptw.unknown")}</p>
      )}
      <button className="btn" onClick={() => again(n + 1)}>
        {t("reg.reload")}
      </button>
    </main>
  );
}
