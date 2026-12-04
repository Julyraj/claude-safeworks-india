"""Fire assets and fire-system impairments.

Fire assets are rows of the equipment register, so their examinations and certificates use the existing workflow.
An impairment records that a fire system is out of service for an area (or the whole site): an officer reports it
with the interim measures, a site head who did not report it authorises those measures, an officer records the
restoration test with evidence, and a site head who did not test it authorises the return to service. From the
moment it is reported until that return, a permit whose approved template says so cannot be authorised or
activated in the affected area (see permit_rules.prereqs).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
from ..rbac import GROUP_ROLES, OVERSIGHT_ROLES, AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/fire")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
FIRE_CLASSES = ["extinguisher", "hydrant", "hose_reel", "fire_alarm", "smoke_detector", "sprinkler", "fire_pump",
                "emergency_light", "fire_exit", "assembly_point"]
# Permits in these states are "affected jobs": requested, approved or running work that the impairment touches.
LIVE_PERMIT_STATES = ["submitted", "authorized", "accepted", "active", "suspended"]
# People who plan, issue or supervise work at a site see what the impairment touches.
REGISTER_ROLES = {"site_safety_officer", "site_head", "hse_manager", "action_owner", "verifier"} | OVERSIGHT_ROLES | GROUP_ROLES


class Report(In):
    client_id: UuidStr
    site_id: UuidStr
    system: Str200 = Field(min_length=1)
    whole_site: bool = False
    area_ids: list[UuidStr] = Field(default_factory=list, max_length=200)
    asset_ids: list[UuidStr] = Field(default_factory=list, max_length=200)
    reason: Str2000 = Field(min_length=1)
    planned: bool
    started_at: datetime
    expected_restore_at: datetime | None = None
    interim_measures: Str2000 = Field(min_length=1)
    responsible_user_id: UuidStr


class Revision(In):
    revision: int = Field(ge=1)


class Decision(Revision):
    note: Str2000 = Field(min_length=1)


class Test(Revision):
    test: Str2000 = Field(min_length=1)
    evidence: EvidenceFile


def can_read_register(user: AuthUser, site_id: str) -> bool:
    return bool(user.roles_at(site_id) & REGISTER_ROLES)


async def blocking(conn, site_id: str, area_id: str) -> dict | None:
    """The open impairment, if any, that covers an area. Used by the permit prerequisites."""
    return await db.one(
        """select i.id,i.case_no,i.system from fire_impairments i where i.site_id=$1 and i.status<>'closed'
              and (i.whole_site or exists(select 1 from fire_impairment_areas a where a.impairment_id=i.id and a.area_id=$2))
            order by i.started_at limit 1""",
        [site_id, area_id],
        conn,
    )


async def affected_permits(conn, row: dict) -> list[dict]:
    """Live permits in the affected areas, with whether their approved rule makes the impairment a block."""
    return await db.q(
        """select w.id,w.case_no,w.state,w.valid_until,t.category,t.title,w.responsible_id,
                  coalesce((t.config->>'blockedByFireImpairment')::boolean,false) as blocked
             from work_permits w join permit_templates t on t.id=w.template_id
            where w.site_id=$1 and w.state=any($2::text[]) and w.valid_until>now()
              and ($3 or (w.payload->>'areaId')::uuid in (select area_id from fire_impairment_areas where impairment_id=$4))
            order by blocked desc,w.valid_until""",
        [row["site_id"], LIVE_PERMIT_STATES, row["whole_site"], row["id"]],
        conn,
    )


async def load(conn, user: AuthUser, iid: str, revision: int | None = None) -> dict:
    row = await db.one(
        "select i.*,s.code as site_code from fire_impairments i join sites s on s.id=i.site_id where i.id=$1 and i.org_id=$2"
        + (" for update of i" if revision is not None else ""),
        [uuid_param(iid), user.org_id],
        conn,
    )
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if revision is not None and row["revision"] != revision:
        raise conflict("The impairment was updated. Reload the current revision.")
    return row


async def step(conn, user: AuthUser, row: dict, kind: str, body: str = "", changes: dict | None = None) -> None:
    await conn.execute("update fire_impairments set revision=revision+1,updated_at=now() where id=$1", row["id"])
    await conn.execute("insert into fire_impairment_events(impairment_id,kind,actor_id,body) values($1,$2,$3,$4)", row["id"], kind, user.id, body)
    await audit(conn, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="fire_impairment",
                record_id=row["id"], changes={"event": kind, **(changes or {})})


async def detail(conn, user: AuthUser, iid: str) -> dict:
    row = await load(conn, user, iid)
    row.pop("test_evidence")
    names = await db.q(
        f"select u.id,{NAME} as name from users u left join people p on p.id=u.person_id where u.id=any($1::uuid[])",
        [[x for x in (row["responsible_user_id"], row["reported_by"], row["authorised_by"], row["tested_by"], row["returned_by"]) if x]],
        conn,
    )
    who = {n["id"]: n["name"] for n in names}
    for key in ("responsible_user_id", "reported_by", "authorised_by", "tested_by", "returned_by"):
        row[key.replace("_user_id", "").replace("_by", "") + "_name"] = who.get(row[key])
    row["areas"] = await db.q(
        "select a.id,a.code,a.name_i18n from fire_impairment_areas x join areas a on a.id=x.area_id where x.impairment_id=$1 order by a.code", [row["id"]], conn
    )
    row["assets"] = await db.q(
        """select a.id,a.tag_no,a.asset_class,a.status from fire_impairment_assets x join assets a on a.id=x.asset_id
            where x.impairment_id=$1 order by a.tag_no""",
        [row["id"]],
        conn,
    )
    row["events"] = await db.q(
        f"""select e.kind,e.at,e.body,{NAME} as actor from fire_impairment_events e left join users u on u.id=e.actor_id
              left join people p on p.id=u.person_id where e.impairment_id=$1 order by e.at,e.id""",
        [row["id"]],
        conn,
    )
    has_evidence = await db._db(conn).fetchval("select test_evidence->>'name' from fire_impairments where id=$1", row["id"])
    row["evidence_name"] = has_evidence
    site = row["site_id"]
    row["permits"] = await affected_permits(conn, row) if can_read_register(user, site) and row["status"] != "closed" else []
    head, officer, writer = user.is_site_head(site), user.is_officer_plus(site), not user.is_read_only
    row["canAuthorise"] = writer and head and row["status"] == "reported" and user.id != row["reported_by"]
    row["canTest"] = writer and officer and row["status"] in ("reported", "authorised")
    row["canReturn"] = writer and head and row["status"] == "tested" and user.id != row["tested_by"]
    return row


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_officer(user, site_id)
    return JSON({
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "assets": await db.q(
            "select id,tag_no,asset_class,area_id,status from assets where site_id=$1 and deleted_at is null and asset_class=any($2::text[]) order by tag_no",
            [site_id, FIRE_CLASSES],
        ),
        "people": await db.q(
            f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
                 where u.org_id=$1 and u.status='active' and (r.site_id=$2 or r.site_id is null) and (r.expires_at is null or r.expires_at>now())
                   and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""",
            [user.org_id, site_id],
        ),
    }, headers=PRIVATE)


@router.get("/assets")
async def fire_assets(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    """The fire-asset view of the equipment register. Each row opens under Equipment examinations for its history."""
    sites = [s for s in user.sites_in_scope() if can_read_register(user, s)]
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        """select a.id,a.tag_no,a.asset_class,a.status,a.status_reason,a.next_exam_due,s.code as site_code,ar.code as area_code,
                  (a.next_exam_due is not null and a.next_exam_due<current_date) as overdue,
                  (select max(e.examined_on) from equipment_examinations e where e.asset_id=a.id) as last_examined
             from assets a join sites s on s.id=a.site_id left join areas ar on ar.id=a.area_id
            where a.org_id=$1 and a.site_id=any($2::uuid[]) and a.deleted_at is null and a.asset_class=any($3::text[])
            order by s.code,a.asset_class,a.tag_no""",
        [user.org_id, [siteId] if siteId else sites, FIRE_CLASSES],
    )
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="fire_asset", changes={"rows": len(rows)})
        cols = ["site_code", "tag_no", "asset_class", "area_code", "status", "status_reason", "last_examined", "next_exam_due"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "fire-assets.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/impairments")
async def impairments(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    """Everyone at a site may see what is impaired there; who it affects and the evidence stay with the register roles."""
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select i.id,i.case_no,i.site_id,s.code as site_code,i.system,i.whole_site,i.planned,i.status,i.started_at,i.expected_restore_at,
                   i.returned_at,i.interim_measures,{NAME} as responsible,
                   (select string_agg(a.code,', ' order by a.code) from fire_impairment_areas x join areas a on a.id=x.area_id where x.impairment_id=i.id) as areas
              from fire_impairments i join sites s on s.id=i.site_id join users u on u.id=i.responsible_user_id left join people p on p.id=u.person_id
             where i.org_id=$1 and i.site_id=any($2::uuid[])
               and ($3='all' or ($3='open' and i.status<>'closed') or ($3='closed' and i.status='closed'))
             order by (i.status='closed'),i.started_at desc limit 500""",
        [user.org_id, [siteId] if siteId else sites, status],
    )
    if export:
        if not any(can_read_register(user, s) for s in sites):
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="fire_impairment", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "system", "areas", "whole_site", "planned", "status", "started_at", "expected_restore_at", "returned_at", "responsible", "interim_measures"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "fire-impairments.csv")
    return JSON({"impairments": rows, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.get("/impairments/{iid}")
async def impairment(iid: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, iid), headers=PRIVATE)


@router.post("/impairments")
async def report(body: Report, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    now = datetime.now(timezone.utc)
    if body.started_at.tzinfo is None or (body.expected_restore_at and body.expected_restore_at.tzinfo is None):
        raise bad_request("Times need their time zone.")
    if not body.planned and body.started_at > now + timedelta(minutes=5):
        raise bad_request("An unplanned impairment has already started. Give the time it was found.")
    if body.expected_restore_at and body.expected_restore_at <= body.started_at:
        raise bad_request("The expected restoration comes after the start.")
    if not body.whole_site and not body.area_ids:
        raise bad_request("Choose the affected areas, or mark the whole site.")
    async with db.tx() as c:
        prior = await db.one("select id,site_id,case_no from fire_impairments where client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The impairment identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        areas, assets = sorted(set(body.area_ids)), sorted(set(body.asset_ids))
        if await c.fetchval("select count(*) from areas where site_id=$1 and id=any($2::uuid[]) and deleted_at is null", body.site_id, areas) != len(areas):
            raise bad_request("Choose areas of this site.")
        if await c.fetchval(
            "select count(*) from assets where site_id=$1 and id=any($2::uuid[]) and deleted_at is null and asset_class=any($3::text[])",
            body.site_id, assets, FIRE_CLASSES,
        ) != len(assets):
            raise bad_request("Choose fire assets registered at this site.")
        if not await user_has_site(c, body.responsible_user_id, body.site_id):
            raise bad_request("Choose a responsible person at this site.")
        site_code = await c.fetchval("select code from sites where id=$1", body.site_id)
        case_no = await next_case_no(c, site_code, "fir", body.started_at)
        row = await db.one(
            """insert into fire_impairments(client_id,org_id,site_id,case_no,system,whole_site,reason,planned,started_at,expected_restore_at,
                      interim_measures,responsible_user_id,reported_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13) returning id,case_no,site_id,whole_site""",
            [body.client_id, user.org_id, body.site_id, case_no, body.system, body.whole_site, body.reason, body.planned, body.started_at,
             body.expected_restore_at, body.interim_measures, body.responsible_user_id, user.id],
            c,
        )
        for a in areas:
            await c.execute("insert into fire_impairment_areas(impairment_id,area_id) values($1,$2)", row["id"], a)
        for a in assets:
            # An asset already out of service for another reason keeps that reason and is not restored by this case.
            taken = await c.fetchval(
                """update assets set status='do_not_use',status_reason=$2,version=version+1,updated_at=now()
                    where id=$1 and status='in_service' returning true""",
                a, f"Fire impairment {case_no}",
            )
            await c.execute("insert into fire_impairment_assets(impairment_id,asset_id,taken_out) values($1,$2,$3)", row["id"], a, bool(taken))
        await c.execute("insert into fire_impairment_events(impairment_id,kind,actor_id,body) values($1,'reported',$2,$3)", row["id"], user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="fire_impairment", record_id=row["id"],
                    changes={"caseNo": case_no, "system": body.system, "wholeSite": body.whole_site, "areas": areas, "assets": assets, "planned": body.planned})
        permits = await affected_permits(c, row)
        # Shift supervisors of affected jobs, the site's officers and heads, and the named responsible person.
        recipients = [body.responsible_user_id, *[w["responsible_id"] for w in permits],
                      *await users_with_roles(c, body.site_id, ["site_safety_officer", "site_head"], user.org_id)]
        await notify(c, org_id=user.org_id, recipients=recipients, event_type="fire_impairment", record_type="fire_impairment", record_id=row["id"],
                     key="fire_impairment", params={"caseNo": case_no, "system": body.system[:150], "jobs": len(permits)},
                     link=f"/fire/{row['id']}", critical=True, exclude=[user.id])
        return JSON({"id": row["id"], "case_no": case_no, "affectedPermits": len(permits)}, headers=PRIVATE)


@router.post("/impairments/{iid}/authorise")
async def authorise(iid: str, body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await load(c, user, iid, body.revision)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["status"] != "reported":
            raise conflict("The interim measures are already authorised.")
        if row["reported_by"] == user.id:
            raise forbidden("A different person authorises the interim measures.")
        await c.execute("update fire_impairments set status='authorised',authorised_by=$2,authorised_at=now(),authorisation_note=$3 where id=$1",
                        row["id"], user.id, body.note)
        await step(c, user, row, "authorised", body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/impairments/{iid}/test")
async def restoration_test(iid: str, body: Test, user: AuthUser = Depends(require_user())):
    require_writer(user)
    evidence = body.evidence.verified()
    async with db.tx() as c:
        row = await load(c, user, iid, body.revision)
        require_officer(user, row["site_id"])
        if row["status"] not in ("reported", "authorised"):
            raise conflict("The restoration test is already recorded.")
        await c.execute("update fire_impairments set status='tested',restoration_test=$2,test_evidence=$3,tested_by=$4,tested_at=now() where id=$1",
                        row["id"], body.test, evidence, user.id)
        await step(c, user, row, "tested", body.test, {"sha256": evidence["sha256"]})
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.post("/impairments/{iid}/return")
async def return_to_service(iid: str, body: Decision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await load(c, user, iid, body.revision)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["status"] != "tested":
            raise conflict("Record the restoration test before returning the system to service.")
        if row["tested_by"] == user.id:
            raise forbidden("A different person from the tester authorises the return to service.")
        await c.execute("update fire_impairments set status='closed',returned_by=$2,returned_at=now(),return_note=$3 where id=$1", row["id"], user.id, body.note)
        await c.execute(
            """update assets set status='in_service',status_reason='',version=version+1,updated_at=now()
                where id in (select asset_id from fire_impairment_assets where impairment_id=$1 and taken_out) and status='do_not_use' and status_reason=$2""",
            row["id"], f"Fire impairment {row['case_no']}",
        )
        await step(c, user, row, "returned", body.note)
        return JSON(await detail(c, user, row["id"]), headers=PRIVATE)


@router.get("/impairments/{iid}/evidence")
async def evidence(iid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, iid)
        if not can_read_register(user, row["site_id"]) or not row["test_evidence"]:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="fire_impairment", record_id=row["id"])
        return download_file(row["test_evidence"])
