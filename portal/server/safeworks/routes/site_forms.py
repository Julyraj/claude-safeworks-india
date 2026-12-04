"""Site-defined forms keep their exact terminology, signed template revision, evidence and ordered approvals."""

from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field, model_validator
from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import bad_request, conflict, forbidden, not_found
from ..http import JSON, csv_response, uuid_param
from ..numbers import next_case_no
from ..permit_rules import library_procedure, Text, SafetyRole
from ..pilot_files import EvidenceFile, download_file
from ..rbac import AuthUser, require_officer, require_scope, require_writer
from ..schemas import In, Str2000, UuidStr
from ..workflow.common import get_site
from .incidents import PRIVATE
from .permits import site_lock

router = APIRouter(prefix="/api/v1/site-forms")
Kind = Literal[
    "risk_assessment",
    "jsa",
    "audit",
    "contractor_induction",
    "training",
    "ppe_issue",
    "emergency_drill",
    "environmental_inspection",
    "spill",
    "waste",
    "monitoring",
    "sop",
    "sds",
]


class FormField(In):
    label: Text
    kind: Literal["text", "number", "date", "yes_no"]
    required: bool = True


class Template(In):
    site_id: UuidStr
    kind: Kind
    title: Text
    procedure_ref: Text
    library_procedure_id: str = ""
    fields: list[FormField] = Field(min_length=1, max_length=80)
    signers: list[SafetyRole] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def distinct(self):
        if len({f.label for f in self.fields}) != len(self.fields):
            raise ValueError("Each field needs a distinct label.")
        return self


class Entry(In):
    client_id: UuidStr
    template_id: UuidStr
    answers: dict[str, Str2000] = Field(max_length=80)
    evidence: EvidenceFile | None = None
    document_key: Text | None = None


@router.get("/templates/{sid}")
async def templates(sid: str, user: AuthUser = Depends(require_user())):
    sid = uuid_param(sid)
    require_scope(user, sid)
    rows = await db.q(
        """select * from form_templates where site_id=$1 and (approved_at is not null or $2) order by kind,revision desc""",
        [sid, user.is_officer_plus(sid)],
    )
    return JSON(rows, headers=PRIVATE)


@router.post("/templates")
async def template(body: Template, user: AuthUser = Depends(require_user())):
    require_officer(user, body.site_id)
    async with db.tx() as c:
        await site_lock(c, body.site_id)
        rev = await c.fetchval(
            "select coalesce(max(revision),0)+1 from form_templates where site_id=$1 and kind=$2",
            body.site_id,
            body.kind,
        )
        r = await db.one(
            """insert into form_templates(site_id,kind,title,procedure_ref,revision,fields,signers,author)
                        values($1,$2,$3,$4,$5,$6,$7,$8) returning id,revision""",
            [
                body.site_id,
                body.kind,
                body.title,
                body.procedure_ref,
                rev,
                [f.model_dump() for f in body.fields],
                body.signers,
                user.id,
            ],
            c,
        )
        if body.library_procedure_id:
            await c.execute(
                "update form_templates set library_snapshot=$2 where id=$1",
                r["id"],
                library_procedure(body.library_procedure_id),
            )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            record_type="form_template",
            record_id=r["id"],
            site_id=body.site_id,
            changes={"revision": rev},
        )
        return JSON(r, headers=PRIVATE)


@router.post("/templates/{tid}/approve")
async def approve(tid: str, user: AuthUser = Depends(require_user())):
    async with db.tx() as c:
        t = await db.one("select * from form_templates where id=$1 for update", [uuid_param(tid)], c)
        if not t:
            raise not_found()
        require_scope(user, t["site_id"])
        if not user.is_site_head(t["site_id"]) or user.id == t["author"]:
            raise forbidden()
        await site_lock(c, t["site_id"])
        if await c.fetchval(
            "select 1 from form_templates where site_id=$1 and kind=$2 and revision>=$3 and approved_at is not null",
            t["site_id"],
            t["kind"],
            t["revision"],
        ):
            raise conflict("This revision was approved or superseded.")
        await c.execute("update form_templates set approver=$2,approved_at=now() where id=$1", tid, user.id)
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="config_change",
            record_type="form_template",
            record_id=tid,
            site_id=t["site_id"],
            changes={"approvedRevision": t["revision"]},
        )
        return JSON({"id": tid, "revision": t["revision"]}, headers=PRIVATE)


@router.post("")
async def create(body: Entry, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        t = await db.one("select * from form_templates where id=$1", [body.template_id], c)
        if not t:
            raise not_found()
        site = t["site_id"]
        require_scope(user, site)
        await site_lock(c, site)
        previous = await db.one("select id,author from site_forms where client_id=$1", [body.client_id], c)
        if previous:
            if previous["author"] != user.id:
                raise conflict("Form identifier already in use.")
            return JSON({"id": previous["id"]}, headers=PRIVATE)
        latest = await c.fetchval(
            "select max(revision) from form_templates where site_id=$1 and kind=$2 and approved_at is not null",
            site,
            t["kind"],
        )
        if t["revision"] != latest:
            raise conflict("Use the latest site-approved form.")
        if set(body.answers) - {f["label"] for f in t["fields"]}:
            raise bad_request("A field is missing from the approved form.")
        for f in t["fields"]:
            val = body.answers.get(f["label"], "").strip()
            if f["required"] and not val:
                raise bad_request("Complete the required field: " + f["label"])
            if not val:
                continue
            try:
                if f["kind"] == "number":
                    from math import isfinite

                    if not isfinite(float(val)):
                        raise ValueError()
                elif f["kind"] == "date":
                    date.fromisoformat(val)
                elif f["kind"] == "yes_no" and val not in ("yes", "no"):
                    raise ValueError()
            except ValueError:
                raise bad_request("Invalid field value: " + f["label"])
        if t["kind"] in ("sop", "sds") and not body.evidence:
            raise bad_request("Attach the controlled document.")
        if t["kind"] in ("sop", "sds") and not body.document_key:
            raise bad_request("Enter the stable document control number.")
        stored = body.evidence.verified() if body.evidence else None
        case = await next_case_no(c, (await get_site(c, site))["code"], "FRM")
        r = await db.one(
            """insert into site_forms(client_id,site_id,case_no,template_id,answers,evidence,author)
                         values($1,$2,$3,$4,$5,$6,$7) returning id,case_no""",
            [body.client_id, site, case, t["id"], body.answers, stored, user.id],
            c,
        )
        if t["kind"] in ("sop", "sds"):
            ref = body.document_key.strip().upper()
            version = await c.fetchval(
                "select coalesce(max(document_revision),0)+1 from site_forms where site_id=$1 and document_key=$2",
                site,
                ref,
            )
            await c.execute(
                "update site_forms set document_key=$2,document_revision=$3 where id=$1",
                r["id"],
                ref,
                version,
            )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            site_id=site,
            record_type="site_form",
            record_id=r["id"],
            changes={"templateRevision": t["revision"], "sha256": stored["sha256"] if stored else None},
        )
        return JSON(r, headers=PRIVATE)


async def load(c, user, fid, lock=False):
    r = await db.one(
        """select f.document_key,f.document_revision,t.library_snapshot,f.id,f.site_id,f.case_no,f.answers,f.author,f.created_at,f.state,t.kind,t.title,t.revision,t.procedure_ref,t.fields,t.signers,
                            f.evidence->>'name' as filename,f.evidence->>'sha256' as sha256
                      from site_forms f join form_templates t on t.id=f.template_id where f.id=$1"""
        + (" for update of f" if lock else ""),
        [uuid_param(fid)],
        c,
    )
    if not r:
        raise not_found()
    require_scope(user, r["site_id"])
    if r["document_key"]:
        r["currentDocumentRevision"] = await db._db(c).fetchval(
            "select max(document_revision) from site_forms where site_id=$1 and document_key=$2 and state='approved'",
            r["site_id"],
            r["document_key"],
        )
    r["signatures"] = await db.q(
        "select ordinal,signer,role,at from form_signatures where form_id=$1 order by ordinal", [fid], c
    )
    role = r["signers"][len(r["signatures"])] if len(r["signatures"]) < len(r["signers"]) else None
    r["canSign"] = (
        role in user.roles_at(r["site_id"])
        and user.id != r["author"]
        and all(s["signer"] != user.id for s in r["signatures"])
    )
    permit_crew = False
    if r["kind"] in ("jsa", "risk_assessment") and r["state"] == "approved":
        permit_crew = bool(
            await db._db(c).fetchval(
                """select 1 from work_permits where site_id=$1 and payload->>'riskFormId'=$2 and (payload->'crew') ? $3 limit 1""",
                r["site_id"],
                fid,
                user.id,
            )
        )
    if not (
        permit_crew
        or user.can_view_site(r["site_id"])
        or r["author"] == user.id
        or user.roles_at(r["site_id"]).intersection(r["signers"])
        or r["kind"] in ("sop", "sds")
        and r["state"] == "approved"
    ):
        raise not_found()
    return r


@router.get("")
async def records(
    siteId: str, kind: Kind | None = None, export: bool = False, user: AuthUser = Depends(require_user())
):
    siteId = uuid_param(siteId)
    require_scope(user, siteId)
    rows = await db.q(
        """select f.document_key,f.document_revision,f.id,f.case_no,f.created_at,f.state,t.title,t.kind,t.revision,t.procedure_ref from site_forms f join form_templates t on t.id=f.template_id
                      where f.site_id=$1 and ($2::text is null or t.kind=$2) and ($3 or f.author=$4 or t.signers ?| $5::text[] or (t.kind in ('sop','sds') and f.state='approved')) order by f.created_at desc""",
        [siteId, kind, user.can_view_site(siteId), user.id, list(user.roles_at(siteId))],
    )
    if export:
        if not user.can_view_site(siteId):
            raise forbidden()
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                site_id=siteId,
                record_type="site_form",
                changes={"rows": len(rows)},
            )
        keys = [
            "document_key",
            "document_revision",
            "case_no",
            "kind",
            "title",
            "state",
            "revision",
            "procedure_ref",
            "created_at",
        ]
        return csv_response([keys] + [[r[k] for k in keys] for r in rows], "site-forms.csv")
    return JSON(rows, headers=PRIVATE)


@router.get("/{fid}")
async def detail(fid: str, user: AuthUser = Depends(require_user())):
    return JSON(await load(None, user, fid), headers=PRIVATE)


@router.get("/{fid}/attachment")
async def attachment(fid: str, user: AuthUser = Depends(require_user())):
    r = await load(None, user, fid)
    if not r["sha256"]:
        raise not_found()
    return download_file((await db.one("select evidence from site_forms where id=$1", [fid]))["evidence"])


@router.post("/{fid}/sign")
async def sign(fid: str, user: AuthUser = Depends(require_user())):
    require_writer(user)
    async with db.tx() as c:
        r = await load(c, user, fid, True)
        if not r["canSign"]:
            raise forbidden()
        n = len(r["signatures"])
        role = r["signers"][n]
        state = "approved" if n + 1 == len(r["signers"]) else "submitted"
        await c.execute(
            "insert into form_signatures(form_id,ordinal,signer,role) values($1,$2,$3,$4)",
            fid,
            n,
            user.id,
            role,
        )
        await c.execute("update site_forms set state=$2 where id=$1", fid, state)
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="transition",
            site_id=r["site_id"],
            record_type="site_form",
            record_id=fid,
            changes={"signoff": n + 1, "role": role, "state": state},
        )
        return JSON({"state": state}, headers=PRIVATE)
