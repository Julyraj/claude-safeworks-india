"""Chemical spills and releases: one record that ties the substance, the place, the samples, the investigation, the
clean-up waste and its disposal receipt together, and is closed by an independent person.

Anyone at the site can report a spill at once, also when they do not know what the substance is. That report is
not an emergency call: the form says so and the site's emergency instructions stay the first step.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify, users_with_roles
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import ActionDraft, In, Str200, Str2000, UuidStr
from ..workflow import actions
from ..workflow.common import get_site
from .chemicals import can_read_register
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/spills")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
REACHED = Literal["drain", "soil", "water", "contained"]


class Report(In):
    client_id: UuidStr
    site_id: UuidStr
    area_id: UuidStr
    chemical_id: UuidStr | None = None
    substance: Str200 = Field(min_length=1)
    reached: list[REACHED] = Field(min_length=1, max_length=4)
    drain_ref: Str200 = ""
    quantity: Decimal | None = Field(default=None, ge=0)
    unit: Str200 = ""
    occurred_at: datetime
    immediate_action: Str2000 = Field(min_length=1)


class Revision(In):
    revision: int = Field(ge=1)


class Identify(Revision):
    chemical_id: UuidStr


class LinkIncident(Revision):
    case_no: Str200 = Field(min_length=1)


class Sample(Revision):
    taken_at: datetime
    location: Str200 = Field(min_length=1)
    medium: Literal["water", "soil", "air", "other"]
    parameter: Str200 = Field(min_length=1)


class SampleResult(Revision):
    result: Str2000 = Field(min_length=1)
    report: EvidenceFile | None = None


class Waste(Revision):
    description: Str200 = Field(min_length=1)
    quantity: Decimal = Field(gt=0)
    unit: Str200 = Field(min_length=1)
    stored_at: Str200 = Field(min_length=1)


class Disposal(Revision):
    disposed_on: date
    facility: Str200 = Field(min_length=1)
    manifest_ref: Str200 = Field(min_length=1)
    receipt: EvidenceFile


class Investigation(Revision):
    cause: Str2000 = Field(min_length=1)


class SpillAction(Revision):
    action: ActionDraft


class Decision(Revision):
    note: Str2000 = Field(min_length=1)


async def spill_at(conn, user: AuthUser, sid: str, revision: int | None = None) -> dict:
    row = await db.one(
        """select x.*,s.code as site_code,a.code as area_code,a.name_i18n as area_name,c.code as chemical_code,c.name as chemical_name
             from chemical_spills x join sites s on s.id=x.site_id join areas a on a.id=x.area_id left join chemicals c on c.id=x.chemical_id
            where x.id=$1 and x.org_id=$2""" + (" for update of x" if revision is not None else ""),
        [uuid_param(sid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if not (can_read_register(user, row["site_id"]) or row["reported_by"] == user.id):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The spill record was updated. Reload the current revision.")
    return row


async def step(conn, user: AuthUser, row: dict, kind: str, body: str = "", changes: dict | None = None) -> None:
    await conn.execute("update chemical_spills set revision=revision+1 where id=$1", row["id"])
    await conn.execute("insert into spill_events(spill_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id, body)
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="chemical_spill", record_id=row["id"],
                changes={"event": kind, **(changes or {})})


def officer(user: AuthUser, row: dict) -> None:
    require_writer(user)
    require_officer(user, row["site_id"])
    if row["status"] == "closed":
        raise conflict("Reopen the spill record before changing it.")


def can_close(user: AuthUser, row: dict) -> bool:
    return (row["status"] == "investigated" and not user.is_read_only and (user.can_verify(row["site_id"]) or user.is_site_head(row["site_id"]))
            and user.id not in (row["investigated_by"], row["reported_by"]))


async def detail(conn, user: AuthUser, sid: str) -> dict:
    row = await spill_at(conn, user, sid)
    row["reporter"] = await db._db(conn).fetchval(f"select {NAME} from users u left join people p on p.id=u.person_id where u.id=$1", row["reported_by"])
    row["samples"] = await db.q(
        """select id,taken_at,location,medium,parameter,result,report->>'name' as report_name,result_at from spill_samples where spill_id=$1 order by taken_at""",
        [row["id"]], conn)
    row["wastes"] = await db.q(
        """select id,description,quantity,unit,stored_at,disposed_on,facility,manifest_ref,receipt->>'name' as receipt_name,receipt->>'sha256' as receipt_sha256
             from spill_wastes where spill_id=$1 order by id""", [row["id"]], conn)
    row["actions"] = await db.q(
        "select id,case_no,title,status,verified_at from actions where source_type='chemical_spill' and source_id=$1 order by created_at", [row["id"]], conn)
    row["events"] = await db.q(
        f"""select e.kind,e.at,e.body,{NAME} as actor from spill_events e left join users u on u.id=e.actor_id left join people p on p.id=u.person_id
             where e.spill_id=$1 order by e.at,e.id""", [row["id"]], conn)
    row["incident_case"] = await db._db(conn).fetchval("select case_no from incidents where id=$1", row["incident_id"]) if row["incident_id"] else None
    site = row["site_id"]
    is_officer = user.is_officer_plus(site) and not user.is_read_only
    row["canManage"] = is_officer and row["status"] != "closed"
    row["canAssign"] = is_officer and row["status"] == "investigated"
    row["canClose"] = can_close(user, row)
    row["canReopen"] = is_officer and row["status"] == "closed"
    if row["canManage"]:
        row["chemicals"] = await db.q("select id,code,name from chemicals where site_id=$1 and status='approved' order by name", [site], conn)
        row["people"] = await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site], conn)
    return row


@router.get("")
async def spills(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    wide = [s for s in sites if can_read_register(user, s)]
    rows = await db.q(
        f"""select x.id,x.case_no,x.site_id,s.code as site_code,a.code as area_code,x.substance,c.code as chemical_code,c.name as chemical_name,x.reached,
                   x.drain_ref,x.quantity,x.unit,x.occurred_at,x.status,x.closed_at,{NAME} as reporter,
                   (select count(*) from spill_wastes w where w.spill_id=x.id and w.receipt is null)::int as waste_without_receipt
              from chemical_spills x join sites s on s.id=x.site_id join areas a on a.id=x.area_id left join chemicals c on c.id=x.chemical_id
              join users u on u.id=x.reported_by left join people p on p.id=u.person_id
             where x.org_id=$1 and (x.site_id=any($2::uuid[]) or (x.reported_by=$3 and x.site_id=any($4::uuid[])))
               and ($5::uuid is null or x.site_id=$5) and ($6='all' or x.status<>'closed') order by (x.status='closed'),x.occurred_at desc limit 500""",
        [user.org_id, wide, user.id, sites, siteId, status])
    if export:
        if not wide:
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="chemical_spill", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "area_code", "substance", "chemical_code", "drain_ref", "quantity", "unit", "occurred_at", "status", "waste_without_receipt", "closed_at"]
        return csv_response([cols + ["reached"]] + [[r[k] for k in cols] + [", ".join(r["reached"])] for r in rows], "spill-register.csv")
    return JSON({"spills": rows, "sites": sites}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    """What the report form needs. Open to everyone at the site: anyone may have to report a spill."""
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    return JSON({
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "chemicals": await db.q("select id,code,name from chemicals where site_id=$1 and status='approved' order by name", [site_id]),
    }, headers=PRIVATE)


@router.post("")
async def report(body: Report, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_scope(user, body.site_id)
    if body.occurred_at.tzinfo is None or body.occurred_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise bad_request("Give the time it happened. It cannot be in the future.")
    if "drain" in body.reached and not body.drain_ref:
        raise bad_request("Say which drain it reached, as it is known on site.")
    async with db.tx() as c:
        prior = await db.one("select id,case_no,site_id from chemical_spills where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The spill identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        if not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.area_id, body.site_id):
            raise bad_request("Choose an area of this site.")
        if body.chemical_id and not await c.fetchval("select 1 from chemicals where id=$1 and site_id=$2", body.chemical_id, body.site_id):
            raise bad_request("Choose a chemical of this site, or leave it out if the substance is not known.")
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "spl", body.occurred_at)
        row = await db.one(
            """insert into chemical_spills(client_id,org_id,site_id,case_no,chemical_id,substance,area_id,reached,drain_ref,quantity,unit,occurred_at,
                      immediate_action,reported_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id,case_no""",
            [body.client_id, user.org_id, body.site_id, case_no, body.chemical_id, body.substance, body.area_id, sorted(set(body.reached)), body.drain_ref,
             body.quantity, body.unit, body.occurred_at, body.immediate_action, user.id], c)
        await c.execute("insert into spill_events(spill_id,kind,actor_id,body) values($1,'reported',$2,$3)", row["id"], user.id, body.immediate_action)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="chemical_spill", record_id=row["id"],
                    changes={"caseNo": case_no, "chemicalId": body.chemical_id, "substance": body.substance, "reached": sorted(set(body.reached))})
        await notify(c, org_id=user.org_id, recipients=await users_with_roles(c, body.site_id, ["site_safety_officer", "site_head"], user.org_id),
                     event_type="chemical_spill", record_type="chemical_spill", record_id=row["id"], key="chemical_spill",
                     params={"caseNo": case_no, "substance": body.substance[:120], "reached": ", ".join(sorted(set(body.reached)))},
                     link=f"/spills/{row['id']}", critical=True, exclude=[user.id])
        return JSON(row, headers=PRIVATE)


@router.get("/{sid}")
async def spill(sid: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, sid), headers=PRIVATE)


@router.post("/{sid}/chemical")
async def identify(sid: str, body: Identify, user: AuthUser = Depends(require_user())):
    """Once the substance is known, name the chemical. What the reporter first wrote stays on the record."""
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        chem = await db.one("select id,code from chemicals where id=$1 and site_id=$2", [body.chemical_id, row["site_id"]], c)
        if not chem:
            raise bad_request("Choose a chemical of this site.")
        await c.execute("update chemical_spills set chemical_id=$2 where id=$1", row["id"], chem["id"])
        await step(c, user, row, "identified", chem["code"], {"chemicalId": chem["id"]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/incident")
async def link_incident(sid: str, body: LinkIncident, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        incident = await c.fetchval("select id from incidents where site_id=$1 and upper(case_no)=upper($2)", row["site_id"], body.case_no)
        if not incident:
            raise bad_request("No investigation with this case number at this site.")
        await c.execute("update chemical_spills set incident_id=$2 where id=$1", row["id"], incident)
        await step(c, user, row, "incident_linked", body.case_no)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/samples")
async def add_sample(sid: str, body: Sample, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        if body.taken_at.tzinfo is None or body.taken_at > datetime.now(timezone.utc) + timedelta(minutes=5) or body.taken_at < row["occurred_at"]:
            raise bad_request("A sample is taken after the spill and not in the future.")
        await c.execute("insert into spill_samples(spill_id,taken_at,location,medium,parameter,taken_by) values($1,$2,$3,$4,$5,$6)",
                        row["id"], body.taken_at, body.location, body.medium, body.parameter, user.id)
        await step(c, user, row, "sample_taken", f"{body.medium}: {body.parameter} at {body.location}")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/samples/{sample_id}/result")
async def sample_result(sid: str, sample_id: str, body: SampleResult, user: AuthUser = Depends(require_user())):
    report_file = body.report.verified() if body.report else None
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        done = await c.fetchval(
            "update spill_samples set result=$3,report=$4,result_by=$5,result_at=now() where id=$1 and spill_id=$2 and result='' returning parameter",
            uuid_param(sample_id), row["id"], body.result, report_file, user.id)
        if not done:
            raise conflict("This sample already has its result.")
        await step(c, user, row, "sample_result", f"{done}: {body.result[:200]}")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/wastes")
async def add_waste(sid: str, body: Waste, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        await c.execute("insert into spill_wastes(spill_id,description,quantity,unit,stored_at,recorded_by) values($1,$2,$3,$4,$5,$6)",
                        row["id"], body.description, body.quantity, body.unit, body.stored_at, user.id)
        await step(c, user, row, "waste_recorded", f"{body.description}: {body.quantity:g} {body.unit}")
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/wastes/{waste_id}/disposal")
async def dispose(sid: str, waste_id: str, body: Disposal, user: AuthUser = Depends(require_user())):
    receipt = body.receipt.verified()
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        if body.disposed_on > db.to_date(db.local_date()) or body.disposed_on < row["occurred_at"].astimezone(db.TZ).date():
            raise bad_request("The disposal date lies between the spill and today.")
        done = await c.fetchval(
            """update spill_wastes set disposed_on=$3,facility=$4,manifest_ref=$5,receipt=$6,disposal_by=$7 where id=$1 and spill_id=$2 and receipt is null
               returning description""",
            uuid_param(waste_id), row["id"], body.disposed_on, body.facility, body.manifest_ref, receipt, user.id)
        if not done:
            raise conflict("This waste already has its disposal receipt.")
        await step(c, user, row, "waste_disposed", f"{done}: {body.manifest_ref}", {"sha256": receipt["sha256"]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/investigation")
async def investigate(sid: str, body: Investigation, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        await c.execute("update chemical_spills set status='investigated',cause=$2,investigated_by=$3,investigated_at=now() where id=$1", row["id"], body.cause, user.id)
        await step(c, user, row, "investigated", body.cause)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/actions")
async def assign(sid: str, body: SpillAction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        officer(user, row)
        if row["status"] != "investigated":
            raise conflict("Record the investigation before assigning an action.")
        existing = await db.one("select source_type,source_id from actions where client_uuid=$1", [body.action.client_uuid.lower()], c)
        if existing:
            if existing["source_type"] != "chemical_spill" or existing["source_id"] != row["id"]:
                raise conflict("The action identifier is already in use.")
            return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
        made = await actions.create(c, user, body.action, org_id=user.org_id, site=await get_site(c, row["site_id"]), area_id=row["area_id"],
                                    source_type="chemical_spill", source_id=row["id"])
        await step(c, user, row, "action_assigned", made["case_no"])
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/{sid}/{operation}")
async def decide(sid: str, operation: Literal["close", "reopen"], body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await spill_at(c, user, sid, body.revision)
        if operation == "reopen":
            require_officer(user, row["site_id"])
            if row["status"] != "closed":
                raise conflict("Only a closed spill record can be reopened.")
            await c.execute("update chemical_spills set status='investigated',closed_by=null,closed_at=null,reopen_count=reopen_count+1 where id=$1", row["id"])
            await step(c, user, row, "reopened", body.note)
            return JSON(await detail(c, user, row["id"]), headers=PRIVATE)
        if row["status"] != "investigated":
            raise conflict("Record the investigation first.")
        if not can_close(user, row):
            raise forbidden("Closure is an independent check by a safety officer or site head who neither reported nor investigated the spill.")
        if await c.fetchval("select 1 from spill_samples where spill_id=$1 and result='' limit 1", row["id"]):
            raise conflict("A sample is still waiting for its result.")
        if await c.fetchval("select 1 from spill_wastes where spill_id=$1 and receipt is null limit 1", row["id"]):
            raise conflict("Clean-up waste is still waiting for its disposal receipt.")
        linked = [a["status"] for a in await c.fetch("select status from actions where source_type='chemical_spill' and source_id=$1 for share", row["id"]) if a["status"] != "cancelled"]
        if not linked or any(s != "verified" for s in linked):
            raise conflict("At least one corrective action is required, and every action must be independently verified.")
        await c.execute("update chemical_spills set status='closed',closed_by=$2,closed_at=now(),closure_note=$3 where id=$1", row["id"], user.id, body.note)
        await step(c, user, row, "closed", body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/{sid}/documents/{kind}/{item_id}")
async def document(sid: str, kind: Literal["sample", "waste"], item_id: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await spill_at(c, user, sid)
        if not can_read_register(user, row["site_id"]):
            raise not_found()
        sql = "select report from spill_samples where id=$1 and spill_id=$2" if kind == "sample" else "select receipt from spill_wastes where id=$1 and spill_id=$2"
        stored = await c.fetchval(sql, uuid_param(item_id), row["id"])
        if not stored:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="chemical_spill", record_id=row["id"],
                    changes={"document": kind})
        return download_file(stored)
