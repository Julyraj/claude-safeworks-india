"""Occupational-health surveillance and personal exposure records, with restricted access.

Three circles of access, enforced here and not in the screens:
- the **health custodian** named for a site (by a site head or HSE manager, never by themselves) records examinations
  and exposure measurements and reads the clinical detail and documents;
- the **person concerned** sees their own results, work restrictions, due dates, reports and exposure measurements;
- supervisors, officers, verifiers, site heads and auditors see the **fitness register** only: who is in which
  programme, fit or not, restrictions in work terms, and the next due date.
An administrator role gives no access. Clinical findings, medical reports and exposure measurements are stored
encrypted, every read of them is written to the audit trail, and nothing here can be linked into an evidence pack.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..crypto import decrypt_json, encrypt_json
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..notify import notify, users_with_roles
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .chemicals import can_read_register
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/health-records")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
OUTCOME = Literal["fit", "fit_with_restrictions", "temporarily_unfit", "unfit_for_task"]


class Appoint(In):
    site_id: UuidStr
    user_id: UuidStr
    reason: Str2000 = Field(min_length=1)


class Reason(In):
    reason: Str2000 = Field(min_length=1)


class Programme(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    name: Str200 = Field(min_length=2)
    hazard: Str2000 = Field(min_length=1)
    interval_months: int = Field(ge=1, le=120)
    basis: Str200 = ""


class Enrol(In):
    user_id: UuidStr
    reason: Str200 = ""


class Exam(In):
    client_id: UuidStr
    programme_id: UuidStr
    user_id: UuidStr
    exam_on: date
    examiner: Str200 = Field(min_length=1)
    examiner_reg: Str200 = ""
    outcome: OUTCOME
    restrictions: Str2000 = ""
    next_due: date
    findings: Str2000 = ""
    advice: Str2000 = ""
    document: EvidenceFile | None = None
    corrects_id: UuidStr | None = None
    correction_reason: Str2000 = ""


class Exposure(In):
    client_id: UuidStr
    site_id: UuidStr
    user_id: UuidStr
    agent: Str200 = Field(min_length=1)
    chemical_id: UuidStr | None = None
    measured_on: date
    value: Decimal = Field(ge=0)
    unit: Str200 = Field(min_length=1)
    duration: Str200 = ""
    method: Str200 = ""
    sampled_by: Str200 = Field(min_length=1)
    reference_value: Str200 = ""      # the site's own reference for this agent; a label, not a built-in limit
    note: Str2000 = ""
    document: EvidenceFile | None = None


# ---------------------------------------------------------------- who may see what
async def custodian_sites(conn, user: AuthUser) -> list[str]:
    rows = await db.q("select site_id from health_custodians where user_id=$1 and ended_at is null", [user.id], conn)
    return [r["site_id"] for r in rows if r["site_id"] in user.sites_in_scope()]


async def is_custodian(conn, user: AuthUser, site_id: str) -> bool:
    return site_id in await custodian_sites(conn, user)


async def require_custodian(conn, user: AuthUser, site_id: str) -> None:
    require_writer(user)
    require_scope(user, site_id)
    if not await is_custodian(conn, user, site_id):
        raise forbidden("Only a health custodian named for this site records or reads health records.")


async def seen(_conn, user: AuthUser, site_id: str, record_type: str, record_id, changes: dict) -> None:
    """Every read of clinical detail, a report or an exposure measurement leaves a trace."""
    async with db.tx() as c:
        await audit(c, org_id=user.org_id, actor=user, action="view_sensitive", site_id=site_id, record_type=record_type, record_id=record_id, changes=changes)


REGISTER = f"""select n.id as enrolment_id,n.user_id,{NAME} as name,g.id as programme_id,g.code,g.name as programme,g.site_id,s.code as site_code,n.enrolled_on,n.reason,
                      x.id as exam_id,x.exam_on,x.outcome,x.restrictions,x.next_due,(x.id is null or x.next_due < $3) as overdue
                 from health_enrolments n join health_programmes g on g.id=n.programme_id join sites s on s.id=g.site_id
                 join users u on u.id=n.user_id left join people p on p.id=u.person_id
                 left join lateral (select e.id,e.exam_on,e.outcome,e.restrictions,e.next_due from health_exams e
                                     where e.programme_id=g.id and e.user_id=n.user_id and e.superseded_by is null order by e.exam_on desc,e.recorded_at desc limit 1) x on true
                where g.org_id=$1 and n.ended_on is null and g.status='approved' and g.site_id=any($2::uuid[])"""


def today() -> date:
    return db.to_date(db.local_date())


# ---------------------------------------------------------------- overview, register, my own records
@router.get("")
async def overview(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    chosen = [siteId] if siteId else sites
    mine_as_custodian = await custodian_sites(None, user)
    wide = [s for s in chosen if can_read_register(user, s) or s in mine_as_custodian]
    register = await db.q(REGISTER + " order by s.code,g.code,name", [user.org_id, wide, today()])
    if export:
        if not wide:
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="health_register", changes={"rows": len(register)})
        cols = ["site_code", "code", "programme", "name", "exam_on", "outcome", "restrictions", "next_due", "overdue"]
        return csv_response([cols] + [[r[k] for k in cols] for r in register], "fitness-register.csv")
    writer = not user.is_read_only
    return JSON({
        "sites": chosen, "registerSites": wide, "custodianSites": mine_as_custodian if writer else [],
        "headSites": [s for s in chosen if writer and user.is_site_head(s)],
        "officerSites": [s for s in chosen if writer and (user.is_officer_plus(s) or s in mine_as_custodian)],
        "custodians": await db.q(
            f"""select k.id,k.site_id,s.code as site_code,k.user_id,{NAME} as name,k.appointed_at from health_custodians k join sites s on s.id=k.site_id
                  join users u on u.id=k.user_id left join people p on p.id=u.person_id where k.site_id=any($1::uuid[]) and k.ended_at is null order by s.code,name""", [chosen]),
        "programmes": await db.q(
            f"""select g.id,g.site_id,s.code as site_code,g.code,g.name,g.hazard,g.interval_months,g.basis,g.status,g.author_id,{NAME} as author,
                       (select count(*) from health_enrolments n where n.programme_id=g.id and n.ended_on is null)::int as enrolled
                  from health_programmes g join sites s on s.id=g.site_id join users u on u.id=g.author_id left join people p on p.id=u.person_id
                 where g.org_id=$1 and g.site_id=any($2::uuid[]) and (g.status='approved' or (g.status='proposed' and g.site_id=any($3::uuid[]))) order by s.code,g.code""",
            [user.org_id, chosen, wide]),
        "register": register,
        "mine": await db.q(REGISTER + " and n.user_id=$4 order by s.code,g.code", [user.org_id, chosen, today(), user.id]),
    }, headers=PRIVATE)


@router.get("/mine")
async def mine(user: AuthUser = Depends(require_user())):
    """A person's own health record: results, restrictions, reports and exposure measurements. Clinical notes stay with the custodian."""
    exams = await db.q(
        """select e.id,g.code,g.name as programme,s.code as site_code,e.exam_on,e.examiner,e.outcome,e.restrictions,e.next_due,e.document_name,
                  e.superseded_by is not null as superseded from health_exams e join health_programmes g on g.id=e.programme_id join sites s on s.id=e.site_id
            where e.user_id=$1 and e.org_id=$2 order by e.exam_on desc,e.recorded_at desc""", [user.id, user.org_id])
    rows = await db.q(
        """select x.id,s.code as site_code,x.site_id,x.agent,x.measured_on,x.payload_enc,x.document_name from exposure_records x join sites s on s.id=x.site_id
            where x.user_id=$1 and x.org_id=$2 and x.voided_at is null order by x.measured_on desc""", [user.id, user.org_id])
    exposures = [{**{k: v for k, v in r.items() if k != "payload_enc"}, **decrypt_json(r["payload_enc"])} for r in rows]
    if exposures:
        await seen(None, user, exposures[0]["site_id"], "exposure_record", None, {"own": True, "rows": len(exposures)})
    return JSON({"exams": exams, "exposures": exposures}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not (user.is_officer_plus(site_id) or await is_custodian(None, user, site_id)):
        raise forbidden()
    return JSON({"people": await db.q(
        f"""select u.id,{NAME} as name from users u left join people p on p.id=u.person_id join user_site_roles r on r.user_id=u.id
             where u.org_id=$1 and u.status='active' and r.site_id=$2 and (r.expires_at is null or r.expires_at>now())
               and r.role::text not in ('admin','site_admin','auditor','ceo','ho_safety_officer') group by u.id,p.full_name order by name""", [user.org_id, site_id])}, headers=PRIVATE)


# ---------------------------------------------------------------- custodians
@router.post("/custodians")
async def appoint(body: Appoint, user: AuthUser = Depends(require_user())):
    """A site head or HSE manager names the person who keeps the site's health records. Nobody names themselves."""
    require_writer(user)
    require_scope(user, body.site_id)
    if not user.is_site_head(body.site_id):
        raise forbidden("A site head or HSE manager names the health custodian.")
    if body.user_id == user.id:
        raise forbidden("A different person names the custodian. Nobody gives themselves access to health records.")
    async with db.tx() as c:
        if not await user_has_site(c, body.user_id, body.site_id):
            raise bad_request("Choose a person who works at this site.")
        if await c.fetchval("select 1 from health_custodians where site_id=$1 and user_id=$2 and ended_at is null", body.site_id, body.user_id):
            raise conflict("This person is already a health custodian of the site.")
        row = await db.one("insert into health_custodians(org_id,site_id,user_id,reason,appointed_by) values($1,$2,$3,$4,$5) returning id",
                           [user.org_id, body.site_id, body.user_id, body.reason, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="permission_change", site_id=body.site_id, record_type="health_custodian", record_id=row["id"],
                    changes={"userId": body.user_id, "granted": True}, reason=body.reason)
        return JSON(row, headers=PRIVATE)


@router.post("/custodians/{kid}/end")
async def end_custodian(kid: str, body: Reason, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        k = await db.one("select * from health_custodians where id=$1 and org_id=$2 for update", [uuid_param(kid), user.org_id], c)
        if not k:
            raise not_found()
        require_scope(user, k["site_id"])
        if not user.is_site_head(k["site_id"]):
            raise forbidden()
        if k["ended_at"]:
            raise conflict("This appointment has already ended.")
        await c.execute("update health_custodians set ended_at=now(),ended_by=$2,end_reason=$3 where id=$1", k["id"], user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="permission_change", site_id=k["site_id"], record_type="health_custodian", record_id=k["id"],
                    changes={"userId": k["user_id"], "granted": False}, reason=body.reason)
        return JSON({"id": k["id"]}, headers=PRIVATE)


# ---------------------------------------------------------------- programmes and enrolment
@router.post("/programmes")
async def add_programme(body: Programme, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_scope(user, body.site_id)
    async with db.tx() as c:
        if not (user.is_officer_plus(body.site_id) or await is_custodian(c, user, body.site_id)):
            raise forbidden()
        if await c.fetchval("select 1 from health_programmes where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A programme with this code already exists at the site.")
        row = await db.one(
            "insert into health_programmes(org_id,site_id,code,name,hazard,interval_months,basis,author_id) values($1,$2,upper($3),$4,$5,$6,$7,$8) returning id",
            [user.org_id, body.site_id, body.code, body.name, body.hazard, body.interval_months, body.basis, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="health_programme", record_id=row["id"],
                    changes={"code": body.code.upper(), "intervalMonths": body.interval_months})
        return JSON(row, headers=PRIVATE)


async def programme_at(conn, user: AuthUser, gid: str) -> dict:
    g = await db.one("select * from health_programmes where id=$1 and org_id=$2 for update", [uuid_param(gid), user.org_id], conn)
    if not g:
        raise not_found()
    require_scope(user, g["site_id"])
    return g


@router.post("/programmes/{gid}/approve")
async def approve_programme(gid: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        g = await programme_at(c, user, gid)
        if not user.is_site_head(g["site_id"]):
            raise forbidden()
        if g["author_id"] == user.id:
            raise forbidden("A different person approves the programme.")
        if g["status"] != "proposed":
            raise conflict("This programme is already approved.")
        await c.execute("update health_programmes set status='approved',approved_by=$2,approved_at=now() where id=$1", g["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=g["site_id"], record_type="health_programme", record_id=g["id"],
                    changes={"code": g["code"], "approved": True, "intervalMonths": g["interval_months"]})
        return JSON({"id": g["id"], "status": "approved"}, headers=PRIVATE)


@router.post("/programmes/{gid}/enrolments")
async def enrol(gid: str, body: Enrol, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        g = await programme_at(c, user, gid)
        if not (user.is_officer_plus(g["site_id"]) or await is_custodian(c, user, g["site_id"])):
            raise forbidden()
        if g["status"] != "approved":
            raise conflict("People are enrolled once the programme is approved.")
        if not await c.fetchval("select 1 from user_site_roles r join users u on u.id=r.user_id where r.user_id=$1 and r.site_id=$2 and u.status='active'", body.user_id, g["site_id"]):
            raise bad_request("Choose a person who works at this site.")
        if await c.fetchval("select 1 from health_enrolments where programme_id=$1 and user_id=$2 and ended_on is null", g["id"], body.user_id):
            raise conflict("This person is already in the programme.")
        row = await db.one("insert into health_enrolments(programme_id,user_id,reason,enrolled_by,enrolled_on) values($1,$2,$3,$4,$5) returning id",
                           [g["id"], body.user_id, body.reason, user.id, today()], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=g["site_id"], record_type="health_enrolment", record_id=row["id"],
                    changes={"programme": g["code"], "userId": body.user_id}, reason=body.reason)
        return JSON(row, headers=PRIVATE)


@router.post("/enrolments/{nid}/end")
async def end_enrolment(nid: str, body: Reason, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        n = await db.one("select n.*,g.site_id,g.code from health_enrolments n join health_programmes g on g.id=n.programme_id where n.id=$1 and g.org_id=$2 for update of n",
                         [uuid_param(nid), user.org_id], c)
        if not n:
            raise not_found()
        require_scope(user, n["site_id"])
        if not (user.is_officer_plus(n["site_id"]) or await is_custodian(c, user, n["site_id"])):
            raise forbidden()
        if n["ended_on"]:
            raise conflict("This enrolment has already ended.")
        await c.execute("update health_enrolments set ended_on=$2,ended_by=$3,end_reason=$4 where id=$1", n["id"], today(), user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=n["site_id"], record_type="health_enrolment", record_id=n["id"],
                    changes={"programme": n["code"], "userId": n["user_id"], "ended": True}, reason=body.reason)
        return JSON({"id": n["id"]}, headers=PRIVATE)


# ---------------------------------------------------------------- examinations
@router.post("/exams")
async def record_exam(body: Exam, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        g = await programme_at(c, user, body.programme_id)
        await require_custodian(c, user, g["site_id"])
        prior = await db.one("select id,programme_id,user_id from health_exams where client_id=$1", [body.client_id], c)
        if prior:
            if prior["programme_id"] != g["id"] or prior["user_id"] != body.user_id:
                raise conflict("The examination identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if g["status"] != "approved":
            raise conflict("Examinations are recorded under an approved programme.")
        if body.user_id == user.id:
            raise forbidden("A custodian does not record their own examination.")
        if not await c.fetchval("select 1 from health_enrolments where programme_id=$1 and user_id=$2 and ended_on is null", g["id"], body.user_id):
            raise conflict("This person is not enrolled in the programme.")
        if body.exam_on > today() or body.next_due <= body.exam_on:
            raise bad_request("The examination date is today or earlier, and the next due date comes after it.")
        if (body.outcome == "fit") != (body.restrictions == ""):
            raise bad_request("A fit result has no restriction; any other result says, in work terms, what the person must not do.")
        corrected = None
        if body.corrects_id:
            corrected = await db.one("select id,superseded_by from health_exams where id=$1 and programme_id=$2 and user_id=$3 for update",
                                     [body.corrects_id, g["id"], body.user_id], c)
            if not corrected or corrected["superseded_by"]:
                raise conflict("Only the current record of this person in this programme can be corrected.")
            if not body.correction_reason:
                raise bad_request("Say why the record is corrected.")
        doc = body.document.verified() if body.document else None
        clinical = {"findings": body.findings, "advice": body.advice}
        row = await db.one(
            """insert into health_exams(client_id,org_id,site_id,programme_id,user_id,exam_on,examiner,examiner_reg,outcome,restrictions,next_due,clinical_enc,
                      document_enc,document_name,corrects_id,correction_reason,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17) returning id""",
            [body.client_id, user.org_id, g["site_id"], g["id"], body.user_id, body.exam_on, body.examiner, body.examiner_reg, body.outcome, body.restrictions,
             body.next_due, encrypt_json(clinical) if body.findings or body.advice else "", encrypt_json(doc) if doc else "", doc["name"] if doc else "",
             body.corrects_id, body.correction_reason, user.id], c)
        if corrected:
            await c.execute("update health_exams set superseded_by=$2 where id=$1", corrected["id"], row["id"])
        # the audit trail records that a result exists and whether it restricts work; never the findings
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=g["site_id"], record_type="health_exam", record_id=row["id"],
                    changes={"programme": g["code"], "userId": body.user_id, "outcome": body.outcome, "nextDue": body.next_due, "corrects": body.corrects_id,
                             "hasClinical": bool(body.findings or body.advice), "sha256": doc["sha256"] if doc else None}, reason=body.correction_reason)
        await notify(c, org_id=user.org_id, recipients=[body.user_id], event_type="health_result", record_type="health_exam", record_id=row["id"], key="health_result",
                     params={"programme": g["name"]}, link="/health-records", exclude=[user.id])
        if body.outcome != "fit":
            who = await db._db(c).fetchval(f"select {NAME} from users u left join people p on p.id=u.person_id where u.id=$1", body.user_id)
            await notify(c, org_id=user.org_id, recipients=await users_with_roles(c, g["site_id"], ["site_safety_officer", "site_head"], user.org_id),
                         event_type="health_restriction", record_type="health_exam", record_id=row["id"], key="health_restriction",
                         params={"name": who, "restrictions": body.restrictions[:200]}, link="/health-records", exclude=[user.id, body.user_id])
        return JSON(row, headers=PRIVATE)


async def exam_at(conn, user: AuthUser, eid: str) -> tuple[dict, bool]:
    e = await db.one(
        f"""select e.*,g.code,g.name as programme,s.code as site_code,{NAME} as name from health_exams e join health_programmes g on g.id=e.programme_id
              join sites s on s.id=e.site_id join users u on u.id=e.user_id left join people p on p.id=u.person_id where e.id=$1 and e.org_id=$2""",
        [uuid_param(eid), user.org_id], conn)
    if not e:
        raise not_found()
    require_scope(user, e["site_id"])
    custodian = await is_custodian(conn, user, e["site_id"])
    if not (custodian or e["user_id"] == user.id):
        raise not_found()
    return e, custodian


@router.get("/exams/{eid}")
async def exam(eid: str, user: AuthUser = Depends(require_user())):
    e, custodian = await exam_at(None, user, eid)
    out = {k: e[k] for k in ("id", "site_id", "site_code", "programme_id", "code", "programme", "user_id", "name", "exam_on", "examiner", "examiner_reg", "outcome",
                             "restrictions", "next_due", "document_name", "corrects_id", "correction_reason", "superseded_by", "recorded_at")}
    out["clinical"] = None
    if custodian:
        out["clinical"] = decrypt_json(e["clinical_enc"]) if e["clinical_enc"] else {"findings": "", "advice": ""}
        await seen(None, user, e["site_id"], "health_exam", e["id"], {"userId": e["user_id"], "part": "clinical"})
    out["canCorrect"] = custodian and not e["superseded_by"] and e["user_id"] != user.id and not user.is_read_only
    return JSON(out, headers=PRIVATE)


@router.get("/exams/{eid}/document")
async def exam_document(eid: str, user: AuthUser = Depends(require_user())):
    e, _ = await exam_at(None, user, eid)
    if not e["document_enc"]:
        raise not_found()
    await seen(None, user, e["site_id"], "health_exam", e["id"], {"userId": e["user_id"], "part": "document", "own": e["user_id"] == user.id})
    return download_file(decrypt_json(e["document_enc"]))


@router.get("/people/{uid}")
async def person(uid: str, siteId: str, user: AuthUser = Depends(require_user())):
    """A person's file at one site, for the custodian: every examination (also corrected ones) and every exposure measurement."""
    site_id, uid = uuid_param(siteId), uuid_param(uid)
    require_scope(user, site_id)
    if not await is_custodian(None, user, site_id):
        raise not_found()
    who = await db.one(f"select u.id,{NAME} as name from users u left join people p on p.id=u.person_id where u.id=$1 and u.org_id=$2", [uid, user.org_id])
    if not who:
        raise not_found()
    exams = await db.q(
        """select e.id,g.code,g.name as programme,e.exam_on,e.examiner,e.outcome,e.restrictions,e.next_due,e.document_name,e.superseded_by,e.corrects_id,
                  e.correction_reason from health_exams e join health_programmes g on g.id=e.programme_id
            where e.site_id=$1 and e.user_id=$2 order by e.exam_on desc,e.recorded_at desc""", [site_id, uid])
    rows = await db.q("select id,agent,measured_on,payload_enc,document_name,voided_at,void_reason from exposure_records where site_id=$1 and user_id=$2 order by measured_on desc",
                      [site_id, uid])
    exposures = [{**{k: v for k, v in r.items() if k != "payload_enc"}, **decrypt_json(r["payload_enc"])} for r in rows]
    await seen(None, user, site_id, "health_file", uid, {"exams": len(exams), "exposures": len(exposures)})
    return JSON({"person": who, "exams": exams, "exposures": exposures, "canRecord": not user.is_read_only and uid != user.id}, headers=PRIVATE)


# ---------------------------------------------------------------- personal exposure measurements
@router.post("/exposures")
async def record_exposure(body: Exposure, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        await require_custodian(c, user, body.site_id)
        prior = await db.one("select id,user_id from exposure_records where client_id=$1", [body.client_id], c)
        if prior:
            if prior["user_id"] != body.user_id:
                raise conflict("The measurement identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if body.user_id == user.id:
            raise forbidden("A custodian does not record their own exposure.")
        if not await c.fetchval("select 1 from user_site_roles r join users u on u.id=r.user_id where r.user_id=$1 and r.site_id=$2 and u.status='active'", body.user_id, body.site_id):
            raise bad_request("Choose a person who works at this site.")
        if body.measured_on > today():
            raise bad_request("The date cannot be in the future.")
        if body.chemical_id and not await c.fetchval("select 1 from chemicals where id=$1 and site_id=$2", body.chemical_id, body.site_id):
            raise bad_request("Choose a chemical of this site.")
        doc = body.document.verified() if body.document else None
        payload = {"value": str(body.value), "unit": body.unit, "duration": body.duration, "method": body.method, "sampled_by": body.sampled_by,
                   "reference_value": body.reference_value, "note": body.note}
        row = await db.one(
            """insert into exposure_records(client_id,org_id,site_id,user_id,agent,chemical_id,measured_on,payload_enc,document_enc,document_name,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id""",
            [body.client_id, user.org_id, body.site_id, body.user_id, body.agent, body.chemical_id, body.measured_on, encrypt_json(payload),
             encrypt_json(doc) if doc else "", doc["name"] if doc else "", user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="exposure_record", record_id=row["id"],
                    changes={"userId": body.user_id, "agent": body.agent, "on": body.measured_on, "sha256": doc["sha256"] if doc else None})
        return JSON(row, headers=PRIVATE)


async def exposure_at(conn, user: AuthUser, xid: str, lock: bool = False) -> tuple[dict, bool]:
    x = await db.one("select * from exposure_records where id=$1 and org_id=$2" + (" for update" if lock else ""), [uuid_param(xid), user.org_id], conn)
    if not x:
        raise not_found()
    require_scope(user, x["site_id"])
    custodian = await is_custodian(conn, user, x["site_id"])
    if not (custodian or x["user_id"] == user.id):
        raise not_found()
    return x, custodian


@router.post("/exposures/{xid}/void")
async def void_exposure(xid: str, body: Reason, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        x, custodian = await exposure_at(c, user, xid, lock=True)
        require_writer(user)
        if not custodian:
            raise forbidden()
        if x["voided_at"]:
            raise conflict("This measurement is already voided.")
        await c.execute("update exposure_records set voided_at=now(),voided_by=$2,void_reason=$3 where id=$1", x["id"], user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=x["site_id"], record_type="exposure_record", record_id=x["id"],
                    changes={"userId": x["user_id"], "voided": True}, reason=body.reason)
        return JSON({"id": x["id"]}, headers=PRIVATE)


@router.get("/exposures/{xid}/document")
async def exposure_document(xid: str, user: AuthUser = Depends(require_user())):
    x, _ = await exposure_at(None, user, xid)
    if not x["document_enc"]:
        raise not_found()
    await seen(None, user, x["site_id"], "exposure_record", x["id"], {"userId": x["user_id"], "part": "document", "own": x["user_id"] == user.id})
    return download_file(decrypt_json(x["document_enc"]))
