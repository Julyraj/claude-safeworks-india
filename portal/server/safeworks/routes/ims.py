"""Integrated management system: standards and editions, what each site adopted, and the clause-to-evidence register.

The catalogue holds references only (code, edition, amendment, a link to the publisher's catalogue entry and how the
entry was verified), never the text of a standard. A site head records which edition the site adopted and why. An
officer writes a control in the site's own words against a clause reference. Operational records are linked to
controls as evidence, automatically where a monitoring plan names the control and by hand otherwise. A linked
record keeps its own ID, date and access rules: opening it goes through that record's own permission check.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..rbac import AuthUser, require_officer, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .incidents import PRIVATE, view_sites
from .reviews import open_gap_review

router = APIRouter(prefix="/api/v1/ims")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
RECORD = Literal["observation", "action", "incident", "inspection_run", "examination", "permit", "site_form",
                 "env_result", "env_exception", "plant_report", "audit", "management_review", "spill", "change_request", "waste_manifest", "esg_period", "drill"]
# record type -> a query returning (site_id, label, record_date) for one id
LOOKUP = {
    "observation": "select site_id,case_no as label,(captured_at at time zone 'UTC')::date as on_date from observations where id=$1",
    "action": "select site_id,case_no as label,(created_at at time zone 'UTC')::date as on_date from actions where id=$1",
    "incident": "select site_id,case_no as label,(learned_at at time zone 'UTC')::date as on_date from incidents where id=$1",
    "inspection_run": "select site_id,case_no as label,(coalesce(completed_at,created_at) at time zone 'UTC')::date as on_date from inspection_runs where id=$1",
    "examination": """select a.site_id,a.tag_no||' '||e.certificate_reference as label,e.examined_on as on_date
                        from equipment_examinations e join assets a on a.id=e.asset_id where e.id=$1""",
    "permit": "select site_id,case_no as label,(created_at at time zone 'UTC')::date as on_date from work_permits where id=$1",
    "site_form": "select site_id,case_no as label,(created_at at time zone 'UTC')::date as on_date from site_forms where id=$1",
    "env_result": """select r.site_id,t.code||' '||r.point_code||' '||r.parameter as label,(r.sampled_at at time zone 'UTC')::date as on_date
                       from env_results r join treatment_plants t on t.id=r.plant_id where r.id=$1 and r.status='validated'""",
    "env_exception": "select site_id,case_no as label,(detected_at at time zone 'UTC')::date as on_date from env_exceptions where id=$1",
    "audit": "select site_id,case_no as label,planned_on as on_date from ims_audits where id=$1",
    "spill": "select site_id,case_no as label,(occurred_at at time zone 'UTC')::date as on_date from chemical_spills where id=$1",
    "change_request": "select site_id,case_no as label,(proposed_at at time zone 'UTC')::date as on_date from change_requests where id=$1",
    "management_review": "select site_id,case_no as label,held_on as on_date from management_reviews where id=$1 and status='approved'",
    "waste_manifest": "select site_id,case_no as label,dispatched_on as on_date from waste_manifests where id=$1",
    "esg_period": "select site_id,case_no as label,period_to as on_date from esg_periods where id=$1 and version>0",
    "drill": "select site_id,case_no as label,(started_at at time zone 'UTC')::date as on_date from drills where id=$1 and status in ('held','reviewed','closed')",
    "plant_report": """select t.site_id,t.code||' '||r.period||' rev '||r.revision as label,(r.submitted_at at time zone 'UTC')::date as on_date
                         from plant_reports r join treatment_plants t on t.id=r.plant_id where r.id=$1""",
}


class Standard(In):
    code: Str200 = Field(min_length=2)
    title: Str200 = Field(min_length=2)
    category: Literal["standard", "guidance", "legislation", "contract", "organisational"]
    publisher: Str200 = ""


class Edition(In):
    edition: Str200 = Field(min_length=1)
    amendment: Str200 = ""
    publication_status: Literal["published", "draft", "withdrawn"]
    published_on: date | None = None
    official_ref: Str2000 = ""
    verification: Literal["unverified", "verified_secondary", "verified_official"] = "unverified"
    verification_note: Str2000 = ""
    reviewer_name: Str200 = ""
    reviewed_on: date | None = None


class Adoption(In):
    edition_id: UuidStr
    state: Literal["adopted", "transition_review"]
    basis: Literal["legal", "contractual", "organisational", "guidance"]
    reason: Str2000 = Field(min_length=1)
    adopted_on: date
    gap_due_on: date | None = None  # needed when the site already has controls under another edition of this standard


class Retire(In):
    retired_on: date
    reason: Str2000 = Field(min_length=1)


class Control(In):
    site_id: UuidStr
    edition_id: UuidStr
    clause_ref: Str200 = Field(min_length=1)
    summary: Str2000 = Field(min_length=1, max_length=400)
    process: Str200 = Field(min_length=1)
    control: Str2000 = Field(min_length=1)
    expected_evidence: Str2000 = Field(min_length=1)
    owner_user_id: UuidStr
    reviewer_user_id: UuidStr | None = None
    version: int = Field(default=0, ge=0)


class Evidence(In):
    record_type: RECORD
    record_id: UuidStr | None = None
    case_no: Str200 = ""  # people link by the number printed on the record; the id is for records without one
    note: Str2000 = ""


class Review(In):
    conclusion: Literal["current", "gap"]
    note: Str2000 = Field(min_length=1)
    reviewed_on: date
    next_review: date


# record types that carry a case number -> their table
BY_CASE_NO = {"observation": "observations", "action": "actions", "incident": "incidents", "inspection_run": "inspection_runs",
              "permit": "work_permits", "site_form": "site_forms", "env_exception": "env_exceptions",
              "audit": "ims_audits", "management_review": "management_reviews",
              "spill": "chemical_spills", "change_request": "change_requests",
              "waste_manifest": "waste_manifests", "esg_period": "esg_periods", "drill": "drills"}


def require_view(user: AuthUser, site_id: str) -> None:
    if site_id not in view_sites(user):
        raise not_found()


def edition_label(r: dict) -> str:
    return f"{r['code']}:{r['edition']}" + (f" + {r['amendment']}" if r["amendment"] else "")


# ---------------------------------------------------------------- catalogue
@router.get("/standards")
async def standards(user: AuthUser = Depends(require_user())):
    if not view_sites(user) and not user.is_admin:
        raise not_found()
    rows = await db.q("select id,code,title,category,publisher from standards where org_id=$1 order by code", [user.org_id])
    editions = await db.q(
        """select e.id,e.standard_id,e.edition,e.amendment,e.publication_status,e.published_on,e.official_ref,e.verification,
                  e.verification_note,e.reviewer_name,e.reviewed_on from standard_editions e join standards s on s.id=e.standard_id
            where s.org_id=$1 order by e.published_on desc nulls last,e.edition desc""",
        [user.org_id],
    )
    for r in rows:
        r["editions"] = [e for e in editions if e["standard_id"] == r["id"]]
    return JSON({"standards": rows, "canEdit": user.can_safety_config, "sites": view_sites(user)}, headers=PRIVATE)


@router.post("/standards")
async def add_standard(body: Standard, user: AuthUser = Depends(require_user())):
    if not user.can_safety_config:
        raise forbidden()
    async with db.tx() as c:
        if await c.fetchval("select 1 from standards where org_id=$1 and lower(code)=lower($2)", user.org_id, body.code):
            raise conflict("This reference is already in the register.")
        row = await db.one(
            "insert into standards(org_id,code,title,category,publisher,added_by) values($1,$2,$3,$4,$5,$6) returning id",
            [user.org_id, body.code, body.title, body.category, body.publisher, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="standard", record_id=row["id"],
                    changes={"code": body.code, "category": body.category})
        return JSON(row, headers=PRIVATE)


@router.post("/standards/{sid}/editions")
async def add_edition(sid: str, body: Edition, user: AuthUser = Depends(require_user())):
    if not user.can_safety_config:
        raise forbidden()
    if body.verification != "unverified" and not (body.official_ref and body.reviewer_name and body.reviewed_on):
        raise bad_request("A verified edition needs the official reference, the reviewer's name and the review date.")
    async with db.tx() as c:
        if not await c.fetchval("select 1 from standards where id=$1 and org_id=$2", uuid_param(sid), user.org_id):
            raise not_found()
        if await c.fetchval("select 1 from standard_editions where standard_id=$1 and edition=$2 and amendment=$3", sid, body.edition, body.amendment):
            raise conflict("This edition is already in the register.")
        row = await db.one(
            """insert into standard_editions(standard_id,edition,amendment,publication_status,published_on,official_ref,verification,
                      verification_note,reviewer_name,reviewed_on,added_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id""",
            [sid, body.edition, body.amendment, body.publication_status, body.published_on, body.official_ref, body.verification,
             body.verification_note, body.reviewer_name, body.reviewed_on, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="standard_edition", record_id=row["id"],
                    changes={"edition": body.edition, "amendment": body.amendment, "status": body.publication_status, "verification": body.verification})
        return JSON(row, headers=PRIVATE)


class Verification(In):
    publication_status: Literal["published", "draft", "withdrawn"]
    published_on: date | None = None
    official_ref: Str2000 = Field(min_length=1)
    verification: Literal["verified_secondary", "verified_official"]
    verification_note: Str2000 = ""
    reviewer_name: Str200 = Field(min_length=1)
    reviewed_on: date


@router.put("/editions/{eid}/verification")
async def verify_edition(eid: str, body: Verification, user: AuthUser = Depends(require_user())):
    """A named reviewer confirms an edition against the publisher's catalogue. Until then a site cannot adopt it."""
    if not user.can_safety_config:
        raise forbidden()
    if body.reviewed_on > db.to_date(db.local_date()):
        raise bad_request("The review date cannot be in the future.")
    async with db.tx() as c:
        e = await db.one(
            "select e.id,e.verification from standard_editions e join standards s on s.id=e.standard_id where e.id=$1 and s.org_id=$2 for update of e",
            [uuid_param(eid), user.org_id],
            c,
        )
        if not e:
            raise not_found()
        await c.execute(
            """update standard_editions set publication_status=$2,published_on=$3,official_ref=$4,verification=$5,verification_note=$6,
                      reviewer_name=$7,reviewed_on=$8 where id=$1""",
            e["id"], body.publication_status, body.published_on, body.official_ref, body.verification, body.verification_note,
            body.reviewer_name, body.reviewed_on,
        )
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="standard_edition", record_id=e["id"],
                    changes={"verification": body.verification, "from": e["verification"], "status": body.publication_status, "reviewer": body.reviewer_name})
        return JSON({"id": e["id"]}, headers=PRIVATE)


# ---------------------------------------------------------------- one site's system
CONTROL_COLS = f"""k.id,k.site_id,k.edition_id,k.clause_ref,k.summary,k.process,k.control,k.expected_evidence,k.owner_user_id,k.reviewer_user_id,
                  k.active,k.version,st.code,e.edition,e.amendment,{NAME} as owner,
                  (select count(*) from evidence_links l where l.control_id=k.id)::int as evidence,
                  (select max(l.record_date) from evidence_links l where l.control_id=k.id) as latest_evidence,
                  rv.conclusion,rv.reviewed_on,rv.next_review,
                  (select a.state from site_standard_adoptions a where a.site_id=k.site_id and a.edition_id=k.edition_id
                    order by (a.state='retired'),a.decided_at desc limit 1) as adoption"""
CONTROL_FROM = """from ims_controls k join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id
                  join users u on u.id=k.owner_user_id left join people p on p.id=u.person_id
                  left join lateral (select conclusion,reviewed_on,next_review from ims_control_reviews r where r.control_id=k.id
                                     order by reviewed_on desc,recorded_at desc limit 1) rv on true"""


def with_state(k: dict, today: date) -> dict:
    """current = reviewed as current, review not overdue, and at least one linked record."""
    k["current"] = bool(k["conclusion"] == "current" and k["next_review"] and k["next_review"] >= today and k["evidence"] > 0)
    k["applicable"] = bool(k["active"] and k["adoption"] == "adopted")
    k["reference"] = edition_label(k)
    return k


@router.get("/sites/{site_id}")
async def site_system(site_id: str, export: bool = False, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_view(user, site_id)
    today = db.to_date(db.local_date())
    adoptions = await db.q(
        f"""select a.id,a.edition_id,a.state,a.basis,a.reason,a.adopted_on,a.retired_on,st.code,st.title,st.category,e.edition,e.amendment,
                   e.publication_status,e.verification,{NAME} as decided_by from site_standard_adoptions a
              join standard_editions e on e.id=a.edition_id join standards st on st.id=e.standard_id
              join users u on u.id=a.decided_by left join people p on p.id=u.person_id
             where a.site_id=$1 order by (a.state='retired'),st.code,a.adopted_on desc""",
        [site_id],
    )
    controls = [with_state(k, today) for k in await db.q(
        f"select {CONTROL_COLS} {CONTROL_FROM} where k.site_id=$1 order by st.code,e.edition,k.clause_ref", [site_id])]
    applicable = [k for k in controls if k["applicable"]]
    if export:
        links = await db.q(
            """select l.control_id,l.record_type,l.label,l.record_date,l.origin from evidence_links l join ims_controls k on k.id=l.control_id
                where k.site_id=$1 order by l.record_date""",
            [site_id],
        )
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", site_id=site_id, record_type="ims_control",
                        changes={"controls": len(controls), "links": len(links)})
        head = ["reference", "clause", "process", "control", "owner", "adoption", "review", "next_review", "evidence_type", "evidence", "evidence_date", "origin"]
        body = []
        for k in controls:
            mine = [l for l in links if l["control_id"] == k["id"]] or [None]
            for l in mine:
                body.append([k["reference"], k["clause_ref"], k["process"], k["control"], k["owner"], k["adoption"] or "", k["conclusion"] or "not reviewed",
                             k["next_review"] or "", l["record_type"] if l else "", l["label"] if l else "", l["record_date"] if l else "", l["origin"] if l else ""])
        return csv_response([head] + body, "evidence-index.csv")
    for a in adoptions:
        a["reference"] = edition_label(a)
    return JSON({
        "adoptions": adoptions, "controls": controls,
        "metric": {"applicable": len(applicable), "current": sum(1 for k in applicable if k["current"])},
        "canAdopt": user.is_site_head(site_id), "canWrite": user.is_officer_plus(site_id),
    }, headers=PRIVATE)


@router.post("/sites/{site_id}/adoptions")
async def adopt(site_id: str, body: Adoption, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_view(user, site_id)
    if not user.is_site_head(site_id):
        raise forbidden()
    if body.adopted_on > db.to_date(db.local_date()):
        raise bad_request("The adoption date cannot be in the future.")
    async with db.tx() as c:
        e = await db.one(
            "select e.publication_status,e.verification from standard_editions e join standards s on s.id=e.standard_id where e.id=$1 and s.org_id=$2",
            [body.edition_id, user.org_id],
            c,
        )
        if not e:
            raise not_found()
        if body.state == "adopted" and (e["publication_status"] != "published" or e["verification"] == "unverified"):
            raise conflict("Only a published edition whose catalogue entry has been verified can be adopted. Record a transition review instead.")
        if await c.fetchval("select 1 from site_standard_adoptions where site_id=$1 and edition_id=$2 and state<>'retired'", site_id, body.edition_id):
            raise conflict("This edition already has an open decision at the site. Retire it before recording another.")
        row = await db.one(
            """insert into site_standard_adoptions(site_id,edition_id,state,basis,reason,adopted_on,decided_by)
               values($1,$2,$3,$4,$5,$6,$7) returning id""",
            [site_id, body.edition_id, body.state, body.basis, body.reason, body.adopted_on, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=site_id, record_type="standard_adoption", record_id=row["id"],
                    changes={"editionId": body.edition_id, "state": body.state, "basis": body.basis}, reason=body.reason)
        # A new edition of a standard the site already works to: every existing control gets a line, an owner and a date.
        earlier = await c.fetchval(
            """select count(*) from ims_controls k join standard_editions e on e.id=k.edition_id where k.site_id=$1 and k.active and e.id<>$2
                  and e.standard_id=(select standard_id from standard_editions where id=$2)""",
            site_id, body.edition_id,
        )
        if earlier:
            if not body.gap_due_on or body.gap_due_on <= body.adopted_on:
                raise bad_request("This site already has controls under another edition of this standard. Give a date, after the decision date, by which the gap review is to be finished.")
            gap = await open_gap_review(c, user, site_id, body.edition_id, body.gap_due_on)
            row["gapReview"] = gap
        return JSON(row, headers=PRIVATE)


@router.post("/adoptions/{aid}/retire")
async def retire(aid: str, body: Retire, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        a = await db.one("select * from site_standard_adoptions where id=$1 for update", [uuid_param(aid)], c)
        if not a:
            raise not_found()
        require_view(user, a["site_id"])
        if not user.is_site_head(a["site_id"]):
            raise forbidden()
        if a["state"] == "retired":
            raise conflict("This decision is already retired.")
        if body.retired_on < a["adopted_on"] or body.retired_on > db.to_date(db.local_date()):
            raise bad_request("The retirement date lies between the adoption date and today.")
        # The decision row stays: controls and evidence recorded under this edition keep pointing at it.
        await c.execute("update site_standard_adoptions set state='retired',retired_on=$2,retired_by=$3 where id=$1", a["id"], body.retired_on, user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=a["site_id"], record_type="standard_adoption",
                    record_id=a["id"], changes={"state": "retired", "from": a["state"]}, reason=body.reason)
        return JSON({"id": a["id"]}, headers=PRIVATE)


# ---------------------------------------------------------------- controls, evidence, reviews
async def control_at(conn, user: AuthUser, kid: str, lock: bool = False) -> dict:
    k = await db.one(f"select {CONTROL_COLS} {CONTROL_FROM} where k.id=$1 and k.org_id=$2" + (" for update of k" if lock else ""),
                     [uuid_param(kid), user.org_id], conn)
    if not k:
        raise not_found()
    if k["site_id"] not in view_sites(user) and not (user.in_scope(k["site_id"]) and user.id in (k["owner_user_id"], k["reviewer_user_id"])):
        raise not_found()
    return with_state(k, db.to_date(db.local_date()))


async def save_control(body: Control, user: AuthUser, kid: str | None) -> JSON:
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        if not await c.fetchval("select 1 from site_standard_adoptions where site_id=$1 and edition_id=$2 and state<>'retired'", body.site_id, body.edition_id):
            raise conflict("Record the site's adoption or transition review of this edition first.")
        for uid in {body.owner_user_id, body.reviewer_user_id} - {None}:
            if not await user_has_site(c, uid, body.site_id):
                raise bad_request("Choose an owner and reviewer at this site.")
        if body.reviewer_user_id == body.owner_user_id:
            raise bad_request("The reviewer is a different person from the owner.")
        vals = [body.clause_ref, body.summary, body.process, body.control, body.expected_evidence, body.owner_user_id, body.reviewer_user_id]
        if kid:
            old = await control_at(c, user, kid, True)
            if old["site_id"] != body.site_id or old["edition_id"] != body.edition_id:
                raise bad_request("A control stays with its site and edition. Write a new control for another edition.")
            if old["version"] != body.version:
                raise conflict("The control was updated. Reload the current version.")
            await c.execute(
                """update ims_controls set clause_ref=$2,summary=$3,process=$4,control=$5,expected_evidence=$6,owner_user_id=$7,reviewer_user_id=$8,
                          version=version+1,updated_at=now() where id=$1""",
                old["id"], *vals,
            )
            row = {"id": old["id"]}
        else:
            row = await db.one(
                """insert into ims_controls(org_id,site_id,edition_id,clause_ref,summary,process,control,expected_evidence,owner_user_id,
                          reviewer_user_id,created_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) returning id""",
                [user.org_id, body.site_id, body.edition_id, *vals, user.id],
                c,
            )
        await audit(c, org_id=user.org_id, actor=user, action="update" if kid else "create", site_id=body.site_id, record_type="ims_control",
                    record_id=row["id"], changes={"clause": body.clause_ref, "process": body.process, "ownerUserId": body.owner_user_id})
        return JSON(row, headers=PRIVATE)


@router.post("/controls")
async def add_control(body: Control, user: AuthUser = Depends(require_user())):
    return await save_control(body, user, None)


@router.put("/controls/{kid}")
async def edit_control(kid: str, body: Control, user: AuthUser = Depends(require_user())):
    return await save_control(body, user, kid)


@router.get("/controls/{kid}")
async def control(kid: str, user: AuthUser = Depends(require_user())):
    k = await control_at(None, user, kid)
    k["links"] = await db.q(
        """select id,record_type,record_id,label,record_date,origin,note,linked_at from evidence_links where control_id=$1
            order by record_date desc,linked_at desc""",
        [k["id"]],
    )
    k["reviews"] = await db.q(
        f"""select r.conclusion,r.note,r.reviewed_on,r.next_review,{NAME} as reviewer from ims_control_reviews r
              join users u on u.id=r.reviewed_by left join people p on p.id=u.person_id where r.control_id=$1
             order by r.reviewed_on desc,r.recorded_at desc""",
        [k["id"]],
    )
    officer = user.is_officer_plus(k["site_id"])
    k["canWrite"] = officer
    k["canLink"] = (officer or k["owner_user_id"] == user.id) and user.role_set() != {"auditor"}
    k["canReview"] = user.id != k["owner_user_id"] and (user.id == k["reviewer_user_id"] or user.is_site_head(k["site_id"]))
    return JSON(k, headers=PRIVATE)


@router.post("/controls/{kid}/evidence")
async def link(kid: str, body: Evidence, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        k = await control_at(c, user, kid)
        if not (user.is_officer_plus(k["site_id"]) or k["owner_user_id"] == user.id):
            raise forbidden()
        record_id = body.record_id
        if not record_id and body.case_no and body.record_type in BY_CASE_NO:
            record_id = await c.fetchval(
                f"select id::text from {BY_CASE_NO[body.record_type]} where site_id=$1 and upper(case_no)=upper($2)", k["site_id"], body.case_no
            )
        found = await db.one(LOOKUP[body.record_type], [record_id], c) if record_id else None
        if not found or found["site_id"] != k["site_id"]:
            raise bad_request("No such record at this site. Check the type and the case number. Results count as evidence once validated.")
        row = await db.one(
            """insert into evidence_links(control_id,site_id,record_type,record_id,label,record_date,origin,note,linked_by)
               values($1,$2,$3,$4,$5,$6,'manual',$7,$8) on conflict (control_id,record_type,record_id) do nothing returning id""",
            [k["id"], k["site_id"], body.record_type, record_id, found["label"], found["on_date"], body.note, user.id],
            c,
        )
        if row:
            await audit(c, org_id=user.org_id, actor=user, action="create", site_id=k["site_id"], record_type="evidence_link", record_id=row["id"],
                        changes={"controlId": k["id"], "recordType": body.record_type, "recordId": record_id, "label": found["label"]})
        return JSON({"linked": bool(row), "label": found["label"]}, headers=PRIVATE)


@router.post("/controls/{kid}/reviews")
async def review(kid: str, body: Review, user: AuthUser = Depends(require_user())):
    require_writer(user)
    today = db.to_date(db.local_date())
    if body.reviewed_on > today or body.next_review <= body.reviewed_on:
        raise bad_request("The review date cannot be in the future and the next review comes after it.")
    async with db.tx() as c:
        k = await control_at(c, user, kid, True)
        if user.id == k["owner_user_id"]:
            raise forbidden("The owner's work is reviewed by someone else.")
        if not (user.id == k["reviewer_user_id"] or user.is_site_head(k["site_id"])):
            raise forbidden()
        if body.conclusion == "current" and not k["evidence"]:
            raise conflict("Link at least one record before concluding that the evidence is current.")
        row = await db.one(
            """insert into ims_control_reviews(control_id,conclusion,note,reviewed_on,next_review,reviewed_by)
               values($1,$2,$3,$4,$5,$6) returning id""",
            [k["id"], body.conclusion, body.note, body.reviewed_on, body.next_review, user.id],
            c,
        )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=k["site_id"], record_type="ims_control_review", record_id=row["id"],
                    changes={"controlId": k["id"], "conclusion": body.conclusion, "nextReview": body.next_review.isoformat()})
        return JSON(row, headers=PRIVATE)


@router.get("/evidence")
async def controls_for(recordType: RECORD, recordId: str, user: AuthUser = Depends(require_user())):
    """From an operational record back to the controls it evidences."""
    rows = await db.q(
        """select k.id,k.site_id,k.clause_ref,k.process,st.code,e.edition,e.amendment,l.origin from evidence_links l
             join ims_controls k on k.id=l.control_id join standard_editions e on e.id=k.edition_id join standards st on st.id=e.standard_id
            where l.record_type=$1 and l.record_id=$2 and k.org_id=$3 and k.site_id=any($4::uuid[]) order by st.code,k.clause_ref""",
        [recordType, uuid_param(recordId), user.org_id, view_sites(user)],
    )
    for r in rows:
        r["reference"] = edition_label(r)
    return JSON(rows, headers=PRIVATE)
