# What is due, and reminders

Stage D item 9 on branch `feature/ehs-environment-ims` (3 December 2026). It adds one list of everything due soon
or overdue across the registers built in this pilot, and a daily job that reminds the people responsible.

Everything in the demo is synthetic. Every number on this page is when the organisation wants to be reminded. None
is a legal deadline, and the screen says so. A reminder does not replace the register: it points at it.

## The due list

**What is due** (field app → More, and the console) is worked out from the registers each time it is opened. Nothing
on it is ticked off by hand. An item leaves the list when the work is recorded where it belongs: the receipt on the
dispatch, the reading on the meter, the examination in the person's file.

| Kind | Due date comes from | Who is reminded | Default: starts / repeats while overdue |
|---|---|---|---|
| Approval expiring | The expiry date of the latest confirmed revision | The approval's responsible person and the site's officers | 60 days before / every 14 days |
| Renewal to submit | The renewal's own submit-by date, while it is being prepared | The renewal's responsible person; officers once it is late | 14 / 7 |
| Renewal step | Each open step's due date | The renewal's responsible person; officers once it is late | 7 / 7 |
| Safety data sheet review | The review date of the approved SDS | Officers | 30 / 30 |
| Emergency plan review | The review date of the approved revision | Officers | 30 / 30 |
| Planned drill | The planned date of a drill not yet recorded | The coordinator; officers once it is late | 3 / 3 |
| Fire system to restore | The expected restoration date of an open impairment | The person responsible for restoring it and officers | on the day / daily |
| Waste dispatch without a receipt | The dispatch date plus the days allowed | Officers | 15 days allowed / every 7 days |
| Water meter without a reading | The last entry on a register meter plus the days allowed | Officers | 7 days allowed / every 7 days |
| Health examination | The next due date, or the enrolment date if never examined | The site's health custodians | 30 / 14 |
| Your health examination | The same | The person concerned | 14 / 30 |

Who sees what:

- Everyone sees the items they themselves are reminded of, under **For you**.
- Officers, site heads, HSE managers and auditors also see the other items of their sites, under **At your sites**.
- Health examinations are shown only to the person and to the health custodian. They never appear on an officer's,
  site head's or auditor's list, and the person's reminder names the programme and nothing else.

## Reminders

A job runs each morning (06:00 local time). For each item it tells each person **once when it comes due and once
when it becomes overdue**, and again while it stays overdue if the rule repeats. What was sent is recorded, so a
second run on the same day, or a restart of the server, tells nobody twice. The reminder arrives as an in-app
notification in the person's own language and counts towards the existing daily push limit.

An HSE manager can press **Send today's reminders now** instead of waiting for the morning.

## Rules

The **Reminder rules** on the same page list every kind with its lead time, repeat interval and whether it is on.
An HSE manager changes them for the whole organisation; each change is written to the audit trail with the values
before and after, and the row shows the default beside a changed value. Officers and auditors can read the rules.

## Rules the server enforces

- Site scope: the due list of another site answers 404.
- Health privacy as above, in the list and in the notifications.
- Only an HSE manager changes a rule or sends reminders by hand. Auditors cannot write.
- A person who is no longer active is skipped.

## Not built yet

- Reminders for registers that already had their own: action due dates, inspections, permits and investigation
  clocks keep their existing notifications and are not repeated here.
- Rules per site (today they are per organisation), escalation to a named manager, and email digests of the due list.
- Expiry of chemical batches, competency expiry and equipment examination due dates on this list (each is visible
  in its own register).
- A calendar view.

## Open decisions for the owner

- The lead times a pilot site wants, and whether site heads should be reminded as well as officers.
- Whether supervisors should be reminded of meter readings (today: officers).
- Whether any of these dates corresponds to a legal deadline at a pilot site. That needs a named legal reviewer and
  would then be recorded on the approval's own condition, not here.
