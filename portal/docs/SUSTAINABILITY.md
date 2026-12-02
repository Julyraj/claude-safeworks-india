# Water balance, waste register, tree register and ESG figures

Stage D item 5 on branch `feature/ehs-environment-ims` (2 December 2026). It delivers scenario H: tree deaths and
replacements reconcile with closing stock without raising the original batch's survival, and an ESG reviewer traces a
water figure to its readings, approves the period and retrieves both the approved figure and a later restatement.

Everything in the demo is synthetic. The software holds no legal limit, emission factor or carbon estimate. A
framework mapping on a metric (for example to BRSR) is a text label and stays unverified until a named reviewer
confirms it.

One principle runs through all four registers: **totals are never typed**. A volume, a stock or a survival rate is
added up from its entries each time it is shown, so a late or corrected entry changes the figure by itself and every
figure can be traced to its entries. Only an approved ESG period keeps a frozen copy.

| Register | Page | Who sees it |
|---|---|---|
| **Water meters and balance** | Field app → More, and the console | Supervisors, officers, verifiers, site heads and auditors of the site |
| **Waste register** | Same | The same group |
| **Tree register** | Same | Everyone at the site sees the trees and their history. Stock, survival and exports are for the wider group |
| **ESG figures** | Same | Officers, site heads and auditors; the period's named reviewer and each metric's owner for their periods |

## Water meters and balance

A meter is a point on the site: a borewell, a purchased supply, harvested rainwater, a consumption point (fresh or
recycled), a discharge point or a storage tank. An officer adds meters; supervisors and officers enter readings.

| Kind of meter | What is entered | How the volume is worked out |
|---|---|---|
| Register meter | The number on the register | The difference from the reading before it |
| Volume per entry | Each delivery or measured volume, with its challan or invoice number | The volume itself |
| Storage tank | The volume held on a day | Closing minus opening for the period |

Rules the server enforces:

- A register meter starts from a **starting reading**. A new, replaced or reset meter gets a new one, with the reason.
- A reading lower than the one before it is refused, unless the meter has a **rollover** value (the register returns
  to zero after it). Then the volume across the rollover is counted and labelled.
- An **estimate** carries its reason and stays labelled. After an estimate the meter needs a starting reading again,
  so the gap is never counted twice.
- A wrong entry is **voided** by an officer with a reason. It stays on the record; nothing is edited or deleted.
- An entry dated before today is marked **entered late**. It still counts from its own date.
- A meter is **taken out of use** on its last day, after its final reading. Later periods leave it out.

The **balance** for any period shows fresh water withdrawn by source, recycled water reused (from the treatment
plants' daily volumes), total water used, metered fresh and recycled consumption, volume sent to treatment,
discharge, change in storage, and the fresh water that no consumption meter or storage change explains. Recycled
water is shown beside fresh withdrawal and never added into it. A register meter counts in full only when it has a
reading on the last day of the period; otherwise the balance is marked **incomplete** and names the meter.

## Waste register

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Officer | **Add a waste stream**: code, name, category, unit, storage area, authorisation reference | The stream is listed with nothing in storage |
| 2 | Supervisor or officer | **Record waste generated**: date, quantity, where it came from | "In storage" rises. More cannot be dispatched than is recorded |
| 3 | Officer | **Dispatch**: date, quantity, transporter, vehicle, receiving facility, route, manifest number, the manifest copy | Case `SITE-WST-YEAR-00001`, "waiting for the receipt", with the days since dispatch |
| 4 | Officer | **Record the receipt**: date, quantity received, the facility's receipt | Same quantity: settled. A different quantity needs an explanation and is "received with a difference" |
| 5 | Site head or HSE manager, not the dispatcher | **Accept the difference** | Settled |

The list flags every dispatch without a receipt and every difference not yet accepted. Clean-up waste from a spill
is recorded on the spill record (`CHEMICALS.md`); it is not copied here.

## Tree register

A **batch** is one planting drive, or the stock that was already there. Every tree has a tag, species, area, exact
place, the day it was planted or first counted, condition, responsible team and an optional photo. An officer adds
trees one by one or many at once (one line per tree; a list with a tag already in use or an unknown area code is
refused whole, with the lines to correct).

| Event | Who | Effect |
|---|---|---|
| Inspection, watering, maintenance, damage, disease | Supervisor or officer | History; an inspection updates the condition |
| Moved within the site | Officer | New area; the tag and the history stay |
| Died | Officer | Leaves the stock on that day; stays in its batch as a loss |
| Removal | Officer asks with the reason; a site head who did not ask approves; the officer records the removal | Leaves the stock only after approval |
| Moved off site | Officer | Leaves the stock |
| Replacement | Officer, on a dead or removed tree | A new tree with its own tag in the **replacement batch** of its year, pointing back to the tree it replaces. One per lost tree |

**Stock and survival** for a period: opening stock, plus planted, replacements and existing trees registered, minus
died, removed and moved off site, equals closing stock. Survival is shown per batch as of the last day: trees of the
batch still alive, out of the trees planted in it. A replacement is counted in stock and in its own batch, and is
shown beside the batch it replaces a loss in, but never in that batch's survival.

## ESG figures

| Step | Who | What they do | Result |
|---|---|---|---|
| 1 | Officer | **Add a metric**: code, name, pillar, unit, definition, reporting boundary, calculation method, owner, where the figure comes from, an optional framework mapping | The metric is part of every new period |
| 2 | Officer | **Open a reporting period** that has ended and name its reviewer | Case `SITE-ESG-YEAR-00001` with one empty figure per metric. The reviewer is notified |
| 3 | Each metric's owner (or an officer) | **Add up again from the records** for a computed figure; for an entered figure give the number, whether it is measured, estimated, zero or missing, and its source | The figure shows its value, its quality and the entries it comes from |
| 4 | The named reviewer, not the person who entered the figure | Open **Where this figure comes from**, follow an entry to its register, then record "agrees with its source" or return it with what to correct | Reviewed, or back with the owner |
| 5 | Site head or HSE manager who neither entered nor reviewed a figure | **Approve the period** | Version 1: a frozen copy with every figure, its definition, its source entries, who entered and who reviewed |
| 6 | Officer | **Start a restatement** with the reason, after the records changed | The approved version stays. Changed figures need a fresh review |
| 7 | Site head | **Approve the restatement** | Version 2. Every version stays retrievable and printable |

Figures added up from the records today: fresh water withdrawn, water reused, water discharged, waste generated and
dispatched (kg), survival of planting batches, and environmental exceedance cases.

What the server enforces:

- A figure is **missing**, with no number, when its sources are incomplete: a meter without a closing reading, a
  plant day marked missing, or no records of that kind. The page names what is missing.
- A dispatch total is an **estimate** until every load has its receipt.
- An entered figure needs a source reference or document; an estimated or missing one needs its reason.
- After approval nothing can be entered. If the records behind an approved figure change, the page shows the approved
  value and what the records now add up to, and an officer can start a restatement.
- A restatement that changes no figure is refused.
- A metric that is no longer reported is retired; earlier periods keep its figures.

## Rules across all four

- Site scope: a record of another site answers 404.
- Separation: dispatcher ≠ accepter of a difference; removal asker ≠ approver; figure owner ≠ reviewer ≠ approver.
  Auditors cannot write.
- Stale tabs: manifest and ESG steps carry the revision they were made against; an old one is refused (409).
- A repeated save with the same client ID returns the first record.
- Each register exports as CSV for the wider group, and the export is written to the audit trail.
- Waste manifests and approved ESG periods can be linked as evidence to a management-system control by case number.

## Not built yet

- A site map with drains, tanks, borewells and outfalls; QR tags on trees and meters.
- Energy, fuel and emission metrics with emission-factor source, geography, year and version; carbon estimates.
- Social metrics added up from the records (injuries, hours worked, training coverage). They can be entered with a
  source today.
- Small-group suppression, multi-site roll-up and reviewed framework mappings.
- Import of meter readings or invoices from a file; reminders for a missing closing reading or receipt.
- Water, waste and tree entries from the offline queue.

## Open decisions for the owner

- Who reads meters and who looks after trees at a pilot site (today: the action-owner role and officers).
- Whether a period needs a reading exactly on its last day, or within a tolerance the site approves.
- Which metrics a pilot site reports, their definitions, and who reviews any framework mapping.
- Whether the ESG reviewer becomes a role of its own (today: any site user named on the period).
