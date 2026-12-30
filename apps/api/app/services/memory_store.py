"""Scoped memory storage. Serialize competing edits within a single local profile."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from app.models.schemas import MemoryItem, MemoryScope

Mutation = Callable[[list[MemoryItem]], MemoryItem | None]


class MemoryStore(Protocol):
    async def list(self, scope: MemoryScope, *, active_only: bool = False) -> list[MemoryItem]: ...

    async def change(self, scope: MemoryScope, mutation: Mutation) -> MemoryItem | None: ...


class LocalMemories:
    def __init__(self):
        self.items: dict[UUID, MemoryItem] = {}

    async def list(self, scope: MemoryScope, *, active_only: bool = False) -> list[MemoryItem]:
        return sorted(
            (
                item
                for item in self.items.values()
                if item.scope == scope and (not active_only or item.status == "active")
            ),
            key=lambda item: item.updated_at,
            reverse=True,
        )

    async def change(self, scope: MemoryScope, mutation: Mutation) -> MemoryItem | None:
        items = await self.list(scope)
        before = {item.id for item in items}
        result = mutation(items)
        updated = {item.id: item for item in items}
        for key in before - updated.keys():
            del self.items[key]
        self.items.update(updated)
        return result


class PostgresMemories:
    def __init__(self, connect):
        self.connect = connect

    @staticmethod
    async def _read(conn, scope: MemoryScope, active_only: bool) -> list[MemoryItem]:
        query = """SELECT * FROM memories
                   WHERE project_id IS NOT DISTINCT FROM %s::uuid
                     AND paper_id IS NOT DISTINCT FROM %s::uuid"""
        if active_only:
            query += " AND status = 'active'"
        cur = await conn.execute(
            query + " ORDER BY updated_at DESC", (scope.project_id, scope.paper_id)
        )
        return [MemoryItem.model_validate(row) for row in await cur.fetchall()]

    async def list(self, scope: MemoryScope, *, active_only: bool = False) -> list[MemoryItem]:
        async with self.connect() as conn:
            return await self._read(conn, scope, active_only)

    async def change(self, scope: MemoryScope, mutation: Mutation) -> MemoryItem | None:
        async with self.connect() as conn:
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (scope.model_dump_json(),)
            )
            items = await self._read(conn, scope, False)
            before = {item.id: item for item in items}
            result = mutation(items)
            for key in before.keys() - {item.id for item in items}:
                await conn.execute("DELETE FROM memories WHERE id=%s", (key,))
            for item in items:
                if before.get(item.id) == item:
                    continue
                data = item.model_dump()
                if item.id in before:
                    await conn.execute(
                        """UPDATE memories SET content=%(content)s, category=%(category)s,
                          status=%(status)s, updated_at=%(updated_at)s WHERE id=%(id)s""",
                        data,
                    )
                else:
                    await conn.execute(
                        """INSERT INTO memories (
                        id, project_id, paper_id, category, content, status, source_session_id,
                        source_message_id, source_document_ids, evidence_ids, created_at, updated_at
                    ) VALUES (
                        %(id)s,%(project_id)s,%(paper_id)s,%(category)s,%(content)s,%(status)s,
                        %(source_session_id)s,%(source_message_id)s,%(source_document_ids)s,
                        %(evidence_ids)s,%(created_at)s,%(updated_at)s
                    )""",
                        data,
                    )
            return result
