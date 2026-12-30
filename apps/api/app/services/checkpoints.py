"""Restartable run journal. No credentials, live clients or Python objects on disk."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Protocol
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from app.models.schemas import AgentChatEvent, RunSummary


class RunRecord(RunSummary):
    version: int = 1
    snapshot: dict = Field(default_factory=dict)
    events: list[AgentChatEvent] = Field(default_factory=list)

    def summary(self):
        return RunSummary.model_validate(self.model_dump(include=set(RunSummary.model_fields)))


class ConcurrentWrite(Exception):
    pass


class Checkpoints(Protocol):
    def lease(self, run_id: UUID): ...
    async def get(self, run_id: UUID) -> RunRecord | None: ...
    async def latest(self, session_id: UUID) -> RunRecord | None: ...
    async def running(self) -> list[UUID]: ...
    async def save(self, record: RunRecord) -> None: ...


class LocalCheckpoints:
    def __init__(self, repository):
        self.repo = repository
        self.rows: dict[UUID, RunRecord] = {}
        self.owners = set()

    @asynccontextmanager
    async def lease(self, run_id):
        if run_id in self.owners:
            raise ConcurrentWrite
        self.owners.add(run_id)
        try:
            yield
        finally:
            self.owners.discard(run_id)

    async def get(self, run_id):
        row = self.rows.get(run_id)
        return row.model_copy(deep=True) if row else None

    async def latest(self, session_id):
        for row in reversed(self.rows.values()):
            if row.session_id == session_id:
                return row.model_copy(deep=True)

    async def running(self):
        return [r.run_id for r in self.rows.values() if r.status == "running"]

    async def save(self, record):
        old = self.rows.get(record.run_id)
        if (
            old.revision if old else 0
        ) != record.revision or record.run_id not in self.repo.agent_runs:
            raise ConcurrentWrite
        step = finished_step(record)
        if step:
            await self.repo.add_agent_run_step(*step)
        record.revision += 1
        self.rows[record.run_id] = record.model_copy(deep=True)
        run = self.repo.agent_runs[record.run_id]
        if record.status in ("running", "paused"):
            self.repo.agent_runs[run.id] = run.model_copy(update={"status": record.status})
        else:
            await self.repo.complete_agent_run(
                run.id,
                record.status,
                record.events[-1].payload.get("message") if record.status == "failed" else None,
            )


class PostgresCheckpoints:
    def __init__(self, connect, url):
        self.connect = connect
        self.url = url

    @asynccontextmanager
    async def lease(self, run_id):
        # A dedicated connection releases its session lock even on process death.
        # Never borrow a pool slot while waiting on the tools that use that pool.
        async with await psycopg.AsyncConnection.connect(self.url, autocommit=True) as conn:
            row = await (
                await conn.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s, 31))", (str(run_id),)
                )
            ).fetchone()
            if not row[0]:
                raise ConcurrentWrite
            try:
                yield
            finally:
                await conn.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 31))", (str(run_id),)
                )

    async def _one(self, query, key):
        async with self.connect() as conn:
            row = await (await conn.execute(query, (key,))).fetchone()
        return RunRecord.model_validate(row["data"]) if row else None

    async def get(self, run_id):
        return await self._one("SELECT data FROM agent_checkpoints WHERE run_id=%s", run_id)

    async def latest(self, session_id):
        return await self._one(
            "SELECT data FROM agent_checkpoints WHERE session_id=%s ORDER BY updated_at DESC LIMIT 1",
            session_id,
        )

    async def running(self):
        async with self.connect() as conn:
            rows = await (
                await conn.execute("SELECT run_id FROM agent_checkpoints WHERE status='running'")
            ).fetchall()
        return [row["run_id"] for row in rows]

    async def save(self, record):
        data = record.model_dump(mode="json")
        data["revision"] += 1
        async with self.connect() as conn:
            if not record.revision:
                cur = await conn.execute(
                    """INSERT INTO agent_checkpoints
                    (run_id,session_id,status,revision,data) VALUES(%s,%s,%s,1,%s)
                    ON CONFLICT DO NOTHING""",
                    (record.run_id, record.session_id, record.status, Jsonb(data)),
                )
            else:
                cur = await conn.execute(
                    """UPDATE agent_checkpoints SET data=%s,revision=revision+1,
                    status=%s,updated_at=clock_timestamp() WHERE run_id=%s AND revision=%s""",
                    (Jsonb(data), record.status, record.run_id, record.revision),
                )
            if cur.rowcount != 1:
                raise ConcurrentWrite
            step = finished_step(record)
            if step:
                await conn.execute(
                    """INSERT INTO agent_run_steps
                    (id,run_id,name,status,detail,elapsed_ms,payload,created_at)
                    VALUES(gen_random_uuid(),%s,%s,%s,%s,%s,%s,now())""",
                    (*step[:-1], Jsonb(step[-1])),
                )
            done = record.status not in ("running", "paused")
            await conn.execute(
                """UPDATE agent_runs SET status=%s,
                completed_at=CASE WHEN %s THEN now() ELSE NULL END,error=%s WHERE id=%s""",
                (
                    record.status,
                    done,
                    record.events[-1].payload.get("message") if record.status == "failed" else None,
                    record.run_id,
                ),
            )
        record.revision += 1


def finished_step(record: RunRecord):
    # A completed tool and its output checkpoint must be committed together.
    if record.events and record.events[-1].event == "tool_finished":
        event = record.events[-1].payload
        return (
            record.run_id,
            event["name"],
            "succeeded" if event.get("ok", True) else "failed",
            event.get("detail"),
            event.get("elapsed_ms"),
            {
                k: v
                for k, v in event.items()
                if k not in {"name", "detail", "ok", "elapsed_ms", "citations"}
            },
        )
