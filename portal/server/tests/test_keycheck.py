"""The key check that the backup and restore scripts run (scripts/keycheck.py)."""
from __future__ import annotations

import os

import keycheck
from conftest import run, run_async
from safeworks import crypto


def test_key_id_and_export_give_nothing_away():
    kid = keycheck.fingerprint()
    key = (crypto.config.field_encryption_key or "")
    assert len(kid) == 16 and set(kid) <= set("0123456789abcdef") and kid == keycheck.fingerprint()
    assert kid not in key and kid not in crypto._load_key().hex()
    # the keys file holds the settings stored data depends on, and nothing else of the server's environment
    env = {"FIELD_ENCRYPTION_KEY": "k" * 44, "FILE_SIGNING_SECRET": "s" * 64, "VAPID_SUBJECT": "", "DATABASE_URL": "postgres://user:secret@db/x", "SMTP_URL": "smtps://u:p@mail"}
    lines = [x for x in keycheck.export_lines(env) if not x.startswith("#")]
    assert lines == ["FIELD_ENCRYPTION_KEY=" + "k" * 44, "FILE_SIGNING_SECRET=" + "s" * 64]
    assert f"Key id {kid}" in "\n".join(keycheck.export_lines(env))
    assert any("development key" in x for x in keycheck.export_lines({}))


def test_key_check_tells_the_right_key_from_a_wrong_one(ctx):
    """The restore script starts the app only when the key opens the stored values: with the right key every value
    opens; with any other key none does, and the key id is another one."""
    run(lambda c: c.execute("update people set phone_enc = $1 where id = (select id from people order by id limit 1)", crypto.encrypt("9000000001")))
    seen: list[str] = []
    tried, failed = run_async(ctx, keycheck.verify, seen.append)
    assert tried >= 1 and failed == 0 and any(line.strip().startswith("people.phone_enc:") for line in seen)
    assert not any("9000000001" in line or "v1:" in line for line in seen)  # counts only: no value is ever printed
    right, kid = crypto._key, keycheck.fingerprint()
    try:
        crypto._key = os.urandom(32)  # the server a backup is restored on has another key
        again, lost = run_async(ctx, keycheck.verify, lambda _line: None)
        assert again == tried and lost == tried and keycheck.fingerprint() != kid
    finally:
        crypto._key = right
    assert run_async(ctx, keycheck.verify, lambda _line: None) == (tried, 0)
