"""Tree register: every tree with its tag, species, place and planting batch (cohort), and what happened to it.

Stock and survival are counted from the trees and their dates. A tree that dies stays in its cohort as a loss.
Its replacement is a new tree in a replacement cohort that points back to the one it replaces, so the original
cohort's survival rate is never raised by replanting. Moving a tree keeps its tag and its history.
"""

from __future__ import annotations

import uuid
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
from .water import dates

router = APIRouter(prefix="/api/v1/trees")

NAME = "coalesce(nullif(p.full_name,''),nullif(u.employee_code,''),u.email)"
TAG = r"^[A-Za-z0-9-]{1,16}$"
CONDITION = Literal["good", "fair", "poor"]


class Cohort(In):
    site_id: UuidStr
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,24}$")
    name: Str200 = Field(min_length=2)
    kind: Literal["existing", "planting"]
    planted_on: date | None = None


class Tree(In):
    tag: str = Field(pattern=TAG)
    species: Str200 = Field(min_length=2)
    area_id: UuidStr
    location_note: Str200 = ""
    registered_on: date
    age_years: Decimal | None = Field(default=None, ge=0, le=500)
    condition: CONDITION = "good"
    responsible: Str200 = ""
    photo: EvidenceFile | None = None


class NewTree(Tree):
    client_id: UuidStr
    site_id: UuidStr
    cohort_id: UuidStr


class Replacement(Tree):
    client_id: UuidStr


class ImportRow(In):
    tag: str = Field(pattern=TAG)
    species: Str200 = Field(min_length=2)
    area_code: Str200 = Field(min_length=1)
    location_note: Str200 = ""
    age_years: Decimal | None = Field(default=None, ge=0, le=500)
    condition: CONDITION = "good"


class Import(In):
    site_id: UuidStr
    cohort_id: UuidStr
    registered_on: date
    rows: list[ImportRow] = Field(min_length=1, max_length=500)


class Event(In):
    client_id: UuidStr
    on_date: date
    note: Str2000 = ""


class Care(Event):
    kind: Literal["inspection", "watering", "maintenance", "damage", "disease"]
    condition: CONDITION | None = None
    photo: EvidenceFile | None = None


class Relocate(Event):
    to_area_id: UuidStr
    location_note: Str200 = ""


class Removal(In):
    client_id: UuidStr
    reason: Str2000 = Field(min_length=1)


class RemovalDecision(In):
    client_id: UuidStr
    approve: bool
    note: Str2000 = Field(min_length=1)


async def tree_at(conn, user: AuthUser, tid: str, lock: bool = False) -> dict:
    row = await db.one(
        """select t.*,t.photo->>'name' as photo_name,s.code as site_code,a.code as area_code,a.name_i18n as area_name,c.code as cohort_code,c.name as cohort_name,
                  c.kind as cohort_kind from trees t join sites s on s.id=t.site_id join areas a on a.id=t.area_id join tree_cohorts c on c.id=t.cohort_id
            where t.id=$1 and t.org_id=$2""" + (" for update of t" if lock else ""), [uuid_param(tid), user.org_id], conn)
    if not row:
        raise not_found()
    require_scope(user, row["site_id"])
    return row


async def record(conn, user: AuthUser, tree: dict, kind: str, client_id: str, on: date, note: str = "", **extra) -> bool:
    """Add an event once. False when this client ID was already recorded for the tree (a repeated save)."""
    prior = await db.one("select tree_id from tree_events where client_id=$1", [client_id], conn)
    if prior:
        if prior["tree_id"] != tree["id"]:
            raise conflict("The event identifier is already in use.")
        return False
    if not tree["registered_on"] <= on <= db.to_date(db.local_date()):
        raise bad_request("The date lies between the day the tree was registered and today.")
    await conn.execute(
        "insert into tree_events(client_id,tree_id,kind,on_date,condition,note,from_area_id,to_area_id,photo,actor_id) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)",
        client_id, tree["id"], kind, on, extra.get("condition"), note, extra.get("from_area_id"), extra.get("to_area_id"), extra.get("photo"), user.id)
    await audit(conn, org_id=user.org_id, actor=user, action="transition" if kind in ("death", "removed", "transferred", "relocated") else "create",
                site_id=tree["site_id"], record_type="tree", record_id=tree["id"], changes={"tag": tree["tag"], "event": kind, "on": on}, reason=note)
    return True


def officer(user: AuthUser, tree: dict, alive: bool = True) -> None:
    require_writer(user)
    require_officer(user, tree["site_id"])
    if alive and tree["status"] != "alive":
        raise conflict("This tree is no longer in the stock.")


async def detail(conn, user: AuthUser, tid: str) -> dict:
    row = await tree_at(conn, user, tid)
    row.pop("photo", None)
    row["events"] = await db.q(
        f"""select e.id,e.kind,e.on_date,e.condition,e.note,f.code as from_area,g.code as to_area,e.photo->>'name' as photo_name,e.at,{NAME} as actor
              from tree_events e join users u on u.id=e.actor_id left join people p on p.id=u.person_id
              left join areas f on f.id=e.from_area_id left join areas g on g.id=e.to_area_id where e.tree_id=$1 order by e.on_date desc,e.id desc""", [row["id"]], conn)
    row["replaces"] = await db.one("select id,tag,status,status_on from trees where id=$1", [row["replaces_tree_id"]], conn) if row["replaces_tree_id"] else None
    row["replacedBy"] = await db.one("select id,tag,registered_on from trees where replaces_tree_id=$1", [row["id"]], conn)
    site, writer = row["site_id"], user.role_set() != {"auditor"}
    is_officer = writer and user.is_officer_plus(site)
    row["canCare"] = writer and can_store(user, site) and row["status"] == "alive"
    row["canManage"] = is_officer and row["status"] == "alive"
    row["canDecideRemoval"] = writer and user.is_site_head(site) and row["removal_state"] == "requested" and row["removal_requested_by"] != user.id
    row["canReplace"] = is_officer and row["status"] in ("dead", "removed") and not row["replacedBy"]
    return row


@router.get("")
async def trees(siteId: str | None = None, status: str = "alive", export: bool = False, user: AuthUser = Depends(require_user())):
    sites = user.sites_in_scope()
    if siteId and uuid_param(siteId) not in sites:
        raise not_found()
    rows = await db.q(
        """select t.id,t.site_id,s.code as site_code,t.tag,t.species,a.code as area_code,t.location_note,c.code as cohort_code,c.kind as cohort_kind,
                  t.registered_on,t.status,t.status_on,t.condition,t.responsible,t.last_inspected_on,t.removal_state,o.tag as replaces_tag
             from trees t join sites s on s.id=t.site_id join areas a on a.id=t.area_id join tree_cohorts c on c.id=t.cohort_id left join trees o on o.id=t.replaces_tree_id
            where t.org_id=$1 and t.site_id=any($2::uuid[]) and ($3='all' or t.status='alive') order by s.code,t.tag limit 3000""",
        [user.org_id, [siteId] if siteId else sites, status])
    wide = [s for s in sites if can_read_register(user, s)]
    if export:
        if not wide:
            raise forbidden()
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="tree", changes={"rows": len(rows)})
        cols = ["site_code", "tag", "species", "area_code", "location_note", "cohort_code", "cohort_kind", "registered_on", "status", "status_on", "condition",
                "last_inspected_on", "replaces_tag", "responsible"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "tree-register.csv")
    return JSON({"trees": rows, "sites": sites, "wideSites": wide, "officerSites": user.officer_sites()}, headers=PRIVATE)


@router.get("/setup/{site_id}")
async def setup(site_id: str, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    return JSON({
        "areas": await db.q("select id,code,name_i18n from areas where site_id=$1 and deleted_at is null order by code", [site_id]),
        "cohorts": await db.q("select id,code,name,kind,planted_on from tree_cohorts where site_id=$1 order by planted_on desc nulls last,code", [site_id]),
    }, headers=PRIVATE)


@router.post("/cohorts")
async def add_cohort(body: Cohort, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    if body.kind == "planting" and not body.planted_on:
        raise bad_request("A planting batch has the date it was planted.")
    async with db.tx() as c:
        if await c.fetchval("select 1 from tree_cohorts where site_id=$1 and code=upper($2)", body.site_id, body.code):
            raise conflict("A batch with this code already exists at the site.")
        row = await db.one("insert into tree_cohorts(org_id,site_id,code,name,kind,planted_on,created_by) values($1,$2,upper($3),$4,$5,$6,$7) returning id",
                           [user.org_id, body.site_id, body.code, body.name, body.kind, body.planted_on, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="tree_cohort", record_id=row["id"],
                    changes={"code": body.code.upper(), "kind": body.kind, "plantedOn": body.planted_on})
        return JSON(row, headers=PRIVATE)


async def insert_tree(conn, user: AuthUser, site_id: str, cohort_id: str, t, client_id: str, replaces: str | None = None) -> str:
    if t.registered_on > db.to_date(db.local_date()):
        raise bad_request("The date cannot be in the future.")
    if await conn.fetchval("select 1 from trees where site_id=$1 and tag=upper($2)", site_id, t.tag):
        raise conflict(f"Tag {t.tag.upper()} is already in the register.")
    if not await conn.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", t.area_id, site_id):
        raise bad_request("Choose an area of this site.")
    photo = t.photo.verified() if getattr(t, "photo", None) else None
    row = await db.one(
        """insert into trees(org_id,site_id,tag,species,cohort_id,area_id,location_note,registered_on,age_years,replaces_tree_id,condition,responsible,photo,created_by)
           values($1,$2,upper($3),$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id,tag,site_id,registered_on""",
        [user.org_id, site_id, t.tag, t.species, cohort_id, t.area_id, t.location_note, t.registered_on, t.age_years, replaces, t.condition,
         getattr(t, "responsible", ""), photo, user.id], conn)
    await conn.execute("insert into tree_events(client_id,tree_id,kind,on_date,condition,to_area_id,actor_id) values($1,$2,'registered',$3,$4,$5,$6)",
                       client_id, row["id"], t.registered_on, t.condition, t.area_id, user.id)
    await audit(conn, org_id=user.org_id, actor=user, action="create", site_id=site_id, record_type="tree", record_id=row["id"],
                changes={"tag": row["tag"], "species": t.species, "cohortId": cohort_id, "replaces": replaces, "on": t.registered_on})
    return row["id"]


async def cohort_of(conn, site_id: str, cohort_id: str) -> dict:
    cohort = await db.one("select id,kind,planted_on from tree_cohorts where id=$1 and site_id=$2", [cohort_id, site_id], conn)
    if not cohort or cohort["kind"] == "replacement":
        raise bad_request("Choose a planting batch or the existing stock of this site. A replacement is recorded on the tree it replaces.")
    return cohort


@router.post("")
async def register(body: NewTree, user: AuthUser = Depends(require_user())):
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        prior = await db.one("select t.id,t.site_id from tree_events e join trees t on t.id=e.tree_id where e.client_id=$1", [body.client_id], c)
        if prior:
            if prior["site_id"] != body.site_id:
                raise conflict("The tree identifier is already in use.")
            return JSON({"id": prior["id"]}, headers=PRIVATE)
        await cohort_of(c, body.site_id, body.cohort_id)
        return JSON({"id": await insert_tree(c, user, body.site_id, body.cohort_id, body, body.client_id)}, headers=PRIVATE)


@router.post("/import")
async def bulk_import(body: Import, user: AuthUser = Depends(require_user())):
    """All rows or none: a list with a wrong area code or a tag already in use is refused with the rows to correct."""
    require_writer(user)
    require_officer(user, body.site_id)
    async with db.tx() as c:
        await cohort_of(c, body.site_id, body.cohort_id)
        areas = {a["code"].upper(): a["id"] for a in await db.q("select id,code from areas where site_id=$1 and deleted_at is null", [body.site_id], c)}
        used = {r["tag"] for r in await db.q("select tag from trees where site_id=$1", [body.site_id], c)}
        errors, seen = [], set()
        for n, r in enumerate(body.rows, 1):
            tag = r.tag.upper()
            if tag in used or tag in seen:
                errors.append(f"Row {n}: tag {tag} is already in use.")
            if r.area_code.upper() not in areas:
                errors.append(f"Row {n}: no area {r.area_code} at this site.")
            seen.add(tag)
        if errors:
            raise bad_request(" ".join(errors[:20]))
        for r in body.rows:
            t = Tree(tag=r.tag, species=r.species, areaId=areas[r.area_code.upper()], locationNote=r.location_note, registeredOn=body.registered_on,
                     ageYears=r.age_years, condition=r.condition)
            await insert_tree(c, user, body.site_id, body.cohort_id, t, str(uuid.uuid4()))
        return JSON({"added": len(body.rows)}, headers=PRIVATE)


@router.get("/reconciliation/{site_id}")
async def reconciliation(site_id: str, start: str = "", end: str = "", export: bool = False, user: AuthUser = Depends(require_user())):
    site_id = uuid_param(site_id)
    require_scope(user, site_id)
    if not can_read_register(user, site_id):
        raise forbidden()
    d_from, d_to = dates(start, end)
    result = await reconcile(None, site_id, d_from, d_to)
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", site_id=site_id, record_type="tree_reconciliation", changes={"from": d_from, "to": d_to})
        cols = ["code", "name", "kind", "planted_on", "planted", "alive", "dead", "removed", "transferred", "survival", "replacements_planted", "inspected", "last_inspected_on"]
        return csv_response([cols] + [[k[x] for x in cols] for k in result["cohorts"]], "tree-survival.csv")
    return JSON(result, headers=PRIVATE)


async def reconcile(conn, site_id: str, d_from: date, d_to: date) -> dict:
    stock = await db.one(
        """select count(*) filter (where t.registered_on < $2 and (t.status='alive' or t.status_on >= $2))::int as opening,
                  count(*) filter (where t.registered_on between $2 and $3 and c.kind='planting')::int as planted,
                  count(*) filter (where t.registered_on between $2 and $3 and c.kind='replacement')::int as replacements,
                  count(*) filter (where t.registered_on between $2 and $3 and c.kind='existing')::int as registered,
                  count(*) filter (where t.status='dead' and t.status_on between $2 and $3)::int as deaths,
                  count(*) filter (where t.status='removed' and t.status_on between $2 and $3)::int as removals,
                  count(*) filter (where t.status='transferred' and t.status_on between $2 and $3)::int as transfers,
                  count(*) filter (where t.registered_on <= $3 and (t.status='alive' or t.status_on > $3))::int as closing
             from trees t join tree_cohorts c on c.id=t.cohort_id where t.site_id=$1""", [site_id, d_from, d_to], conn)
    stock["balanced"] = (stock["opening"] + stock["planted"] + stock["replacements"] + stock["registered"]
                         - stock["deaths"] - stock["removals"] - stock["transfers"]) == stock["closing"]
    cohorts = await db.q(
        """select c.id,c.code,c.name,c.kind,c.planted_on,
                  count(t.id) filter (where t.registered_on <= $2)::int as planted,
                  count(t.id) filter (where t.registered_on <= $2 and (t.status='alive' or t.status_on > $2))::int as alive,
                  count(t.id) filter (where t.status='dead' and t.status_on <= $2)::int as dead,
                  count(t.id) filter (where t.status='removed' and t.status_on <= $2)::int as removed,
                  count(t.id) filter (where t.status='transferred' and t.status_on <= $2)::int as transferred,
                  (select count(*) from trees r join trees o on o.id=r.replaces_tree_id where o.cohort_id=c.id and r.registered_on <= $2)::int as replacements_planted,
                  (select count(distinct e.tree_id) from tree_events e join trees x on x.id=e.tree_id
                    where x.cohort_id=c.id and e.kind='inspection' and e.on_date between $3 and $2)::int as inspected,
                  (select max(e.on_date) from tree_events e join trees x on x.id=e.tree_id where x.cohort_id=c.id and e.kind='inspection' and e.on_date <= $2) as last_inspected_on
             from tree_cohorts c left join trees t on t.cohort_id=c.id where c.site_id=$1 group by c.id order by c.kind,c.planted_on nulls first,c.code""",
        [site_id, d_to, d_from], conn)
    for k in cohorts:
        # survival of the trees that were planted in this batch; a replacement belongs to its own batch and is not counted here
        k["survival"] = round(Decimal(100 * k["alive"]) / k["planted"], 1) if k["planted"] else None
    return {"from": d_from, "to": d_to, "stock": stock, "cohorts": cohorts}


@router.get("/{tid}")
async def tree(tid: str, user: AuthUser = Depends(require_user())):
    return JSON(await detail(None, user, tid), headers=PRIVATE)


@router.get("/{tid}/photo")
async def tree_photo(tid: str, event: int | None = None, user: AuthUser = Depends(require_user())):
    row = await tree_at(None, user, tid)
    doc = (await db._db(None).fetchval("select photo from tree_events where id=$1 and tree_id=$2", event, row["id"])) if event else row["photo"]
    if not doc:
        raise not_found()
    return download_file(doc)


@router.post("/{tid}/events")
async def care(tid: str, body: Care, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        if not can_store(user, t["site_id"]):
            raise forbidden()
        if t["status"] != "alive":
            raise conflict("This tree is no longer in the stock.")
        if body.kind in ("inspection", "damage", "disease") and not body.condition:
            raise bad_request("Give the tree's condition.")
        photo = body.photo.verified() if body.photo else None
        if await record(c, user, t, body.kind, body.client_id, body.on_date, body.note, condition=body.condition, photo=photo) and body.condition:
            await c.execute("update trees set condition=$2,last_inspected_on=case when $3 then greatest(coalesce(last_inspected_on,$4),$4) else last_inspected_on end where id=$1",
                            t["id"], body.condition, body.kind == "inspection", body.on_date)
        return JSON(await detail(c, user, t["id"]), headers=PRIVATE)


@router.post("/{tid}/relocate")
async def relocate(tid: str, body: Relocate, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        officer(user, t)
        if not await c.fetchval("select 1 from areas where id=$1 and site_id=$2 and deleted_at is null", body.to_area_id, t["site_id"]):
            raise bad_request("Choose an area of this site.")
        if await record(c, user, t, "relocated", body.client_id, body.on_date, body.note, from_area_id=t["area_id"], to_area_id=body.to_area_id):
            await c.execute("update trees set area_id=$2,location_note=$3 where id=$1", t["id"], body.to_area_id, body.location_note)
        return JSON(await detail(c, user, t["id"]), headers=PRIVATE)


async def leave(tid: str, body: Event, user: AuthUser, kind: str, status: str):
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        prior = await db.one("select tree_id from tree_events where client_id=$1", [body.client_id], c)
        if not prior:
            officer(user, t)
            if not body.note:
                raise bad_request("Say what happened.")
            if kind == "removed" and t["removal_state"] != "approved":
                raise conflict("A removal needs the site head's approval first.")
            last = await c.fetchval("select max(on_date) from tree_events where tree_id=$1", t["id"])
            if body.on_date < last:
                raise bad_request("The date cannot be before the tree's last recorded event.")
        if await record(c, user, t, kind, body.client_id, body.on_date, body.note):
            await c.execute("update trees set status=$2,status_on=$3,removal_state=null where id=$1", t["id"], status, body.on_date)
        return JSON(await detail(c, user, t["id"]), headers=PRIVATE)


@router.post("/{tid}/death")
async def death(tid: str, body: Event, user: AuthUser = Depends(require_user())):
    return await leave(tid, body, user, "death", "dead")


@router.post("/{tid}/removed")
async def removed(tid: str, body: Event, user: AuthUser = Depends(require_user())):
    return await leave(tid, body, user, "removed", "removed")


@router.post("/{tid}/transfer")
async def transfer(tid: str, body: Event, user: AuthUser = Depends(require_user())):
    return await leave(tid, body, user, "transferred", "transferred")


@router.post("/{tid}/removal")
async def request_removal(tid: str, body: Removal, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        officer(user, t)
        if t["removal_state"]:
            raise conflict("A removal is already requested for this tree.")
        if await record(c, user, t, "removal_requested", body.client_id, db.to_date(db.local_date()), body.reason):
            await c.execute("update trees set removal_state='requested',removal_requested_by=$2 where id=$1", t["id"], user.id)
        return JSON(await detail(c, user, t["id"]), headers=PRIVATE)


@router.post("/{tid}/removal/decide")
async def decide_removal(tid: str, body: RemovalDecision, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        if not user.is_site_head(t["site_id"]):
            raise forbidden()
        if t["removal_state"] != "requested":
            raise conflict("No removal is waiting for a decision.")
        if t["removal_requested_by"] == user.id:
            raise forbidden("A different person from the one who asked decides the removal.")
        if await record(c, user, t, "removal_approved" if body.approve else "removal_refused", body.client_id, db.to_date(db.local_date()), body.note):
            await c.execute("update trees set removal_state=$2 where id=$1", t["id"], "approved" if body.approve else None)
        return JSON(await detail(c, user, t["id"]), headers=PRIVATE)


@router.post("/{tid}/replacement")
async def replacement(tid: str, body: Replacement, user: AuthUser = Depends(require_user())):
    """Plant a replacement for a dead or removed tree. It joins the site's replacement batch of that year, not the original batch."""
    async with db.tx() as c:
        t = await tree_at(c, user, tid, lock=True)
        officer(user, t, alive=False)
        prior = await db.one("select tree_id from tree_events where client_id=$1", [body.client_id], c)
        if prior:
            return JSON({"id": prior["tree_id"]}, headers=PRIVATE)
        if t["status"] not in ("dead", "removed"):
            raise conflict("Only a dead or removed tree is replaced.")
        if await c.fetchval("select 1 from trees where replaces_tree_id=$1", t["id"]):
            raise conflict("This tree already has its replacement.")
        if body.registered_on < t["status_on"]:
            raise bad_request("The replacement is planted on or after the day the tree was lost.")
        code = f"REPL-{body.registered_on.year}"
        cohort = await c.fetchval("select id from tree_cohorts where site_id=$1 and code=$2", t["site_id"], code)
        if not cohort:
            cohort = await c.fetchval("insert into tree_cohorts(org_id,site_id,code,name,kind,created_by) values($1,$2,$3,$4,'replacement',$5) returning id",
                                      user.org_id, t["site_id"], code, f"Replacement planting {body.registered_on.year}", user.id)
        new = await insert_tree(c, user, t["site_id"], str(cohort), body, body.client_id, replaces=t["id"])
        await c.execute("insert into tree_events(client_id,tree_id,kind,on_date,note,actor_id) values($1,$2,'replaced',$3,$4,$5)",
                        str(uuid.uuid4()), t["id"], body.registered_on, body.tag.upper(), user.id)
        return JSON({"id": new}, headers=PRIVATE)
