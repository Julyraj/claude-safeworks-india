"""Only instructions explicitly approved by a second authorized person appear to reporters."""

from fastapi import APIRouter, Depends
from pydantic import Field
from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, uuid_param
from ..permit_rules import Text
from ..rbac import AuthUser, require_officer, require_scope
from ..schemas import In, Str2000, UuidStr
from .incidents import PRIVATE
from .permits import site_lock

router = APIRouter(prefix="/api/v1/emergency")


class Instruction(In):
    site_id: UuidStr
    procedure_ref: Text
    instructions: dict[str, Str2000] = Field(min_length=1, max_length=4)


async def approved(site):
    return await db.one(
        """select procedure_ref,revision,instructions from site_emergency_instructions where site_id=$1
                           and approved_at is not null order by revision desc limit 1""",
        [site],
    )


@router.get("/{site}")
async def get(site: str, user: AuthUser = Depends(require_user())):
    site = uuid_param(site)
    require_scope(user, site)
    rows = (
        await db.q(
            "select id,procedure_ref,revision,instructions,approved_at from site_emergency_instructions where site_id=$1 order by revision desc",
            [site],
        )
        if user.is_officer_plus(site)
        else []
    )
    return JSON({"approved": await approved(site), "records": rows}, headers=PRIVATE)


@router.post("")
async def propose(body: Instruction, user: AuthUser = Depends(require_user())):
    site = body.site_id
    require_officer(user, site)
    if not body.instructions.get("en", "").strip() or set(body.instructions) - {"en", "hi", "ta", "kn"}:
        raise bad_request("Provide the approved procedure wording and its language.")
    async with db.tx() as c:
        await site_lock(c, site)
        rev = await c.fetchval(
            "select coalesce(max(revision),0)+1 from site_emergency_instructions where site_id=$1", site
        )
        r = await db.one(
            "insert into site_emergency_instructions(site_id,revision,instructions,procedure_ref,author_id) values($1,$2,$3,$4,$5) returning id,revision",
            [site, rev, body.instructions, body.procedure_ref, user.id],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=site,
            record_type="emergency_instruction",
            record_id=r["id"],
            changes={"revision": rev},
        )
        return JSON(r, headers=PRIVATE)


@router.post("/{iid}/approve")
async def approve(iid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await db.one(
            "select * from site_emergency_instructions where id=$1 for update", [uuid_param(iid)], c
        )
        if not r:
            raise not_found()
        site = r["site_id"]
        require_scope(user, site)
        if not user.is_site_head(site) or user.id == r["author_id"]:
            raise forbidden()
        await site_lock(c, site)
        if await c.fetchval(
            "select 1 from site_emergency_instructions where site_id=$1 and approved_at is not null and revision>=$2",
            site,
            r["revision"],
        ):
            raise conflict("This revision was approved previously or superseded.")
        await c.execute(
            "update site_emergency_instructions set approved_at=now(),approved_by=$2 where id=$1",
            iid,
            user.id,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            site_id=site,
            record_type="emergency_instruction",
            record_id=iid,
            changes={"approvedRevision": r["revision"]},
        )
        return JSON({"revision": r["revision"]}, headers=PRIVATE)
