"""A hosted provider's connection string is accepted as it is copied from the provider's page."""
import asyncio
import os

import asyncpg

from safeworks.config import database_dsn


def test_connection_string_from_a_hosted_provider():
    neon = "postgresql://user:secret@ep-example-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    assert database_dsn(neon) == "postgresql://user:secret@ep-example-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"  # TLS stays required
    plain = "postgres://safeworks:safeworks@127.0.0.1:5432/safeworks"
    assert database_dsn(plain) == plain and database_dsn(plain + "?sslmode=disable") == plain + "?sslmode=disable"

    async def connects(url: str) -> int:
        conn = await asyncpg.connect(url)
        try:
            return await conn.fetchval("select 1")
        finally:
            await conn.close()

    # the driver refuses the provider's extra setting; with it removed the same string connects
    extra = os.environ["DATABASE_URL"] + "?channel_binding=require"
    try:
        asyncio.run(connects(extra))
        refused = False
    except asyncpg.PostgresError:
        refused = True
    assert refused and asyncio.run(connects(database_dsn(extra))) == 1
