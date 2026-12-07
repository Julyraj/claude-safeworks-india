#!/usr/bin/env python
"""The key that encrypts fields inside the database, for the backup and restore scripts (run in the app container).

    python scripts/keycheck.py fingerprint   # a short id of the key: two servers show the same id only if they hold the same key
    python scripts/keycheck.py export        # the settings stored data depends on, as NAME=value lines (secrets: into a private file only)
    python scripts/keycheck.py verify        # exit 0 when the key opens the encrypted values in the database, 2 when it does not

Why: phone numbers, second-sign-in secrets, QR reporter contacts, anonymous-report seals, health records and investigation
notes are stored encrypted with FIELD_ENCRYPTION_KEY. A database backup restored on a server with another key cannot be
read there, and an app started on it would add values the right key cannot read. deploy/backup.sh writes the key id beside
every dump and keeps the key itself in a folder of its own; deploy/restore.sh checks both before the app starts again.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from safeworks import db  # noqa: E402
from safeworks.crypto import decrypt, hmac_id  # noqa: E402

# What stored data depends on. FIELD_ENCRYPTION_KEY opens the encrypted columns and ties anonymous reporters to their
# reports; FILE_SIGNING_SECRET signs the long-lived links inside stored reports; the VAPID keys are the ones the phones'
# alert subscriptions were made for; IP_HASH_SALT only where it was set apart from the signing secret.
KEEP = ("FIELD_ENCRYPTION_KEY", "FILE_SIGNING_SECRET", "IP_HASH_SALT", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT")
SMALL = 200_000  # bytes: values up to this size are enough to try a key on; whole documents are not fetched for it
PER_COLUMN = 200


def fingerprint() -> str:
    """A keyed hash of a fixed text, cut to 16 hex digits: it names the key and gives nothing of it away."""
    return hmac_id("safeworks", "backup-key-id")[:16]


def export_lines(environ=os.environ) -> list[str]:
    lines = [
        "# SafeWorks keys: the settings that stored data depends on (written by deploy/backup.sh).",
        f"# Key id {fingerprint()}: a backup whose .keyid file shows this id opens with this file.",
        "# Keep this file private, with a copy away from the data backups. deploy/restore.sh --keys reads it.",
    ]
    lines += [f"{name}={environ[name]}" for name in KEEP if environ.get(name)]
    if not environ.get("FIELD_ENCRYPTION_KEY"):
        lines.append("# FIELD_ENCRYPTION_KEY is not set on this server: it runs on the built-in development key, which is not for real data.")
    return lines


async def verify(say=print) -> tuple[int, int]:
    """Tries the key on stored values of every encrypted column (they are all named *_enc).
    Returns (values tried, values the key did not open)."""
    cols = await db.q(
        """select c.table_name, c.column_name from information_schema.columns c
             join information_schema.tables t on t.table_schema = c.table_schema and t.table_name = c.table_name and t.table_type = 'BASE TABLE'
            where c.table_schema = 'public' and c.data_type = 'text' and c.column_name like '%\\_enc' order by 1, 2""")
    tried = failed = 0
    for c in cols:
        table, col = c["table_name"], c["column_name"]
        rows = await db.q(f'select "{col}" as v from "{table}" where "{col}" <> \'\' and octet_length("{col}") <= {SMALL} limit {PER_COLUMN}')
        if not rows:  # a column that holds only large values (documents): one of them is enough
            rows = await db.q(f'select "{col}" as v from "{table}" where "{col}" <> \'\' limit 1')
        bad = 0
        for r in rows:
            try:
                decrypt(r["v"])
            except Exception:
                bad += 1
        tried += len(rows)
        failed += bad
        if rows:
            say(f"  {table}.{col}: {len(rows)} tried, {bad} not opened")
    return tried, failed


async def _verify() -> int:
    await db.init_pool()
    try:
        tried, failed = await verify()
    finally:
        await db.close_pool()
    if failed:
        print(f"KEY MISMATCH: {failed} of {tried} encrypted values do not open with the key on this server (key id {fingerprint()}).")
        return 2
    if not tried:
        print("No encrypted values in the database: nothing to try the key on.")
    else:
        print(f"Key ok: {tried} encrypted values open with the key on this server (key id {fingerprint()}).")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "fingerprint":
        print(fingerprint())
        return 0
    if cmd == "export":
        print("\n".join(export_lines()))
        return 0
    if cmd == "verify":
        return asyncio.run(_verify())
    print((__doc__ or "").strip(), file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv))
