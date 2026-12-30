"""Optional offline browser fixture. Run uvicorn recovery_fixture:app --app-dir ../../scripts from apps/api."""
import asyncio
import os

if os.environ.get("PAPERQA_OFFLINE") != "1":
    raise RuntimeError("This fixture is only for the offline demo")

from app.agent.multi_document import MultiDocumentWorkflow
from app.main import app as app

verify = MultiDocumentWorkflow.verify


async def delay_verification(self, state):
    if "checkpointprobe" in state.request.message and not getattr(self, "_delayed", False):
        self._delayed = True
        await asyncio.sleep(6)
    async for update in verify(self, state):
        yield update


MultiDocumentWorkflow.verify = delay_verification
