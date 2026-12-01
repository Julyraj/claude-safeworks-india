# 1. SafeWorks — the basics

## 1.1 The problem it solves

On an Indian construction site or factory, hazards are everywhere: a missing scaffold guardrail, a damaged cable, a worker without a harness. Today most of this is noticed and forgotten, or written on paper that nobody follows up. The law (OSH Code 2020, the Factories and BOCW rules still used in Tamil Nadu and Karnataka) expects records, inspections, accident reporting with deadlines, and proof that problems were fixed.

SafeWorks makes the **report → fix → verify** loop fast enough that people actually do it, and keeps the evidence the law and the company need.

## 1.2 The two products

| | SafeWorks India (library) | SafeWorks Portal |
|---|---|---|
| What | A reference: rules, procedures, checklists, talks, documents, tools | A workflow system: observations, actions, inspections, dashboards |
| Who | Anyone; a safety officer on any site in India | One company's sites, with logins and roles |
| Needs internet? | No (fully offline after first load) | Works offline on the phone; syncs when there is signal |
| Form | One web page (PWA) + Android APK; also served inside the portal at `/library/` | Web app for phones (PWA) + Android APK + no-login QR form + admin console for laptops |
| Content | 23 industries, 181 task packs, 123 regulations, 396 official documents, 117 procedures, 107 checklists, 96 toolbox talks, first aid, glossary, forms, deadlines | The company's own data: sites, areas, people, reports, actions, inspections |

## 1.3 A day with SafeWorks (a story)

Meet five people on **site TN1**, a building site near Chennai.

- **Kavya**, a contract worker. She sees a damaged power cable lying in water near the batching plant. She opens SafeWorks on her phone — or scans the QR poster on the wall, which needs no login — taps **Unsafe condition**, takes a photo, and taps **Submit**. Thirty seconds. There is no signal under the slab, so the phone keeps the report and sends it later. She can tick **Report anonymously** if she prefers; then nobody, not even the admin, can see it was her.
- **Ravi**, the site safety officer. His **Triage** inbox shows Kavya's report, critical ones first. He taps one cell on a 5×5 grid (how likely × how bad), SafeWorks suggests the category, the responsible contractor and the owner, and sets the due date from the risk band (an *extreme* item is due in 72 hours, a *low* one in 90 days). He taps **Assign**. If it is extreme, the site head gets a stop-work alert he must acknowledge.
- **Murugan**, the electrical supervisor, is the **action owner**. He gets the action, fixes the cable, takes an **after-photo** and writes what he did. Without the photo, SafeWorks refuses to let him complete it.
- **Priya**, the **verifier**, walks over, compares the before and after photos side by side and marks it **Effective**. If she said *Not effective*, it would go back to Murugan with a new due date. Murugan cannot verify his own work; the server refuses.
- The report shows **Closed**, and Kavya gets a notice telling her what was done. If she reported anonymously, she still sees the closure in her own "My reports" — the app proves it is hers without anyone else being able to.

Meanwhile **Arjun**, the admin, set the site up in three steps (name it, pick the industry "Building construction", create) — that gave the site its areas, categories, checklists and QR posters to print. **Meenakshi**, the HSE manager, watches the dashboard across all five sites and approves new checklist templates (she cannot approve one she wrote herself).

Every click above is recorded in a tamper-evident log, and every reminder (owner at T-7, T-3, due day; escalation to the officer and site head the day after; to the HSE manager three days after) is sent automatically.

## 1.4 The main screens

**Field app (phone, `/`)** — Home ("Needs you now" cards), Report (one screen), My reports, Actions (mine / to verify), Triage (officers), Inspections (run a checklist, scan equipment QR), Outbox (what is waiting to sync), Notifications, Settings (language, privacy notice).

**QR form (`/q/<token>`)** — no login; language first; the same one-screen report; a status link with a secret so the reporter can check progress.

**Admin console (laptop, `/admin/`)** — Dashboard and "Attention" board, registers of observations/actions/inspections, Sites (3-step wizard) and areas, equipment, QR codes and posters, people and contractors, users and roles, categories, risk matrix, due dates and reminders, rule sets (legal packs), checklist templates (builder with phone preview), schedules, language packs, audit log with chain check, privacy, retention, settings, health.

**Library (`/library/` or the GitHub Pages site)** — Home with industry tiles → Industry hub → Task pack (rules → procedure → live checklist → permit → toolbox talk → documents); command palette search; risk-matrix calculator; deadline calculator; checklist runner; SOS; permit builder; incident navigator.

## 1.5 Words used (glossary)

| Word | Meaning here |
|---|---|
| Observation / report | One hazard or good practice someone reported: type (good practice, unsafe act, unsafe condition, near miss), categories, photos, description |
| Triage | The officer's decision on a report: accept and assign, fixed on the spot, return with a question, reviewed/no action, merge into a duplicate, discard, escalate to incident |
| Risk band | Low / Moderate / High / Extreme from likelihood × severity on the 5×5 matrix |
| Action | A corrective task with one owner, a due date from the band, an after-photo and an independent verification |
| Verifier | Someone who is neither the owner nor the completer and confirms the fix worked |
| Inspection / run | Filling a versioned checklist template; a failed item must raise an action before submit |
| Outbox | The phone's queue of things not yet sent to the server |
| Case number | `TN1-OBS-2026-00042` = site code, type (OBS/ACT/INS), year, sequence; the phone shows "Pending number" until the server assigns it |
| Site scope | Each user only sees the sites they have a role at; anything else answers "not found" |
| Rule set | A pack of legal deadlines and forms for a state and site type (e.g. `TN_FACTORY_LEGACY`), with a status label saying how well verified it is |
| Industry profile | One of 23 industries; sets a site's default categories, checklists, areas and library links |
| Status label | "Verified (primary)", "Verified (secondary)", "Draft rule", "Unverified", "design default" … shown next to every configurable legal or numeric value |
| DPDP | India's Digital Personal Data Protection Act 2023 and its 2025 Rules — why phones are encrypted, notices shown, retention tracked |
| PWA | A website that installs like an app and works offline |
| APK | The Android install file built automatically by GitHub |
