"""Chemical register: identity and hazards, the approved safety data sheet, stock by storage area, storage rules.

Everyone at a site can look up a chemical, where it is kept and its current approved SDS. Stock is the sum of the
recorded movements, never a typed total. A chemical can be received only once it is approved (through a change
request, or as existing stock when the register is first loaded) and has an SDS that a site head has approved.
Whether two hazard classes may share a storage area is the site's own reviewed rule, held as data.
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
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..pilot_files import EvidenceFile, download_file
from ..rbac import GROUP_ROLES, OVERSIGHT_ROLES, AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/chemicals")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
HAZARD = Literal["flammable", "oxidiser", "corrosive", "toxic", "health_hazard", "environmental", "gas_under_pressure", "explosive", "irritant"]
# People who plan, store or supervise: they see movements and may record receipts, issues and transfers.
REGISTER_ROLES = {"site_safety_officer", "site_head", "hse_manager", "action_owner", "verifier"} | OVERSIGHT_ROLES | GROUP_ROLES
STORE_ROLES = {"site_safety_officer", "site_head", "hse_manager", "action_owner"}
STOCK = """select area_id,sum(delta) as quantity from (
             select area_id,case kind when 'receipt' then quantity when 'adjustment' then sign*quantity else -quantity end as delta
               from chemical_movements where chemical_id=$1
             union all select to_area_id,quantity from chemical_movements where chemical_id=$1 and kind='transfer') x group by area_id"""


class Chemical(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    name: Str200 = Field(min_length=1)
    cas_no: Str200 = ""
    supplier: Str200 = ""
    hazard_classes: list[HAZARD] = Field(default_factory=list, max_length=9)
    unit: Literal["kg", "L"]


class Sds(In):
    previous_revision: int = Field(ge=0)
    supplier_revision: Str200 = Field(min_length=1)
    issued_on: date
    review_due: date | None = None
    document: EvidenceFile


class Movement(In):
    client_id: UuidStr
    kind: Literal["receipt", "issue", "transfer", "disposal", "adjustment"]
    area_id: UuidStr
    to_area_id: UuidStr | None = None
    quantity: Decimal = Field(gt=0)
    increase: bool = True  # adjustments only
    container: Str200 = ""
    batch_no: Str200 = ""
    expiry_on: date | None = None
    reference: Str200 = ""
    document: EvidenceFile | None = None
    note: Str2000 = ""


class Rule(In):
    site_id: UuidStr
    class_a: HAZARD
    class_b: HAZARD
    rule_ref: Str200 = Field(min_length=1)


def can_read_register(user: AuthUser, site_id: str) -> bool:
    return bool(user.roles_at(site_id) & REGISTER_ROLES)


def can_store(user: AuthUser, site_id: str) -> bool:
    return bool(user.roles_at(site_id) & STORE_ROLES)


async def chemical_at(conn, user: AuthUser, cid: str, lock: bool = False) -> dict:
    row = await db.one(
        "select c.*,s.code as site_code from chemicals c join sites s on s.id=c.site_id where c.id=$1 and c.org_id=$2" + (" for update of c" if lock else ""),
        [uuid_param(cid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if row["status"] != "approved" and not can_read_register(user, row["site_id"]):
        raise not_found()  # a proposal is not yet something for the shop floor
    return row


async def approved_sds(conn, chemical_id: str) -> dict | None:
    return await db.one(
        """select id,revision,supplier_revision,issued_on,review_due,approved_at,document->>'name' as document_name,document->>'sha256' as sha256
             from chemical_sds where chemical_id=$1 and approved_at is not null order by revision desc limit 1""",
        [chemical_id], conn)


async def storage_conflicts(conn, site_id: str, area_id: str, classes: list[str], exclude: str | None = None) -> list[dict]:
    """Chemicals already kept in an area that the site's approved rules say must not share it with these classes."""
    if not classes:
        return []
    return await db.q(
        """select c.code,c.name,r.rule_ref,r.class_a,r.class_b from storage_rules r
             join chemicals c on c.site_id=r.site_id and c.status='approved' and ($4::uuid is null or c.id<>$4)
            where r.site_id=$1 and r.approved_at is not null
              and ((r.class_a=any($3::text[]) and r.class_b=any(c.hazard_classes)) or (r.class_b=any($3::text[]) and r.class_a=any(c.hazard_classes)))
              and coalesce((select sum(case m.kind when 'receipt' then m.quantity when 'adjustment' then m.sign*m.quantity else -m.quantity end)
                              from chemical_movements m where m.chemical_id=c.id and m.area_id=$2),0)
                + coalesce((select sum(m.quantity) from chemical_movements m where m.chemical_id=c.id and m.kind='transfer' and m.to_area_id=$2),0) > 0
            order by c.code""",
        [site_id, area_id, classes, exclude], conn)


# ---------------------------------------------------------------- register
@router.get("")
async def register(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    wide = [s for s in sites if can_read_register(user, s)]
    rows = await db.q(
        """select c.id,c.site_id,s.code as site_code,c.code,c.name,c.cas_no,c.supplier,c.hazard_classes,c.unit,c.status,
                  (select max(d.revision) from chemical_sds d where d.chemical_id=c.id and d.approved_at is not null) as sds_revision,
                  (select d.review_due from chemical_sds d where d.chemical_id=c.id and d.approved_at is not null order by d.revision desc limit 1) as sds_review_due,
                  coalesce((select sum(case m.kind when 'receipt' then m.quantity when 'adjustment' then m.sign*m.quantity when 'transfer' then 0 else -m.quantity end)
                              from chemical_movements m where m.chemical_id=c.id),0) as stock,
                  (select string_agg(distinct a.code,', ') from chemical_movements m join areas a on a.id=coalesce(m.to_area_id,m.area_id) where m.chemical_id=c.id) as areas
             from chemicals c join sites s on s.id=c.site_id
            where c.org_id=$1 and c.site_id=any($2::uuid[]) and (c.status='approved' or c.site_id=any($3::uuid[])) and c.status<>'withdrawn'
            order by s.code,c.name""",
        [user.org_id, [siteId] if siteId else sites, wide])
    if export:
        if not wide:
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="chemical", changes={"rows": len(rows)})
        cols = ["site_code", "code", "name", "cas_no", "supplier", "unit", "stock", "areas", "status", "sds_revision", "sds_review_due"]
        return csv_response([cols + ["hazard_classes"]] + [[r[k] for k in cols] + [", ".join(r["hazard_classes"])] for r in rows], "chemical-register.csv")
    return JSON({"chemicals": rows, "officerSites": user.officer_sites(), "storeSites": [s for s in sites if can_store(user, s)]}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_read_register(user, site_id):
        raise forbidden()
    return JSON({
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "rules": await db.q(
            f"""select r.id,r.class_a,r.class_b,r.rule_ref,r.approved_at,r.author_id,{NAME} as author from storage_rules r
                  join users u on u.id=r.author_id left join people p on p.id=u.person_id where r.site_id=$1 order by r.class_a,r.class_b""",
            [site_id]),
        "canPropose": user.is_officer_plus(site_id), "canApprove": user.is_site_head(site_id),
    }, headers=PRIVATE)


@router.post("")
async def add_existing(body: Chemical, user: AuthUser = Depends(require_user())):
    """Load a chemical that is already on site. A new chemical comes in through a change request instead."""
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        if await c.fetchval("select 1 from chemicals where site_id=$1 and upper(code)=upper($2)", body.site_id, body.code):
            raise conflict("A chemical with this code is already in the register.")
        row = await db.one(
            """insert into chemicals(org_id,site_id,code,name,cas_no,supplier,hazard_classes,unit,status,basis,created_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,'approved','existing',$9) returning id""",
            [user.org_id, body.site_id, body.code.upper(), body.name, body.cas_no, body.supplier, sorted(set(body.hazard_classes)), body.unit, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="chemical", record_id=row["id"],
                    changes={"code": body.code.upper(), "name": body.name, "basis": "existing", "hazards": sorted(set(body.hazard_classes))})
        return JSON(row, headers=PRIVATE)


@router.get("/{cid}")
async def chemical(cid: str, user: AuthUser = Depends(require_user())):
    row = await chemical_at(None, user, cid)
    site, wide = row["site_id"], can_read_register(user, row["site_id"])
    row["sds"] = await approved_sds(None, row["id"])
    row["stock"] = await db.q(
        f"select a.id as area_id,a.code,a.name_i18n,x.quantity from ({STOCK}) x join areas a on a.id=x.area_id where x.quantity<>0 order by a.code", [row["id"]])
    row["sdsRevisions"] = await db.q(
        f"""select d.revision,d.supplier_revision,d.issued_on,d.review_due,d.approved_at,d.recorded_by,{NAME} as recorded_name from chemical_sds d
              join users u on u.id=d.recorded_by left join people p on p.id=u.person_id where d.chemical_id=$1 order by d.revision desc""",
        [row["id"]]) if wide else []
    row["movements"] = await db.q(
        f"""select m.id,m.kind,m.quantity,m.sign,m.container,m.batch_no,m.expiry_on,m.reference,m.note,m.at,a.code as area,t.code as to_area,
                   m.document->>'name' as document_name,{NAME} as recorded_by,(m.expiry_on is not null and m.expiry_on<current_date) as expired
              from chemical_movements m join areas a on a.id=m.area_id left join areas t on t.id=m.to_area_id
              join users u on u.id=m.recorded_by left join people p on p.id=u.person_id where m.chemical_id=$1 order by m.at desc limit 200""",
        [row["id"]]) if wide else []
    writer = not user.is_read_only
    latest = row["sdsRevisions"][0] if row["sdsRevisions"] else None
    row["canRecordSds"] = writer and user.is_officer_plus(site) and row["status"] != "withdrawn"
    row["canApproveSds"] = bool(writer and latest and not latest["approved_at"] and user.is_site_head(site) and latest["recorded_by"] != user.id)
    row["canMove"] = writer and can_store(user, site) and row["status"] == "approved" and bool(row["sds"])
    row["canDispose"] = row["canMove"] and user.is_officer_plus(site)
    row["wide"] = wide
    return JSON(row, headers=PRIVATE)


# ---------------------------------------------------------------- safety data sheet
@router.post("/{cid}/sds")
async def record_sds(cid: str, body: Sds, user: AuthUser = Depends(require_user())):
    require_writer(user)
    doc = body.document.verified()
    async with db.tx() as c:
        row = await chemical_at(c, user, cid, True)
        require_officer(user, row["site_id"])
        if row["status"] == "withdrawn":
            raise conflict("This chemical was withdrawn.")
        rev = await c.fetchval("select coalesce(max(revision),0) from chemical_sds where chemical_id=$1", row["id"])
        if rev != body.previous_revision:
            raise conflict("A newer SDS revision was recorded. Reload it.")
        if body.issued_on > db.to_date(db.local_date()) or (body.review_due and body.review_due <= body.issued_on):
            raise bad_request("The issue date cannot be in the future and the review date comes after it.")
        saved = await db.one(
            """insert into chemical_sds(chemical_id,revision,supplier_revision,issued_on,review_due,document,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7) returning id,revision""",
            [row["id"], rev + 1, body.supplier_revision, body.issued_on, body.review_due, doc, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=row["site_id"], record_type="chemical_sds", record_id=saved["id"],
                    changes={"chemical": row["code"], "revision": saved["revision"], "sha256": doc["sha256"]})
        return JSON(saved, headers=PRIVATE)


@router.post("/{cid}/sds/{revision}/approve")
async def approve_sds(cid: str, revision: int, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        row = await chemical_at(c, user, cid, True)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        d = await db.one("select id,revision,recorded_by,approved_at from chemical_sds where chemical_id=$1 order by revision desc limit 1", [row["id"]], c)
        if not d or d["revision"] != revision or d["approved_at"]:
            raise conflict("Only the latest recorded SDS can be approved.")
        if d["recorded_by"] == user.id:
            raise forbidden("A different person approves the safety data sheet.")
        await c.execute("update chemical_sds set approved_by=$2,approved_at=now() where id=$1", d["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="chemical_sds", record_id=d["id"],
                    changes={"chemical": row["code"], "revision": revision, "approved": True})
        return JSON({"revision": revision}, headers=PRIVATE)


@router.get("/{cid}/sds/{revision}/document")
async def sds_document(cid: str, revision: int, user: AuthUser = Depends(require_user())):
    """The approved sheet is for everyone at the site. An unapproved or earlier one is for the register roles."""
    async with db.tx() as c:
        row = await chemical_at(c, user, cid)
        d = await db.one("select id,document,approved_at from chemical_sds where chemical_id=$1 and revision=$2", [row["id"], revision], c)
        current = await approved_sds(c, row["id"])
        if not d or not (can_read_register(user, row["site_id"]) or (current and current["revision"] == revision)):
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="chemical_sds", record_id=d["id"])
        return download_file(d["document"])


# ---------------------------------------------------------------- stock movements
@router.post("/{cid}/movements")
async def move(cid: str, body: Movement, user: AuthUser = Depends(require_user())):
    require_writer(user)
    doc = body.document.verified() if body.document else None
    async with db.tx() as c:
        row = await chemical_at(c, user, cid, True)
        site = row["site_id"]
        if not can_store(user, site):
            raise forbidden()
        prior = await db.one("select id,chemical_id from chemical_movements where client_id=$1", [body.client_id], c)
        if prior:
            if prior["chemical_id"] != row["id"]:
                raise conflict("The movement identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if row["status"] != "approved" or not await approved_sds(c, row["id"]):
            raise conflict("This chemical cannot be moved until it is approved and has an approved safety data sheet.")
        if body.kind in ("disposal", "adjustment") and not user.is_officer_plus(site):
            raise forbidden("A site officer records disposals and stock corrections.")
        if (body.kind == "transfer") != bool(body.to_area_id) or body.to_area_id == body.area_id:
            raise bad_request("A transfer names a different area to move to; other movements do not.")
        if body.kind == "disposal" and not (doc and body.reference):
            raise bad_request("A disposal needs the receipt or manifest number and the document.")
        if body.kind == "adjustment" and not body.note:
            raise bad_request("Say why the stock figure is being corrected.")
        areas = [body.area_id] + ([body.to_area_id] if body.to_area_id else [])
        if await c.fetchval("select count(*) from areas where site_id=$1 and id=any($2::uuid[]) and deleted_at is null", site, areas) != len(areas):
            raise bad_request("Choose storage areas of this site.")
        arriving = body.area_id if body.kind == "receipt" else body.to_area_id
        if arriving:
            clash = await storage_conflicts(c, site, arriving, row["hazard_classes"], row["id"])
            if clash:
                k = clash[0]
                raise conflict(f"The site's storage rule {k['rule_ref']} does not allow this chemical in the same area as {k['code']} {k['name']}.")
        sign = 1 if body.kind == "receipt" or (body.kind == "adjustment" and body.increase) else -1
        if sign < 0:
            held = await c.fetchval(f"select coalesce((select quantity from ({STOCK}) x where area_id=$2),0)", row["id"], body.area_id)
            if body.quantity > held:
                raise conflict(f"Only {held:g} {row['unit']} is recorded in that area.")
        saved = await db.one(
            """insert into chemical_movements(client_id,chemical_id,site_id,kind,area_id,to_area_id,quantity,sign,container,batch_no,expiry_on,reference,document,note,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15) returning id""",
            [body.client_id, row["id"], site, body.kind, body.area_id, body.to_area_id, body.quantity, sign, body.container, body.batch_no, body.expiry_on,
             body.reference, doc, body.note, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=site, record_type="chemical_movement", record_id=saved["id"],
                    changes={"chemical": row["code"], "kind": body.kind, "quantity": body.quantity, "sign": sign, "areaId": body.area_id, "toAreaId": body.to_area_id,
                             "sha256": doc["sha256"] if doc else None}, reason=body.note)
        return JSON(saved, headers=PRIVATE)


@router.get("/movements/{mid}/document")
async def movement_document(mid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        m = await db.one("select site_id,document from chemical_movements where id=$1", [uuid_param(mid)], c)
        if not m or not m["document"] or not user.in_scope(m["site_id"]) or not can_read_register(user, m["site_id"]):
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=m["site_id"], record_type="chemical_movement", record_id=mid)
        return download_file(m["document"])


# ---------------------------------------------------------------- storage rules
@router.post("/rules")
async def propose_rule(body: Rule, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    a, b = sorted([body.class_a, body.class_b])
    if a == b:
        raise bad_request("A storage rule names two different hazard classes.")
    async with db.tx() as c:
        if await c.fetchval("select 1 from storage_rules where site_id=$1 and class_a=$2 and class_b=$3", body.site_id, a, b):
            raise conflict("This pair already has a rule.")
        row = await db.one("insert into storage_rules(site_id,class_a,class_b,rule_ref,author_id) values($1,$2,$3,$4,$5) returning id",
                           [body.site_id, a, b, body.rule_ref, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=body.site_id, record_type="storage_rule", record_id=row["id"],
                    changes={"classes": [a, b], "ref": body.rule_ref})
        return JSON(row, headers=PRIVATE)


@router.post("/rules/{rid}/approve")
async def approve_rule(rid: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        r = await db.one("select * from storage_rules where id=$1 for update", [uuid_param(rid)], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        if not user.is_site_head(r["site_id"]) or r["author_id"] == user.id:
            raise forbidden("A site head who did not write the rule approves it.")
        if r["approved_at"]:
            raise conflict("This rule is already approved.")
        await c.execute("update storage_rules set approved_by=$2,approved_at=now() where id=$1", r["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", site_id=r["site_id"], record_type="storage_rule", record_id=r["id"],
                    changes={"approved": True})
        return JSON({"id": r["id"]}, headers=PRIVATE)
