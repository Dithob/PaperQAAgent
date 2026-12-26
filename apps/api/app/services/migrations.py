from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings


async def run_migrations(settings: Settings) -> None:
    migrations_dir = Path(__file__).resolve().parents[4] / "infra" / "migrations"
    files = sorted(migrations_dir.glob("*.sql"))
    if not files:
        return

    async with await psycopg.AsyncConnection.connect(settings.database_url, row_factory=dict_row) as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(734291)")
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        cursor = await conn.execute("SELECT version FROM schema_migrations")
        applied = {row["version"] for row in await cursor.fetchall()}
        for path in files:
            if path.name in applied:
                continue
            await conn.execute(path.read_text(encoding="utf-8"))
            await conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
        await conn.commit()
