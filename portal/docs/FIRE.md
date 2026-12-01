# Fire equipment and fire-system impairments

Stage D item 1 on branch `feature/ehs-environment-ims` (2 December 2026). It completes scenario F: a fire impairment
blocks a hot-work job under the site's approved permit rule.

Everything in the demo is synthetic. In a fire or other emergency, people raise the alarm and call the site emergency
number first. This register records the outage and controls permits; it does not replace the site's fire procedure.

## Two registers

**Fire equipment** is part of the existing equipment register. The console's Equipment page now offers hydrant, hose
reel, fire alarm, smoke or heat detector, sprinkler system, fire pump, emergency light, fire exit and assembly point,
next to fire extinguisher. Inspection intervals, service history and certificates use *Equipment examinations*
exactly as for a crane or a ladder: a site head approves the interval, an officer records each examination with its
certificate, earlier certificates stay. *Fire systems and impairments* shows the fire items with availability, last
inspection and next due date, and exports them.

**Impairments** record that a fire system is out of service for some areas or the whole site.

## An impairment, step by step

| Step | Who | Where | What they do | Result |
|---|---|---|---|---|
| 1 | Site safety officer | Field app → More → **Fire systems and impairments** → Report an impairment (or the console) | System affected, planned or found, start time, expected return, areas left without protection (or whole site), fire equipment out of service, reason, **interim measures**, the person responsible for restoring it | Case `SITE-FIR-YEAR-00001`. Ticked equipment becomes "Out of service". The site's officers and heads, the responsible person and the supervisors of affected jobs are notified at once |
| 2 | Everyone at the site | Same page; supervisors also see a warning at the top of **Work permits** | Read what is out and the interim measures | Workers see the impairment; only planners, supervisors, verifiers, officers and auditors see which jobs it touches |
| 3 | Site head or HSE manager, not the reporter | The impairment → **Authorise interim measures** | Say what was checked | Status "interim measures authorised". The block on work stays |
| 4 | Site safety officer | The impairment → **Restoration test** | What was tested, the result, the test record (PDF or photo) | Status "tested, waiting for return to service". The block stays |
| 5 | Site head or HSE manager, not the tester | The impairment → **Return to service** | Say what was checked | Status "returned to service". Equipment this impairment took out goes back to "In service". Blocked work can now be authorised |

## How it blocks work

The block is a site decision, written into the approved permit procedure: in *Work permits → Site procedures*, the
officer ticks **Block this work while a fire system is impaired in its area** when proposing a category (hot work, for
example), and a different site head approves it. For permits of such a category:

- **Authorise**, **start** and **accept a shift handover** are refused while any open impairment covers the job's
  area or the whole site. The refusal names the impairment and is shown in the user's language.
- A job that is already running is listed on the impairment for its supervisor and the officer. Suspending it is their
  act under the site procedure; the software does not stop running work by itself.
- A suspended job needs revalidation, a fresh authorisation and a fresh start, each of which is checked again on the
  server. A stale browser tab cannot restart it.
- A category whose approved rule does not tick the box is listed as "not blocked by its permit rule" and proceeds.

## Rules the server enforces

- Site scope: an impairment of another site answers 404.
- Separation: reporter ≠ authoriser of the interim measures; tester ≠ authoriser of the return. Auditors cannot write.
- Stale tabs: each step carries the revision it was made against; an old one is refused (409).
- A repeated report with the same client ID returns the first case.
- Equipment already out of service for another reason keeps that reason and is not put back by this impairment.

## Not built yet

- Emergency plans, drills with attendance and findings, and the fire-watch roster as records of their own (drills are
  a configurable Site form today).
- Automatic reminders when the expected restoration time passes.
- Impairment reporting from the offline queue. It needs a connection, because other people act on it at once.

## Open decisions for the owner

1. Whether running hot work should be **suspended automatically** when an impairment opens. Today the supervisor and
   officer are notified and decide.
2. Which permit categories at the pilot site carry the fire-impairment block, and the site's interim-measure rules
   (fire watch, extra extinguishers, notifying the insurer or fire service).
3. Kannada, Tamil and Hindi wording in `fire.<lang>.json` is a draft for site review.
