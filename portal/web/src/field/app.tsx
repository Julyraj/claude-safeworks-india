/* Routes, the role-aware shell (bottom nav on phones, left rail on tablets and desktops), keyboard shortcuts,
   the Android back button and the sign-in gate. Every route is lazy and sits in its own error boundary. */
import { lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useI18n } from "../shared/i18n";
import { Button, ErrorBoundary, ErrorCard, Sheet, useShortcutsHelp } from "../shared/ui";
import { useHotkeys, useMediaQuery } from "../shared/hooks";
import { IconHome, IconList, IconPlus, IconClipboard, IconMore, IconBell, IconInbox, IconSettings, IconQr, IconWalk, IconLogout, IconWifiOff, IconChart } from "../shared/icons";
import { isOfficer, isVerifier, useSession } from "./session";
import { useSync } from "./offline/sync";
import { useActions, useNotifications, useObservations, useRuns } from "./offline/store";
import { PageSkeleton } from "./components/common";
import { api as fieldApi } from "./api";
import { APP_VERSION } from "./api";

/* Every page is its own chunk. Each loader is kept so that, once the app is up with a connection, all pages are
   fetched in the background: the service worker caches them, and a page never opened online still opens offline. */
const PAGES = {
  Login: () => import("./pages/Login"),
  ServerAddress: () => import("./pages/ServerAddress"),
  Home: () => import("./pages/Home"),
  QuickReport: () => import("./pages/QuickReport"),
  Reports: () => import("./pages/Reports"),
  ObservationDetail: () => import("./pages/ObservationDetail"),
  Actions: () => import("./pages/Actions"),
  ActionDetail: () => import("./pages/ActionDetail"),
  Inspections: () => import("./pages/Inspections"),
  RunRoute: () => import("./pages/RunRoute"),
  Scan: () => import("./pages/Scan"),
  Outbox: () => import("./pages/Outbox"),
  Notifications: () => import("./pages/Notifications"),
  Settings: () => import("./pages/Settings"),
  More: () => import("./pages/More"),
  Insights: () => import("./pages/Insights"),
};
const Permits = lazy(() => import("../shared/Permits"));
const Toolbox = lazy(() => import("../shared/Toolbox"));
const Emergency = lazy(() => import("../shared/Emergency"));
const SiteForms = lazy(() => import("../shared/SiteForms"));
const ShiftReports = lazy(() => import("../shared/ShiftReports"));
const Examinations = lazy(() => import("../shared/Examinations"));
const Environment = lazy(() => import("../shared/Environment"));
const Fire = lazy(() => import("../shared/Fire"));
const Chemicals = lazy(() => import("../shared/Chemicals"));
const Spills = lazy(() => import("../shared/Spills"));
const Changes = lazy(() => import("../shared/Changes"));
const Water = lazy(() => import("../shared/Water"));
const Waste = lazy(() => import("../shared/Waste"));
const Trees = lazy(() => import("../shared/Trees"));
const Esg = lazy(() => import("../shared/Esg"));
const EmergencyPlans = lazy(() => import("../shared/EmergencyPlans"));
const Drills = lazy(() => import("../shared/Drills"));
const Health = lazy(() => import("../shared/Health"));
const Due = lazy(() => import("../shared/Due"));
const SiteGroup = lazy(() => import("../shared/SiteGroup"));
const SafetyAudits = lazy(() => import("../shared/SafetyAudits"));
const Overview = lazy(() => import("../shared/Overview"));
const Audits = lazy(() => import("../shared/Audits"));
const AuditReport = lazy(() => import("../shared/Audits").then((m) => ({ default: m.AuditReport })));
const AuditFinding = lazy(() => import("../shared/Audits").then((m) => ({ default: m.AuditFinding })));
const Reviews = lazy(() => import("../shared/Reviews"));
const GapReview = lazy(() => import("../shared/Reviews").then((m) => ({ default: m.GapReview })));
const Consents = lazy(() => import("../shared/Consents"));
const Renewals = lazy(() => import("../shared/Renewals"));
const Standards = lazy(() => import("../shared/Standards"));
const EnvResult = lazy(() => import("../shared/EnvRecords").then((m) => ({ default: m.EnvResult })));
const EnvException = lazy(() => import("../shared/EnvRecords").then((m) => ({ default: m.EnvException })));
const EnvReport = lazy(() => import("../shared/EnvRecords").then((m) => ({ default: m.EnvReport })));
const Investigations = lazy(() => import("../shared/Investigations"));
const Login = lazy(PAGES.Login);
const ServerAddress = lazy(PAGES.ServerAddress);
const Home = lazy(PAGES.Home);
const QuickReport = lazy(PAGES.QuickReport);
const Reports = lazy(PAGES.Reports);
const ObservationDetail = lazy(PAGES.ObservationDetail);
const Actions = lazy(PAGES.Actions);
const ActionDetail = lazy(PAGES.ActionDetail);
const Inspections = lazy(PAGES.Inspections);
const RunRoute = lazy(PAGES.RunRoute);
const Scan = lazy(PAGES.Scan);
const Outbox = lazy(PAGES.Outbox);
const Notifications = lazy(PAGES.Notifications);
const Settings = lazy(PAGES.Settings);
const More = lazy(PAGES.More);
const Insights = lazy(PAGES.Insights);

function prefetchPages() {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return;
  const run = () => { for (const load of Object.values(PAGES)) void load().catch(() => { /* retried on the next start */ }); };
  const idle = (window as Window & { requestIdleCallback?: (cb: () => void) => number }).requestIdleCallback;
  if (idle) idle(run); else setTimeout(run, 1500);
}

function RouteShell({ children }: { children: ReactNode }) {
  const loc = useLocation();
  return (
    <ErrorBoundary key={loc.pathname}>
      <Suspense fallback={<PageSkeleton />}>{children}</Suspense>
    </ErrorBoundary>
  );
}

export function App() {
  const { status, bootError, retryBoot } = useSession();
  const { t } = useI18n();
  useCapacitorBackButton();
  if (status === "booting") return <div className="splash"><div className="stack" style={{ alignItems: "center" }}><span className="spin" /><span>{t("common.loading")}</span></div></div>;
  if (status === "needs_server") return <RouteShell><ServerAddress /></RouteShell>;
  if (status === "boot_error") return <div className="page" style={{ paddingTop: 40 }}><ErrorCard error={bootError} onRetry={retryBoot} /></div>;
  if (status !== "authed") return <RouteShell><Login /></RouteShell>;
  return <Shell />;
}

function Shell() {
  const { t } = useI18n();
  useEffect(() => { prefetchPages(); }, []);
  const nav = useNavigate();
  const loc = useLocation();
  const { me, logout, forceSignOutKeepData } = useSession();
  const wide = useMediaQuery("(min-width: 961px)");
  const sync = useSync();
  const { data: notifications } = useNotifications();
  const { data: actions } = useActions();
  const { data: observations } = useObservations();
  const { data: runs } = useRuns();
  const [logoutBlocked, setLogoutBlocked] = useState<number | null>(null);
  const officer = isOfficer(me);
  const verifier = isVerifier(me);

  const counts = useMemo(() => {
    const unread = notifications.filter((n) => !n.readAt).length;
    const myOpen = actions.filter((a) => a.ownerUserId === me?.id && !["completed", "verified", "cancelled"].includes(a.status));
    const overdue = myOpen.filter((a) => a.overdue).length;
    const triage = officer ? observations.filter((o) => o.status === "submitted" && !o.local).length : 0;
    const toVerify = verifier ? actions.filter((a) => a.status === "completed" && a.ownerUserId !== me?.id).length : 0;
    const inspections = runs.filter((r) => (r.status === "scheduled" || r.status === "in_progress") && (!r.inspectorUserId || r.inspectorUserId === me?.id)).length;
    return { unread, overdue, triage, toVerify, inspections, myOpen: myOpen.length };
  }, [notifications, actions, observations, runs, me?.id, officer, verifier]);

  useHotkeys([
    { keys: "n", handler: () => nav("/report") },
    { keys: "g h", handler: () => nav("/") },
    { keys: "g r", handler: () => nav("/reports") },
    { keys: "g a", handler: () => nav("/actions") },
    { keys: "g i", handler: () => nav("/inspections") },
    { keys: "g o", handler: () => nav("/outbox") },
    { keys: "/", handler: () => document.dispatchEvent(new CustomEvent("sw:focus-search")) },
  ]);
  const help = useShortcutsHelp([
    { keys: ["n"], label: t("shortcuts.new") },
    { keys: ["g", "h"], label: t("shortcuts.home") },
    { keys: ["g", "r"], label: t("shortcuts.reports") },
    { keys: ["g", "a"], label: t("shortcuts.actions") },
    { keys: ["g", "i"], label: t("shortcuts.inspections") },
    { keys: ["g", "o"], label: t("shortcuts.outbox") },
    { keys: ["/"], label: t("shortcuts.search") },
    { keys: ["↑", "↓"], label: t("shortcuts.nav") },
    { keys: ["Enter"], label: t("shortcuts.open") },
    { keys: ["Esc"], label: t("shortcuts.close") },
    { keys: ["?"], label: t("shortcuts.help") },
  ]);

  const doLogout = async () => {
    const r = await logout();
    if (r.blocked) setLogoutBlocked(r.pending);
  };

  const navItems = [
    { to: "/", icon: <IconHome />, label: t("nav.home"), end: true },
    { to: "/reports", icon: <IconList />, label: t("nav.reports"), badge: counts.triage || 0 },
    { to: "/actions", icon: <IconClipboard />, label: t("nav.actions"), badge: counts.overdue + counts.toVerify },
    { to: "/more", icon: <IconMore />, label: t("nav.more"), badge: counts.unread + (sync.failed ? 1 : 0) },
  ];

  return (
    <div className="shell">
      {wide ? (
        <nav className="rail" aria-label={t("nav.main")}>
          <div className="brand"><span className="mark">SW</span><h1>{t("app.name")}</h1></div>
          <Button variant="primary" block className="report" onClick={() => nav("/report")}><IconPlus size={20} /> {t("nav.report")}</Button>
          <NavLink to="/" end><IconHome />{t("nav.home")}</NavLink>
          <NavLink to="/reports"><IconList />{t("nav.reports")}{counts.triage ? <span className="cnt">{counts.triage}</span> : null}</NavLink>
          {officer ? <NavLink to="/reports?tab=triage"><IconInbox />{t("nav.triage")}{counts.triage ? <span className="cnt">{counts.triage}</span> : null}</NavLink> : null}
          <NavLink to="/actions"><IconClipboard />{t("nav.actions")}{counts.overdue ? <span className="cnt">{counts.overdue}</span> : null}</NavLink>
          {verifier ? <NavLink to="/actions?tab=verify"><IconWalk />{t("nav.verify")}{counts.toVerify ? <span className="cnt">{counts.toVerify}</span> : null}</NavLink> : null}
          <NavLink to="/insights"><IconChart />{t("nav.charts")}</NavLink>
          <NavLink to="/inspections"><IconClipboard />{t("nav.inspections")}{counts.inspections ? <span className="cnt">{counts.inspections}</span> : null}</NavLink>
          <div className="section">{t("nav.more")}</div>
          <NavLink to="/scan"><IconQr />{t("nav.scan")}</NavLink>
          <NavLink to="/notifications"><IconBell />{t("nav.notifications")}{counts.unread ? <span className="cnt">{counts.unread}</span> : null}</NavLink>
          <NavLink to="/outbox"><IconInbox />{t("nav.outbox")}{sync.pending + sync.failed ? <span className="cnt">{sync.pending + sync.failed}</span> : null}</NavLink>
          <NavLink to="/settings"><IconSettings />{t("nav.settings")}</NavLink>
          <div className="user">
            <div className="sync"><span className={`dotc${!sync.online ? " off" : sync.failed ? " bad" : ""}`} />{!sync.online ? t("sync.offline") : sync.failed ? t("sync.failed", { count: sync.failed }) : sync.pending ? t("sync.waiting", { count: sync.pending }) : t("sync.allSynced")}</div>
            <b>{me?.name}</b>{me?.employeeCode} · v{APP_VERSION}
            <div style={{ marginTop: 8 }}><Button size="sm" variant="ghost" onClick={doLogout} style={{ color: "#c9d4de" }}><IconLogout size={16} /> {t("common.signOut")}</Button></div>
          </div>
        </nav>
      ) : null}
      <main>
        {!wide ? <TopBar /> : null}
        <Routes>
          <Route path="/" element={<RouteShell><Home /></RouteShell>} />
          <Route path="/permits/:id?" element={<RouteShell><Permits api={fieldApi} field/></RouteShell>} />
          <Route path="/toolbox/:id?" element={<RouteShell><Toolbox api={fieldApi}/></RouteShell>} />
          <Route path="/toolbox/attend/:token" element={<RouteShell><Toolbox api={fieldApi}/></RouteShell>} />
          <Route path="/emergency" element={<RouteShell><Emergency api={fieldApi}/></RouteShell>} />
          <Route path="/site-forms/:id?" element={<RouteShell><SiteForms api={fieldApi}/></RouteShell>} />
          <Route path="/shift-reports" element={<RouteShell><ShiftReports api={fieldApi}/></RouteShell>} />
          <Route path="/examinations/:id?" element={<RouteShell><Examinations api={fieldApi}/></RouteShell>} />
          <Route path="/fire/:id?" element={<RouteShell><Fire api={fieldApi}/></RouteShell>} />
          <Route path="/chemicals/:id?" element={<RouteShell><Chemicals api={fieldApi}/></RouteShell>} />
          <Route path="/spills/:id?" element={<RouteShell><Spills api={fieldApi}/></RouteShell>} />
          <Route path="/changes/:id?" element={<RouteShell><Changes api={fieldApi}/></RouteShell>} />
          <Route path="/water/:id?" element={<RouteShell><Water api={fieldApi}/></RouteShell>} />
          <Route path="/waste/:id?" element={<RouteShell><Waste api={fieldApi}/></RouteShell>} />
          <Route path="/trees/:id?" element={<RouteShell><Trees api={fieldApi}/></RouteShell>} />
          <Route path="/esg/:id?/:version?" element={<RouteShell><Esg api={fieldApi}/></RouteShell>} />
          <Route path="/emergency-plans/:id?" element={<RouteShell><EmergencyPlans api={fieldApi}/></RouteShell>} />
          <Route path="/drills/:id?" element={<RouteShell><Drills api={fieldApi}/></RouteShell>} />
          <Route path="/health-records/:view?/:id?/:site?" element={<RouteShell><Health api={fieldApi}/></RouteShell>} />
          <Route path="/due" element={<RouteShell><Due api={fieldApi}/></RouteShell>} />
          <Route path="/site-group" element={<RouteShell><SiteGroup api={fieldApi} field/></RouteShell>} />
          <Route path="/safety-audits/:id?" element={<RouteShell><SafetyAudits api={fieldApi} field/></RouteShell>} />
          <Route path="/overview" element={<RouteShell><Overview api={fieldApi} field/></RouteShell>} />
          <Route path="/environment" element={<RouteShell><Environment api={fieldApi}/></RouteShell>} />
          <Route path="/environment/plants/:id" element={<RouteShell><Environment api={fieldApi}/></RouteShell>} />
          <Route path="/environment/results/:id" element={<RouteShell><EnvResult api={fieldApi}/></RouteShell>} />
          <Route path="/environment/exceptions/:id" element={<RouteShell><EnvException api={fieldApi}/></RouteShell>} />
          <Route path="/environment/reports/:id" element={<RouteShell><EnvReport api={fieldApi}/></RouteShell>} />
          <Route path="/environment/consents/:id?" element={<RouteShell><Consents api={fieldApi}/></RouteShell>} />
          <Route path="/environment/renewals/:id" element={<RouteShell><Renewals api={fieldApi}/></RouteShell>} />
          <Route path="/audits" element={<RouteShell><Audits api={fieldApi}/></RouteShell>} />
          <Route path="/audits/findings/:id" element={<RouteShell><AuditFinding api={fieldApi}/></RouteShell>} />
          <Route path="/audits/:id" element={<RouteShell><Audits api={fieldApi}/></RouteShell>} />
          <Route path="/audits/:id/report/:revision" element={<RouteShell><AuditReport api={fieldApi}/></RouteShell>} />
          <Route path="/management-reviews/:id?" element={<RouteShell><Reviews api={fieldApi}/></RouteShell>} />
          <Route path="/standards/gap-reviews/:id" element={<RouteShell><GapReview api={fieldApi}/></RouteShell>} />
          <Route path="/standards" element={<RouteShell><Standards api={fieldApi}/></RouteShell>} />
          <Route path="/standards/controls/:id" element={<RouteShell><Standards api={fieldApi}/></RouteShell>} />
          <Route path="/investigations/:id?" element={<RouteShell><Investigations api={fieldApi}/></RouteShell>} />
          <Route path="/report" element={<RouteShell><QuickReport /></RouteShell>} />
          <Route path="/reports" element={<RouteShell><Reports /></RouteShell>} />
          <Route path="/o/:id" element={<RouteShell><ObservationDetail /></RouteShell>} />
          <Route path="/actions" element={<RouteShell><Actions /></RouteShell>} />
          <Route path="/a/:id" element={<RouteShell><ActionDetail /></RouteShell>} />
          <Route path="/inspections" element={<RouteShell><Inspections /></RouteShell>} />
          <Route path="/inspections/runs/:id" element={<RouteShell><RunRoute /></RouteShell>} />
          <Route path="/scan" element={<RouteShell><Scan /></RouteShell>} />
          <Route path="/scan/:token" element={<RouteShell><Scan /></RouteShell>} />
          <Route path="/outbox" element={<RouteShell><Outbox /></RouteShell>} />
          <Route path="/notifications" element={<RouteShell><Notifications /></RouteShell>} />
          <Route path="/settings" element={<RouteShell><Settings onLogout={doLogout} /></RouteShell>} />
          <Route path="/more" element={<RouteShell><More onLogout={doLogout} /></RouteShell>} />
          <Route path="/insights" element={<RouteShell><Insights /></RouteShell>} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="/raise" element={<Navigate to="/report" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        {!wide ? (
          <nav className="bottom-nav" aria-label={t("nav.main")}>
            {navItems.slice(0, 2).map((it) => <NavItem key={it.to} {...it} />)}
            <NavLink to="/report" aria-label={t("nav.report")} className={loc.pathname === "/report" ? "fab on" : "fab"}><IconPlus /></NavLink>
            {navItems.slice(2).map((it) => <NavItem key={it.to} {...it} />)}
          </nav>
        ) : null}
      </main>
      {help}
      {logoutBlocked !== null ? (
        <Sheet title={t("logout.blockedTitle")} onClose={() => setLogoutBlocked(null)} footer={
          <>
            <Button onClick={() => setLogoutBlocked(null)}>{t("common.cancel")}</Button>
            <Button variant="primary" loading={sync.syncing} onClick={async () => { await sync.syncNow(); const r = await logout(); if (r.blocked) setLogoutBlocked(r.pending); else setLogoutBlocked(null); }}>{t("sync.now")}</Button>
          </>
        }>
          <p>{t("logout.blockedBody", { count: logoutBlocked })}</p>
          {!sync.online ? <p className="small muted"><IconWifiOff size={14} /> {t("logout.blockedOffline")}</p> : null}
          <p className="small muted">{t("logout.keepHint")}</p>
          <Button size="sm" variant="ghost" onClick={() => { setLogoutBlocked(null); forceSignOutKeepData(); }}>{t("logout.lockInstead")}</Button>
        </Sheet>
      ) : null}
    </div>
  );
}

function NavItem({ to, icon, label, end, badge }: { to: string; icon: ReactNode; label: string; end?: boolean; badge?: number }) {
  return (
    <NavLink to={to} end={end}>
      {icon}
      <span>{label}</span>
      {badge ? <span className="badge" aria-label={String(badge)}>{badge > 99 ? "99+" : badge}</span> : null}
    </NavLink>
  );
}

function TopBar() {
  const { t } = useI18n();
  const loc = useLocation();
  const nav = useNavigate();
  const sync = useSync();
  const { data: notifications } = useNotifications();
  const unread = notifications.filter((n) => !n.readAt).length;
  const title = useMemo(() => {
    const p = loc.pathname;
    if (p === "/") return t("app.name");
    if (p.startsWith("/reports")) return t("nav.reports"); // before "/report", which it also starts with
    if (p.startsWith("/report")) return t("report.title");
    if (p.startsWith("/o/")) return t("obs.title");
    if (p.startsWith("/actions")) return t("nav.actions");
    if (p.startsWith("/a/")) return t("action.title");
    if (p.startsWith("/inspections")) return t("nav.inspections");
    if (p.startsWith("/scan")) return t("nav.scan");
    if (p.startsWith("/outbox")) return t("nav.outbox");
    if (p.startsWith("/notifications")) return t("nav.notifications");
    if (p.startsWith("/settings")) return t("nav.settings");
    if (p.startsWith("/insights")) return t("nav.charts");
    return t("nav.more");
  }, [loc.pathname, t]);
  return (
    <header className="topbar">
      <div className="brand grow"><span className="mark">SW</span><div style={{ minWidth: 0 }}><h1 className="truncate">{title}</h1></div></div>
      {!sync.online ? <span className="sub" title={t("sync.offline")}><IconWifiOff size={18} /></span> : null}
      <Button variant="ghost" icon onClick={() => nav("/scan")} aria-label={t("nav.scan")}><IconQr /></Button>
      <Button variant="ghost" icon onClick={() => nav("/notifications")} aria-label={t("nav.notifications")} style={{ position: "relative" }}>
        <IconBell />{unread ? <span className="badge">{unread > 99 ? "99+" : unread}</span> : null}
      </Button>
    </header>
  );
}

/** Android hardware back: close an open sheet, else go back, else leave the app (as the old SafeWorks app did). */
function useCapacitorBackButton() {
  const nav = useNavigate();
  const loc = useLocation();
  useEffect(() => {
    const cap = (window as { Capacitor?: { isNativePlatform?: () => boolean; Plugins?: { App?: { addListener: (ev: string, fn: (s: { canGoBack: boolean }) => void) => Promise<{ remove: () => void }> | { remove: () => void }; exitApp: () => void } } } }).Capacitor;
    const AppPlugin = cap?.isNativePlatform?.() ? cap.Plugins?.App : undefined;
    if (!AppPlugin) return;
    let handle: { remove: () => void } | null = null;
    const res = AppPlugin.addListener("backButton", ({ canGoBack }) => {
      if (document.querySelector(".sheet, .scrim")) { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); return; }
      if (loc.pathname !== "/" && (canGoBack || window.history.length > 1)) nav(-1);
      else if (loc.pathname !== "/") nav("/");
      else AppPlugin.exitApp();
    });
    Promise.resolve(res).then((h) => { handle = h; });
    return () => { handle?.remove(); };
  }, [nav, loc.pathname]);
}
