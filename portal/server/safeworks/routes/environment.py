"""STP and ETP operation: shift logs, daily volumes, monitoring results, exceptions and the monthly plant report.

A result is recorded by an operator or officer, validated by a different officer, and only then judged against the
confirmed regulatory condition in force on its sampling date. An exceedance, a missed sample or an abnormal event
opens an exception routed to the plant's named owner. The original result is never changed: a resample is a second
result linked to the first, and closing the exception is an independent review by someone who neither owns nor
investigated it. Physical plant operation stays under the site's approved procedures.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..config import config
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import GROUP_ROLES, OVERSIGHT_ROLES, AuthUser, require_officer, require_writer
from ..schemas import ActionDraft, In, Str200, Str2000, UuidStr
from ..workflow import actions
from ..workflow.common import get_site, user_has_site
from .incidents import PRIVATE
from .regulatory import effective_condition

router = APIRouter(prefix="/api/v1/environment")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
STREAMS = ("inlet", "outlet", "reuse", "discharge")
PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


# ---------------------------------------------------------------- request bodies
class Point(In):
    code: str = Field(pattern=r"^[A-Z0-9-]{1,12}$")
    name: Str200 = Field(min_length=1)
    stage: Literal["inlet", "treatment", "outlet", "reuse", "sludge", "other"]


class Plant(In):
    site_id: UuidStr
    kind: Literal["stp", "etp"]
    code: str = Field(pattern=r"^[A-Z0-9-]{2,12}$")
    name: Str200 = Field(min_length=1)
    design_capacity_kld: Decimal = Field(gt=0)
    owner_user_id: UuidStr
    points: list[Point] = Field(min_length=1, max_length=40)


class Operators(In):
    user_ids: list[UuidStr] = Field(max_length=100)


class PlanItem(In):
    key: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    point_code: str = Field(pattern=r"^[A-Z0-9-]{1,12}$")
    parameter: Str200 = Field(min_length=1)
    unit: Str200 = Field(min_length=1)
    source: Literal["operator", "instrument", "laboratory"]
    frequency: Literal["shift", "daily", "weekly", "monthly", "as_required"]
    condition_series_id: UuidStr | None = None
    condition_no: Str200 = ""
    control_id: UuidStr | None = None


class Plan(In):
    previous_revision: int = Field(ge=0)
    procedure_ref: Str200 = Field(min_length=1)
    items: list[PlanItem] = Field(min_length=1, max_length=120)


class ShiftLog(In):
    client_id: UuidStr
    log_date: date
    shift: Str200 = Field(min_length=1, max_length=20)
    operating_hours: Decimal = Field(ge=0, le=24)
    downtime_minutes: int = Field(default=0, ge=0, le=1440)
    downtime_reason: Str2000 = ""
    maintenance: Str2000 = ""
    sludge_generated_kg: Decimal | None = Field(default=None, ge=0)
    sludge_disposed_kg: Decimal | None = Field(default=None, ge=0)
    sludge_disposal_ref: Str200 = ""
    handover_notes: Str2000 = ""
    unresolved_issues: Str2000 = ""


class Flow(In):
    flow_date: date
    stream: Literal["inlet", "outlet", "reuse", "discharge"]
    qualifier: Literal["measured", "estimated", "missing"]
    volume_kl: Decimal | None = Field(default=None, ge=0)
    note: Str2000 = ""


class Result(In):
    client_id: UuidStr
    item_key: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    sampled_at: datetime
    qualifier: Literal["measured", "estimated", "below_detection", "missing"]
    value: Decimal | None = None
    detection_limit: Decimal | None = None
    source: Literal["operator", "instrument", "laboratory"] | None = None
    sample_id: Str200 = ""
    collector: Str200 = ""
    custody: Str2000 = ""
    method: Str200 = ""
    laboratory: Str200 = ""
    report: EvidenceFile | None = None
    instrument_ref: Str200 = ""
    calibration_ref: Str200 = ""
    note: Str2000 = ""
    resample_of: UuidStr | None = None


class Validation(In):
    decision: Literal["validated", "rejected"]
    note: Str2000 = ""


class Raise(In):
    kind: Literal["bypass", "abnormal_discharge", "equipment_failure"]
    summary: Str2000 = Field(min_length=1)
    detected_at: datetime


class Revision(In):
    revision: int = Field(ge=1)


class Investigation(Revision):
    cause: Str2000 = Field(min_length=1)
    containment: Str2000 = Field(min_length=1)


class ExceptionAction(Revision):
    action: ActionDraft


class Decision(Revision):
    note: Str2000 = Field(min_length=1)


class Submit(In):
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    previous_revision: int = Field(ge=0)


# ---------------------------------------------------------------- access
READ_ROLES = {"verifier", "site_safety_officer", "site_head", "hse_manager"} | OVERSIGHT_ROLES | GROUP_ROLES


def view_sites(user: AuthUser) -> list[str]:
    """Sites whose plants the caller may read. Verifiers are included: they carry out the independent closure review."""
    return [s for s in user.sites_in_scope() if user.roles_at(s) & READ_ROLES]


async def plant_at(conn, user: AuthUser, pid: str, lock: bool = False) -> dict:
    row = await db.one(
        "select t.*,s.code as site_code from treatment_plants t join sites s on s.id=t.site_id where t.id=$1 and t.org_id=$2"
        + (" for update of t" if lock else ""),
        [uuid_param(pid), user.org_id],
        conn,
    )
    if not row:
        raise not_found()
    row["operator"] = bool(
        await db._db(conn).fetchval("select 1 from plant_operators where plant_id=$1 and user_id=$2", row["id"], user.id)
    )
    if row["site_id"] not in view_sites(user) and not (row["operator"] and user.in_scope(row["site_id"])):
        raise not_found()
    return row


def can_operate(user: AuthUser, plant: dict) -> bool:
    return not user.is_read_only and (plant["operator"] or user.is_officer_plus(plant["site_id"]))


def require_operate(user: AuthUser, plant: dict) -> None:
    require_writer(user)
    if not can_operate(user, plant):
        raise forbidden()


async def my_plants(conn, user: AuthUser, site_id: str | None = None) -> list[str]:
    """Plants the caller may read: every plant of the sites they supervise or audit, plus plants they operate."""
    site_id = uuid_param(site_id) if site_id else None
    rows = await db.q(
        """select t.id from treatment_plants t where t.org_id=$1 and ($4::uuid is null or t.site_id=$4) and (t.site_id=any($2::uuid[])
              or (t.site_id=any($5::uuid[]) and exists(select 1 from plant_operators o where o.plant_id=t.id and o.user_id=$3)))""",
        [user.org_id, view_sites(user), user.id, site_id, user.sites_in_scope()],
        conn,
    )
    return [r["id"] for r in rows]


async def current_plan(conn, plant_id: str) -> dict | None:
    return await db.one(
        "select * from monitoring_plans where plant_id=$1 and approved_at is not null order by revision desc limit 1", [plant_id], conn
    )


def local_day(d: datetime) -> date:
    return d.astimezone(db.TZ).date()


def num(v):
    return None if v is None else float(v)


# ---------------------------------------------------------------- evaluation
async def limit_for(conn, plant: dict, item: dict, sampled_at: datetime) -> dict:
    """The limit source for one plan item on a sampling date, with the reason when there is none."""
    control = None
    if item.get("controlId"):
        control = await db.one(
            """select k.id,k.clause_ref,k.process,st.code as standard,e.edition,e.amendment from ims_controls k
                 join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id where k.id=$1""",
            [item["controlId"]],
            conn,
        )
    out: dict = {"control": control, "condition": None, "reason": ""}
    if not item.get("conditionSeriesId"):
        out["reason"] = "no_condition"
        return out
    cond = await effective_condition(conn, plant["site_id"], item["conditionSeriesId"], item["conditionNo"], local_day(sampled_at))
    if not cond:
        out["reason"] = "no_effective_condition"
        return out
    out["condition"] = {
        "instrumentId": cond["instrument_id"], "revision": cond["revision"], "kind": cond["kind"], "authority": cond["authority"],
        "referenceNo": cond["reference_no"], "conditionNo": cond["condition_no"], "summary": cond["summary"],
        "limitMin": num(cond["limit_min"]), "limitMax": num(cond["limit_max"]), "unit": cond["unit"],
        "effectiveFrom": cond["effective_from"].isoformat(), "expiresOn": cond["expires_on"].isoformat() if cond["expires_on"] else None,
    }
    if cond["unit"].strip().lower() != item["unit"].strip().lower():
        out["reason"] = "unit_mismatch"
    return out


def evaluate(result: dict, limit: dict) -> str:
    cond = limit["condition"]
    if result["qualifier"] == "missing" or not cond or limit["reason"]:
        return "not_evaluated"
    lo, hi = cond["limitMin"], cond["limitMax"]
    if lo is None and hi is None:
        return "not_evaluated"
    if result["qualifier"] == "below_detection":
        dl = float(result["detection_limit"])
        if hi is not None and dl > hi:
            return "not_evaluated"  # the method cannot show compliance with this limit
        if lo is not None:
            return "exceeded" if dl <= lo else "not_evaluated"
        return "within"
    v = float(result["value"])
    return "within" if (lo is None or v >= lo) and (hi is None or v <= hi) else "exceeded"


def limit_text(limit: dict | None) -> str:
    cond = (limit or {}).get("condition")
    if not cond:
        return ""
    lo, hi = cond["limitMin"], cond["limitMax"]
    rng = f"{lo:g}–{hi:g}" if lo is not None and hi is not None else (f"≤ {hi:g}" if hi is not None else (f"≥ {lo:g}" if lo is not None else ""))
    return f"{rng} {cond['unit']} · {cond['referenceNo']} rev {cond['revision']} · {cond['conditionNo']}".strip()


def value_text(r: dict) -> str:
    if r["qualifier"] == "missing":
        return "missing"
    if r["qualifier"] == "below_detection":
        return f"< {float(r['detection_limit']):g} {r['unit']}"
    return f"{float(r['value']):g} {r['unit']}" + (" (estimated)" if r["qualifier"] == "estimated" else "")


async def link_evidence(conn, control_id: str | None, site_id: str, record_type: str, record_id: str, label: str, on: date) -> None:
    if control_id:
        await conn.execute(
            """insert into evidence_links(control_id,site_id,record_type,record_id,label,record_date,origin)
               select $1,$2,$3,$4,$5,$6,'automatic' where exists(select 1 from ims_controls where id=$1 and site_id=$2)
               on conflict do nothing""",
            control_id, site_id, record_type, record_id, label, on,
        )


async def open_exception(conn, actor: AuthUser | None, plant: dict, kind: str, summary: str, detected_at: datetime,
                         result_id: str | None = None, missed_key: str | None = None, control_id: str | None = None) -> dict:
    case_no = await next_case_no(conn, plant["site_code"], "env", detected_at)
    row = await db.one(
        """insert into env_exceptions(org_id,site_id,plant_id,case_no,kind,result_id,missed_key,detected_at,summary,owner_user_id,created_by)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id,case_no""",
        [plant["org_id"], plant["site_id"], plant["id"], case_no, kind, result_id, missed_key, detected_at, summary,
         plant["owner_user_id"], actor.id if actor else None],
        conn,
    )
    await conn.execute(
        "insert into env_exception_events(exception_id,kind,actor_id,body) values($1,'opened',$2,$3)", row["id"], actor.id if actor else None, summary
    )
    await audit(conn, org_id=plant["org_id"], actor=actor, actor_role="" if actor else "scheduler", action="create", site_id=plant["site_id"],
                record_type="env_exception", record_id=row["id"], changes={"caseNo": case_no, "kind": kind, "resultId": result_id, "missedKey": missed_key})
    await notify(conn, org_id=plant["org_id"], recipients=[plant["owner_user_id"]], event_type="env_exception", record_type="env_exception",
                 record_id=row["id"], key="env_exception", params={"caseNo": case_no, "plant": plant["code"], "summary": summary[:200]},
                 link=f"/environment/exceptions/{row['id']}")
    await link_evidence(conn, control_id, plant["site_id"], "env_exception", row["id"], case_no, local_day(detected_at))
    return row


# ---------------------------------------------------------------- plants and their set-up
@router.get("/plants")
async def plants(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    ids = await my_plants(None, user, siteId)
    rows = await db.q(
        f"""select t.id,t.site_id,s.code as site_code,t.kind,t.code,t.name,t.design_capacity_kld,t.active,{NAME} as owner,
                   (select count(*) from env_exceptions x where x.plant_id=t.id and x.status<>'closed')::int as open_exceptions,
                   (select count(*) from env_results r where r.plant_id=t.id and r.status='recorded')::int as awaiting_validation,
                   (select max(revision) from monitoring_plans m where m.plant_id=t.id and m.approved_at is not null) as plan_revision
              from treatment_plants t join sites s on s.id=t.site_id join users u on u.id=t.owner_user_id left join people p on p.id=u.person_id
             where t.id=any($1::uuid[]) order by s.code,t.code""",
        [ids],
    )
    return JSON({"plants": rows, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    """What an officer needs to register a plant or edit a plan at one site: people, confirmed conditions, controls."""
    site_id = uuid_param(site_id)
    require_officer(user, site_id)
    people = await db.q(
        f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
             where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
               and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
        [user.org_id, site_id],
    )
    conditions = await db.q(
        """select distinct on (i.series_id,c.condition_no) i.series_id,i.reference_no,i.revision,c.condition_no,c.summary,c.parameter,
                  c.unit,c.limit_min,c.limit_max from regulatory_instruments i join instrument_conditions c on c.instrument_id=i.id
            where i.site_id=$1 and i.confirmed_at is not null order by i.series_id,c.condition_no,i.revision desc""",
        [site_id],
    )
    controls = await db.q(
        """select k.id,k.clause_ref,k.process,st.code as standard,e.edition from ims_controls k join standard_editions e on e.id=k.edition_id
             join standards st on st.id=e.standard_id where k.site_id=$1 and k.active order by st.code,k.clause_ref""",
        [site_id],
    )
    return JSON({"people": people, "conditions": conditions, "controls": controls}, headers=PRIVATE)


@router.post("/plants")
async def create_plant(body: Plant, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    if len({p.code for p in body.points}) != len(body.points):
        raise bad_request("Each sampling point needs its own code.")
    async with db.tx() as c:
        if not await user_has_site(c, body.owner_user_id, body.site_id):
            raise bad_request("Choose a plant owner at this site.")
        if await c.fetchval("select 1 from treatment_plants where site_id=$1 and code=$2", body.site_id, body.code):
            raise conflict("A plant with this code already exists at the site.")
        row = await db.one(
            """insert into treatment_plants(org_id,site_id,kind,code,name,design_capacity_kld,owner_user_id,created_by)
               values($1,$2,$3,$4,$5,$6,$7,$8) returning id""",
            [user.org_id, body.site_id, body.kind, body.code, body.name, body.design_capacity_kld, body.owner_user_id, user.id],
            c,
        )
        for p in body.points:
            await c.execute("insert into sampling_points(plant_id,code,name,stage) values($1,$2,$3,$4)", row["id"], p.code, p.name, p.stage)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="treatment_plant", record_id=row["id"],
                    changes={"code": body.code, "kind": body.kind, "capacityKld": body.design_capacity_kld, "points": [p.code for p in body.points]})
        return JSON(row, headers=PRIVATE)


@router.get("/plants/{pid}")
async def plant(pid: str, user: AuthUser = Depends(require_user())):
    row = await plant_at(None, user, pid)
    row["points"] = await db.q("select code,name,stage from sampling_points where plant_id=$1 order by code", [row["id"]])
    row["operators"] = await db.q(
        f"""select u.id,{NAME} as name from plant_operators o join users u on u.id=o.user_id left join people p on p.id=u.person_id
             where o.plant_id=$1 order by name""",
        [row["id"]],
    )
    row["plan"] = await current_plan(None, row["id"])
    proposed = await db.one("select * from monitoring_plans where plant_id=$1 order by revision desc limit 1", [row["id"]])
    row["proposed"] = proposed if proposed and not proposed["approved_at"] else None
    row["planRevision"] = proposed["revision"] if proposed else 0
    row["canOperate"] = can_operate(user, row)
    row["canConfigure"] = user.is_officer_plus(row["site_id"])
    row["canApprove"] = bool(row["proposed"]) and user.is_site_head(row["site_id"]) and row["proposed"]["author_id"] != user.id
    row["today"] = db.local_date()
    return JSON(row, headers=PRIVATE)


@router.post("/plants/{pid}/operators")
async def set_operators(pid: str, body: Operators, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_officer(user, row["site_id"])
        for uid in body.user_ids:
            if not await user_has_site(c, uid, row["site_id"]):
                raise bad_request("Choose operators who work at this site.")
        await c.execute("delete from plant_operators where plant_id=$1 and not user_id=any($2::uuid[])", row["id"], body.user_ids)
        for uid in body.user_ids:
            await c.execute("insert into plant_operators(plant_id,user_id,assigned_by) values($1,$2,$3) on conflict do nothing", row["id"], uid, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="permission_change", site_id=row["site_id"], record_type="treatment_plant",
                    record_id=row["id"], changes={"operators": sorted(body.user_ids)})
        return JSON({"operators": len(body.user_ids)}, headers=PRIVATE)


@router.post("/plants/{pid}/plan")
async def propose_plan(pid: str, body: Plan, user: AuthUser = Depends(require_user())):
    require_writer(user)
    if len({i.key for i in body.items}) != len(body.items):
        raise bad_request("Each plan line needs its own key.")
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_officer(user, row["site_id"])
        rev = await c.fetchval("select coalesce(max(revision),0) from monitoring_plans where plant_id=$1", row["id"])
        if rev != body.previous_revision:
            raise conflict("The monitoring plan changed. Reload the current revision.")
        points = {p["code"] for p in await db.q("select code from sampling_points where plant_id=$1", [row["id"]], c)}
        for i in body.items:
            if i.point_code not in points:
                raise bad_request(f"Sampling point {i.point_code} is not registered for this plant.")
            if bool(i.condition_series_id) != bool(i.condition_no):
                raise bad_request("A plan line names both the approval and its condition number, or neither.")
            if i.condition_series_id and not await c.fetchval(
                """select 1 from regulatory_instruments r join instrument_conditions k on k.instrument_id=r.id
                    where r.site_id=$1 and r.series_id=$2 and k.condition_no=$3 and r.confirmed_at is not null""",
                row["site_id"], i.condition_series_id, i.condition_no,
            ):
                raise bad_request("Choose a confirmed condition of this site's approvals.")
            if i.control_id and not await c.fetchval("select 1 from ims_controls where id=$1 and site_id=$2 and active", i.control_id, row["site_id"]):
                raise bad_request("Choose a management-system control of this site.")
        saved = await db.one(
            "insert into monitoring_plans(plant_id,revision,procedure_ref,items,author_id) values($1,$2,$3,$4,$5) returning id,revision",
            [row["id"], rev + 1, body.procedure_ref, [i.model_dump(by_alias=True) for i in body.items], user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=row["site_id"], record_type="monitoring_plan",
                    record_id=saved["id"], changes={"revision": saved["revision"], "procedure": body.procedure_ref, "lines": len(body.items)})
        return JSON(saved, headers=PRIVATE)


@router.post("/plants/{pid}/plan/{revision}/approve")
async def approve_plan(pid: str, revision: int, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        plan = await db.one("select * from monitoring_plans where plant_id=$1 order by revision desc limit 1", [row["id"]], c)
        if not plan or plan["revision"] != revision or plan["approved_at"]:
            raise conflict("Only the latest proposed plan can be approved.")
        if plan["author_id"] == user.id:
            raise forbidden("A different person approves the monitoring plan.")
        await c.execute("update monitoring_plans set approved_by=$2,approved_at=now() where id=$1", plan["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=row["site_id"], record_type="monitoring_plan",
                    record_id=plan["id"], changes={"revision": revision, "approved": True})
        return JSON({"id": plan["id"], "revision": revision}, headers=PRIVATE)


# ---------------------------------------------------------------- shift log and daily volumes
@router.get("/plants/{pid}/logs")
async def logs(pid: str, period: str | None = None, user: AuthUser = Depends(require_user())):
    row = await plant_at(None, user, pid)
    start, end = month_bounds(period or db.local_date()[:7])
    rows = await db.q(
        f"""select l.*,{NAME} as operator,(select {NAME} from users u left join people p on p.id=u.person_id where u.id=l.accepted_by) as accepted_name
              from plant_shift_logs l join users u on u.id=l.operator_id left join people p on p.id=u.person_id
             where l.plant_id=$1 and l.log_date>=$2 and l.log_date<$3 order by l.log_date desc,l.recorded_at desc""",
        [row["id"], start, end],
    )
    for r in rows:
        r["canAccept"] = can_operate(user, row) and not r["accepted_at"] and r["operator_id"] != user.id
    return JSON(rows, headers=PRIVATE)


@router.post("/plants/{pid}/logs")
async def add_log(pid: str, body: ShiftLog, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_operate(user, row)
        prior = await db.one("select id,plant_id from plant_shift_logs where client_id=$1", [body.client_id], c)
        if prior:
            if prior["plant_id"] != row["id"]:
                raise conflict("The log identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if body.log_date > db.to_date(db.local_date()):
            raise bad_request("A shift log cannot be dated in the future.")
        if body.downtime_minutes and not body.downtime_reason:
            raise bad_request("Give the reason for the downtime.")
        if await c.fetchval("select 1 from plant_shift_logs where plant_id=$1 and log_date=$2 and shift=$3", row["id"], body.log_date, body.shift):
            raise conflict("This shift already has a log. Record anything further in the next shift's handover.")
        saved = await db.one(
            """insert into plant_shift_logs(client_id,plant_id,log_date,shift,operator_id,operating_hours,downtime_minutes,downtime_reason,
                      maintenance,sludge_generated_kg,sludge_disposed_kg,sludge_disposal_ref,handover_notes,unresolved_issues)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id""",
            [body.client_id, row["id"], body.log_date, body.shift, user.id, body.operating_hours, body.downtime_minutes, body.downtime_reason,
             body.maintenance, body.sludge_generated_kg, body.sludge_disposed_kg, body.sludge_disposal_ref, body.handover_notes, body.unresolved_issues],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=row["site_id"], record_type="plant_shift_log", record_id=saved["id"],
                    changes={"plant": row["code"], "date": body.log_date.isoformat(), "shift": body.shift})
        return JSON(saved, headers=PRIVATE)


@router.post("/logs/{lid}/accept")
async def accept_log(lid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        log = await db.one("select * from plant_shift_logs where id=$1 for update", [uuid_param(lid)], c)
        if not log:
            raise not_found()
        row = await plant_at(c, user, log["plant_id"])
        require_operate(user, row)
        if log["operator_id"] == user.id:
            raise forbidden("The incoming person accepts the handover.")
        if log["accepted_at"]:
            raise conflict("This handover is already accepted.")
        await c.execute("update plant_shift_logs set accepted_by=$2,accepted_at=now() where id=$1", log["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="plant_shift_log",
                    record_id=log["id"], changes={"handoverAccepted": True})
        return JSON({"id": log["id"]}, headers=PRIVATE)


@router.post("/plants/{pid}/flows")
async def enter_flow(pid: str, body: Flow, user: AuthUser = Depends(require_user())):
    if (body.qualifier == "missing") != (body.volume_kl is None):
        raise bad_request("Enter the volume, or mark the reading missing. A missing reading has no volume, and zero is a reading.")
    today = db.to_date(db.local_date())
    if body.flow_date > today:
        raise bad_request("A volume cannot be dated in the future.")
    if body.qualifier != "measured" and not body.note:
        raise bad_request("Say why the reading is estimated or missing.")
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_operate(user, row)
        prior = await db.one(
            "select id,revision,volume_kl,qualifier from plant_flows where plant_id=$1 and flow_date=$2 and stream=$3 and superseded_at is null for update",
            [row["id"], body.flow_date, body.stream],
            c,
        )
        if prior and prior["qualifier"] == body.qualifier and prior["volume_kl"] == body.volume_kl:
            return JSON({"id": prior["id"], "revision": prior["revision"]}, headers=PRIVATE)
        if prior:
            if not body.note:
                raise bad_request("Say why the earlier entry is being changed.")
            await c.execute("update plant_flows set superseded_at=now() where id=$1", prior["id"])
        late = body.flow_date < today
        saved = await db.one(
            """insert into plant_flows(plant_id,flow_date,stream,revision,volume_kl,qualifier,note,late,entered_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9) returning id,revision""",
            [row["id"], body.flow_date, body.stream, (prior["revision"] if prior else 0) + 1, body.volume_kl, body.qualifier, body.note, late, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update" if prior else "create", site_id=row["site_id"], record_type="plant_flow",
                    record_id=saved["id"], reason=body.note,
                    changes={"plant": row["code"], "date": body.flow_date.isoformat(), "stream": body.stream, "late": late,
                             "from": {"qualifier": prior["qualifier"], "volumeKl": prior["volume_kl"]} if prior else None,
                             "to": {"qualifier": body.qualifier, "volumeKl": body.volume_kl}})
        return JSON(saved, headers=PRIVATE)


# ---------------------------------------------------------------- results
RESULT_COLS = f"""r.id,r.site_id,r.plant_id,t.code as plant_code,t.kind as plant_kind,s.code as site_code,r.plan_id,m.revision as plan_revision,
                 r.item_key,r.point_code,r.parameter,r.unit,r.source,r.sampled_at,r.value,r.qualifier,r.detection_limit,r.sample_id,r.collector,
                 r.custody,r.method,r.laboratory,r.report->>'name' as report_name,r.report->>'sha256' as report_sha256,r.instrument_ref,
                 r.calibration_ref,r.note,r.resample_of,r.status,r.validated_by,r.validated_at,r.validation_note,r.evaluation,r.limit_snapshot,
                 r.recorded_by,r.recorded_at,{NAME} as recorded_name,
                 (select x.id from env_exceptions x where x.result_id=r.id) as exception_id,
                 (select x.case_no from env_exceptions x where x.result_id=r.id) as exception_case"""
RESULT_FROM = """from env_results r join treatment_plants t on t.id=r.plant_id join sites s on s.id=r.site_id
                 join monitoring_plans m on m.id=r.plan_id join users u on u.id=r.recorded_by left join people p on p.id=u.person_id"""


async def result_at(conn, user: AuthUser, rid: str, lock: bool = False) -> tuple[dict, dict]:
    r = await db.one(f"select {RESULT_COLS} {RESULT_FROM} where r.id=$1 and r.org_id=$2" + (" for update of r" if lock else ""),
                     [uuid_param(rid), user.org_id], conn)
    if not r:
        raise not_found()
    return r, await plant_at(conn, user, r["plant_id"])


@router.get("/results")
async def results(plantId: str | None = None, status: str | None = None, period: str | None = None, user: AuthUser = Depends(require_user())):
    ids = await my_plants(None, user)
    if plantId:
        if plantId not in ids:
            raise not_found()
        ids = [plantId]
    start, end = month_bounds(period) if period else (None, None)
    rows = await db.q(
        f"""select {RESULT_COLS} {RESULT_FROM} where r.plant_id=any($1::uuid[]) and ($2::text is null or r.status=$2)
               and ($3::date is null or (r.sampled_at at time zone $5)::date>=$3) and ($4::date is null or (r.sampled_at at time zone $5)::date<$4)
             order by r.sampled_at desc limit 500""",
        [ids, status, start, end, config.timezone],
    )
    for r in rows:
        r["canValidate"] = r["status"] == "recorded" and user.is_officer_plus(r["site_id"]) and r["recorded_by"] != user.id
    return JSON(rows, headers=PRIVATE)


@router.get("/results/{rid}")
async def result(rid: str, user: AuthUser = Depends(require_user())):
    r, plant_row = await result_at(None, user, rid)
    plan = await db.one("select items from monitoring_plans where id=$1", [r["plan_id"]])
    item = next((i for i in plan["items"] if i["key"] == r["item_key"]), None)
    # Before validation, show the reviewer the limit that will apply; afterwards, the limit that was applied.
    r["limit"] = r["limit_snapshot"] or (await limit_for(None, plant_row, item, r["sampled_at"]) if item else None)
    r["limitText"] = limit_text(r["limit"])
    r["canValidate"] = r["status"] == "recorded" and user.is_officer_plus(r["site_id"]) and r["recorded_by"] != user.id
    r["resamples"] = await db.q("select id,sampled_at,value,qualifier,unit,status,evaluation from env_results where resample_of=$1 order by sampled_at", [r["id"]])
    return JSON(r, headers=PRIVATE)


@router.post("/plants/{pid}/results")
async def record_result(pid: str, body: Result, user: AuthUser = Depends(require_user())):
    report = body.report.verified() if body.report else None
    if (body.qualifier in ("measured", "estimated")) != (body.value is not None):
        raise bad_request("Enter the value, or choose below detection limit or missing. Zero is a value.")
    if (body.qualifier == "below_detection") != (body.detection_limit is not None):
        raise bad_request("A below-detection result needs the detection limit, and only that result has one.")
    if body.qualifier in ("estimated", "missing") and not body.note:
        raise bad_request("Say why the result is estimated or missing.")
    if body.sampled_at.tzinfo is None:
        raise bad_request("The sampling time needs its time zone.")
    if body.sampled_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise bad_request("The sampling time cannot be in the future.")
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_operate(user, row)
        prior = await db.one("select id,plant_id from env_results where client_id=$1", [body.client_id], c)
        if prior:
            if prior["plant_id"] != row["id"]:
                raise conflict("The result identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        plan = await current_plan(c, row["id"])
        if not plan:
            raise conflict("This plant has no approved monitoring plan yet.")
        item = next((i for i in plan["items"] if i["key"] == body.item_key), None)
        if not item:
            raise bad_request("This parameter is not in the approved monitoring plan.")
        source = body.source or item["source"]
        if source == "laboratory" and body.qualifier != "missing" and not (body.sample_id and body.laboratory and body.method and report):
            raise bad_request("A laboratory result needs the sample ID, laboratory, test method and the laboratory report.")
        if source == "instrument" and body.qualifier != "missing" and not body.instrument_ref:
            raise bad_request("An instrument reading needs the instrument reference.")
        if body.resample_of:
            first = await db.one("select plant_id,item_key,status,evaluation from env_results where id=$1", [body.resample_of], c)
            if not first or first["plant_id"] != row["id"] or first["item_key"] != body.item_key:
                raise bad_request("A resample repeats the same parameter at the same point of this plant.")
            if first["status"] != "validated" or first["evaluation"] != "exceeded":
                raise conflict("Only a validated exceedance is resampled.")
        saved = await db.one(
            """insert into env_results(client_id,org_id,site_id,plant_id,plan_id,item_key,point_code,parameter,unit,source,sampled_at,value,qualifier,
                      detection_limit,sample_id,collector,custody,method,laboratory,report,instrument_ref,calibration_ref,note,resample_of,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25) returning id""",
            [body.client_id, user.org_id, row["site_id"], row["id"], plan["id"], item["key"], item["pointCode"], item["parameter"], item["unit"], source,
             body.sampled_at, body.value, body.qualifier, body.detection_limit, body.sample_id, body.collector, body.custody, body.method,
             body.laboratory, report, body.instrument_ref, body.calibration_ref, body.note, body.resample_of, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=row["site_id"], record_type="env_result", record_id=saved["id"],
                    changes={"plant": row["code"], "item": item["key"], "qualifier": body.qualifier, "value": body.value, "source": source,
                             "planRevision": plan["revision"], "resampleOf": body.resample_of, "reportSha256": report["sha256"] if report else None})
        return JSON(saved, headers=PRIVATE)


@router.post("/results/{rid}/validate")
async def validate(rid: str, body: Validation, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r, plant_row = await result_at(c, user, rid, True)
        require_officer(user, r["site_id"])
        if r["status"] != "recorded":
            raise conflict("This result has already been reviewed.")
        if r["recorded_by"] == user.id:
            raise forbidden("A different person validates the result.")
        if body.decision == "rejected":
            if not body.note:
                raise bad_request("Say why the result is rejected.")
            await c.execute(
                "update env_results set status='rejected',evaluation='not_evaluated',validated_by=$2,validated_at=now(),validation_note=$3 where id=$1",
                r["id"], user.id, body.note,
            )
            await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=r["site_id"], record_type="env_result", record_id=r["id"],
                        changes={"status": "rejected"}, reason=body.note)
            return JSON({"id": r["id"], "status": "rejected", "evaluation": "not_evaluated"}, headers=PRIVATE)
        plan = await db.one("select items from monitoring_plans where id=$1", [r["plan_id"]], c)
        item = next(i for i in plan["items"] if i["key"] == r["item_key"])
        limit = await limit_for(c, plant_row, item, r["sampled_at"])
        outcome = evaluate(r, limit)
        await c.execute(
            "update env_results set status='validated',evaluation=$2,limit_snapshot=$3,validated_by=$4,validated_at=now(),validation_note=$5 where id=$1",
            r["id"], outcome, limit, user.id, body.note,
        )
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=r["site_id"], record_type="env_result", record_id=r["id"],
                    changes={"status": "validated", "evaluation": outcome, "condition": limit["condition"], "reason": limit["reason"]})
        label = f"{plant_row['code']} {r['point_code']} {r['parameter']} {value_text(r)}"
        await link_evidence(c, item.get("controlId"), r["site_id"], "env_result", r["id"], label, local_day(r["sampled_at"]))
        exception = None
        if r["resample_of"]:
            first = await db.one("select id,revision,status from env_exceptions where result_id=$1 for update", [r["resample_of"]], c)
            if first:
                passed = outcome == "within"
                if passed and first["status"] != "closed":
                    await c.execute("update env_exceptions set resample_id=$2,revision=revision+1,updated_at=now() where id=$1", first["id"], r["id"])
                await c.execute(
                    "insert into env_exception_events(exception_id,kind,actor_id,body) values($1,$2,$3,$4)",
                    first["id"], "resample_passed" if passed else "resample_failed", user.id, label,
                )
                exception = first["id"]
        elif outcome == "exceeded":
            exception = (await open_exception(c, user, plant_row, "exceedance", f"{label} against {limit_text(limit)}", r["sampled_at"],
                                              result_id=r["id"], control_id=item.get("controlId")))["id"]
        elif r["qualifier"] == "missing":
            exception = (await open_exception(c, user, plant_row, "missed_sample", f"{label}: {r['note']}", r["sampled_at"],
                                              result_id=r["id"], control_id=item.get("controlId")))["id"]
        return JSON({"id": r["id"], "status": "validated", "evaluation": outcome, "exceptionId": exception}, headers=PRIVATE)


@router.get("/results/{rid}/report")
async def lab_report(rid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r, _ = await result_at(c, user, rid)
        stored = await c.fetchval("select report from env_results where id=$1", r["id"])
        if not stored:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=r["site_id"], record_type="env_result", record_id=r["id"])
        return download_file(stored)


# ---------------------------------------------------------------- exceptions
async def exception_at(conn, user: AuthUser, eid: str, revision: int | None = None) -> tuple[dict, dict]:
    row = await db.one(
        """select x.*,t.code as plant_code,t.kind as plant_kind,s.code as site_code from env_exceptions x
             join treatment_plants t on t.id=x.plant_id join sites s on s.id=x.site_id where x.id=$1 and x.org_id=$2"""
        + (" for update of x" if revision is not None else ""),
        [uuid_param(eid), user.org_id],
        conn,
    )
    if not row:
        raise not_found()
    if row["owner_user_id"] == user.id and user.in_scope(row["site_id"]):
        plant_row = await db.one("select t.*,s.code as site_code from treatment_plants t join sites s on s.id=t.site_id where t.id=$1", [row["plant_id"]], conn)
        plant_row["operator"] = False
    else:
        plant_row = await plant_at(conn, user, row["plant_id"])
    if revision is not None and row["revision"] != revision:
        raise conflict("The exception was updated. Reload the current revision.")
    return row, plant_row


async def exception_event(conn, user: AuthUser, row: dict, kind: str, body: str = "", changes: dict | None = None) -> None:
    await conn.execute("update env_exceptions set revision=revision+1,updated_at=now() where id=$1", row["id"])
    await conn.execute("insert into env_exception_events(exception_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id, body)
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="env_exception",
                record_id=row["id"], changes={"event": kind, **(changes or {})})


def can_close(user: AuthUser, row: dict) -> bool:
    return (row["status"] == "investigated" and (user.can_verify(row["site_id"]) or user.is_site_head(row["site_id"]))
            and user.in_scope(row["site_id"]) and user.id not in (row["owner_user_id"], row["investigated_by"]))


async def exception_detail(conn, user: AuthUser, eid: str) -> dict:
    row, _ = await exception_at(conn, user, eid)
    row["owner"] = await db._db(conn).fetchval(
        f"select {NAME} from users u left join people p on p.id=u.person_id where u.id=$1", row["owner_user_id"]
    )
    for key in ("result_id", "resample_id"):
        row[key.replace("_id", "")] = await db.one(
            """select id,item_key,point_code,parameter,unit,value,qualifier,detection_limit,sampled_at,source,status,evaluation,limit_snapshot,
                      sample_id,laboratory,report->>'name' as report_name from env_results where id=$1""",
            [row[key]],
            conn,
        ) if row[key] else None
    if row["result"]:
        row["limitText"] = limit_text(row["result"]["limit_snapshot"])
    row["events"] = await db.q(
        f"""select e.kind,e.at,e.body,{NAME} as actor from env_exception_events e left join users u on u.id=e.actor_id
              left join people p on p.id=u.person_id where e.exception_id=$1 order by e.at,e.id""",
        [row["id"]],
        conn,
    )
    row["actions"] = await db.q(
        "select id,case_no,title,status,owner_user_id,verified_at from actions where source_type='environmental_exception' and source_id=$1 order by created_at",
        [row["id"]],
        conn,
    )
    row["controls"] = await db.q(
        """select k.id,k.clause_ref,k.process,st.code as standard,e.edition,e.amendment from evidence_links l join ims_controls k on k.id=l.control_id
             join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id
            where l.record_type='env_exception' and l.record_id=$1""",
        [row["id"]],
        conn,
    )
    officer = user.is_officer_plus(row["site_id"])
    open_ = row["status"] != "closed"
    row["canInvestigate"] = open_ and (officer or row["owner_user_id"] == user.id) and not user.is_read_only
    row["canAssign"] = row["status"] == "investigated" and officer
    row["canClose"] = can_close(user, row)
    row["canReopen"] = row["status"] == "closed" and officer
    if row["canAssign"]:
        row["people"] = await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
            [user.org_id, row["site_id"]],
            conn,
        )
    return row


@router.get("/exceptions")
async def exceptions(siteId: str | None = None, status: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    ids = await my_plants(None, user, siteId)
    rows = await db.q(
        f"""select x.id,x.case_no,x.kind,x.status,x.summary,x.detected_at,x.closed_at,x.reopen_count,s.code as site_code,t.code as plant_code,
                   {NAME} as owner,(x.resample_id is not null) as resample_passed,
                   (select count(*) from actions a where a.source_type='environmental_exception' and a.source_id=x.id and a.status not in ('verified','cancelled'))::int as open_actions
              from env_exceptions x join treatment_plants t on t.id=x.plant_id join sites s on s.id=x.site_id
              join users u on u.id=x.owner_user_id left join people p on p.id=u.person_id
             where (x.plant_id=any($1::uuid[]) or (x.owner_user_id=$2 and x.site_id=any($4::uuid[])))
               and ($3::text is null or ($3='open' and x.status<>'closed') or x.status=$3)
             order by (x.status='closed'),x.detected_at desc limit 500""",
        [ids, user.id, status, user.sites_in_scope()],
    )
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="env_exception", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "plant_code", "kind", "status", "detected_at", "summary", "owner", "resample_passed", "open_actions", "closed_at"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "environmental-exceptions.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/exceptions/{eid}")
async def exception(eid: str, user: AuthUser = Depends(require_user())):
    return JSON(await exception_detail(None, user, eid), headers=PRIVATE)


@router.post("/plants/{pid}/exceptions")
async def raise_exception(pid: str, body: Raise, user: AuthUser = Depends(require_user())):
    if body.detected_at.tzinfo is None or body.detected_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise bad_request("Give the time the event was noticed. It cannot be in the future.")
    async with db.tx() as c:
        row = await plant_at(c, user, pid)
        require_operate(user, row)
        return JSON(await open_exception(c, user, row, body.kind, body.summary, body.detected_at), headers=PRIVATE)


@router.post("/exceptions/{eid}/investigation")
async def investigate(eid: str, body: Investigation, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row, _ = await exception_at(c, user, eid, body.revision)
        if row["status"] == "closed":
            raise conflict("Reopen the exception before editing it.")
        if not (user.is_officer_plus(row["site_id"]) or row["owner_user_id"] == user.id):
            raise forbidden()
        await c.execute(
            "update env_exceptions set status='investigated',cause=$2,containment=$3,investigated_by=$4,investigated_at=now() where id=$1",
            row["id"], body.cause, body.containment, user.id,
        )
        await exception_event(c, user, row, "investigated", body.cause)
        return JSON(await exception_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/exceptions/{eid}/actions")
async def assign_action(eid: str, body: ExceptionAction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row, plant_row = await exception_at(c, user, eid, body.revision)
        require_officer(user, row["site_id"])
        if row["status"] != "investigated":
            raise conflict("Record the investigation before assigning an action.")
        existing = await db.one("select source_type,source_id from actions where client_uuid=$1", [body.action.client_uuid.lower()], c)
        if existing:
            if existing["source_type"] != "environmental_exception" or existing["source_id"] != row["id"]:
                raise conflict("The action identifier is already in use.")
            return JSON(await exception_detail(c, user, row["id"]), headers=PRIVATE)
        action = await actions.create(c, user, body.action, org_id=user.org_id, site=await get_site(c, row["site_id"]), area_id=plant_row["area_id"],
                                      source_type="environmental_exception", source_id=row["id"])
        await exception_event(c, user, row, "action_assigned", action["case_no"])
        return JSON(await exception_detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/exceptions/{eid}/{operation}")
async def decide(eid: str, operation: Literal["close", "reopen"], body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row, _ = await exception_at(c, user, eid, body.revision)
        if operation == "reopen":
            require_officer(user, row["site_id"])
            if row["status"] != "closed":
                raise conflict("Only a closed exception can be reopened.")
            await c.execute("update env_exceptions set status='investigated',closed_by=null,closed_at=null,reopen_count=reopen_count+1 where id=$1", row["id"])
            await exception_event(c, user, row, "reopened", body.note)
            return JSON(await exception_detail(c, user, row["id"]), headers=PRIVATE)
        if row["status"] != "investigated":
            raise conflict("Record the investigation first.")
        if not can_close(user, row):
            raise forbidden("Closure is an independent review by a safety officer or site head who neither owns nor investigated the exception.")
        linked = await c.fetch("select status from actions where source_type='environmental_exception' and source_id=$1 for share", row["id"])
        live = [a["status"] for a in linked if a["status"] != "cancelled"]
        if not live or any(s != "verified" for s in live):
            raise conflict("At least one corrective action is required, and every action must be independently verified.")
        if row["kind"] == "exceedance" and not row["resample_id"]:
            raise conflict("A validated resample within the limit is required before closure.")
        await c.execute("update env_exceptions set status='closed',closed_by=$2,closed_at=now(),closure_note=$3 where id=$1", row["id"], user.id, body.note)
        await exception_event(c, user, row, "closed", body.note)
        return JSON(await exception_detail(c, user, row["id"]), headers=PRIVATE)


# ---------------------------------------------------------------- missed samples
def complete_periods(frequency: str, start: date, today: date) -> list[tuple[str, date, date]]:
    """Whole days, ISO weeks or calendar months that began on or after `start` and ended before `today`."""
    out: list[tuple[str, date, date]] = []
    if frequency == "daily":
        d = start
        while d < today:
            out.append((f"D:{d.isoformat()}", d, d + timedelta(days=1)))
            d += timedelta(days=1)
    elif frequency == "weekly":
        d = start + timedelta(days=(7 - start.weekday()) % 7)
        while d + timedelta(days=7) <= today:
            y, w, _ = d.isocalendar()
            out.append((f"W:{y}-W{w:02d}", d, d + timedelta(days=7)))
            d += timedelta(days=7)
    elif frequency == "monthly":
        d = start if start.day == 1 else (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        while True:
            nxt = (d + timedelta(days=32)).replace(day=1)
            if nxt > today:
                break
            out.append((f"M:{d.isoformat()[:7]}", d, nxt))
            d = nxt
    return out


async def detect_missed(conn, plant_row: dict, actor: AuthUser | None = None, today: date | None = None) -> list[str]:
    """Open one missed-sample exception for each planned sample whose whole period passed without a usable result."""
    plan = await current_plan(conn, plant_row["id"])
    if not plan or not plant_row["active"]:
        return []
    today = today or db.to_date(db.local_date())
    start = max(local_day(plan["approved_at"]), today - timedelta(days=45))
    opened: list[str] = []
    for item in plan["items"]:
        for key, a, b in complete_periods(item["frequency"], start, today):
            missed_key = f"{item['key']}|{key}"
            if await conn.fetchval("select 1 from env_exceptions where plant_id=$1 and missed_key=$2", plant_row["id"], missed_key):
                continue
            if await conn.fetchval(
                """select 1 from env_results where plant_id=$1 and item_key=$2 and status<>'rejected' and qualifier<>'missing'
                      and (sampled_at at time zone $5)::date>=$3 and (sampled_at at time zone $5)::date<$4""",
                plant_row["id"], item["key"], a, b, config.timezone,
            ):
                continue
            summary = f"{plant_row['code']} {item['pointCode']} {item['parameter']}: no {item['frequency']} sample for {key[2:]}"
            at = datetime.combine(b, datetime.min.time(), tzinfo=db.TZ)
            opened.append((await open_exception(conn, actor, plant_row, "missed_sample", summary, at, missed_key=missed_key,
                                                control_id=item.get("controlId")))["case_no"])
    return opened


async def missed_samples_job(conn) -> None:
    rows = await db.q("select t.*,s.code as site_code from treatment_plants t join sites s on s.id=t.site_id where t.active", [], conn)
    for row in rows:
        await detect_missed(conn, row)


@router.post("/plants/{pid}/missed-check")
async def missed_check(pid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_officer(user, row["site_id"])
        return JSON({"opened": await detect_missed(c, row, user)}, headers=PRIVATE)


# ---------------------------------------------------------------- monthly report
def month_bounds(period: str) -> tuple[date, date]:
    if not PERIOD.match(period or ""):
        raise bad_request("Give the month as YYYY-MM.")
    start = date(int(period[:4]), int(period[5:7]), 1)
    return start, (start + timedelta(days=32)).replace(day=1)


async def monthly(conn, plant_row: dict, period: str) -> dict:
    start, end = month_bounds(period)
    today = db.to_date(db.local_date())
    last = min(end, today + timedelta(days=1))
    days = [start + timedelta(days=n) for n in range(max((last - start).days, 0))]
    flows = {(f["flow_date"], f["stream"]): f for f in await db.q(
        "select flow_date,stream,volume_kl,qualifier,late,revision,note from plant_flows where plant_id=$1 and flow_date>=$2 and flow_date<$3 and superseded_at is null",
        [plant_row["id"], start, end], conn)}
    streams: dict = {}
    for s in STREAMS:
        got = [flows.get((d, s)) for d in days]
        vals = [f for f in got if f and f["volume_kl"] is not None]
        streams[s] = {
            "totalKl": round(sum(float(f["volume_kl"]) for f in vals), 3), "daysWithVolume": len(vals),
            "estimatedDays": sum(1 for f in vals if f["qualifier"] == "estimated"), "lateEntries": sum(1 for f in vals if f["late"]),
            "missingDays": [d.isoformat() for d, f in zip(days, got) if not f or f["volume_kl"] is None],
        }

    def paired(*names: str) -> list[date]:
        return [d for d in days if all(flows.get((d, n)) and flows[(d, n)]["volume_kl"] is not None for n in names)]

    def total(name: str, on: list[date]) -> float:
        return sum(float(flows[(d, name)]["volume_kl"]) for d in on)

    through, split = paired("inlet", "outlet"), paired("outlet", "reuse", "discharge")
    balance = {
        "daysInPeriod": len(days),
        "treatment": {"days": len(through), "inletKl": round(total("inlet", through), 3), "outletKl": round(total("outlet", through), 3),
                      "differenceKl": round(total("inlet", through) - total("outlet", through), 3)},
        "disposition": {"days": len(split), "outletKl": round(total("outlet", split), 3), "reuseKl": round(total("reuse", split), 3),
                        "dischargeKl": round(total("discharge", split), 3),
                        "unexplainedKl": round(total("outlet", split) - total("reuse", split) - total("discharge", split), 3)},
        "averageInletKld": round(streams["inlet"]["totalKl"] / streams["inlet"]["daysWithVolume"], 3) if streams["inlet"]["daysWithVolume"] else None,
        "designCapacityKld": float(plant_row["design_capacity_kld"]),
    }
    results = await db.q(
        """select r.id,r.item_key,r.point_code,r.parameter,r.unit,r.source,r.sampled_at,r.value,r.qualifier,r.detection_limit,r.status,r.evaluation,
                  r.limit_snapshot,r.resample_of,(select x.case_no from env_exceptions x where x.result_id=r.id) as exception_case
             from env_results r where r.plant_id=$1 and r.status<>'rejected' and (r.sampled_at at time zone $4)::date>=$2
              and (r.sampled_at at time zone $4)::date<$3 order by r.point_code,r.parameter,r.sampled_at""",
        [plant_row["id"], start, end, config.timezone], conn)
    summary: dict = {}
    for r in results:
        s = summary.setdefault(r["item_key"], {"pointCode": r["point_code"], "parameter": r["parameter"], "unit": r["unit"], "results": 0, "values": [],
                                               "belowDetection": 0, "missing": 0, "awaitingValidation": 0, "exceeded": 0, "limit": ""})
        s["results"] += 1
        if r["value"] is not None:
            s["values"].append(float(r["value"]))
        s["belowDetection"] += r["qualifier"] == "below_detection"
        s["missing"] += r["qualifier"] == "missing"
        s["awaitingValidation"] += r["status"] == "recorded"
        s["exceeded"] += r["evaluation"] == "exceeded"
        s["limit"] = limit_text(r["limit_snapshot"]) or s["limit"]
    for s in summary.values():
        v = s.pop("values")
        s["min"], s["max"], s["mean"] = (min(v), max(v), round(sum(v) / len(v), 2)) if v else (None, None, None)
    logs = await db.one(
        """select count(*)::int as logs,coalesce(sum(operating_hours),0) as operating_hours,coalesce(sum(downtime_minutes),0)::int as downtime_minutes,
                  coalesce(sum(sludge_generated_kg),0) as sludge_generated_kg,coalesce(sum(sludge_disposed_kg),0) as sludge_disposed_kg,
                  count(*) filter (where accepted_at is null)::int as handovers_not_accepted
             from plant_shift_logs where plant_id=$1 and log_date>=$2 and log_date<$3""",
        [plant_row["id"], start, end], conn)
    # Every exception detected in the month stays in the report whatever happened to it afterwards.
    exceptions_ = await db.q(
        """select x.id,x.case_no,x.kind,x.status,x.summary,x.detected_at,x.closed_at,x.reopen_count,(x.resample_id is not null) as resample_passed
             from env_exceptions x where x.plant_id=$1 and (x.detected_at at time zone $4)::date>=$2 and (x.detected_at at time zone $4)::date<$3
            order by x.detected_at""",
        [plant_row["id"], start, end, config.timezone], conn)
    plan = await current_plan(conn, plant_row["id"])
    return {
        "plant": {"id": plant_row["id"], "code": plant_row["code"], "name": plant_row["name"], "kind": plant_row["kind"], "siteCode": plant_row["site_code"]},
        "period": period, "generatedAt": datetime.now(timezone.utc).isoformat(), "planRevision": plan["revision"] if plan else None,
        "procedureRef": plan["procedure_ref"] if plan else "", "streams": streams, "balance": balance, "parameters": list(summary.values()),
        "results": [{"id": r["id"], "pointCode": r["point_code"], "parameter": r["parameter"], "sampledAt": r["sampled_at"].isoformat(),
                     "value": value_text(r), "source": r["source"], "status": r["status"], "evaluation": r["evaluation"],
                     "limit": limit_text(r["limit_snapshot"]), "resample": bool(r["resample_of"]), "exceptionCase": r["exception_case"]} for r in results],
        "logs": {k: (float(v) if isinstance(v, Decimal) else v) for k, v in logs.items()},
        "exceptions": [{**x, "detected_at": x["detected_at"].isoformat(), "closed_at": x["closed_at"].isoformat() if x["closed_at"] else None} for x in exceptions_],
    }


@router.get("/plants/{pid}/monthly")
async def monthly_report(pid: str, period: str, export: bool = False, user: AuthUser = Depends(require_user())):
    row = await plant_at(None, user, pid)
    report = await monthly(None, row, period)
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="plant_report",
                        changes={"plant": row["code"], "period": period, "rows": len(report["results"])})
        head = ["plant", "period", "point", "parameter", "sampled_at", "value", "source", "status", "evaluation", "limit", "resample", "exception"]
        body = [[row["code"], period, r["pointCode"], r["parameter"], r["sampledAt"], r["value"], r["source"], r["status"], r["evaluation"],
                 r["limit"], r["resample"], r["exceptionCase"] or ""] for r in report["results"]]
        return csv_response([head] + body, f"{row['code']}-{period}.csv")
    report["revisions"] = await db.q(
        f"""select r.id,r.revision,r.submitted_at,{NAME} as submitted_by from plant_reports r join users u on u.id=r.submitted_by
              left join people p on p.id=u.person_id where r.plant_id=$1 and r.period=$2 order by r.revision desc""",
        [row["id"], period],
    )
    report["canSubmit"] = user.is_officer_plus(row["site_id"])
    return JSON(report, headers=PRIVATE)


@router.post("/plants/{pid}/monthly")
async def submit_report(pid: str, body: Submit, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await plant_at(c, user, pid, True)
        require_officer(user, row["site_id"])
        _, end = month_bounds(body.period)
        if end > db.to_date(db.local_date()):
            raise conflict("The month is not over yet.")
        rev = await c.fetchval("select coalesce(max(revision),0) from plant_reports where plant_id=$1 and period=$2", row["id"], body.period)
        if rev != body.previous_revision:
            raise conflict("A newer revision of this report was submitted. Reload it.")
        snapshot = await monthly(c, row, body.period)
        saved = await db.one(
            "insert into plant_reports(plant_id,period,revision,snapshot,submitted_by) values($1,$2,$3,$4,$5) returning id,revision",
            [row["id"], body.period, rev + 1, snapshot, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=row["site_id"], record_type="plant_report", record_id=saved["id"],
                    changes={"plant": row["code"], "period": body.period, "revision": saved["revision"], "exceptions": len(snapshot["exceptions"])})
        return JSON(saved, headers=PRIVATE)


@router.get("/reports/{rid}")
async def frozen_report(rid: str, user: AuthUser = Depends(require_user())):
    rep = await db.one(
        f"""select r.id,r.plant_id,r.period,r.revision,r.snapshot,r.submitted_at,{NAME} as submitted_by from plant_reports r
              join users u on u.id=r.submitted_by left join people p on p.id=u.person_id where r.id=$1""",
        [uuid_param(rid)],
    )
    if not rep:
        raise not_found()
    await plant_at(None, user, rep["plant_id"])
    return JSON(rep, headers=PRIVATE)
