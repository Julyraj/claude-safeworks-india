"""What is due across the registers, and the daily reminders that follow from it.

`collect` reads the registers and returns one item per thing that is due soon or overdue, with the people to tell.
Nothing about "due" is stored: change a date in a register and the list changes with it. `send` notifies each
person once per stage (soon, then overdue), and again while overdue if the rule says so.

A lead time here is how early the organisation wants to be reminded. It is never a legal deadline.
Health examinations keep their privacy: the person is told a programme is due, the custodian is told who; nobody else.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import db
from .notify import notify, users_with_roles

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
# kind -> (days before the due date to start reminding, days between reminders while overdue, counted from an event)
DEFAULTS = {
    "consent_expiry": (60, 14, False),
    "renewal_submit": (14, 7, False),
    "renewal_step": (7, 7, False),
    "sds_review": (30, 30, False),
    "plan_review": (30, 30, False),
    "drill_planned": (3, 3, False),
    "fire_restore": (0, 1, False),
    "waste_receipt": (15, 7, True),     # days after dispatch without a receipt
    "meter_reading": (7, 7, True),      # days without an entry on a register meter
    "health_exam": (30, 14, False),
    "health_exam_self": (14, 30, False),
}
PRIVATE = {"health_exam", "health_exam_self"}   # shown to their recipients only


async def rules(conn, org_id: str) -> dict[str, dict]:
    saved = {r["kind"]: r for r in await db.q("select kind,lead_days,repeat_days,enabled from reminder_rules where org_id=$1", [org_id], conn)}
    out = {}
    for kind, (lead, repeat, waits) in DEFAULTS.items():
        r = saved.get(kind)
        out[kind] = {"kind": kind, "lead_days": r["lead_days"] if r else lead, "repeat_days": r["repeat_days"] if r else repeat,
                     "enabled": r["enabled"] if r else True, "waits": waits, "default_lead_days": lead, "default_repeat_days": repeat}
    return out


async def collect(conn, org_id: str, today: date, sites: list[str] | None = None) -> list[dict]:
    """Everything due soon or overdue in the organisation (or the given sites), most overdue first."""
    rule = await rules(conn, org_id)
    scope = "and x.site_id=any($2::uuid[])" if sites is not None else "and ($2::uuid[] is null or true)"
    args = [org_id, sites]
    officers: dict[str, list[str]] = {}
    custodians: dict[str, list[str]] = {}

    async def officers_of(site_id: str) -> list[str]:
        if site_id not in officers:
            officers[site_id] = await users_with_roles(conn, site_id, ["site_safety_officer"], org_id)
        return officers[site_id]

    async def custodians_of(site_id: str) -> list[str]:
        if site_id not in custodians:
            custodians[site_id] = [r["user_id"] for r in await db.q("select user_id from health_custodians where site_id=$1 and ended_at is null", [site_id], conn)]
        return custodians[site_id]

    items: list[dict] = []

    async def add(kind: str, row: dict, due_on: date, label: str, link: str, people: list, late_people: list | None = None) -> None:
        r = rule[kind]
        if not r["enabled"] or due_on is None:
            return
        if r["waits"]:
            due_on = due_on + timedelta(days=r["lead_days"])
        days = (due_on - today).days
        stage = "overdue" if days < 0 else "soon" if days <= (0 if r["waits"] else r["lead_days"]) else None
        if not stage:
            return
        tell = list(people) + (list(late_people or []) if stage == "overdue" else [])
        items.append({"kind": kind, "site_id": row["site_id"], "site_code": row["site_code"], "record_id": row["id"], "label": label, "due_on": due_on, "days": days,
                      "stage": stage, "link": link, "recipients": [u for u in dict.fromkeys(tell) if u]})

    for x in await db.q(
            f"""select distinct on (x.series_id) x.id,x.site_id,s.code as site_code,x.reference_no,x.expires_on,x.responsible_user_id
                  from regulatory_instruments x join sites s on s.id=x.site_id where x.org_id=$1 and x.confirmed_at is not null {scope}
                 order by x.series_id,x.revision desc""", args, conn):
        await add("consent_expiry", x, x["expires_on"], x["reference_no"], f"/environment/consents/{x['id']}", [x["responsible_user_id"], *await officers_of(x["site_id"])])
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.case_no,x.submit_by,x.responsible_user_id from instrument_renewals x join sites s on s.id=x.site_id
                 where x.org_id=$1 and x.status='preparing' {scope}""", args, conn):
        await add("renewal_submit", x, x["submit_by"], x["case_no"], f"/environment/renewals/{x['id']}", [x["responsible_user_id"]], await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select m.id,x.site_id,s.code as site_code,x.id as renewal_id,x.case_no,m.title,m.due_on,x.responsible_user_id from renewal_milestones m
                  join instrument_renewals x on x.id=m.renewal_id join sites s on s.id=x.site_id
                 where x.org_id=$1 and m.done_at is null and x.status in ('preparing','submitted','acknowledged') {scope}""", args, conn):
        await add("renewal_step", x, x["due_on"], f"{x['case_no']} · {x['title']}", f"/environment/renewals/{x['renewal_id']}", [x["responsible_user_id"]], await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.code,x.name,
                       (select d.review_due from chemical_sds d where d.chemical_id=x.id and d.approved_at is not null order by d.revision desc limit 1) as review_due
                  from chemicals x join sites s on s.id=x.site_id where x.org_id=$1 and x.status='approved' {scope}""", args, conn):
        await add("sds_review", x, x["review_due"], f"{x['code']} · {x['name']}", f"/chemicals/{x['id']}", await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.code,x.title,
                       (select d.review_due from emergency_plan_revisions d where d.plan_id=x.id and d.approved_at is not null order by d.revision desc limit 1) as review_due
                  from emergency_plans x join sites s on s.id=x.site_id where x.org_id=$1 and x.status='active' {scope}""", args, conn):
        await add("plan_review", x, x["review_due"], f"{x['code']} · {x['title']}", f"/emergency-plans/{x['id']}", await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.case_no,(x.planned_at at time zone '{db.TZ.key}')::date as planned_on,x.coordinator_user_id
                  from drills x join sites s on s.id=x.site_id where x.org_id=$1 and x.status='planned' {scope}""", args, conn):
        await add("drill_planned", x, x["planned_on"], x["case_no"], f"/drills/{x['id']}", [x["coordinator_user_id"]], await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.case_no,x.system,(x.expected_restore_at at time zone '{db.TZ.key}')::date as expected_on,x.responsible_user_id
                  from fire_impairments x join sites s on s.id=x.site_id
                 where x.org_id=$1 and x.status in ('reported','authorised') and x.expected_restore_at is not null {scope}""", args, conn):
        await add("fire_restore", x, x["expected_on"], f"{x['case_no']} · {x['system']}", f"/fire/{x['id']}", [x["responsible_user_id"], *await officers_of(x["site_id"])])
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.case_no,x.dispatched_on,x.stream_id,x.facility from waste_manifests x join sites s on s.id=x.site_id
                 where x.org_id=$1 and x.status='dispatched' {scope}""", args, conn):
        await add("waste_receipt", x, x["dispatched_on"], f"{x['case_no']} · {x['facility']}", f"/waste/{x['stream_id']}", await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select x.id,x.site_id,s.code as site_code,x.code,x.name,
                       coalesce((select max(r.reading_on) from water_readings r where r.meter_id=x.id and r.voided_at is null),
                                (x.created_at at time zone '{db.TZ.key}')::date) as last_on
                  from water_meters x join sites s on s.id=x.site_id where x.org_id=$1 and x.status='active' and x.kind='totaliser' {scope}""", args, conn):
        await add("meter_reading", x, x["last_on"], f"{x['code']} · {x['name']}", f"/water/{x['id']}", await officers_of(x["site_id"]))
    for x in await db.q(
            f"""select n.id,x.site_id,s.code as site_code,x.code,x.name as programme,n.user_id,{NAME} as person,
                       coalesce((select e.next_due from health_exams e where e.programme_id=x.id and e.user_id=n.user_id and e.superseded_by is null
                                  order by e.exam_on desc,e.recorded_at desc limit 1),n.enrolled_on) as due_on
                  from health_enrolments n join health_programmes x on x.id=n.programme_id join sites s on s.id=x.site_id
                  join users u on u.id=n.user_id left join people p on p.id=u.person_id
                 where x.org_id=$1 and n.ended_on is null and x.status='approved' {scope}""", args, conn):
        await add("health_exam", x, x["due_on"], f"{x['person']} · {x['code']}", f"/health-records/person/{x['user_id']}/{x['site_id']}", await custodians_of(x["site_id"]))
        await add("health_exam_self", x, x["due_on"], x["programme"], "/health-records", [x["user_id"]])
    return sorted(items, key=lambda i: (i["days"], i["kind"], i["label"]))


async def send(conn, org_id: str, today: date) -> int:
    """Tell each person once per stage, and again while overdue when the rule repeats. Returns how many notifications went out."""
    rule, sent = await rules(conn, org_id), 0
    for item in await collect(conn, org_id, today):
        repeat = rule[item["kind"]]["repeat_days"]
        for user_id in item["recipients"]:
            prior = await db.one("select id,last_sent_on from reminders_sent where kind=$1 and record_id=$2 and user_id=$3 and stage=$4 and due_on=$5",
                                 [item["kind"], item["record_id"], user_id, item["stage"], item["due_on"]], conn)
            if prior and not (item["stage"] == "overdue" and repeat and (today - prior["last_sent_on"]).days >= repeat):
                continue
            made = await notify(conn, org_id=org_id, recipients=[user_id], event_type="register_reminder", record_type=item["kind"], record_id=item["record_id"],
                                key=f"rem_{item['kind']}_{item['stage']}", params={"label": item["label"], "on": item["due_on"].isoformat(), "site": item["site_code"]},
                                link=item["link"])
            if not made:
                continue  # the person is no longer active
            if prior:
                await conn.execute("update reminders_sent set last_sent_on=$2,sent_count=sent_count+1 where id=$1", prior["id"], today)
            else:
                await conn.execute(
                    "insert into reminders_sent(org_id,kind,record_id,user_id,stage,due_on,first_sent_on,last_sent_on) values($1,$2,$3,$4,$5,$6,$7,$7)",
                    org_id, item["kind"], item["record_id"], user_id, item["stage"], item["due_on"], today)
            sent += 1
    return sent


async def reminders_job(conn) -> None:
    today = db.to_date(db.local_date())
    for org in await db.q("select id from organisations", [], conn):
        await send(conn, org["id"], today)
