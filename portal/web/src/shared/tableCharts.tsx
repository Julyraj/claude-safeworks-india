/* Charts that sit over the dashboard tables, so a reader sees the shape before the rows.
   Two forms, both plain HTML and CSS (no chart library):
     ShareBar   one whole split into its parts — what a pie chart is asked to do, but parts on one line compare better
     BarRows    one thin bar a row on a shared scale — sites, departments, risk bands, repeat findings
   The table stays underneath as the detailed view. Every figure a hover shows is also printed in the legend, at the
   bar's end or in the table, so nothing depends on a mouse. */
import { useState, type FocusEvent, type PointerEvent, type ReactNode } from "react";
import "./tableCharts.css";

/** The state a colour stands for, the same on every chart (see tableCharts.css). */
export type Tone = "idle" | "blue" | "amber" | "orange" | "red" | "green";
export type Part = { key: string; label: string; n: number; tone: Tone };
export type Series = { key: string; label: string; tone: Tone };
export type BarRow = {
  key: string;
  label: ReactNode;      // shown beside the bar
  name: string;          // the same in plain words, for the hover text and screen readers
  values: number[];      // one figure a series, in the series' order
  tones?: Tone[];        // a colour of the row's own (risk bands), instead of the series colour
  tip?: string;          // the text at the bar's end, where it is not the plain total
  note?: string;         // a quieter remark after it
};

type Tip = { x: number; y: number; value: string; label: string };
function useTip() {
  const [tip, setTip] = useState<Tip | null>(null);
  const place = (el: HTMLElement, value: string, label: string) => {
    const r = el.getBoundingClientRect();
    setTip({ x: Math.min(window.innerWidth - 124, Math.max(124, r.left + r.width / 2)), y: r.top, value, label });
  };
  const on = (value: string, label: string) => ({
    onPointerEnter: (e: PointerEvent<HTMLElement>) => place(e.currentTarget, value, label),
    onPointerLeave: () => setTip(null),
    onFocus: (e: FocusEvent<HTMLElement>) => place(e.currentTarget, value, label),
    onBlur: () => setTip(null),
  });
  const node = tip ? <div className="chart-tip" role="tooltip" style={{ left: tip.x, top: tip.y }}><b>{tip.value}</b>{tip.label}</div> : null;
  return { on, node };
}

function Legend({ items }: { items: { key: string; label: string; tone: Tone; n?: number }[] }) {
  return (
    <div className="chart-legend">
      {items.map((p) => <span key={p.key} data-part={p.key}><i className={"tc-sw tone-" + p.tone} />{p.label}{p.n === undefined ? null : <b>{p.n}</b>}</span>)}
    </div>
  );
}

/** One whole split into its parts. A part's share is printed inside it where it fits; the legend gives every count. */
export function ShareBar({ parts, label, testId }: { parts: Part[]; label: string; testId?: string }) {
  const tip = useTip();
  const total = parts.reduce((s, p) => s + Math.max(0, p.n), 0);
  if (!total) return null;
  const share = (n: number) => Math.round((n / total) * 100) + "%";
  return (
    <figure className="sw-chart" data-testid={testId} role="group" aria-label={label + ": " + parts.map((p) => p.label + " " + p.n).join(", ")}>
      <div className="share-bar">
        {parts.filter((p) => p.n > 0).map((p) => {
          const fits = p.n / total >= 0.12; // narrower than this and the share would not fit inside the part on a phone
          return (
            <span key={p.key} className={"tc-seg tone-" + p.tone + (fits ? " has-label" : "")} style={{ flexGrow: p.n }} tabIndex={0}
              data-part={p.key} aria-label={p.label + ": " + p.n + " (" + share(p.n) + ")"} {...tip.on(p.n + " · " + share(p.n), p.label)}>
              {fits ? share(p.n) : null}
            </span>
          );
        })}
      </div>
      <Legend items={parts} />
      {tip.node}
    </figure>
  );
}

/** One bar a row, all on the same scale; a row with several series is stacked, and a legend names the series.
    `tail` is the room (in rem) kept after the longest bar for the figure at its end. */
export function BarRows({ series, rows, label, long = false, tail = 3.5, testId }: { series: Series[]; rows: BarRow[]; label: string; long?: boolean; tail?: number; testId?: string }) {
  const tip = useTip();
  const totals = rows.map((r) => r.values.reduce((s, v) => s + Math.max(0, v), 0));
  const max = Math.max(...totals, 0);
  if (!rows.length) return null;
  const one = series.length === 1;
  return (
    <figure className={"sw-chart bar-rows" + (long ? " long" : "")} data-testid={testId} role="group" aria-label={label}
      style={{ "--tail": tail + "rem" } as React.CSSProperties}>
      {rows.map((r, i) => (
        <div className="tc-row" key={r.key} data-row={r.key}>
          <span className={long ? "tc-name" : "tc-name truncate"}>{r.label}</span>
          <span className="tc-plot">
            {totals[i] > 0 ? (
              <span className="tc-stack" style={{ "--share": totals[i] / max } as React.CSSProperties}>
                {r.values.map((v, j) => v > 0 ? (
                  <span key={series[j].key} className={"tc-seg tone-" + (r.tones?.[j] ?? series[j].tone)} style={{ flexGrow: v }} tabIndex={0}
                    aria-label={r.name + ", " + series[j].label + ": " + (one && r.tip ? r.tip : v)}
                    {...tip.on(one && r.tip ? r.tip : String(v), one ? r.name : r.name + " · " + series[j].label)} />
                ) : null)}
              </span>
            ) : null}
            <span className="tc-end">{r.tip ?? totals[i]}</span>
            {r.note ? <span className="tc-note">{r.note}</span> : null}
          </span>
        </div>
      ))}
      {one ? null : <Legend items={series} />}
      {tip.node}
    </figure>
  );
}
