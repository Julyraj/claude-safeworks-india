# Company hierarchy, site group, permit approvers, safety audits and dashboards

Branch `feature/ehs-environment-ims` (4 December 2026, migrations 019–021). This changes how the existing product
works for a company with a head office, construction sites and industrial plants. Everything in the demo is synthetic.

## Who is who

| In the company | Role in SafeWorks | Sees | Can do |
|---|---|---|---|
| Worker, employee, supervisor | Worker / employee (`reporter`), Responsible person (`action_owner`) | Their own reports and the actions given to them | Report a hazard, fill a permit form, close their own action |
| Safety officer of a site or plant (often 4–5) | Safety officer (`site_safety_officer`) | Everything at their location | Approve reports, name the person, department and due date, approve closures, approve and stop permits, fill checklists, audit when assigned |
| Site in-charge (construction) / Department in-charge (plant) | `site_incharge` | The site group, the site's audits and dashboard | Give the first permit approval where named; stop work with a reason |
| Site manager (construction) / Department head (plant) | `department_head` | The same | The same |
| Head of the whole plant or project | Plant head / Project head (`site_head`) | Everything at their location | Name the permit approvers; may always give the first permit approval; stop work. Does not approve the closure of an action |
| Head-office safety officer | `ho_safety_officer` | Every site, like the EHS Head, with reporter names | Nothing: read only |
| EHS Head | `hse_manager` | Every site | Everything a safety officer can, at any site; assign and review safety audits; set the rules |
| CEO | `ceo` | Every site, without reporter names | Nothing: read only |
| The person who sets the system up for the company | Main administrator (`admin`) | Every site and plant | Create sites and plants, set the planned number of employees, name the site administrators, add or edit anyone, company settings. No safety decision |
| The person who keeps one site's or plant's people up to date | Site administrator (`site_admin`) | Their own site or plant only | Add and edit its people, logins and roles, its locations, equipment and QR codes. Nothing at another site, no company settings, no safety decision |

One account can hold several roles at one site. The read-only rule is enforced in one place on the server: an account
whose roles are all read-only (CEO, head-office safety officer, auditor) is refused on every request that changes a
record, whatever the screen shows. Its own sign-in, language and notification settings still work.

Roles are given under **Users** in the console. A person's department is set under **People**.

## Administrators: one for the company, one for each site

- **The main administrator** creates each site or plant with its locations and its planned number of employees, and
  names its site administrator on the site's page (**Sites → the site → People and access**). The list of sites shows,
  for each one, the employees added against the number planned, the locations and the site administrator.
- **A site administrator** sees one site. Under **Users** they create logins and give the roles of that site (worker,
  responsible person, safety officer, in-charge, department head, plant head). Under **People** they keep the workers
  without a login. They cannot name another administrator, give a company-wide role, or change their own roles.
- **Nobody at one site sees another site's people.** Lists show the people who hold a role at the reader's own sites,
  and of each person only the roles held there. Only the EHS Head, the CEO, the head-office safety officer, an auditor
  and the main administrator read every site.
- **A manager who works at three sites** has one account and is added at each site by that site's administrator:
  **Users → Add existing person**, with the manager's exact employee code or email. The administrator is told only
  that the person works elsewhere too, never where.
- **An account that opens more than one site belongs to the main administrator.** A site administrator can change or
  remove that person's roles at their own site, and cannot reset the password, the second sign-in step, the name or
  the status: a reset would open the other site. An account wholly inside one site is that site administrator's.
- A site administrator signs in with a second step wherever the main administrator must, and every change they make
  is in the audit log of their site.

## Observations: report → safety officer → site group → closure

1. A worker, employee or supervisor reports a hazard from their own site or plant (as before, also offline and by QR).
2. Only the safety officers of the **same location** see it. One of them approves it (**Accept and assign**) and names
   the **responsible person**, the **department responsible** and the **due date**. The department is the person's own
   unless the officer chooses another.
3. At that moment it is **posted to the site group** (More → **Site group**): the in-charges, the department heads or
   site manager, the plant or project head, and the safety team. Workers outside the group do not see it. Everyone in
   a plant's group sees the whole plant and can narrow the list to one department; the list marks "my department".
4. The responsible person closes the action with a note and an after-photo. The group sees it as **Waiting for the
   safety officer**.
5. A safety officer approves the closure (not the responsible person, and not the old Verifier role). The post moves to
   **Closed** and the group is told.

The group reads; it does not approve. The reporter's name is not shown to the group.

**Where a point came from.** A safety officer's own point carries a tag and a comment: **General observation**,
**Safety walk** or **Safety checklist** (with the checklist's number when posted from one). Workers' reports are always
general; the server refuses the other tags from anyone who is not a safety officer of that site.

## Checklists and inspections: safety officers only

PPE, machinery, vehicle and every other checklist is started and filled by a safety officer (or the plant or project
head, or the EHS Head). Others can read the ones done at their site. From a checklist the officer presses **Post an
observation point from this checklist**; the point goes through the same route as any observation and is tagged with
the checklist. The server refuses a checklist started by anyone else.

## Permits: head of the location first, then the safety officer

**Set-up.** When a site or plant is set up, the plant or project head (or the EHS Head, or an administrator) names who
gives the first approval: console → Sites → the site → **Permit approvers**, or the same block on the Work permits page.

- Construction site: the site in-charge or site manager, for the whole site.
- Plant: a department head (or in-charge) for each department. An approver named for "the whole plant" covers every
  department.
- The plant or project head may always give this approval.

**Flow.** The worker or supervisor fills the permit form and submits it. It waits for the named approver of the
requester's department (or the whole-site approver). After that approval it reaches the safety officer. After the
safety officer's approval the work can be accepted and started. The permit shows the approval order and who it is
waiting for; each person is told when it is their turn.

**Stopping work.** A safety officer, the named approver or the plant or project head can **suspend** running work or
**cancel** a permit that has not started. A reason is required; the reason and the person's name are on the permit's
timeline and the requester and crew are told.

Where no approver is named for a location, permits go straight to the safety officer and the page says so.

## Safety audits (separate from observations, and from the ISO-style internal audits)

More → **Safety audits**.

1. The **EHS Head** assigns an audit: the site or plant, the date, a title, what to look at, and the safety officer who
   audits (from any site). The auditor and the site's head and safety officers are told.
2. From the audit date onward the **auditor** records points on the phone: what, where, risk, recommendation, photo.
   Only points of this audit; they are not in the observation list. The site knows an audit is planned but does not
   see the points.
3. The auditor **sends** the audit to the EHS Head with a short summary.
4. The EHS Head **reviews it once**: corrects wording, drops a point with a reason, or returns the audit to the
   auditor. Then names a responsible person and a due date for every point and **shares it with the site**.
5. The shared audit is the site's **audit group** page: the plant or project head, safety officers, in-charges,
   department heads and each responsible person see the points, who has each one and by when.
6. Each point is an action in the normal register (source "Safety audit"): reminders, the after-photo and the safety
   officer's approval of the closure work as for an observation. The auditor is not given their own points. When the
   last point is closed the audit closes itself.

The audit report is a CSV file or the printed page.

## Dashboards

One screen with two faces (console menu and More on the phone):

- **Site dashboard** — for the people of one site or plant (safety officers, in-charges, department heads, plant or
  project head): observation points, safety walk points, checklist points, permits, checklists and inspections, and
  safety audits.
- **EHS Head dashboard** — the same for every site and plant with a by-site table, for the EHS Head, the head-office
  safety officers and the CEO.

Filters: one day, a week, a month or chosen dates; site; location (after choosing a site); safety officer; open or
closed. Reports: **Print / Save as PDF** prints what is on the screen with the period and filters in the heading;
five CSV files (observations, permits, checklists, audit list, audit points) hold every row of the period. Each
download is rate-limited and written to the audit log.

Charts: over each list sits one bar split into its parts, with the count of each beside its name — observation points
(new, open, overdue, waiting for closure approval, closed), permits (waiting for approval, approved, at work, stopped,
finished), checklists and inspections (in progress, failed, done) and audit points (open, closed). On the EHS Head
dashboard the table of sites has one bar a site (overdue, open, closed observations). The colours mean the same
everywhere: grey not started, blue open or in progress, amber waiting for approval, red overdue, stopped or failed,
green closed. The tables stay underneath and the charts print with the page.

In-charges and department heads see on the dashboard only the observations already posted to the site group.

## Try it (demo users; KA1 is a construction site, KA2 a factory)

| Step | Sign in as | Do | Result |
|---|---|---|---|
| 1 | `WORKER-KA2-1` (phone) | Report a hazard | Case number |
| 2 | `DH-KA2` (phone) | More → Site group | The report is not there |
| 3 | `SO-KA2` | Reports → the case → Triage → Accept and assign: owner `OWN-KA2-3`, department MAINT, a due date | Posted |
| 4 | `DH-KA2` | Site group | The post with the person, MAINT and the date; filter by department |
| 5 | `OWN-KA2-3` | Actions → complete with an after-photo | Group shows "Waiting for the safety officer" |
| 6 | `SO-KA2` | Actions → verify | Group shows it under Closed |
| 7 | `SH-KA1` (console) | Sites → KA1 → Permit approvers | `SI-KA1` is named for the whole site |
| 8 | `OWN-KA1-1`, then `SI-KA1`, then `SO-KA1` | Submit a permit; in-charge authorises; officer authorises | Approval order on the permit; work can start |
| 9 | `SI-KA1` | The running permit → reason → Suspend work | Reason and name on the timeline |
| 10 | `HSE01` (console) | Safety audits → assign KA1 to `SO-KA2` for today | Audit number |
| 11 | `SO-KA2` (phone) | Safety audits → the audit → record points → Send | With the EHS Head |
| 12 | `HSE01` | The audit → person and due date for each point → Share with the site | `SI-KA1` sees the points |
| 13 | `SH-KA1`, `HSE01`, `CEO01` | Site dashboard / EHS Head dashboard | Counts, lists, CSV, print |

The browser test `portal/e2e/hierarchy.cjs` runs all of this.

To try the administrators: `ADMIN01` is the main administrator; every demo site has a site administrator
`SADM-<site>` (for example `SADM-KA1`). Both ask for an authenticator code after the password.
`portal/e2e/site-admin.cjs` runs the story of a new plant, its administrator and a manager shared by two sites.

## Limits to know

- The planned number of employees is shown beside the number added; it does not stop anyone being added.
- Departments, contractors, categories, templates, rule sets and settings are company-wide and stay with the main
  administrator and the EHS Head. A site administrator reads the site's safety records and cannot act on them.
- The head-office safety officer and auditors still read every site, as before. The owner asked that only the EHS Head
  and the CEO see across sites; whether these two roles keep their view is an open question in `DECISIONS.md`.
- A person whose every role has been removed keeps an account that opens no site; the main administrator deactivates it.

- "PDF" is the browser's Save as PDF on the printed page. The server writes CSV only; no PDF library was added.
- The closure of an action is approved by safety officers only: a safety officer of the location or the EHS Head, and
  never the person who owns or completed the work. The plant or project head and the separate **Verifier** role from
  earlier versions no longer approve it; both still read the records. A location with one safety officer who is also
  the responsible person for an action needs the EHS Head to approve that closure.
- A spill, a drill or an environmental exception is closed by a safety officer or the plant or project head who did
  not report, investigate or coordinate it (the demo has a second officer, `SO2-<site>`). The head's part in these
  three registers stays as it is (owner decision, 4 December 2026).
- The first permit approval applies only where approvers are named. A plant permit from a requester with no department
  goes to the whole-plant approver or the plant head.
- The dashboard lists show the first 500 rows of each kind; the CSV files hold up to 2,000.
- Site group and dashboards need a connection. Reporting still works offline.
- The product is in English only for now (owner decision, 4 December 2026). Hindi, Tamil and Kannada texts for these
  screens and notifications exist, checked mechanically and not by a native reviewer, and are parked behind the
  `LANGUAGES` setting (see `DECISIONS.md`).
