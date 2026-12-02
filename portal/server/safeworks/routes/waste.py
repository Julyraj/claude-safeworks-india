"""Waste register: streams, what was generated, and each dispatch followed to its receipt.

The quantity in storage is what was generated minus what was dispatched, so more cannot leave than is recorded.
A manifest stays open until the receiving facility's receipt is recorded with its document. A received quantity
that differs from the dispatched one needs an explanation and is accepted by a site head who did not dispatch it.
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
from ..numbers import next_case_no
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from .chemicals import can_read_register, can_store
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/waste")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
STORED = """coalesce((select sum(e.quantity) from waste_entries e where e.stream_id=w.id and e.voided_at is null),0)
          - coalesce((select sum(m.quantity) from waste_manifests m where m.stream_id=w.id),0)"""


class Stream(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    name: Str200 = Field(min_length=2)
    category: Literal["hazardous", "non_hazardous", "used_oil", "e_waste", "battery", "sludge", "biomedical", "construction", "other"]
    unit: Literal["kg", "L", "nos"]
    storage_area_id: UuidStr | None = None
    authorisation_ref: Str200 = ""


class Entry(In):
    client_id: UuidStr
    generated_on: date
    quantity: Decimal = Field(gt=0)
    source: Str200 = ""


class Void(In):
    reason: Str2000 = Field(min_length=1)


class Dispatch(In):
    client_id: UuidStr
    stream_id: UuidStr
    dispatched_on: date
    quantity: Decimal = Field(gt=0)
    transporter: Str200 = Field(min_length=1)
    vehicle_no: Str200 = ""
    facility: Str200 = Field(min_length=1)
    route: Literal["recycling", "recovery", "co_processing", "incineration", "landfill", "other"]
    manifest_no: Str200 = Field(min_length=1)
    document: EvidenceFile


class Receipt(In):
    revision: int = Field(ge=1)
    received_on: date
    received_quantity: Decimal = Field(ge=0)
    receipt: EvidenceFile
    difference_note: Str2000 = ""


class Reconcile(In):
    revision: int = Field(ge=1)
    note: Str2000 = Field(min_length=1)


async def stream_at(conn, user: AuthUser, sid: str, lock: bool = False) -> dict:
    row = await db.one(
        f"""select w.*,s.code as site_code,a.code as area_code,{STORED} as stored from waste_streams w join sites s on s.id=w.site_id
              left join areas a on a.id=w.storage_area_id where w.id=$1 and w.org_id=$2""" + (" for update of w" if lock else ""),
        [uuid_param(sid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if not can_read_register(user, row["site_id"]):
        raise not_found()
    return row


MANIFEST = f"""select m.*,m.document->>'name' as document_name,m.receipt->>'name' as receipt_name,m.receipt->>'sha256' as receipt_sha256,
                      s.code as site_code,w.code as stream_code,w.name as stream_name,w.category,w.unit,{NAME} as dispatcher,
                      case when m.receipt is null then current_date - m.dispatched_on end as days_waiting,
                      m.quantity - m.received_quantity as difference
                 from waste_manifests m join sites s on s.id=m.site_id join waste_streams w on w.id=m.stream_id
                 join users u on u.id=m.dispatched_by left join people p on p.id=u.person_id"""
HIDE = ("document", "receipt")


async def manifest_at(conn, user: AuthUser, mid: str, revision: int | None = None) -> dict:
    row = await db.one(MANIFEST + " where m.id=$1 and m.org_id=$2" + (" for update of m" if revision is not None else ""), [uuid_param(mid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if not can_read_register(user, row["site_id"]):
        raise not_found()
    if revision is not None and row["revision"] != revision:
        raise conflict("The manifest was updated. Reload the current revision.")
    return row


def shown(user: AuthUser, row: dict) -> dict:
    site, writer = row["site_id"], user.role_set() != {"auditor"}
    out = {k: v for k, v in row.items() if k not in HIDE}
    out["canReceive"] = writer and user.is_officer_plus(site) and row["status"] == "dispatched"
    out["canReconcile"] = writer and user.is_site_head(site) and row["status"] == "received" and user.id != row["dispatched_by"]
    return out


@router.get("")
async def streams(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    sites = [s for s in user.sites_in_scope() if can_read_register(user, s)]
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        f"""select w.id,w.site_id,s.code as site_code,w.code,w.name,w.category,w.unit,w.authorisation_ref,w.status,a.code as area_code,{STORED} as stored,
                   coalesce((select sum(e.quantity) from waste_entries e where e.stream_id=w.id and e.voided_at is null),0) as generated,
                   coalesce((select sum(m.quantity) from waste_manifests m where m.stream_id=w.id),0) as dispatched,
                   (select count(*) from waste_manifests m where m.stream_id=w.id and m.receipt is null)::int as awaiting_receipt,
                   (select count(*) from waste_manifests m where m.stream_id=w.id and m.status='received')::int as unreconciled
              from waste_streams w join sites s on s.id=w.site_id left join areas a on a.id=w.storage_area_id
             where w.org_id=$1 and w.site_id=any($2::uuid[]) order by s.code,w.code""", [user.org_id, [siteId] if siteId else sites])
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="waste_stream", changes={"rows": len(rows)})
        cols = ["site_code", "code", "name", "category", "unit", "area_code", "authorisation_ref", "generated", "dispatched", "stored", "awaiting_receipt", "unreconciled"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "waste-register.csv")
    return JSON({"streams": rows, "sites": sites, "officerSites": user.officer_sites(), "storeSites": [s for s in sites if can_store(user, s)]}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_read_register(user, site_id):
        raise forbidden()
    return JSON({"areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id])}, headers=PRIVATE)


@router.post("/streams")
async def add_stream(body: Stream, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        if await c.fetchval("select 1 from waste_streams where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A waste stream with this code already exists at the site.")
        if body.storage_area_id and not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.storage_area_id, body.site_id):
            raise bad_request("Choose an area of this site.")
        row = await db.one(
            """insert into waste_streams(org_id,site_id,code,name,category,unit,storage_area_id,authorisation_ref,created_by)
               values($1,$2,upper($3),$4,$5,$6,$7,$8,$9) returning id""",
            [user.org_id, body.site_id, body.code, body.name, body.category, body.unit, body.storage_area_id, body.authorisation_ref, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="waste_stream", record_id=row["id"],
                    changes={"code": body.code.upper(), "category": body.category, "unit": body.unit})
        return JSON(row, headers=PRIVATE)


async def stream_detail(conn, user: AuthUser, sid: str) -> dict:
    row = await stream_at(conn, user, sid)
    row["entries"] = await db.q(
        f"""select e.id,e.generated_on,e.quantity,e.source,e.entered_at,e.voided_at,e.void_reason,{NAME} as entered_by
              from waste_entries e join users u on u.id=e.entered_by left join people p on p.id=u.person_id
             where e.stream_id=$1 order by e.generated_on desc,e.entered_at desc limit 300""", [row["id"]], conn)
    row["manifests"] = [shown(user, m) for m in await db.q(MANIFEST + " where m.stream_id=$1 order by m.dispatched_on desc,m.created_at desc limit 200", [row["id"]], conn)]
    writer = user.role_set() != {"auditor"}
    row["canEnter"] = writer and can_store(user, row["site_id"]) and row["status"] == "active"
    row["canDispatch"] = writer and user.is_officer_plus(row["site_id"]) and row["status"] == "active"
    return row


@router.get("/streams/{sid}")
async def stream(sid: str, user: AuthUser = Depends(require_user())):
    return JSON(await stream_detail(None, user, sid), headers=PRIVATE)


@router.post("/streams/{sid}/entries")
async def add_entry(sid: str, body: Entry, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        w = await stream_at(c, user, sid, lock=True)
        if not can_store(user, w["site_id"]):
            raise forbidden()
        prior = await db.one("select id,stream_id from waste_entries where client_id=$1", [body.client_id], c)
        if prior:
            if prior["stream_id"] != w["id"]:
                raise conflict("The entry identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if w["status"] != "active":
            raise conflict("This waste stream is retired.")
        if body.generated_on > db.to_date(db.local_date()):
            raise bad_request("The date cannot be in the future.")
        saved = await db.one("insert into waste_entries(client_id,stream_id,generated_on,quantity,source,entered_by) values($1,$2,$3,$4,$5,$6) returning id",
                             [body.client_id, w["id"], body.generated_on, body.quantity, body.source, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=w["site_id"], record_type="waste_entry", record_id=saved["id"],
                    changes={"stream": w["code"], "on": body.generated_on, "quantity": body.quantity, "source": body.source})
        return JSON(saved, headers=PRIVATE)


@router.post("/entries/{eid}/void")
async def void_entry(eid: str, body: Void, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        e = await db.one("select id,stream_id,quantity,voided_at from waste_entries where id=$1", [uuid_param(eid)], c)
        if not e:
            raise not_found()
        w = await stream_at(c, user, e["stream_id"], lock=True)
        require_officer(user, w["site_id"])
        if e["voided_at"]:
            raise conflict("This entry is already voided.")
        if e["quantity"] > w["stored"]:
            raise conflict("This quantity has already been dispatched. Correct the manifest's receipt instead.")
        await c.execute("update waste_entries set voided_at=now(),voided_by=$2,void_reason=$3 where id=$1", e["id"], user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=w["site_id"], record_type="waste_entry", record_id=e["id"],
                    changes={"stream": w["code"], "voided": True, "quantity": e["quantity"]}, reason=body.reason)
        return JSON(await stream_detail(c, user, w["id"]), headers=PRIVATE)


@router.get("/manifests")
async def manifests(siteId: str | None = None, status: str = "open", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = [s for s in user.sites_in_scope() if can_read_register(user, s)]
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(MANIFEST + """ where m.org_id=$1 and m.site_id=any($2::uuid[]) and ($3='all' or m.status<>'reconciled')
                                    order by (m.status='reconciled'),m.dispatched_on desc limit 500""", [user.org_id, [siteId] if siteId else sites, status])
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="waste_manifest", changes={"rows": len(rows)})
        cols = ["case_no", "site_code", "stream_code", "category", "dispatched_on", "quantity", "unit", "transporter", "vehicle_no", "facility", "route", "manifest_no",
                "status", "received_on", "received_quantity", "difference", "difference_note", "days_waiting", "receipt_sha256"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "waste-manifests.csv")
    return JSON({"manifests": [shown(user, r) for r in rows]}, headers=PRIVATE)


@router.post("/manifests")
async def dispatch(body: Dispatch, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        prior = await db.one("select id,case_no,stream_id from waste_manifests where client_id=$1", [body.client_id], c)
        if prior:
            if prior["stream_id"] != body.stream_id:
                raise conflict("The manifest identifier is already in use.")
            return JSON({"id": prior["id"], "case_no": prior["case_no"]}, headers=PRIVATE)
        w = await stream_at(c, user, body.stream_id, lock=True)
        require_officer(user, w["site_id"])
        if w["status"] != "active":
            raise conflict("This waste stream is retired.")
        if body.dispatched_on > db.to_date(db.local_date()):
            raise bad_request("The dispatch date cannot be in the future.")
        if body.quantity > w["stored"]:
            raise conflict(f"Only {w['stored']:g} {w['unit']} is recorded in storage for this stream. Record what was generated first.")
        doc = body.document.verified()
        case_no = await next_case_no(c, w["site_code"], "wst")
        row = await db.one(
            """insert into waste_manifests(client_id,org_id,site_id,case_no,stream_id,dispatched_on,quantity,transporter,vehicle_no,facility,route,manifest_no,
                      document,dispatched_by) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id,case_no""",
            [body.client_id, user.org_id, w["site_id"], case_no, w["id"], body.dispatched_on, body.quantity, body.transporter, body.vehicle_no, body.facility,
             body.route, body.manifest_no, doc, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=w["site_id"], record_type="waste_manifest", record_id=row["id"],
                    changes={"caseNo": case_no, "stream": w["code"], "quantity": body.quantity, "facility": body.facility, "route": body.route,
                             "manifestNo": body.manifest_no, "sha256": doc["sha256"]})
        return JSON(row, headers=PRIVATE)


@router.get("/manifests/{mid}")
async def manifest(mid: str, user: AuthUser = Depends(require_user())):
    return JSON(shown(user, await manifest_at(None, user, mid)), headers=PRIVATE)


@router.post("/manifests/{mid}/receipt")
async def record_receipt(mid: str, body: Receipt, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        m = await manifest_at(c, user, mid, body.revision)
        require_officer(user, m["site_id"])
        if m["status"] != "dispatched":
            raise conflict("This manifest already has its receipt.")
        if not m["dispatched_on"] <= body.received_on <= db.to_date(db.local_date()):
            raise bad_request("The receipt date lies between the dispatch and today.")
        same = body.received_quantity == m["quantity"]
        if not same and not body.difference_note:
            raise bad_request("The received quantity differs from the dispatched one. Say why.")
        doc = body.receipt.verified()
        await c.execute(
            """update waste_manifests set status=$2,received_on=$3,received_quantity=$4,receipt=$5,receipt_by=$6,receipt_at=now(),difference_note=$7,
                      revision=revision+1 where id=$1""",
            m["id"], "reconciled" if same else "received", body.received_on, body.received_quantity, doc, user.id, body.difference_note)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=m["site_id"], record_type="waste_manifest", record_id=m["id"],
                    changes={"event": "receipt", "receivedQuantity": body.received_quantity, "dispatched": m["quantity"], "sha256": doc["sha256"]},
                    reason=body.difference_note)
        return JSON(shown(user, await manifest_at(c, user, m["id"])), headers=PRIVATE)


@router.post("/manifests/{mid}/reconcile")
async def reconcile(mid: str, body: Reconcile, user: AuthUser = Depends(require_user())):
    """A site head who did not dispatch the load accepts the explained difference."""
    require_writer(user)
    async with db.tx() as c:
        m = await manifest_at(c, user, mid, body.revision)
        if not user.is_site_head(m["site_id"]):
            raise forbidden()
        if user.id == m["dispatched_by"]:
            raise forbidden("A different person from the one who dispatched the load accepts the difference.")
        if m["status"] != "received":
            raise conflict("Only a manifest whose received quantity differs is waiting for this.")
        await c.execute("update waste_manifests set status='reconciled',reconciled_by=$2,reconciled_at=now(),revision=revision+1 where id=$1", m["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=m["site_id"], record_type="waste_manifest", record_id=m["id"],
                    changes={"event": "reconciled", "difference": m["difference"]}, reason=body.note)
        return JSON(shown(user, await manifest_at(c, user, m["id"])), headers=PRIVATE)


@router.get("/manifests/{mid}/documents/{kind}")
async def manifest_document(mid: str, kind: Literal["manifest", "receipt"], user: AuthUser = Depends(require_user())):
    m = await manifest_at(None, user, mid)
    doc = m["document"] if kind == "manifest" else m["receipt"]
    if not doc:
        raise not_found()
    return download_file(doc)
