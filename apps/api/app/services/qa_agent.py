from __future__ import annotations

from contextlib import aclosing
from uuid import UUID

from app.core.config import Settings
from app.models.schemas import AskPaperResponse, LLMConfig
from app.services.paper_agent import PaperChatAgent
from app.services.storage import PaperRepository


class SessionConflict(ValueError):
    """The requested conversation is unavailable for this turn."""


class PaperQaAgent:
    """Compatibility facade that uses the same pipeline as the streaming Agent."""

    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.agent = PaperChatAgent(settings, repository)

    async def answer(
        self,
        paper_id: UUID,
        question: str,
        top_k: int,
        llm_config: LLMConfig | None = None,
        session_id: UUID | None = None,
        memory_enabled: bool = True,
    ) -> AskPaperResponse:
        from app.models.schemas import AgentChatRequest

        request = AgentChatRequest(
            paper_id=paper_id,
            session_id=session_id,
            memory_enabled=memory_enabled,
            message=question,
            reasoning_level="balanced",
            strict_citations=True,
            top_k=top_k,
            llm_config=llm_config,
        )
        async with aclosing(self.agent.stream(request)) as events:
            async for event in events:
                if event.event == "final":
                    return AskPaperResponse.model_validate(event.payload)
                if event.event == "error":
                    detail = str(event.payload.get("message") or "Agent failed.")
                    if event.payload.get("code") in {"session_busy", "session_mismatch"}:
                        raise SessionConflict(detail)
                    raise ValueError(detail)
        raise RuntimeError("Agent stream ended without a final response.")
