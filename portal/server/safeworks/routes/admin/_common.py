"""Shared pieces for the admin console routes (`kind: admin` sessions)."""
from __future__ import annotations

import csv
import io

from fastapi import Depends, Request

from ...auth import require_user
from ...errors import HttpError, forbidden, not_found
from ...http import json_body
from ...rbac import AuthUser, require_writer

console_user = require_user("admin")


def admin_dep():
    return Depends(console_user)


def need_admin(user: AuthUser) -> None:
    if not user.is_admin:
        raise forbidden()


def need_safety_config(user: AuthUser) -> None:
    """Templates, categories, risk matrix, due-date rules, ladders, rule sets: HSE manager (admin configures too)."""
    if not (user.is_admin or user.is_hse):
        raise forbidden()


def need_site_config(user: AuthUser, site_id: str | None) -> None:
    """Areas, QR codes, schedules, template copies: officers and the site administrator for their site; the main
    administrator and the EHS Head everywhere."""
    if site_id is None or not user.in_scope(site_id):
        raise not_found()
    if not (user.is_hse or user.can_configure_site(site_id)):
        raise forbidden()


def need_people_admin(user: AuthUser, site_id: str | None) -> None:
    """The people, logins and roles of a site: its site administrator, and the main administrator everywhere.
    A site outside the caller's own answers 404, like every other record."""
    if site_id is None or not (user.is_admin or user.in_scope(site_id)):
        raise not_found()
    if not user.is_people_admin(site_id):
        raise forbidden()


def need_any_admin(user: AuthUser) -> None:
    if not user.is_any_admin:
        raise forbidden()


def need_write(user: AuthUser) -> None:
    require_writer(user)


def scope_sites(user: AuthUser, site_id: str | None = None) -> list[str]:
    scope = user.sites_in_scope()
    if site_id:
        if site_id not in scope:
            raise not_found()
        return [site_id]
    return scope


async def csv_body(request: Request) -> tuple[str, dict]:
    """The CSV text of an import request plus the other JSON fields. The console sends JSON `{csv, ...}`;
    raw `text/csv` and multipart `file` uploads are accepted too (curl, scripts)."""
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        f = form.get("file")
        raw = (await f.read()) if f is not None and hasattr(f, "read") else b""
        return raw.decode("utf-8-sig", errors="replace"), {k: v for k, v in form.items() if k != "file" and isinstance(v, str)}
    if ctype.startswith("application/json"):
        body = await json_body(request)
        if not isinstance(body, dict) or not isinstance(body.get("csv"), str):
            raise HttpError(400, "Send the file as JSON {\"csv\": \"…\"}.", "bad_request", key="err.import_bad_header", params={"header": "csv"})
        return body["csv"].lstrip("﻿"), {k: v for k, v in body.items() if k != "csv"}
    raw = await request.body()
    return raw.decode("utf-8-sig", errors="replace"), {}


async def read_csv(request: Request, required: list[str], text: str | None = None) -> list[dict[str, str]]:
    """Reads a CSV (see `csv_body`) with a header row; returns dict rows with stripped, lower-cased keys."""
    if text is None:
        text, _ = await csv_body(request)
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    if any(r not in header for r in required):
        raise HttpError(400, f"The CSV header must be: {', '.join(required)}.", "bad_request", key="err.import_bad_header", params={"header": ", ".join(required)})
    rows = []
    for r in reader:
        rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in r.items()})
    return rows


def i18n_or(value, fallback: dict | None = None) -> dict:
    if value is None:
        return fallback or {"en": ""}
    if hasattr(value, "dump"):
        return value.dump()
    return dict(value)
