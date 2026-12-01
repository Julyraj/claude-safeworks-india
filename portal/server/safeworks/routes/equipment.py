"""Historical examination certificates and site-approved examination intervals."""

from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field
from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..permit_rules import library_procedure
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_scope
from ..schemas import In, Str200, Str2000, UuidStr
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1/equipment")


class Policy(In):
    interval_days: int = Field(ge=1, le=36500)
    procedure_ref: Str200 = Field(min_length=1)
    library_procedure_id: str = ""
    previous_revision: int = Field(ge=0)


class Examination(In):
    client_id: UuidStr
    asset_version: int = Field(ge=1)
    policy_id: UuidStr
    examined_on: date
    condition: Literal["serviceable", "out_of_service"]
    finding: Str2000 = Field(min_length=1)
    examiner: Str200 = Field(min_length=1)
    certificate_reference: Str200 = Field(min_length=1)
    certificate: EvidenceFile


async def asset_at(conn, user, aid, lock=False):
    a = await db.one(
        """select a.*,s.code as site_code from assets a join sites s on s.id=a.site_id
                      where a.id=$1 and a.org_id=$2 and a.deleted_at is null"""
        + (" for update of a" if lock else ""),
        [uuid_param(aid), user.org_id],
        conn,
    )
    if not a or a["site_id"] not in view_sites(user):
        raise not_found()
    return a


@router.get("")
async def equipment(
    siteId: str | None = None,
    dueBefore: date | None = None,
    export: bool = False,
    user: AuthUser = Depends(require_user()),
):
    sites = view_sites(user)
    if siteId and siteId not in sites:
        raise not_found()
    rows = await db.q(
        """select a.id,a.tag_no,a.site_id,s.code as site_code,a.asset_class,a.status,a.next_exam_due,
                              a.version,co.name as owner from assets a join sites s on a.site_id=s.id
                       left join contractors co on a.owner_employer_id=co.id where a.org_id=$1 and a.site_id=any($2::uuid[])
                       and a.deleted_at is null and ($3::date is null or a.next_exam_due<=$3) order by a.next_exam_due nulls last,a.tag_no""",
        [user.org_id, [siteId] if siteId else sites, dueBefore],
    )
    if export:
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                record_type="equipment",
                changes={"rows": len(rows)},
            )
        cols = ["site_code", "tag_no", "asset_class", "owner", "status", "next_exam_due"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "equipment-register.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/{aid}")
async def detail(aid: str, user: AuthUser = Depends(require_user())):
    a = await asset_at(None, user, aid)
    a["policy"] = await db.one(
        """select * from examination_policies where site_id=$1 and asset_class=$2
                                order by revision desc limit 1""",
        [a["site_id"], a["asset_class"]],
    )
    a["history"] = await db.q(
        """select e.id,e.examined_on,e.next_due,e.condition,e.finding,e.examiner,e.certificate_reference,
                                      e.certificate->>'sha256' as sha256,e.certificate->>'name' as filename,
                                      p.revision as policy_revision,p.procedure_ref,p.library_snapshot
                               from equipment_examinations e join examination_policies p on e.policy_id=p.id
                               where e.asset_id=$1 order by e.examined_on desc,e.recorded_at desc""",
        [a["id"]],
    )
    a["canApprove"] = user.is_site_head(a["site_id"])
    a["canRecord"] = user.is_officer_plus(a["site_id"])
    return JSON(a, headers=PRIVATE)


@router.post("/{aid}/policy")
async def approve_policy(aid: str, body: Policy, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        a = await asset_at(c, user, aid)
        require_scope(user, a["site_id"])
        if not user.is_site_head(a["site_id"]):
            raise forbidden()
        await c.execute(
            "select pg_advisory_xact_lock(hashtextextended($1,0))", a["site_id"] + ":" + a["asset_class"]
        )
        rev = await c.fetchval(
            "select coalesce(max(revision),0) from examination_policies where site_id=$1 and asset_class=$2",
            a["site_id"],
            a["asset_class"],
        )
        if rev != body.previous_revision:
            raise conflict("The approved examination interval changed.")
        saved = await db.one(
            """insert into examination_policies(site_id,asset_class,revision,interval_days,procedure_ref,approved_by)
                             values($1,$2,$3,$4,$5,$6) returning id,revision""",
            [a["site_id"], a["asset_class"], rev + 1, body.interval_days, body.procedure_ref, user.id],
            c,
        )
        if body.library_procedure_id:
            await c.execute(
                "update examination_policies set library_snapshot=$2 where id=$1",
                saved["id"],
                library_procedure(body.library_procedure_id),
            )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            site_id=a["site_id"],
            record_type="examination_policy",
            record_id=saved["id"],
            changes={
                "revision": rev + 1,
                "intervalDays": body.interval_days,
                "procedure": body.procedure_ref,
            },
        )
        return JSON(saved, headers=PRIVATE)


@router.post("/{aid}/examinations")
async def examine(aid: str, body: Examination, user: AuthUser = Depends(require_user())):
    cert = body.certificate.verified()
    async with db.tx() as c:
        a = await asset_at(c, user, aid, True)
        require_officer(user, a["site_id"])
        prior = await db.one(
            "select id,asset_id,next_due from equipment_examinations where client_id=$1", [body.client_id], c
        )
        if prior:
            if prior["asset_id"] != a["id"]:
                raise conflict("The examination identifier is already in use.")
            return JSON(prior, headers=PRIVATE)
        if a["version"] != body.asset_version or a["status"] == "retired":
            raise conflict("Reload the current equipment record before renewing.")
        await c.execute(
            "select pg_advisory_xact_lock(hashtextextended($1,0))", a["site_id"] + ":" + a["asset_class"]
        )
        policy = await db.one(
            "select * from examination_policies where site_id=$1 and asset_class=$2 order by revision desc limit 1",
            [a["site_id"], a["asset_class"]],
            c,
        )
        if not policy or policy["id"] != body.policy_id:
            raise conflict("Choose the current site-approved examination interval.")
        last = await c.fetchval(
            "select max(examined_on) from equipment_examinations where asset_id=$1", a["id"]
        )
        if body.examined_on > await c.fetchval("select current_date") or (last and body.examined_on < last):
            raise bad_request(
                "The examination must be current or later than this asset's previous examination, and cannot be in the future."
            )
        due = body.examined_on + timedelta(days=policy["interval_days"])
        row = await db.one(
            """insert into equipment_examinations(asset_id,client_id,policy_id,examined_on,next_due,condition,
                           finding,examiner,certificate_reference,certificate,recorded_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                           returning id,next_due""",
            [
                a["id"],
                body.client_id,
                policy["id"],
                body.examined_on,
                due,
                body.condition,
                body.finding,
                body.examiner,
                body.certificate_reference,
                cert,
                user.id,
            ],
            c,
        )
        status = "in_service" if body.condition == "serviceable" else "do_not_use"
        await c.execute(
            "update assets set next_exam_due=$2,status=$3,status_reason=$4,version=version+1,updated_at=now() where id=$1",
            a["id"],
            due,
            status,
            body.finding,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=a["site_id"],
            record_type="examination",
            record_id=row["id"],
            changes={
                "assetId": a["id"],
                "policyRevision": policy["revision"],
                "sha256": cert["sha256"],
                "condition": body.condition,
                "due": due.isoformat(),
            },
        )
        return JSON(row, headers=PRIVATE)


@router.get("/{aid}/examinations/{eid}/certificate")
async def certificate(aid: str, eid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        a = await asset_at(c, user, aid)
        f = await c.fetchval(
            "select certificate from equipment_examinations where id=$1 and asset_id=$2",
            uuid_param(eid),
            a["id"],
        )
        if not f:
            raise not_found()
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="export",
            site_id=a["site_id"],
            record_type="examination",
            record_id=eid,
        )
        return download_file(f)
