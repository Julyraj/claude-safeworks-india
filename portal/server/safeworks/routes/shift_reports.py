"""Site-scoped operational reporting. Every total is derived from the returned record rows."""

from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends
from pydantic import Field, model_validator
from .. import db
from ..audit import audit
from ..auth import require_user
from ..errors import forbidden, not_found, conflict
from ..http import JSON, csv_response, uuid_param
from ..rbac import AuthUser, require_scope
from ..schemas import In, UuidStr
from .incidents import PRIVATE
from .permits import site_lock

router = APIRouter(prefix="/api/v1/shift-reports")


class Criteria(In):
    site_id: UuidStr
    start: datetime
    end: datetime
    contractor_id: UuidStr | None = None
    department_id: UuidStr | None = None

    @model_validator(mode="after")
    def valid(self):
        if (
            not self.start.tzinfo
            or not self.end.tzinfo
            or not 0 < (self.end - self.start).total_seconds() <= 366 * 86400
        ):
            raise ValueError("Select a dated interval of up to one year.")
        return self


class Submit(Criteria):
    series_id: UuidStr | None = None
    previous_revision: int = Field(ge=0, default=0)


def scope(u, s):
    require_scope(u, s)
    if not (u.is_officer_plus(s) or "auditor" in u.roles_at(s)):
        raise forbidden()


QUERY = """
with records(metric,id,label,state,contractor,department,kind,at) as (
 select 'investigations',i.id,i.case_no,i.status,o.employer_involved_id,o.reporter_department_id,'investigations',i.learned_at
 from incidents i left join observations o on o.id=i.observation_id where i.site_id=$1 and i.status<>'closed' and i.learned_at<$3
 union all select 'high',i.id,i.case_no,i.status,o.employer_involved_id,o.reporter_department_id,'investigations',i.learned_at from incidents i
 left join observations o on o.id=i.observation_id where i.site_id=$1 and i.event_class='near_miss' and i.high_potential and i.learned_at>=$2 and i.learned_at<$3
 union all select 'permits',p.id,p.case_no,case when p.valid_until<=now() and p.state in ('submitted','authorized','accepted','active','suspended') then 'expired' else p.state end,
 (p.payload->>'contractorId')::uuid,p.department_id,'permits',p.valid_from from work_permits p where p.site_id=$1 and p.valid_from<$3 and p.valid_until>$2
 union all select 'handovers',p.id,p.case_no,p.state,(p.payload->>'contractorId')::uuid,p.department_id,'permits',p.updated_at from work_permits p
 where p.site_id=$1 and p.handover_to is not null and p.state='active' and p.valid_until>now() and p.valid_from<$3 and p.valid_until>$2
 union all select 'overdue',a.id,a.case_no,a.status,a.responsible_employer_id,a.department_id,'actions',a.due_at from actions a
 where a.site_id=$1 and a.status not in ('verified','cancelled') and a.due_at<least($3,now())
 union all select 'due',a.id,a.case_no,a.status,a.responsible_employer_id,a.department_id,'actions',a.due_at from actions a
 where a.site_id=$1 and a.status not in ('verified','cancelled') and a.due_at>=$2 and a.due_at<$3
 union all select 'failed',a.id,a.case_no,a.status,a.responsible_employer_id,a.department_id,'actions',max(e.received_at) from actions a join action_events e on e.action_id=a.id
 where a.site_id=$1 and e.payload->>'result'='not_effective' and e.received_at>=$2 and e.received_at<$3 group by a.id
 union all select 'equipment',a.id,a.tag_no,a.status,a.owner_employer_id,a.department_id,'examinations',a.next_exam_due::timestamptz from assets a
 where a.site_id=$1 and a.deleted_at is null and a.status<>'retired' and a.next_exam_due is not null and a.next_exam_due::timestamptz<$3
 union all select distinct 'recurring',r.id,r.case_no,r.status,a.responsible_employer_id,a.department_id,'inspections',r.completed_at from inspection_answers x join inspection_runs r on r.id=x.run_id left join actions a on a.id=x.action_id
 where r.site_id=$1 and x.repeat_finding and r.completed_at>=$2 and r.completed_at<$3
 union all select 'triage',o.id,o.case_no,o.status,o.employer_involved_id,o.reporter_department_id,'observations',o.received_at from observations o
 where o.site_id=$1 and o.status='submitted' and o.received_at<$3
 union all select 'verify',a.id,a.case_no,a.status,a.responsible_employer_id,a.department_id,'actions',a.completed_at from actions a
 where a.site_id=$1 and a.status='completed' and a.completed_at<$3
) select distinct metric,id,label,state,kind,at from records where ($4::uuid is null or contractor=$4) and ($5::uuid is null or department=$5) order by metric,at,label,id
"""


async def results(c, filters):
    rows = await db.q(
        QUERY, [filters.site_id, filters.start, filters.end, filters.contractor_id, filters.department_id], c
    )
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "filters": filters.model_dump(mode="json", by_alias=True, include=set(Criteria.model_fields)),
        "items": rows,
    }


@router.get("/options/{sid}")
async def options(sid: str, user: AuthUser = Depends(require_user())):
    sid = uuid_param(sid)
    scope(user, sid)
    departments = await db.q(
        "select id,name_i18n from departments where org_id=$1 and deleted_at is null and active order by code",
        [user.org_id],
    )
    contractors = await db.q(
        """select id,name from contractors k where org_id=$1 and active and (is_own_company or exists(select 1 from contractor_sites cs where cs.contractor_id=k.id and cs.site_id=$2)) order by name""",
        [user.org_id, sid],
    )
    saved = await db.q(
        "select id,series_id,revision,submitted_at from shift_report_copies where site_id=$1 order by submitted_at desc",
        [sid],
    )
    return JSON({"departments": departments, "contractors": contractors, "saved": saved}, headers=PRIVATE)


@router.post("/preview")
async def preview(body: Criteria, user: AuthUser = Depends(require_user())):
    scope(user, body.site_id)
    return JSON(await results(None, body), headers=PRIVATE)


@router.post("")
async def save(body: Submit, user: AuthUser = Depends(require_user())):
    scope(user, body.site_id)
    if not user.is_officer_plus(body.site_id):
        raise forbidden()
    async with db.tx() as c:
        await site_lock(c, body.site_id)
        series = body.series_id or str(uuid4())
        if body.series_id:
            prior = await db.one(
                "select max(revision) as rev from shift_report_copies where series_id=$1 and site_id=$2",
                [series, body.site_id],
                c,
            )
            if not prior["rev"]:
                raise not_found()
            if prior["rev"] != body.previous_revision:
                raise conflict("Use the latest submitted report revision.")
        elif body.previous_revision:
            raise conflict("A new report starts at revision one.")
        snapshot = await results(c, body)
        from ..audit import normalize

        r = await db.one(
            """insert into shift_report_copies(series_id,revision,site_id,filters,snapshot,submitted_by) values($1,$2,$3,$4,$5,$6)
                    returning id,series_id,revision,submitted_at""",
            [
                series,
                body.previous_revision + 1,
                body.site_id,
                snapshot["filters"],
                normalize(snapshot),
                user.id,
            ],
            c,
        )
        await audit(
            c,
            org_id=user.org_id,
            actor=user,
            action="create",
            record_type="shift_report",
            record_id=r["id"],
            site_id=body.site_id,
            changes={"revision": r["revision"]},
        )
        return JSON(r, headers=PRIVATE)


@router.get("/{rid}")
async def get(rid: str, export: bool = False, user: AuthUser = Depends(require_user())):
    r = await db.one("select * from shift_report_copies where id=$1", [uuid_param(rid)])
    if not r:
        raise not_found()
    scope(user, r["site_id"])
    if export:
        async with db.tx() as c:
            await audit(
                c,
                org_id=user.org_id,
                actor=user,
                action="export",
                record_type="shift_report",
                record_id=rid,
                site_id=r["site_id"],
                changes={"revision": r["revision"]},
            )
        return csv_response(
            [["revision", "generated", "measure", "case", "status", "record_type", "record_id"]]
            + [
                [
                    r["revision"],
                    r["snapshot"]["generatedAt"],
                    i["metric"],
                    i["label"],
                    i["state"],
                    i["kind"],
                    i["id"],
                ]
                for i in r["snapshot"]["items"]
            ],
            "shift-report-r" + str(r["revision"]) + ".csv",
        )
    return JSON(r, headers=PRIVATE)
