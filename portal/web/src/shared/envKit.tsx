/* Small pieces shared by the environmental and management-system registers. */
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

export type Person = { id: string; name: string };

/** Loads a value, keeps the error, and reloads on demand or when a dependency changes. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setError("");
    load().then(
      (v) => live && setData(v),
      (e) => live && setError(String(e?.message || e)),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { data, error, reload, setError };
}

/** A form that keeps what was typed when the server refuses it, and clears only after a successful save. */
export function SaveForm({
  onSave,
  children,
  label,
  primary = true,
  keep = false,
  testId,
}: {
  onSave: (f: FormData, form: HTMLFormElement) => Promise<unknown>;
  children: ReactNode;
  label: string;
  primary?: boolean;
  keep?: boolean;
  testId?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return; // a second tap while the first is in flight does nothing
    const form = e.currentTarget;
    setBusy(true);
    setError("");
    try {
      await onSave(new FormData(form), form);
      if (!keep) form.reset();
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} data-testid={testId}>
      {children}
      {error && <p role="alert">{error}</p>}
      <button className={primary ? "btn primary" : "btn"} disabled={busy}>
        {label}
      </button>
    </form>
  );
}

export const str = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
export const numOrNull = (f: FormData, k: string) => (str(f, k) === "" ? null : Number(str(f, k)));
/** Calendar date on the reader's clock. A plain date stays as it is; a timestamp is shown as its local day. */
export function day(iso: string | null | undefined) {
  if (!iso) return "—";
  if (iso.length <= 10) return iso;
  const d = new Date(iso);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}
export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "—");
/** Today's calendar date on the reader's clock (not the UTC date, which is still yesterday before 05:30 in India). */
export function localToday() {
  const d = new Date();
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}
const month = (d: Date) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
export const thisMonth = () => month(new Date());
export function lastMonth() {
  const d = new Date();
  d.setDate(0);
  return month(d);
}
/** Local date-time value for an <input type="datetime-local">, defaulting to now. */
export function nowLocal() {
  const d = new Date();
  return new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
export const uuid = () => crypto.randomUUID();
