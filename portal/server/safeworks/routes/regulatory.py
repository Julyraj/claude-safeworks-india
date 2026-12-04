"""Site register of regulatory approvals (consents, authorisations) and their individual conditions.

An officer records an approval from the authority's document. A different site head or HSE manager confirms the
transcription before any monitoring result is evaluated against it. A change is a new revision of the same series;
earlier revisions and their conditions stay retrievable, so a result is always judged by the revision in force on
its sampling date.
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
from ..rbac import AuthUser, require_officer, require_writer
from ..schemas import In, Str200, Str2000, UuidStr
from ..workflow.common import user_has_site
from .incidents import PRIVATE, view_sites

router = APIRouter(prefix="/api/v1/regulatory")

KIND = Literal["consent_to_establish", "consent_to_operate", "waste_authorisation", "water_permission", "fire_approval", "other"]
COLS = """i.id,i.site_id,s.code as site_code,i.series_id,i.revision,i.kind,i.authority,i.jurisdiction,i.reference_no,i.scope,
          i.effective_from,i.expires_on,i.responsible_user_id,i.recorded_by,i.recorded_at,i.confirmed_by,i.confirmed_at,
          i.document->>'name' as document_name,i.document->>'sha256' as document_sha256"""


class Condition(In):
    condition_no: Str200 = Field(min_length=1)
    summary: Str2000 = Field(min_length=1)
    parameter: Str200 = ""
    unit: Str200 = ""
    limit_min: Decimal | None = None
    limit_max: Decimal | None = None
    monitoring_frequency: Str200 = ""
    evidence_required: Str2000 = ""
    owner_user_id: UuidStr | None = None


class Instrument(In):
    site_id: UuidStr
    series_id: UuidStr | None = None  # set to revise an existing approval
    previous_revision: int = Field(default=0, ge=0)
    kind: KIND
    authority: Str200 = Field(min_length=1)
    jurisdiction: Str200 = Field(min_length=1)
    reference_no: Str200 = Field(min_length=1)
    scope: Str2000 = ""
    effective_from: date
    expires_on: date | None = None
    responsible_user_id: UuidStr | None = None
    document: EvidenceFile
    conditions: list[Condition] = Field(min_length=1, max_length=200)


async def load(conn, user: AuthUser, iid: str, lock: bool = False) -> dict:
    row = await db.one(
        f"select {COLS} from regulatory_instruments i join sites s on s.id=i.site_id where i.id=$1 and i.org_id=$2"
        + (" for update of i" if lock else ""),
        [uuid_param(iid), user.org_id],
        conn,
    )
    if not row or row["site_id"] not in view_sites(user):
        raise not_found()
    return row


async def effective_condition(conn, site_id: str, series_id: str, condition_no: str, on: date) -> dict | None:
    """The confirmed condition in force on a date: the highest confirmed revision of the series whose validity covers it."""
    return await db.one(
        """select i.id as instrument_id,i.revision,i.kind,i.authority,i.reference_no,i.effective_from,i.expires_on,
                  c.id as condition_id,c.condition_no,c.summary,c.parameter,c.unit,c.limit_min,c.limit_max
             from regulatory_instruments i join instrument_conditions c on c.instrument_id=i.id
            where i.site_id=$1 and i.series_id=$2 and c.condition_no=$3 and i.confirmed_at is not null
              and i.effective_from<=$4 and (i.expires_on is null or i.expires_on>=$4)
            order by i.revision desc limit 1""",
        [site_id, series_id, condition_no, on],
        conn,
    )


@router.get("/instruments")
async def instruments(siteId: str | None = None, export: bool = False, user: AuthUser = Depends(require_user())):
    sites = view_sites(user)
    if siteId and siteId not in sites:
        raise not_found()
    rows = await db.q(
        f"""select {COLS},(select count(*) from instrument_conditions c where c.instrument_id=i.id)::int as conditions,
                   not exists(select 1 from regulatory_instruments n where n.series_id=i.series_id and n.revision>i.revision
                              and n.confirmed_at is not null) as latest,
                   (i.expires_on-current_date) as days_to_expiry,
                   (select w.status from instrument_renewals w where w.series_id=i.series_id and w.status in ('preparing','submitted','acknowledged')) as renewal
              from regulatory_instruments i join sites s on s.id=i.site_id
             where i.org_id=$1 and i.site_id=any($2::uuid[]) order by s.code,i.reference_no,i.revision desc""",
        [user.org_id, [siteId] if siteId else sites],
    )
    if export:
        async with db.tx() as c:
            await audit(c, org_id=user.org_id, actor=user, action="export", record_type="regulatory_instrument", changes={"rows": len(rows)})
        cols = ["site_code", "kind", "authority", "reference_no", "revision", "effective_from", "expires_on", "days_to_expiry", "confirmed_at", "conditions", "renewal"]
        return csv_response([cols] + [[r[k] for k in cols] for r in rows], "regulatory-register.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/instruments/{iid}")
async def instrument(iid: str, user: AuthUser = Depends(require_user())):
    row = await load(None, user, iid)
    row["conditions"] = await db.q(
        """select id,condition_no,summary,parameter,unit,limit_min,limit_max,monitoring_frequency,evidence_required,owner_user_id
             from instrument_conditions where instrument_id=$1 order by condition_no""",
        [row["id"]],
    )
    row["revisions"] = await db.q(
        """select id,revision,effective_from,expires_on,confirmed_at from regulatory_instruments
            where series_id=$1 order by revision desc""",
        [row["series_id"]],
    )
    row["renewals"] = await db.q(
        """select id,case_no,status,submit_by,submitted_on,decided_on,from_instrument_id,granted_instrument_id from instrument_renewals
            where series_id=$1 order by started_at desc""",
        [row["series_id"]],
    )
    latest = row["revisions"][0]["revision"] == row["revision"] if row["revisions"] else True
    row["canRenew"] = (user.is_officer_plus(row["site_id"]) and bool(row["confirmed_at"]) and latest
                       and not any(w["status"] in ("preparing", "submitted", "acknowledged") for w in row["renewals"]))
    row["daysToExpiry"] = (row["expires_on"] - db.to_date(db.local_date())).days if row["expires_on"] else None
    row["canConfirm"] = user.is_site_head(row["site_id"]) and row["confirmed_at"] is None and user.id != row["recorded_by"]
    row["canRevise"] = user.is_officer_plus(row["site_id"])
    return JSON(row, headers=PRIVATE)


@router.post("/instruments")
async def record(body: Instrument, user: AuthUser = Depends(require_user())):
    require_writer(user)
    doc = body.document.verified()
    numbers = [c.condition_no for c in body.conditions]
    if len(set(numbers)) != len(numbers):
        raise bad_request("Each condition needs its own number.")
    for c in body.conditions:
        if c.limit_min is not None and c.limit_max is not None and c.limit_max < c.limit_min:
            raise bad_request("A condition's upper limit is below its lower limit.")
        if (c.limit_min is not None or c.limit_max is not None) and not (c.parameter and c.unit):
            raise bad_request("A condition with a limit needs its parameter and unit.")
    if body.expires_on and body.expires_on < body.effective_from:
        raise bad_request("The expiry date is before the effective date.")
    async with db.tx() as c:
        require_officer(user, body.site_id)
        series = body.series_id or str(uuid.uuid4())
        await c.execute("select pg_advisory_xact_lock(hashtextextended($1,0))", "instrument:" + series)
        latest = await db.one(
            "select site_id,revision from regulatory_instruments where series_id=$1 order by revision desc limit 1", [series], c
        )
        if body.series_id and (not latest or latest["site_id"] != body.site_id):
            raise not_found()
        if (latest["revision"] if latest else 0) != body.previous_revision:
            raise conflict("The approval was revised. Reload the current revision.")
        for uid in {body.responsible_user_id, *(x.owner_user_id for x in body.conditions)} - {None}:
            if not await user_has_site(c, uid, body.site_id):
                raise bad_request("Choose responsible people at this site.")
        row = await db.one(
            """insert into regulatory_instruments(org_id,site_id,series_id,revision,kind,authority,jurisdiction,reference_no,scope,
                      effective_from,expires_on,document,responsible_user_id,recorded_by)
               values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) returning id,series_id,revision""",
            [user.org_id, body.site_id, series, body.previous_revision + 1, body.kind, body.authority, body.jurisdiction,
             body.reference_no, body.scope, body.effective_from, body.expires_on, doc, body.responsible_user_id, user.id],
            c,
        )
        for x in body.conditions:
            await c.execute(
                """insert into instrument_conditions(instrument_id,condition_no,summary,parameter,unit,limit_min,limit_max,
                          monitoring_frequency,evidence_required,owner_user_id) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                row["id"], x.condition_no, x.summary, x.parameter, x.unit, x.limit_min, x.limit_max,
                x.monitoring_frequency, x.evidence_required, x.owner_user_id,
            )
        await audit(c, org_id=user.org_id, actor=user, action="create", site_id=body.site_id, record_type="regulatory_instrument",
                    record_id=row["id"], changes={"referenceNo": body.reference_no, "revision": row["revision"], "sha256": doc["sha256"],
                                                  "conditions": len(body.conditions)})
        return JSON(row, headers=PRIVATE)


@router.post("/instruments/{iid}/confirm")
async def confirm(iid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, iid, True)
        if not user.is_site_head(row["site_id"]):
            raise forbidden()
        if row["confirmed_at"]:
            raise conflict("This revision is already confirmed.")
        if row["recorded_by"] == user.id:
            raise forbidden("A different person confirms the transcription.")
        await c.execute("update regulatory_instruments set confirmed_by=$2,confirmed_at=now() where id=$1", row["id"], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="transition", site_id=row["site_id"], record_type="regulatory_instrument",
                    record_id=row["id"], changes={"confirmed": True, "revision": row["revision"]})
        return JSON({"id": row["id"], "confirmed": True}, headers=PRIVATE)


@router.get("/instruments/{iid}/document")
async def document(iid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        row = await load(c, user, iid)
        stored = await c.fetchval("select document from regulatory_instruments where id=$1", row["id"])
        if not stored:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="export", site_id=row["site_id"], record_type="regulatory_instrument", record_id=row["id"])
        return download_file(stored)
