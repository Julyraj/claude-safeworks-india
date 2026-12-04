/* SafeWorks admin console — entry. React 18 + react-router (basename /admin), code-split routes. */
import React, { lazy, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "../shared/base.css";
import "./admin.css";
import { I18nProvider } from "../shared/i18n";
import { ErrorBoundary, ToastProvider, Skeleton } from "../shared/ui";
import adminEn from "../shared/i18n/admin.en.json";
import adminHi from "../shared/i18n/admin.hi.json";
import adminTa from "../shared/i18n/admin.ta.json";
import adminKn from "../shared/i18n/admin.kn.json";
import { AuthProvider, useAuth } from "./auth";
import { ScopeProvider } from "./scope";
import { AttentionProvider } from "./attention";
import { Shell } from "./shell";
import Login from "./pages/Login";

const packs = { en: adminEn, hi: adminHi, ta: adminTa, kn: adminKn };

import { api as adminApi } from "./api";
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
const HealthRecords = lazy(() => import("../shared/Health"));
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
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Attention = lazy(() => import("./pages/Attention"));
const Observations = lazy(() => import("./pages/Observations"));
const Actions = lazy(() => import("./pages/Actions"));
const Inspections = lazy(() => import("./pages/Inspections"));
const Sites = lazy(() => import("./pages/Sites"));
const Assets = lazy(() => import("./pages/Assets"));
const QrCodes = lazy(() => import("./pages/QrCodes"));
const People = lazy(() => import("./pages/People"));
const Users = lazy(() => import("./pages/Users"));
const Categories = lazy(() => import("./pages/Categories"));
const RiskMatrixPage = lazy(() => import("./pages/RiskMatrix"));
const DueDates = lazy(() => import("./pages/DueDates"));
const RuleSets = lazy(() => import("./pages/RuleSets"));
const Templates = lazy(() => import("./pages/Templates"));
const Languages = lazy(() => import("./pages/Languages"));
const AuditLog = lazy(() => import("./pages/AuditLog"));
const NotificationsLog = lazy(() => import("./pages/NotificationsLog"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Retention = lazy(() => import("./pages/Retention"));
const Settings = lazy(() => import("./pages/Settings"));
const Health = lazy(() => import("./pages/Health"));

function Gate() {
  const { stage } = useAuth();
  if (stage === "booting") return <div className="login-wrap"><div className="login-card"><Skeleton lines={4} /></div></div>;
  if (stage !== "ready") return <Login />;
  return (
    <ScopeProvider>
      <AttentionProvider>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Dashboard />} />
            <Route path="attention" element={<Attention />} />
            <Route path="permits/:id?" element={<Permits api={adminApi}/>} />
            <Route path="toolbox/:id?" element={<Toolbox api={adminApi}/>} />
            <Route path="toolbox/attend/:token" element={<Toolbox api={adminApi}/>} />
            <Route path="emergency" element={<Emergency api={adminApi}/>} />
            <Route path="site-forms/:id?" element={<SiteForms api={adminApi}/>} />
            <Route path="shift-reports" element={<ShiftReports api={adminApi} admin/>} />
            <Route path="examinations/:id?" element={<Examinations api={adminApi}/>} />
            <Route path="fire/:id?" element={<Fire api={adminApi}/>} />
            <Route path="chemicals/:id?" element={<Chemicals api={adminApi}/>} />
            <Route path="spills/:id?" element={<Spills api={adminApi}/>} />
            <Route path="changes/:id?" element={<Changes api={adminApi}/>} />
            <Route path="water/:id?" element={<Water api={adminApi}/>} />
            <Route path="waste/:id?" element={<Waste api={adminApi}/>} />
            <Route path="trees/:id?" element={<Trees api={adminApi}/>} />
            <Route path="esg/:id?/:version?" element={<Esg api={adminApi}/>} />
            <Route path="emergency-plans/:id?" element={<EmergencyPlans api={adminApi}/>} />
            <Route path="drills/:id?" element={<Drills api={adminApi}/>} />
            <Route path="health-records/:view?/:id?/:site?" element={<HealthRecords api={adminApi}/>} />
            <Route path="due" element={<Due api={adminApi}/>} />
            <Route path="site-group" element={<SiteGroup api={adminApi}/>} />
            <Route path="safety-audits/:id?" element={<SafetyAudits api={adminApi}/>} />
            <Route path="overview" element={<Overview api={adminApi}/>} />
            <Route path="environment" element={<Environment api={adminApi}/>} />
            <Route path="environment/plants/:id" element={<Environment api={adminApi}/>} />
            <Route path="environment/results/:id" element={<EnvResult api={adminApi}/>} />
            <Route path="environment/exceptions/:id" element={<EnvException api={adminApi}/>} />
            <Route path="environment/reports/:id" element={<EnvReport api={adminApi}/>} />
            <Route path="environment/consents/:id?" element={<Consents api={adminApi}/>} />
            <Route path="environment/renewals/:id" element={<Renewals api={adminApi}/>} />
            <Route path="audits" element={<Audits api={adminApi}/>} />
            <Route path="audits/findings/:id" element={<AuditFinding api={adminApi}/>} />
            <Route path="audits/:id" element={<Audits api={adminApi}/>} />
            <Route path="audits/:id/report/:revision" element={<AuditReport api={adminApi}/>} />
            <Route path="management-reviews/:id?" element={<Reviews api={adminApi}/>} />
            <Route path="standards/gap-reviews/:id" element={<GapReview api={adminApi}/>} />
            <Route path="standards" element={<Standards api={adminApi} admin/>} />
            <Route path="standards/controls/:id" element={<Standards api={adminApi} admin/>} />
            <Route path="investigations/:id?" element={<Investigations api={adminApi} admin/>} />
            <Route path="observations" element={<Observations />} />
            <Route path="observations/:id" element={<Observations />} />
            <Route path="actions" element={<Actions />} />
            <Route path="actions/:id" element={<Actions />} />
            <Route path="inspections" element={<Inspections />} />
            <Route path="inspections/:id" element={<Inspections />} />
            <Route path="sites" element={<Sites />} />
            <Route path="sites/new" element={<Sites />} />
            <Route path="sites/:id" element={<Sites />} />
            <Route path="sites/:id/:tab" element={<Sites />} />
            <Route path="equipment" element={<Assets />} />
            <Route path="qr" element={<QrCodes />} />
            <Route path="people" element={<People />} />
            <Route path="contractors" element={<People tab="contractors" />} />
            <Route path="departments" element={<People tab="departments" />} />
            <Route path="users" element={<Users />} />
            <Route path="users/:id" element={<Users />} />
            <Route path="categories" element={<Categories />} />
            <Route path="risk-matrix" element={<RiskMatrixPage />} />
            <Route path="due-dates" element={<DueDates />} />
            <Route path="rule-sets" element={<RuleSets />} />
            <Route path="templates" element={<Templates />} />
            <Route path="templates/:id" element={<Templates />} />
            <Route path="schedules" element={<Templates tab="schedules" />} />
            <Route path="languages" element={<Languages />} />
            <Route path="audit-log" element={<AuditLog />} />
            <Route path="notifications-log" element={<NotificationsLog />} />
            <Route path="privacy" element={<Privacy />} />
            <Route path="retention" element={<Retention />} />
            <Route path="settings" element={<Settings />} />
            <Route path="health" element={<Health />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </AttentionProvider>
    </ScopeProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <I18nProvider packs={packs}>
      <ToastProvider>
        <ErrorBoundary>
          <BrowserRouter basename="/admin">
            <AuthProvider>
              <Gate />
            </AuthProvider>
          </BrowserRouter>
        </ErrorBoundary>
      </ToastProvider>
    </I18nProvider>
  </StrictMode>,
);
