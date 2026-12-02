# Chemicals, safety data sheets, spills and management of change

Stage D item 4 on branch `feature/ehs-environment-ims` (2 December 2026). It delivers scenario E: a spill of an unknown
substance that reaches a drain, and a new chemical that cannot arrive before its reviews and approval.

Everything in the demo is synthetic. A spill report is not an emergency call: people raise the alarm and call the site
emergency number first, and the form says so in the user's language. The hazard classes are a fixed list of labels a
person ticks from the supplier's safety data sheet (SDS). The software does not classify chemicals, and it holds no
legal threshold, exposure limit or compatibility table: the site writes its own storage rules.

## Three registers

| Register | Page | Who sees it |
|---|---|---|
| **Chemicals and safety data sheets** | Field app → More, and the console | Everyone at the site sees approved chemicals, their hazards, where the stock is and the current approved SDS. Movement history, earlier SDS revisions and proposed chemicals are for supervisors, officers, verifiers, site heads and auditors |
| **Spills and releases** | Same | Anyone at the site can report. The reporter follows their own report; officers, verifiers, site heads and auditors see all of the site's records |
| **Change requests** | Same | The proposer, the named reviewers, and the same wider group |

## The chemical register

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Site safety officer | **Add a chemical already on site**: site code, name, CAS number, supplier, unit (kg or L), hazard classes | The chemical is in the register, with no stock and no SDS |
| 2 | Officer | **Record a new SDS revision**: the revision printed on the sheet, issue date, review date, the file | "Recorded, waiting for approval by a second person". Workers still see no SDS |
| 3 | Site head or HSE manager, not the recorder | **Approve this safety data sheet** | Workers can open it. Earlier revisions stay |
| 4 | Supervisor or storekeeper (action-owner role), officer | **Record** a receipt (area, quantity, container, batch, expiry), an issue or a transfer | Stock per area is the sum of the movements; nobody types a stock figure |
| 5 | Officer only | A **disposal** (with manifest number and receipt) or a **stock count correction** (with the reason) | Kept as movements of their own |

The site's **storage rules** are pairs of hazard classes that must not share a storage area, each with the site
procedure it comes from. An officer proposes a rule; a site head who did not write it approves it. From then on a
receipt or transfer into an area that already holds a chemical of the other class is refused, naming the rule and the
chemical.

Refused by the server: any movement while the chemical is unapproved or has no approved SDS; more out of an area than
is recorded there; a transfer without a destination; a repeated save (same client ID returns the first movement).

## A new chemical: management of change

A chemical that is new to the site comes in through a change request. The same request form serves new equipment, a
process change, a new contractor and a plant modification.

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Supervisor, storekeeper or officer | **Propose a change**: what and why, planned date, review date; for a chemical its identity, hazards and planned storage area; a named reviewer per topic | Case `SITE-MOC-YEAR-00001`. The chemical exists as "proposed": not in the workers' register, cannot be received. Reviewers are notified |
| 2 | Each named reviewer | Open the request and record **Acceptable**, **Acceptable with conditions** or **Not acceptable**, with what was checked | Only the named person can record their topic |
| 3 | Site head or HSE manager, not the proposer | **Approve** (every review recorded, none "not acceptable") or **Reject** | Approved: the chemical joins the register. Rejected: it is withdrawn |

A new chemical always has five reviews: **safety data sheet**, **storage and compatibility**, **competence and
training**, **emergency response** and **environmental conditions**. Permits and risk assessment are optional topics.
Other kinds of change need at least one review.

What the request does for the reviewers:

- The SDS review cannot be recorded until an SDS for the chemical is recorded and approved by a second person.
- If the planned area already holds a chemical the site's storage rules keep apart, the request shows it, and
  "Acceptable" for storage is refused. The reviewer records a condition (another area) or "Not acceptable".
- It lists the site's confirmed consent conditions, approved permit procedures, recorded competencies and the current
  emergency instructions, so each reviewer checks against the site's own records.

Approval does not switch off the storage rule: a receipt into the wrong area is still refused at the store.

## A spill, step by step

| Step | Who | Where | What they do | Result |
|---|---|---|---|---|
| 1 | Anyone at the site | More → **Spills and releases** → Report | Area, what they see, the chemical if known, when, about how much, where it went (bund, drain, soil, water), which drain, what was done at once | Case `SITE-SPL-YEAR-00001`. Officers and site heads are notified at once |
| 2 | Officer | The record → **Identify and link** | Pick the chemical from the register; link the investigation by its case number | The reporter's own words stay. The record links to the chemical page with its SDS |
| 3 | Officer | **Samples**, **Clean-up waste** | Where and when a sample was taken and of what; what waste the clean-up produced and where it is stored | Each waits: the sample for its result, the waste for its disposal receipt |
| 4 | Officer | **Investigation**, **Corrective actions** | The cause; actions in the shared action register | Owners complete actions with evidence; a verifier verifies them |
| 5 | Officer | Sample **result** (with the laboratory report), waste **disposal** (date, facility, manifest number, receipt) | | The open list shows how much waste still has no receipt |
| 6 | Verifier or site head who neither reported nor investigated | **Close spill record** | Say what was checked | Closed. An officer can reopen it with a reason |

Closure is refused until the record is investigated, every sample has its result, all clean-up waste has its disposal
receipt, and there is at least one action with every action verified.

## Rules the server enforces

- Site scope: a chemical, spill or change request of another site answers 404.
- Separation: SDS recorder ≠ approver; rule author ≠ approver; proposer ≠ decider; reporter and investigator ≠ closer.
  Auditors cannot write.
- Stale tabs: spill and change steps carry the revision they were made against; an old one is refused (409).
- Documents (SDS, laboratory report, disposal receipt) are PDF, JPEG or PNG up to 4 MB, stored with their SHA-256.
  Workers open the approved SDS; the other documents are for the wider group.
- Each register exports as CSV for the wider group, and the export is written to the audit trail.
- Spills and change requests can be linked as evidence to a management-system control by case number.

## Not built yet

- Stock limits per area, minimum stock, and alerts before a batch expires or an SDS review falls due (both dates are
  recorded and shown).
- Container labels and QR codes that open the chemical page.
- Spill reporting from the offline queue. It needs a connection, because other people act on it at once.
- Linking a spill sample to the monitoring results of a treatment plant.
- The waste register and manifests as records of their own (scenario H); spill waste is recorded on the spill.

## Open decisions for the owner

- Who at a pilot site approves an SDS and a storage rule (today: site head or HSE manager).
- Whether the storekeeper should be a role of its own (today: the action-owner role records receipts and issues).
- The site's real storage procedure and its hazard-class pairs.
- Whether "release" should cover gas releases with their own fields.
