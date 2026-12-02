"""Site water meters and the water balance.

A meter is a point on the site: a borewell, a purchased supply, a consumption point, a discharge point or a storage
tank. Volumes are worked out from the readings each time they are asked for, so a late or corrected reading changes
the balance by itself and every figure can be traced to its entries.

Rules that keep the figure honest:
- a totaliser needs a starting reading (baseline) before its first reading, after a replacement or reset, and after
  an estimate, so a period without readings is never counted twice;
- a reading lower than the one before it is refused unless the meter has a rollover value;
- an estimate always carries its reason and stays labelled as an estimate;
- a wrong entry is voided with a reason and stays on the record;
- recycled water is shown beside fresh withdrawal and never added into it.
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
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from .chemicals import can_read_register, can_store
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/water")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
WITHDRAWAL = ("groundwater", "purchased", "rainwater")
KINDS = {"totaliser": {"reading", "baseline", "estimate"}, "volume": {"volume", "estimate"}, "level": {"level"}}
ZERO = Decimal(0)


class Meter(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,16}$")
    name: Str200 = Field(min_length=2)
    role: Literal["groundwater", "purchased", "rainwater", "consumption", "discharge", "storage"]
    water_type: Literal["fresh", "recycled"] = "fresh"
    kind: Literal["totaliser", "volume", "level"]
    area_id: UuidStr | None = None
    rollover_at: Decimal | None = Field(default=None, gt=0)


class Reading(In):
    client_id: UuidStr
    reading_on: date
    kind: Literal["reading", "baseline", "estimate", "volume", "level"]
    value: Decimal | None = Field(default=None, ge=0)
    volume_kl: Decimal | None = Field(default=None, ge=0)
    reason: Str2000 = ""
    reference: Str200 = ""
    document: EvidenceFile | None = None


class Retire(In):
    on: date
    reason: Str2000 = Field(min_length=1)


class Void(In):
    reason: Str2000 = Field(min_length=1)


def walk(meter: dict, rows: list[dict]) -> list[dict]:
    """Give each entry (oldest first) the volume it adds, in kL, and a flag: baseline, estimate, rollover, or a fault."""
    prev, out = None, []
    for r in rows:
        volume, flag = None, ""
        if r["kind"] == "volume":
            volume = r["volume_kl"]
        elif r["kind"] == "estimate":
            volume, flag, prev = r["volume_kl"], "estimate", None
        elif r["kind"] == "baseline":
            volume, flag, prev = ZERO, "baseline", r["value"]
        elif r["kind"] == "reading":
            if prev is None:
                flag = "no_baseline"
            else:
                volume = r["value"] - prev
                if volume < 0:
                    if meter["rollover_at"] and prev <= meter["rollover_at"]:
                        volume, flag = meter["rollover_at"] - prev + r["value"], "rollover"
                    else:
                        volume, flag = None, "decrease"
                prev = r["value"]
        out.append({**r, "volume": volume, "flag": flag})
    return out


async def entries(conn, meter_id: str) -> list[dict]:
    return await db.q(
        f"""select r.id,r.reading_on,r.kind,r.value,r.volume_kl,r.reason,r.reference,r.document->>'name' as document_name,r.entered_at,
                   (r.entered_at at time zone '{db.TZ.key}')::date > r.reading_on as late,{NAME} as entered_by
              from water_readings r join users u on u.id=r.entered_by left join people p on p.id=u.person_id
             where r.meter_id=$1 and r.voided_at is null order by r.reading_on,r.entered_at,r.id""", [meter_id], conn)


async def meter_at(conn, user: AuthUser, mid: str, lock: bool = False) -> dict:
    row = await db.one(
        """select m.*,s.code as site_code,a.code as area_code from water_meters m join sites s on s.id=m.site_id left join areas a on a.id=m.area_id
            where m.id=$1 and m.org_id=$2""" + (" for update of m" if lock else ""), [uuid_param(mid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    if not can_read_register(user, row["site_id"]):
        raise not_found()
    return row


def period_of(meter: dict, rows: list[dict], d_from: date, d_to: date) -> dict:
    """One meter's part of a period: the entries dated inside it, their sum, and why the sum may be incomplete."""
    if meter["retired_on"]:
        d_to = min(d_to, meter["retired_on"])  # a meter taken out of use owes no reading after its last day
    inside = [r for r in rows if d_from <= r["reading_on"] <= d_to and r["volume"] is not None]
    gaps = []
    if meter["kind"] == "totaliser":
        dated = [r["reading_on"] for r in rows if r["reading_on"] <= d_to]
        if not dated:
            gaps.append("no_reading")
        else:
            if min(dated) > d_from:
                gaps.append("starts_late")
            if max(dated) < d_to:
                gaps.append("no_closing_reading")
    return {"id": meter["id"], "code": meter["code"], "name": meter["name"], "role": meter["role"], "water_type": meter["water_type"], "kind": meter["kind"],
            "area_code": meter.get("area_code"), "total": sum((r["volume"] for r in inside), ZERO), "estimated": any(r["flag"] == "estimate" for r in inside),
            "gaps": gaps, "entries": inside}


async def balance(conn, site_id: str, d_from: date, d_to: date) -> dict:
    meters = await db.q(
        """select m.*,a.code as area_code from water_meters m left join areas a on a.id=m.area_id where m.site_id=$1 order by m.role,m.code""", [site_id], conn)
    parts, storage = [], {"opening": None, "closing": None, "change": None, "gaps": []}
    for m in meters:
        if m["retired_on"] and m["retired_on"] < d_from:
            continue  # out of use before the period began
        rows = await entries(conn, m["id"])
        if m["kind"] == "level":
            before = [r["value"] for r in rows if r["reading_on"] < d_from]
            upto = [r["value"] for r in rows if r["reading_on"] <= d_to]
            if before and upto:
                storage["opening"] = (storage["opening"] or ZERO) + before[-1]
                storage["closing"] = (storage["closing"] or ZERO) + upto[-1]
            else:
                storage["gaps"].append(m["code"])
            continue
        parts.append(period_of(m, walk(m, rows), d_from, d_to))
    if storage["opening"] is not None and not storage["gaps"]:
        storage["change"] = storage["closing"] - storage["opening"]
    flows = await db.q(
        """select f.stream,coalesce(sum(f.volume_kl),0) as total,count(*) filter (where f.qualifier='missing')::int as missing,
                  count(*) filter (where f.qualifier='estimated')::int as estimated,count(*)::int as days
             from plant_flows f join treatment_plants t on t.id=f.plant_id
            where t.site_id=$1 and f.superseded_at is null and f.flow_date between $2 and $3 group by f.stream""", [site_id, d_from, d_to], conn)
    plant = {s: next((f for f in flows if f["stream"] == s), {"total": ZERO, "missing": 0, "estimated": 0, "days": 0}) for s in ("inlet", "outlet", "reuse", "discharge")}
    total = lambda pick: sum((p["total"] for p in parts if pick(p)), ZERO)  # noqa: E731
    withdrawal = total(lambda p: p["role"] in WITHDRAWAL)
    fresh_use = total(lambda p: p["role"] == "consumption" and p["water_type"] == "fresh")
    recycled_use = total(lambda p: p["role"] == "consumption" and p["water_type"] == "recycled")
    reuse = plant["reuse"]["total"]
    has_use = any(p["role"] == "consumption" and p["water_type"] == "fresh" for p in parts)
    return {
        "from": d_from, "to": d_to, "meters": parts, "storage": storage,
        "withdrawal": withdrawal, "bySource": {r: total(lambda p, r=r: p["role"] == r) for r in WITHDRAWAL},
        "freshUse": fresh_use, "recycledUse": recycled_use, "reuse": reuse, "totalUse": withdrawal + reuse,
        "treated": plant["outlet"]["total"], "toTreatment": plant["inlet"]["total"],
        "discharge": plant["discharge"]["total"] + total(lambda p: p["role"] == "discharge"),
        "plantDays": {s: {k: plant[s][k] for k in ("missing", "estimated", "days")} for s in plant},
        # fresh water drawn that no consumption meter or storage change accounts for; shown, never hidden
        "unexplainedFresh": withdrawal - fresh_use - (storage["change"] or ZERO) if has_use else None,
        "unexplainedRecycled": reuse - recycled_use if any(p["role"] == "consumption" and p["water_type"] == "recycled" for p in parts) else None,
        "complete": not any(p["gaps"] for p in parts) and not storage["gaps"],
        "estimated": any(p["estimated"] for p in parts),
    }


def dates(d_from: str, d_to: str) -> tuple[date, date]:
    try:
        a, b = date.fromisoformat(d_from), date.fromisoformat(d_to)
    except ValueError:
        raise bad_request("Give the period as two dates.")
    if b < a or (b - a).days > 400:
        raise bad_request("The period ends on or after its first day and is at most 400 days long.")
    return a, b


@router.get("")
async def meters(siteId: str | None = None, user: AuthUser = Depends(require_user())):
    sites = [s for s in user.sites_in_scope() if can_read_register(user, s)]
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        """select m.id,m.site_id,s.code as site_code,m.code,m.name,m.role,m.water_type,m.kind,m.status,m.retired_on,a.code as area_code,
                  (select max(r.reading_on) from water_readings r where r.meter_id=m.id and r.voided_at is null) as last_on
             from water_meters m join sites s on s.id=m.site_id left join areas a on a.id=m.area_id
            where m.org_id=$1 and m.site_id=any($2::uuid[]) order by s.code,m.role,m.code""", [user.org_id, [siteId] if siteId else sites])
    return JSON({"meters": rows, "sites": sites, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_read_register(user, site_id):
        raise forbidden()
    return JSON({"areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id])}, headers=PRIVATE)


@router.post("/meters")
async def add_meter(body: Meter, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    if (body.role == "storage") != (body.kind == "level"):
        raise bad_request("A storage tank records the volume held; other meters record a register reading or a volume.")
    if body.rollover_at and body.kind != "totaliser":
        raise bad_request("Only a register meter has a rollover value.")
    async with db.tx() as c:
        if await c.fetchval("select 1 from water_meters where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A meter with this code already exists at the site.")
        if body.area_id and not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.area_id, body.site_id):
            raise bad_request("Choose an area of this site.")
        row = await db.one(
            """insert into water_meters(org_id,site_id,code,name,role,water_type,kind,area_id,rollover_at,created_by)
               values($1,$2,upper($3),$4,$5,$6,$7,$8,$9,$10) returning id""",
            [user.org_id, body.site_id, body.code, body.name, body.role, body.water_type if body.role == "consumption" else "fresh", body.kind, body.area_id,
             body.rollover_at, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="water_meter", record_id=row["id"],
                    changes={"code": body.code.upper(), "role": body.role, "kind": body.kind, "waterType": body.water_type, "rolloverAt": body.rollover_at})
        return JSON(row, headers=PRIVATE)


async def meter_detail(conn, user: AuthUser, mid: str) -> dict:
    row = await meter_at(conn, user, mid)
    row["entries"] = list(reversed(walk(row, await entries(conn, row["id"]))))[:400]
    row["voided"] = await db.q(
        f"""select r.id,r.reading_on,r.kind,r.value,r.volume_kl,r.void_reason,r.voided_at,{NAME} as voided_by
              from water_readings r join users u on u.id=r.voided_by left join people p on p.id=u.person_id
             where r.meter_id=$1 and r.voided_at is not null order by r.voided_at desc limit 50""", [row["id"]], conn)
    writer = user.role_set() != {"auditor"}
    row["canEnter"] = writer and can_store(user, row["site_id"]) and row["status"] == "active"
    row["canVoid"] = writer and user.is_officer_plus(row["site_id"])
    row["canRetire"] = row["canVoid"] and row["status"] == "active"
    return row


@router.get("/meters/{mid}")
async def meter(mid: str, user: AuthUser = Depends(require_user())):
    return JSON(await meter_detail(None, user, mid), headers=PRIVATE)


FAULT = {
    "no_baseline": "Record the meter's starting reading first. A new, replaced or reset meter, and a meter after an estimate, starts from a baseline.",
    "decrease": "A reading cannot be lower than the one before it. For a replaced or reset meter record a new starting reading; set a rollover value on the meter if its register wraps round.",
}


@router.post("/meters/{mid}/readings")
async def add_reading(mid: str, body: Reading, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        m = await meter_at(c, user, mid, lock=True)
        if not can_store(user, m["site_id"]):
            raise forbidden()
        prior = await db.one("select id,meter_id from water_readings where client_id=$1", [body.client_id], c)
        if prior:
            if prior["meter_id"] != m["id"]:
                raise conflict("The reading identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        if m["status"] != "active":
            raise conflict("This meter is retired.")
        if body.kind not in KINDS[m["kind"]]:
            raise bad_request("This kind of entry does not fit this meter.")
        if body.reading_on > db.to_date(db.local_date()):
            raise bad_request("The date cannot be in the future.")
        register = body.kind in ("reading", "baseline", "level")
        if register != (body.value is not None) or register == (body.volume_kl is not None):
            raise bad_request("Give the register reading or volume held for a reading, and the volume for a delivery or an estimate.")
        rows = await entries(c, m["id"])
        if body.kind == "estimate" and not body.reason:
            raise bad_request("Say why the volume is estimated.")
        if body.kind == "baseline" and rows and not body.reason:
            raise bad_request("Say why the meter starts from a new reading (replaced, reset, repaired).")
        new = {"id": None, "reading_on": body.reading_on, "kind": body.kind, "value": body.value, "volume_kl": body.volume_kl}
        merged = sorted(rows + [new], key=lambda r: (r["reading_on"], r["id"] is None))  # a new entry goes after the others of its day
        fault = next((r["flag"] for r in walk(m, merged) if r["flag"] in FAULT), None)
        if fault:
            raise conflict(FAULT[fault])
        doc = body.document.verified() if body.document else None
        saved = await db.one(
            """insert into water_readings(client_id,meter_id,reading_on,kind,value,volume_kl,reason,reference,document,entered_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) returning id""",
            [body.client_id, m["id"], body.reading_on, body.kind, body.value, body.volume_kl, body.reason, body.reference, doc, user.id], c)
        late = body.reading_on < db.to_date(db.local_date())
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=m["site_id"], record_type="water_reading", record_id=saved["id"],
                    changes={"meter": m["code"], "on": body.reading_on, "kind": body.kind, "value": body.value, "volumeKl": body.volume_kl, "late": late},
                    reason=body.reason)
        return JSON(saved, headers=PRIVATE)


@router.post("/meters/{mid}/retire")
async def retire(mid: str, body: Retire, user: AuthUser = Depends(require_user())):
    """Take a meter out of use from the day after its last day. Its entries stay; later periods leave it out."""
    require_writer(user)
    async with db.tx() as c:
        m = await meter_at(c, user, mid, lock=True)
        require_officer(user, m["site_id"])
        if m["status"] != "active":
            raise conflict("This meter is already out of use.")
        last = await c.fetchval("select max(reading_on) from water_readings where meter_id=$1 and voided_at is null", m["id"])
        if body.on > db.to_date(db.local_date()) or (last and body.on < last):
            raise bad_request("The last day in use is today or earlier, and not before the meter's last entry.")
        if m["kind"] == "totaliser" and last and body.on != last:
            raise conflict("Record the meter's final reading on its last day in use first.")
        await c.execute("update water_meters set status='retired',retired_on=$2 where id=$1", m["id"], body.on)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=m["site_id"], record_type="water_meter", record_id=m["id"],
                    changes={"code": m["code"], "retiredOn": body.on}, reason=body.reason)
        return JSON(await meter_detail(c, user, m["id"]), headers=PRIVATE)


@router.post("/readings/{rid}/void")
async def void_reading(rid: str, body: Void, user: AuthUser = Depends(require_user())):
    """A wrong entry is not edited or deleted: it is voided with a reason and the right one is entered."""
    require_writer(user)
    async with db.tx() as c:
        r = await db.one("select id,meter_id,voided_at,reading_on,kind,value,volume_kl from water_readings where id=$1", [uuid_param(rid)], c)
        if not r:
            raise not_found()
        m = await meter_at(c, user, r["meter_id"], lock=True)
        require_officer(user, m["site_id"])
        if r["voided_at"]:
            raise conflict("This entry is already voided.")
        rest = [x for x in await entries(c, m["id"]) if x["id"] != r["id"]]
        fault = next((x["flag"] for x in walk(m, rest) if x["flag"] in FAULT), None)
        if fault:
            raise conflict("Voiding this entry would leave later readings without a starting reading. Void those first, or enter the correct one before it.")
        await c.execute("update water_readings set voided_at=now(),voided_by=$2,void_reason=$3 where id=$1", r["id"], user.id, body.reason)
        await audit(c, org_id=user.org_id, actor=user, action="update", site_id=m["site_id"], record_type="water_reading", record_id=r["id"],
                    changes={"meter": m["code"], "voided": True, "on": r["reading_on"], "kind": r["kind"], "value": r["value"], "volumeKl": r["volume_kl"]},
                    reason=body.reason)
        return JSON(await meter_detail(c, user, m["id"]), headers=PRIVATE)


@router.get("/readings/{rid}/document")
async def reading_document(rid: str, user: AuthUser = Depends(require_user())):
    r = await db.one("select r.document,m.id as meter_id from water_readings r join water_meters m on m.id=r.meter_id where r.id=$1", [uuid_param(rid)])
    if not r or not r["document"]:
        raise not_found()
    await meter_at(None, user, r["meter_id"])
    return download_file(r["document"])


@router.get("/balance/{site_id}")
async def site_balance(site_id: str, start: str = "", end: str = "", export: bool = False, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_read_register(user, site_id):
        raise forbidden()
    d_from, d_to = dates(start, end)
    result = await balance(None, site_id, d_from, d_to)
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", site_id=site_id, record_type="water_balance", changes={"from": d_from, "to": d_to})
        head = ["meter", "name", "role", "water_type", "date", "entry", "reading", "volume_kl", "flag", "entered_by"]
        lines = [[p["code"], p["name"], p["role"], p["water_type"], e["reading_on"], e["kind"], e["value"], e["volume"], e["flag"], e["entered_by"]]
                 for p in result["meters"] for e in p["entries"]]
        return csv_response([head] + lines, "water-balance.csv")
    return JSON(result, headers=PRIVATE)
