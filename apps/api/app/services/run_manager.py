"""An SSE consumer may leave or rejoin without owning the execution task."""

from __future__ import annotations

import asyncio
import logging
from contextlib import AsyncExitStack, aclosing
from uuid import UUID

from app.agent.checkpoint import TERMINALS, IncompatibleCheckpoint, Journal
from app.models.schemas import AgentChatEvent, AgentChatRequest, LLMConfig
from app.services.checkpoints import ConcurrentWrite, RunRecord
from app.services.paper_agent import PaperChatAgent

logger = logging.getLogger(__name__)


class Job:
    def __init__(self, journal: Journal):
        self.journal = journal
        self.log = (
            [event for event in journal.record.events if event.event != "paused"]
            if journal.record
            else []
        )
        self.changed = asyncio.Event()
        self.ready = asyncio.Event()
        self.done = False
        self.flushing = False
        self.stop = None
        self.task: asyncio.Task

    async def publish(self, event: AgentChatEvent):
        self.flushing = True
        try:
            if self.journal.record:
                event.run_id = self.journal.record.run_id
                event.session_id = self.journal.record.session_id
            await self.journal.append(event)
            self.log.append(event)
            self.changed.set()
            self.ready.set()
        finally:
            self.flushing = False

    async def listen(self, after=0):
        index = 0
        while True:
            self.changed.clear()
            while index < len(self.log):
                event = self.log[index]
                index += 1
                if event.event == "paused" and index < len(self.log):
                    continue
                # Deltas have no durable cursor. Reconnecting clients wait for the
                # verified answer instead of appending a second copy of a draft.
                if after and event.event == "token":
                    continue
                if event.sequence is not None and event.sequence <= after:
                    continue
                yield event
            if self.done:
                return
            await self.changed.wait()

    def interrupt(self, reason):
        if self.done or self.journal.committing or self.stop:
            return
        self.stop = reason
        if not self.flushing and self.ready.is_set():
            self.task.cancel()


class RunManager:
    def __init__(self):
        self.jobs: dict[UUID, Job] = {}
        self.background: set[Job] = set()

    def start(
        self,
        agent: PaperChatAgent,
        request: AgentChatRequest | None = None,
        record: RunRecord | None = None,
        config: LLMConfig | None = None,
    ) -> Job:
        if record and record.run_id in self.jobs:
            return self.jobs[record.run_id]
        job = Job(Journal(agent.repository.checkpoints, record))
        if record:
            self.jobs[record.run_id] = job
        job.task = asyncio.create_task(self._drive(job, agent, request, config))
        self.background.add(job)
        job.task.add_done_callback(lambda _: self.background.discard(job))
        return job

    async def _drive(self, job, agent, request, config):
        journal = job.journal
        try:
            async with AsyncExitStack() as stack:
                if journal.record:
                    await stack.enter_async_context(journal.store.lease(journal.record.run_id))
                    latest = await journal.store.get(journal.record.run_id)
                    if latest is None or latest.revision != journal.record.revision:
                        raise ConcurrentWrite
                    try:
                        request = journal.request()
                    except IncompatibleCheckpoint as exc:
                        await job.publish(
                            AgentChatEvent(
                                event="error",
                                payload={"code": "incompatible_checkpoint", "message": str(exc)},
                            )
                        )
                        return
                    request.llm_config = config
                stream = await stack.enter_async_context(aclosing(agent.stream(request, journal)))
                try:
                    async for event in stream:
                        if journal.record and journal.record.run_id not in self.jobs:
                            await stack.enter_async_context(
                                journal.store.lease(journal.record.run_id)
                            )
                            self.jobs[journal.record.run_id] = job
                        await job.publish(event)
                        if job.stop and event.event not in TERMINALS:
                            raise asyncio.CancelledError
                except asyncio.CancelledError:
                    await stream.aclose()
                    if journal.record and job.stop in ("cancelled", "paused"):
                        await job.publish(AgentChatEvent(event=job.stop, payload={}))
                    # Shutdown deliberately leaves a running checkpoint for startup.
        except ConcurrentWrite:
            job.log.append(
                AgentChatEvent(
                    event="error",
                    payload={"code": "session_busy", "message": "任务正在其他执行器中运行。"},
                )
            )
        except Exception as exc:
            logger.warning("Run worker interrupted: %s", type(exc).__name__)
            job.log.append(
                AgentChatEvent(
                    event="error",
                    payload={
                        "code": "worker_interrupted",
                        "message": "任务中断，请重新连接以恢复。",
                    },
                )
            )
        finally:
            if journal.record and self.jobs.get(journal.record.run_id) is job:
                del self.jobs[journal.record.run_id]
            job.done = True
            job.changed.set()
            job.ready.set()

    async def recover(self, agent: PaperChatAgent):
        store = agent.repository.checkpoints
        for key in await store.running():
            record = await store.get(key)
            if record and record.status == "running":
                self.start(agent, record=record)

    async def shutdown(self):
        for job in list(self.background):
            job.interrupt("shutdown")
        if self.background:
            await asyncio.gather(*(job.task for job in self.background), return_exceptions=True)

    async def control(self, agent: PaperChatAgent, record: RunRecord, action: str, config=None):
        store = agent.repository.checkpoints
        job = self.jobs.get(record.run_id)
        if action == "resume" and record.status in ("paused", "running") and not job:
            job = self.start(agent, record=record, config=config)
            await job.ready.wait()
        elif action in ("pause", "cancel") and job:
            job.interrupt("paused" if action == "pause" else "cancelled")
            await asyncio.shield(job.task)
        elif record.status == "paused" and action == "cancel":
            async with store.lease(record.run_id):
                journal = Journal(store, record)
                await journal.append(
                    AgentChatEvent(
                        event="cancelled", run_id=record.run_id, session_id=record.session_id
                    )
                )
        elif record.status == "running" and not job:
            raise ConcurrentWrite
        return await store.get(record.run_id)

    async def subscribe(self, agent: PaperChatAgent, record: RunRecord, after: int):
        job = self.jobs.get(record.run_id)
        if job:
            async for event in job.listen(after):
                yield event
            return
        # The worker may have finished between the scope check and opening the stream.
        while True:
            current = await agent.repository.checkpoints.get(record.run_id)
            if not current:
                return
            for event in current.events[after:]:
                if event.event == "paused" and event.sequence != len(current.events):
                    continue
                yield event
            after = len(current.events)
            if current.status != "running":
                return
            await asyncio.sleep(0.5)
