# Emergency plans, contacts and drills

Stage D item 7 on branch `feature/ehs-environment-ims` (3 December 2026). It covers the brief's "approved emergency
plans, site contacts, evacuation drills, attendance and accountability, findings, actions and verified closure".

Everything in the demo is synthetic. In an emergency people raise the alarm and follow the person in charge; these
pages say so at the top and are for preparing and reviewing, not for use during the event. The software holds no
legal drill frequency: the site decides how often each plan is exercised, and each plan shows when it was last
exercised.

The short **Emergency instructions** shown on report forms (already in the pilot) stay as they are. Plans, contacts
and drills are separate records.

| Register | Page | Who sees it |
|---|---|---|
| **Emergency plans and contacts** | Field app → More, and the console | Everyone at the site sees the approved plan revision and the approved contact list. Earlier revisions and anything waiting for approval are for officers, site heads and auditors |
| **Emergency drills** | Same | Everyone at the site sees each drill, its date and status, and whether they themselves are on its attendance list. The names, the people not accounted for, the findings and the review are for the coordinator, supervisors, officers, verifiers, site heads and auditors |

## Plans and contacts

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Site safety officer | **Add an emergency plan**: code, title, kind of emergency, what to do, who does what, assembly point, procedure reference, review date, the document | Revision 1, "waiting for approval". The site does not see it |
| 2 | Site head or HSE manager, not the author | **Approve the latest revision** | Everyone at the site can open the plan and its document |
| 3 | Officer | **Record a new revision** | The approved revision stays in force until the new one is approved |
| 4 | Officer | **Update the contact list**: one line per contact with role, name, phone and whether on site or an outside service | "Waiting for approval". The site still sees the earlier list |
| 5 | Site head or HSE manager, not the author | **Approve this contact list** | The whole list replaces the earlier one; each number is a tap-to-call link |

## A drill, step by step

| Step | Who | Where | What they do | Result |
|---|---|---|---|---|
| 1 | Officer | Emergency drills → Plan a drill | The approved plan to exercise, kind of drill, what will be simulated, planned time, areas (or the whole site), the coordinator | Case `SITE-DRL-YEAR-00001`. It records the plan revision exercised. The coordinator is notified |
| 2 | Coordinator or officer | The drill → **Record the drill** | Alarm and all-clear times, people expected, people accounted for, minutes to complete the headcount, where the expected number came from, what happened, who took part (people with a login are ticked; visitors and contract workers are written in) | "Held". If fewer were accounted for than expected, the record is refused until it says who was missing and how each was found |
| 3 | Coordinator or officer | **Add a finding** | A gap, or something that worked well | Listed with a number |
| 4 | Officer | The gap → **Assign action** | Owner, title, risk band | A corrective action in the shared action register, shown as `CASE / 1`. The owner completes it with evidence; a verifier verifies it there |
| 5 | Coordinator or officer | **Complete the review** | What the debrief concluded | "Reviewed". No more findings |
| 6 | Verifier or site head who did not coordinate or record the drill | **Close the drill record** | What was checked | "Closed" |

The attendance list can be corrected with a reason until the drill is closed; the audit trail keeps the count before
and after. A planned drill can be cancelled by an officer with a reason. A planned drill whose time has passed is
marked in the list.

## Rules the server enforces

- Site scope: a plan or drill of another site answers 404.
- Separation: plan author ≠ approver; contact-list author ≠ approver; drill coordinator and recorder ≠ closer.
  Auditors cannot write.
- A drill can only be planned against a plan that has an approved revision.
- People accounted for cannot exceed people expected; a shortfall needs its explanation.
- At least one finding before the review; a corrective action only on a gap.
- Closure needs the review, at least one corrective action for every gap, and every action verified.
- Stale tabs: each drill step carries the revision it was made against; an old one is refused (409).
- A repeated save with the same client ID returns the first drill or action.
- The drill register exports as CSV without names; the export is written to the audit trail.
- A held drill can be linked as evidence to a management-system control by its case number.

## Not built yet

- A drill calendar with a site-approved frequency per plan, and reminders before a planned drill or a plan's review date.
- Acknowledgement of a plan by each worker, and training records linked to roles in the plan.
- Attendance by scanning a QR code at the assembly point; attendance from the offline queue.
- Emergency equipment checks (spill kits, first-aid boxes, eyewash) as records of their own; fire equipment already
  has its register (`FIRE.md`).
- Reopening a closed drill.

## Open decisions for the owner

- How often each plan is exercised at a pilot site, and who coordinates drills.
- Whether workers should see the findings of a drill they took part in.
- Whether the contact list may hold personal mobile numbers, and who keeps it current.
