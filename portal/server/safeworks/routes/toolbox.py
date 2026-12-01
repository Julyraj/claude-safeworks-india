"""QR attendance uses an authenticated site identity and preserves the issued talk and every correction."""

import hashlib
import json
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from .. import db
from ..audit import audit
from ..auth import require_user
from ..config import config
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..permit_rules import Text
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, UuidStr
from ..workflow.common import user_has_site
from .incidents import PRIVATE

router = APIRouter(prefix="/api/v1/toolbox")


class Session(In):
    site_id: UuidStr
    talk: Text
    location: Text
    starts_at: datetime
    ends_at: datetime


class Correction(In):
    person_id: UuidStr
    present: bool
    reason: Text


def talks():
    return json.loads((config.data_dir / "toolbox-talks.json").read_text())


@router.get("/topics")
async def topics(user: AuthUser = Depends(require_user())):
    return JSON([t["t"] for t in talks()], headers=PRIVATE)


@router.get("")
async def register(user: AuthUser = Depends(require_user())):
    rows = await db.q(
        """select s.id,s.title,s.site_id,s.location,s.starts_at,s.ends_at, s.version_hash,
                              (select count(*) from toolbox_attendance a where a.session_id=s.id and a.present) as attendance
                       from toolbox_sessions s where s.site_id=any($1::uuid[]) order by starts_at desc""",
        [user.sites_in_scope()],
    )
    return JSON(rows, headers=PRIVATE)


@router.post("")
async def create(body: Session, user: AuthUser = Depends(require_user())):
    require_officer(user, body.site_id)
    if not body.starts_at.tzinfo or not body.ends_at.tzinfo or body.ends_at <= body.starts_at:
        raise bad_request("Enter a valid attendance window.")
    talk = next((t for t in talks() if t["t"] == body.talk), None)
    if not talk:
        raise bad_request("Select a Library toolbox talk.")
    digest = hashlib.sha256(json.dumps(talk, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    async with db.tx() as c:
        r = await db.one(
            """insert into toolbox_sessions(site_id,title,location,starts_at,ends_at,facilitator,procedure,version_hash,token)
                         values($1,$2,$3,$4,$5,$6,$7,$8,$9) returning id,token""",
            [
                body.site_id,
                body.talk,
                body.location,
                body.starts_at,
                body.ends_at,
                user.id,
                talk,
                digest,
                secrets.token_urlsafe(24),
            ],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=body.site_id,
            record_type="toolbox_session",
            record_id=r["id"],
            changes={"version": digest},
        )
        return JSON(r, headers=PRIVATE)


@router.post("/attend/{token}")
async def attend(token: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        r = await db.one("select * from toolbox_sessions where token=$1 for update", [token], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        if not r["starts_at"] <= datetime.now(timezone.utc) < r["ends_at"]:
            raise conflict("Attendance is outside the session window.")
        added = await c.fetchval(
            """insert into toolbox_attendance(session_id,person_id) values($1,$2)
                                 on conflict do nothing returning true""",
            r["id"],
            user.id,
        )
        if added:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="create",
                site_id=r["site_id"],
                record_type="toolbox_attendance",
                record_id=r["id"],
                changes={"person": user.id},
            )
        state = await c.fetchval(
            "select present from toolbox_attendance where session_id=$1 and person_id=$2", r["id"], user.id
        )
        return JSON({"id": r["id"], "present": state, "alreadyRecorded": not bool(added)}, headers=PRIVATE)


@router.get("/{sid}")
async def detail(sid: str, export: bool = False, user: AuthUser = Depends(require_user())):
    r = await db.one("select * from toolbox_sessions where id=$1", [uuid_param(sid)])
    if not r:
        raise not_found()
    site = r["site_id"]
    require_scope(user, site)
    allowed = user.is_officer_plus(site) or "auditor" in user.roles_at(site)
    if export and not allowed:
        raise forbidden()
    if not allowed:
        r.pop("token")
    rows = await db.q(
        """select u.employee_code,a.person_id,a.present,a.first_seen,a.corrected_at from toolbox_attendance a join users u on u.id=a.person_id
                       where a.session_id=$1 and ($2::boolean or a.person_id=$3) order by employee_code""",
        [sid, allowed, user.id],
    )
    r["attendees"] = rows
    r["canCorrect"] = user.is_site_head(site)
    if allowed:
        r["corrections"] = await db.q(
            "select person_id,actor_id,present,reason,at from toolbox_corrections where session_id=$1 order by at",
            [sid],
        )
    if export:
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                site_id=site,
                record_type="toolbox_attendance",
                record_id=sid,
                changes={"rows": len(rows)},
            )
        return csv_response(
            [["session", "procedure_version", "employee", "present", "first_recorded", "corrected_at"]]
            + [
                [
                    r["title"],
                    r["version_hash"],
                    a["employee_code"],
                    a["present"],
                    a["first_seen"],
                    a["corrected_at"],
                ]
                for a in rows
            ],
            "toolbox-attendance.csv",
        )
    return JSON(r, headers=PRIVATE)


@router.post("/{sid}/correct")
async def correct(sid: str, body: Correction, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        r = await db.one("select * from toolbox_sessions where id=$1 for update", [uuid_param(sid)], c)
        if not r:
            raise not_found()
        require_scope(user, r["site_id"])
        if not user.is_site_head(r["site_id"]) or user.id == body.person_id:
            raise forbidden()
        if not await user_has_site(c, body.person_id, r["site_id"]):
            raise bad_request("Select a member at this site.")
        await c.execute(
            """insert into toolbox_attendance(session_id,person_id,present,corrected_at) values($1,$2,$3,now())
                         on conflict(session_id,person_id) do update set present=excluded.present,corrected_at=now()""",
            sid,
            body.person_id,
            body.present,
        )
        await c.execute(
            "insert into toolbox_corrections(session_id,person_id,actor_id,present,reason) values($1,$2,$3,$4,$5)",
            sid,
            body.person_id,
            user.id,
            body.present,
            body.reason,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="update",
            site_id=r["site_id"],
            record_type="toolbox_attendance",
            record_id=sid,
            changes={"person": body.person_id, "present": body.present, "reason": body.reason},
        )
        return JSON({"present": body.present}, headers=PRIVATE)
