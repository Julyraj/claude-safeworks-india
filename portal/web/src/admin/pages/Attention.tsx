/* "What needs attention" board: each card is a link into the screen that fixes the problem. */
import { Link } from "react-router-dom";
import { useI18n } from "../../shared/i18n";
import { Button, ErrorCard, Skeleton } from "../../shared/ui";
import { IconAlert, IconRefresh } from "../../shared/icons";
import { relative } from "../../shared/format";
import { useAttention } from "../attention";
import { PageHead } from "../components";
import { useScope } from "../scope";

export default function Attention() {
  const { t, lang } = useI18n();
  const { items, loading, error, reload, loadedAt } = useAttention();
  const { siteId, siteName } = useScope();
  // a count that could not be loaded is not a zero: those cards come first and say so, and never read "All clear"
  const rank = (it: (typeof items)[number]) => (it.failed ? 2 : it.count > 0 ? 1 : 0);
  const anyFailed = items.some((it) => it.failed);
  return (
    <>
      <PageHead title={t("attention.title")} sub={`${siteId ? siteName(siteId) : t("top.allSites")}${loadedAt ? ` · ${t("attention.updated", { time: relative(loadedAt, t, lang) })}` : ""}`}
        tools={<Button size="sm" onClick={reload} loading={loading}><IconRefresh size={16} />{t("attention.refresh")}</Button>} />
      {error && items.length === 0 ? <ErrorCard error={error} onRetry={reload} /> : null}
      {loading && items.length === 0 ? <div className="attention">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} block className="card" />)}</div> : null}
      {anyFailed ? <div className="banner warn" role="status" data-testid="attention-not-loaded" style={{ marginBottom: 12 }}><IconAlert size={16} /><span>{t("attention.someNotLoaded")}</span></div> : null}
      {items.length ? (
        <div className="attention">
          {[...items].sort((a, b) => rank(b) - rank(a)).map((it) => (
            <Link key={it.kind} to={it.to} className={`card clickable ${it.failed ? "failed" : it.count > 0 ? it.tone : "ok"}`} data-kind={it.kind} data-state={it.failed ? "failed" : it.count > 0 ? "open" : "clear"}>
              <span className="big">{it.failed ? "—" : it.count}</span>
              <span className="lbl">{t(`attention.${it.kind}`)}</span>
              <span className="det">{it.failed ? t("attention.notLoaded") : it.count > 0 ? (it.detail || t(`attention.${it.kind}.hint`)) : t("attention.allClear")}</span>
              <span className="go">{t(`attention.${it.kind}.go`)} →</span>
            </Link>
          ))}
        </div>
      ) : null}
    </>
  );
}
