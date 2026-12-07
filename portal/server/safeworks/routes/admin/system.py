"""Admin: translations, audit log (+ chain verify), notifications log, privacy notices/requests, retention, legal holds, health."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from starlette.responses import Response

from ... import db
from ...audit import audit, verify_chain
from ...config import PORTAL_ROOT, config
from ...crypto import hmac_id
from ...errors import bad_request, not_found
from ...http import JSON, json_body, page_params, parse_dt, sort_sql, uuid_param
from ...i18n import LANGS, clear_overrides, keys as pack_keys, load_overrides, norm_lang, pack
from ...rbac import AuthUser
from ...retention import dry_run
from ...schemas import LegalHoldIn, PrivacyNoticeIn, PrivacyRequestIn, PrivacyRequestUpdate, RetentionPolicyIn, TranslationsPut, parse
from ...views import audit_row, paged
from ...workflow import observations as obs_wf
from ._common import console_user, need_admin

router = APIRouter(prefix="/api/v1/admin")


# ---------- translations ----------

I18N_DIR = PORTAL_ROOT / "web" / "src" / "shared" / "i18n"


def _web_pack(lang: str) -> dict[str, str] | None:
    """The web packs for one language merged (shared, field, qr, admin: `<part>.<lang>.json`), or None when the web source is absent."""
    files = sorted(I18N_DIR.glob(f"*.{lang}.json")) if I18N_DIR.is_dir() else []
    if not files:
        return None
    out: dict[str, str] = {}
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.update({k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, str)})
    return out


def _web_keys() -> list[str] | None:
    en = _web_pack("en")
    return sorted(en.keys()) if en else None


async def _pack_out(org_id: str, lang: str) -> dict:
    lang = norm_lang(lang)
    overrides = (await load_overrides(org_id)).get(lang, {})
    web = _web_keys()
    base_keys = web if web else pack_keys()
    repo = pack(lang) if not web else {}
    if web:
        repo = _web_pack(lang) or {}
    translated = [k for k in base_keys if (overrides.get(k) or repo.get(k))]
    missing = [k for k in base_keys if k not in translated]
    return {"lang": lang, "total": len(base_keys), "translated": len(translated), "missing": missing, "overrides": overrides, "source": "web" if web else "server"}


@router.get("/translations")
async def get_translations(request: Request, user: AuthUser = Depends(console_user)):
    return JSON(await _pack_out(user.org_id, request.query_params.get("lang", "en")))


@router.put("/translations/{lang}")
async def put_translations(lang: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    if lang not in LANGS:
        raise not_found()
    inp = parse(TranslationsPut, await json_body(request))
    async with db.tx() as c:
        for k, v in inp.overrides.items():
            if v is None or v == "":
                await c.execute("delete from translations where org_id = $1 and key = $2 and lang = $3", user.org_id, k, lang)
            else:
                await c.execute(
                    """insert into translations (org_id, key, lang, text, updated_by) values ($1,$2,$3,$4,$5)
                       on conflict (org_id, key, lang) do update set text = excluded.text, updated_by = excluded.updated_by, updated_at = now()""", user.org_id, k[:200], lang, v[:2000], user.id)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="translations", record_id=lang, changes={"keys": sorted(inp.overrides.keys())[:200]})
    clear_overrides(user.org_id)
    return JSON(await _pack_out(user.org_id, lang))


@router.get("/translations/export")
async def export_translations(request: Request, user: AuthUser = Depends(console_user)):
    lang = norm_lang(request.query_params.get("lang", "en"))
    out = await _pack_out(user.org_id, lang)
    merged = {**(_web_pack(lang) or pack(lang)), **out["overrides"]}
    body = json.dumps({"lang": lang, "_status": "export", "strings": merged}, ensure_ascii=False, indent=2)
    return Response(body, media_type="application/json; charset=utf-8", headers={"content-disposition": f'attachment; filename="safeworks-{lang}.json"'})


@router.post("/translations/import")
async def import_translations(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    body = await json_body(request)
    if not isinstance(body, dict):
        raise bad_request("Expected {lang, strings}.")
    lang = norm_lang(body.get("lang", "en"))
    strings = body.get("strings") or body.get("overrides") or {}
    if not isinstance(strings, dict):
        raise bad_request("strings must be an object of key → text.")
    n = 0
    async with db.tx() as c:
        for k, v in strings.items():
            if isinstance(v, str) and v:
                await c.execute(
                    """insert into translations (org_id, key, lang, text, updated_by) values ($1,$2,$3,$4,$5)
                       on conflict (org_id, key, lang) do update set text = excluded.text, updated_by = excluded.updated_by, updated_at = now()""", user.org_id, str(k)[:200], lang, v[:2000], user.id)
                n += 1
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="translations", record_id=lang, changes={"imported": n})
    clear_overrides(user.org_id)
    return JSON({"imported": n, **(await _pack_out(user.org_id, lang))})


# ---------- audit log ----------

@router.get("/audit-log")
async def audit_log(request: Request, user: AuthUser = Depends(console_user)):
    q = request.query_params
    page, size = page_params(request, 100, 500)
    params: list = [user.org_id]
    where = ["l.org_id = $1"]
    if not user.is_all_sites_role:
        params.append(user.sites_in_scope())
        where.append(f"(l.site_id = any(${len(params)}::uuid[]) or l.actor_user_id = '{user.id}'::uuid)")
    if q.get("from"):
        params.append(parse_dt(q["from"]))
        where.append(f"l.at >= ${len(params)}")
    if q.get("to"):
        params.append(parse_dt(q["to"], end_of_day=True))
        where.append(f"l.at <= ${len(params)}")
    if q.get("actor"):
        params.append(f"%{q['actor']}%")
        where.append(f"(coalesce(p.full_name, '') ilike ${len(params)} or coalesce(u.employee_code, '') ilike ${len(params)} or l.actor_user_id::text = trim(both '%' from ${len(params)}))")
        # A search by person must not find the rows that are shown without a name (an anonymous reporter on their own
        # report, see obs_wf.hide_anonymous_actors): finding them would say whose they are.
        people = await db.q(
            """select u.id from users u left join people p on p.id = u.person_id
                where u.org_id = $1 and (coalesce(p.full_name, '') ilike $2 or coalesce(u.employee_code, '') ilike $2 or u.id::text = trim(both '%' from $2))""",
            [user.org_id, params[-1]])
        if people:
            params += [[str(x["id"]) for x in people], [hmac_id(str(x["id"])) for x in people]]
            where.append(f"""not exists (select 1 from unnest(${len(params) - 1}::uuid[], ${len(params)}::text[]) as m(uid, h)
                                           join observation_reporter_seals rs on rs.reporter_user_hash = m.h
                                          where m.uid = l.actor_user_id and rs.observation_id::text = {obs_wf.AUDIT_OBSERVATION_SQL})""")
    if q.get("action"):
        params.append(q["action"])
        where.append(f"l.action = ${len(params)}")
    if q.get("recordType"):
        params.append(q["recordType"])
        where.append(f"l.record_type = ${len(params)}")
    if q.get("recordId"):
        params.append(q["recordId"])
        where.append(f"l.record_id = ${len(params)}")
    if q.get("siteId"):
        params.append(uuid_param(q["siteId"]))
        where.append(f"l.site_id = ${len(params)}")
    if q.get("siteCode"):
        params.append(q["siteCode"].upper())
        where.append(f"s.code = ${len(params)}")
    if q.get("q"):
        params.append(f"%{q['q'].strip()}%")
        where.append(f"(l.action ilike ${len(params)} or l.record_type ilike ${len(params)} or l.record_id ilike ${len(params)} or l.reason ilike ${len(params)})")
    base = "from audit_log l left join users u on u.id = l.actor_user_id left join people p on p.id = u.person_id left join sites s on s.id = l.site_id"
    total = await db.one(f"select count(*)::int as n {base} where {' and '.join(where)}", params)
    rows = await db.q(f"select l.*, coalesce(p.full_name, u.employee_code) as actor_name, s.code as site_code {base} where {' and '.join(where)} order by {sort_sql(request, {"at": "l.id"}, "l.id desc")} limit {size} offset {(page - 1) * size}", params)
    rows = await obs_wf.hide_anonymous_actors(rows)
    return JSON(paged([audit_row(r) for r in rows], total["n"], page, size))


@router.post("/audit-log/verify")
async def audit_verify(user: AuthUser = Depends(console_user)):
    result = await verify_chain(user.org_id)
    async with db.tx() as c:
        await audit(c, org_id=user.org_id, actor=user, action="view_sensitive", record_type="audit_log", record_id="verify", changes={"ok": result["ok"], "rows": result["rows"], "firstBadId": result["firstBadId"]})
    return JSON(result)


# ---------- notifications log ----------

@router.get("/notifications-log")
async def notifications_log(request: Request, user: AuthUser = Depends(console_user)):
    if not (user.is_admin or user.is_hse):
        raise not_found()
    q = request.query_params
    page, size = page_params(request, 100, 500)
    params: list = [user.org_id]
    where = ["n.org_id = $1"]
    for key, col in (("status", "status"), ("channel", "channel"), ("eventType", "event_type")):
        if q.get(key):
            params.append(q[key])
            where.append(f"n.{col} = ${len(params)}")
    if q.get("from"):
        params.append(parse_dt(q["from"]))
        where.append(f"n.created_at >= ${len(params)}")
    if q.get("to"):
        params.append(parse_dt(q["to"], end_of_day=True))
        where.append(f"n.created_at <= ${len(params)}")
    if q.get("q"):
        params.append(f"%{q['q'].strip()}%")
        where.append(f"(n.title ilike ${len(params)} or n.event_type ilike ${len(params)})")
    total = await db.one(f"select count(*)::int as n from notifications n where {' and '.join(where)}", params)
    rows = await db.q(
        f"""select n.*, coalesce(p.full_name, u.employee_code) as recipient_name from notifications n join users u on u.id = n.recipient_user_id left join people p on p.id = u.person_id
             where {' and '.join(where)} order by {sort_sql(request, {"at": "n.id"}, "n.id desc")} limit {size} offset {(page - 1) * size}""", params)
    rows = await obs_wf.hide_anonymous_recipients(rows)
    items = [{"id": r["id"], "eventType": r["event_type"], "recordType": r["record_type"], "recordId": r["record_id"], "recipientName": r["recipient_name"], "channel": r["channel"],
              "language": r["language"], "title": r["title"], "critical": r["critical"], "status": r["status"], "attempts": r["attempts"], "sentAt": r["sent_at"], "error": r["error"],
              "costEstimateInr": float(r["cost_estimate_inr"]), "at": r["created_at"]} for r in rows]
    return JSON(paged(items, total["n"], page, size))


# ---------- privacy ----------

@router.get("/privacy/notices")
async def list_notices(user: AuthUser = Depends(console_user)):
    rows = await db.q("select * from privacy_notices where org_id = $1 order by version desc, lang", [user.org_id])
    by_v: dict[int, dict] = {}
    for r in rows:
        v = by_v.setdefault(r["version"], {"version": r["version"], "status": r["status"], "effectiveFrom": r["effective_from"], "body": {}, "createdAt": r["created_at"]})
        v["body"][r["lang"]] = r["body"]
    return JSON(sorted(by_v.values(), key=lambda x: -x["version"]))


@router.post("/privacy/notices")
async def create_notice(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(PrivacyNoticeIn, await json_body(request))
    if "en" not in inp.body or not inp.body["en"]:
        raise bad_request("body.en: required")
    async with db.tx() as c:
        version = inp.version or ((await c.fetchval("select coalesce(max(version), 0) from privacy_notices where org_id = $1", user.org_id)) + 1)
        await c.execute("update privacy_notices set status = 'retired' where org_id = $1 and status = 'active' and version <> $2", user.org_id, version)
        for lang, body in inp.body.items():
            if lang in LANGS and body:
                await c.execute(
                    """insert into privacy_notices (org_id, version, lang, body, effective_from, status) values ($1,$2,$3,$4,$5::text::date,'active')
                       on conflict (org_id, version, lang) do update set body = excluded.body, effective_from = excluded.effective_from, status = 'active'""", user.org_id, version, lang, body, inp.effective_from)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="privacy_notice", record_id=str(version), changes={"langs": sorted(inp.body.keys()), "effectiveFrom": inp.effective_from})
    return await list_notices(user)


@router.get("/privacy/requests")
async def list_requests(user: AuthUser = Depends(console_user)):
    need_admin(user)
    rows = await db.q("""select r.*, coalesce(nullif(p.full_name, ''), u.employee_code) as handled_by_name from privacy_requests r
                           left join users u on u.id = r.handled_by left join people p on p.id = u.person_id where r.org_id = $1 order by r.received_at desc""", [user.org_id])
    return JSON([{"id": r["id"], "personName": r["person_name"], "identifier": r["identifier"], "type": r["type"], "details": r["details"], "receivedAt": r["received_at"],
                  "dueAt": r["due_at"], "status": r["status"], "handledBy": r["handled_by"], "handledByName": r["handled_by_name"], "response": r["response"],
                  "closedAt": r["closed_at"]} for r in rows])


@router.post("/privacy/requests")
async def create_request(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(PrivacyRequestIn, await json_body(request))
    async with db.tx() as c:
        row = await db.one("insert into privacy_requests (org_id, person_name, identifier, type, details, due_at) values ($1,$2,$3,$4,$5, now() + interval '90 days') returning id",
                           [user.org_id, inp.person_name, inp.identifier, inp.type, inp.details], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="privacy_request", record_id=row["id"], changes={"type": inp.type, "identifier": inp.identifier})
    return await list_requests(user)


@router.put("/privacy/requests/{rid}")
async def update_request(rid: str, request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    r = await db.one("select * from privacy_requests where id = $1 and org_id = $2", [uuid_param(rid), user.org_id])
    if not r:
        raise not_found()
    inp = parse(PrivacyRequestUpdate, await json_body(request))
    async with db.tx() as c:
        await c.execute(
            "update privacy_requests set status = coalesce($2, status), response = coalesce($3, response), handled_by = $4, closed_at = case when $2 in ('answered','rejected') then now() else closed_at end where id = $1",
            r["id"], inp.status, inp.response, user.id,
        )
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="privacy_request", record_id=r["id"], changes={"status": [r["status"], inp.status]})
    return await list_requests(user)


# ---------- retention, legal holds ----------

@router.get("/retention-policies")
async def list_policies(user: AuthUser = Depends(console_user)):
    rows = await db.q("select * from retention_policies where org_id = $1 order by record_type", [user.org_id])
    return JSON([{"id": r["id"], "recordType": r["record_type"], "retentionYears": r["retention_years"], "basisNote": r["basis_note"], "endAction": r["end_action"], "statusLabel": r["status_label"]} for r in rows])


@router.put("/retention-policies")
async def put_policies(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    body = await json_body(request)
    items = [parse(RetentionPolicyIn, x) for x in (body if isinstance(body, list) else body.get("items", []))]
    async with db.tx() as c:
        for p in items:
            await c.execute(
                """insert into retention_policies (org_id, record_type, retention_years, basis_note, end_action, status_label) values ($1,$2,$3,$4,$5,$6)
                   on conflict (org_id, record_type) do update set retention_years = excluded.retention_years, basis_note = excluded.basis_note, end_action = excluded.end_action, status_label = excluded.status_label""",
                user.org_id, p.record_type, p.retention_years, p.basis_note, p.end_action, p.status_label)
        await audit(c, org_id=user.org_id, actor=user, action="config_change", record_type="retention_policies", record_id="all", changes={"policies": [x.model_dump(by_alias=True) for x in items]})
    return await list_policies(user)


@router.get("/legal-holds")
async def list_holds(user: AuthUser = Depends(console_user)):
    rows = await db.q("""select h.*, coalesce(nullif(p.full_name, ''), u.employee_code) as placed_by_name from legal_holds h
                           left join users u on u.id = h.placed_by left join people p on p.id = u.person_id where h.org_id = $1 order by h.placed_at desc""", [user.org_id])
    return JSON([{"id": r["id"], "scopeType": r["scope_type"], "scopeId": r["scope_id"], "reason": r["reason"], "placedBy": r["placed_by"], "placedByName": r["placed_by_name"],
                  "placedAt": r["placed_at"], "releasedAt": r["released_at"], "releasedBy": r["released_by"]} for r in rows])


@router.post("/legal-holds")
async def create_hold(request: Request, user: AuthUser = Depends(console_user)):
    need_admin(user)
    inp = parse(LegalHoldIn, await json_body(request))
    async with db.tx() as c:
        row = await db.one("insert into legal_holds (org_id, scope_type, scope_id, reason, placed_by) values ($1,$2,$3,$4,$5) returning id", [user.org_id, inp.scope_type, inp.scope_id, inp.reason, user.id], c)
        await audit(c, org_id=user.org_id, actor=user, action="create", record_type="legal_hold", record_id=row["id"], changes={"scopeType": inp.scope_type, "scopeId": inp.scope_id}, reason=inp.reason)
    return await list_holds(user)


@router.post("/legal-holds/{hid}/release")
async def release_hold(hid: str, user: AuthUser = Depends(console_user)):
    need_admin(user)
    async with db.tx() as c:
        row = await db.one("update legal_holds set released_at = now(), released_by = $2 where id = $1 and org_id = $3 and released_at is null returning id", [uuid_param(hid), user.id, user.org_id], c)
        if not row:
            raise not_found()
        await audit(c, org_id=user.org_id, actor=user, action="update", record_type="legal_hold", record_id=row["id"], changes={"released": True})
    return await list_holds(user)


@router.post("/retention/dry-run")
async def retention_dry_run(user: AuthUser = Depends(console_user)):
    need_admin(user)
    result = await dry_run(user.org_id)
    async with db.tx() as c:
        await audit(c, org_id=user.org_id, actor=user, action="view_sensitive", record_type="retention", record_id="dry-run", changes=result)
    return JSON(result)


# ---------- health ----------

@router.get("/health")
async def admin_health(user: AuthUser = Depends(console_user)):
    if not (user.is_admin or user.is_hse):
        raise not_found()
    try:
        await db.execute("select 1")
        db_ok = "ok"
    except Exception:
        db_ok = "error"
    queued = await db.one("select count(*)::int as n from email_outbox where sent_at is null")
    failed = await db.one("select count(*)::int as n from notifications where org_id = $1 and status = 'failed' and created_at > now() - interval '24 hours'", [user.org_id])
    rejected = await db.one("select count(*)::int as n from sync_commands where result_status = 'rejected' and received_at > now() - interval '24 hours'")
    versions = await db.q("select coalesce(nullif(app_version, ''), 'unknown') as app_version, count(*)::int as count from devices where revoked_at is null and last_seen_at > now() - interval '30 days' group by 1 order by 2 desc")
    jobs = await db.q("select key, at from job_marks where key like 'job:%' order by key")
    backup = await db.one("select at from job_marks where key = 'backup:last'")
    return JSON({
        "serverTime": datetime.now(timezone.utc), "version": config.version, "db": db_ok, "storageDriver": config.storage_driver, "queuedEmails": queued["n"],
        "failedNotifications24h": failed["n"], "syncRejected24h": rejected["n"], "devicesByVersion": [{"appVersion": v["app_version"], "count": v["count"]} for v in versions],
        "lastJobRuns": [{"key": j["key"][4:], "at": j["at"]} for j in jobs],
        "backups": {"lastAt": backup["at"] if backup else None, "note": "deploy/backup.sh writes job_marks key backup:last; on Render use the managed database backups."},
        "smtpConfigured": bool(config.smtp_url), "pushConfigured": bool(config.vapid_private_key and config.vapid_public_key),
        "uptimeHint": (datetime.now(timezone.utc) - timedelta(seconds=0)).isoformat(),
    })


