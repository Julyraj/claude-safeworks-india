"""English only for now (owner decision, 4 December 2026).

The LANGUAGES setting lists the languages people are offered; its default is English alone. The other tests run with all
four languages on (conftest) so the translation machinery stays covered. Here the others are switched off, as on a
default installation, and the checks are what a person then reads: English, whatever their account or browser asks for.
Nothing is deleted: the packs and each account's saved language stay, and switching the setting back offers them again.
"""
import uuid

import pytest

from safeworks import auth, i18n, settings
from safeworks.notify import notify

from conftest import run, run_job


@pytest.fixture()
def english_only(ctx, monkeypatch):
    def forget():
        auth._cache.clear()
        settings._cache.clear()

    monkeypatch.setattr(i18n, "ENABLED", ("en",))
    forget()
    yield
    forget()  # the next test reads accounts and settings again with all four languages on


def test_packs_stay_in_the_repository():
    assert i18n.LANGS == ("en", "hi", "ta", "kn")
    for lang in ("hi", "ta", "kn"):
        assert len(i18n.pack(lang)) > 400, lang


def test_people_read_english_whatever_is_saved_or_asked_for(ctx, english_only):
    w1 = uuid.UUID(ctx.ids["w1"])
    saved = run(lambda c: c.fetchval("select language from users where id = $1", w1))
    run(lambda c: c.execute("update users set language = 'ta' where id = $1", w1))
    try:
        assert ctx.client.get("/api/v1/version").json()["languages"] == ["en"]
        # an account saved in Tamil is shown in English, and its saved language is left alone
        assert ctx.get("W1", "/api/v1/me").json()["language"] == "en"
        assert run(lambda c: c.fetchval("select language from users where id = $1", w1)) == "ta"
        # a browser asking for Tamil gets the English message
        r = ctx.client.post("/api/v1/auth/login", json={"login": "W1", "password": "wrong-password-1", "kind": "field"}, headers={"accept-language": "ta"})
        assert r.status_code == 401 and "கடவுச்சொல்" not in r.json()["error"] and r.json()["error"] == i18n.pack("en")["err.login_invalid"]
        # the company's settings offer English alone, and refuse nothing: a saved four-language list is narrowed on reading
        st = ctx.get("ADMIN", "/api/v1/admin/settings").json()
        assert st["languages"] == ["en"] and st["defaultLanguage"] == "en"
        # a notice to the Tamil account is written in English

        async def tell(conn):
            return await notify(conn, org_id=ctx.ids["org"], recipients=[ctx.ids["w1"]], event_type="verification_sla", record_type="action",
                                key="verification_sla", params={"caseNo": "TN1-ACT-ENGLISH", "completed": "today", "hours": 72})

        assert run_job(ctx, tell)
        row = run(lambda c: c.fetchrow("select language, title from notifications where recipient_user_id = $1 order by id desc limit 1", w1))
        assert row["language"] == "en" and row["title"] == "Action TN1-ACT-ENGLISH waits for verification"
        # a poster asked for in three languages is printed in English
        code = run(lambda c: c.fetchval("select id from qr_codes where org_id = $1 and active limit 1", uuid.UUID(ctx.ids["org"])))
        if code:
            poster = ctx.get("ADMIN", f"/api/v1/admin/qr-codes/{code}/poster?lang=en,ta,kn&size=A4")
            assert poster.status_code == 200 and "Scan to report in 30 seconds" in poster.text and "ஸ்கேன்" not in poster.text
        # choosing a language that is not offered saves English (an older copy of the app may still send one)
        out = ctx.put("W1", "/api/v1/me/preferences", {"language": "ta", "digest": "daily", "quietHours": True})
        assert out.status_code == 200 and out.json()["language"] == "en"
        assert run(lambda c: c.fetchval("select language from users where id = $1", w1)) == "en"
    finally:
        run(lambda c: c.execute("update users set language = $2 where id = $1", w1, saved))


def test_switching_the_setting_back_offers_the_languages_again(ctx):
    """With LANGUAGES=en,hi,ta,kn (as in these tests) the same request is answered in Tamil."""
    auth._cache.clear()
    r = ctx.client.post("/api/v1/auth/login", json={"login": "W1", "password": "wrong-password-1", "kind": "field"}, headers={"accept-language": "ta"})
    assert r.status_code == 401 and "கடவுச்சொல்" in r.json()["error"]
    assert ctx.client.get("/api/v1/version").json()["languages"] == ["en", "hi", "ta", "kn"]
