from __future__ import annotations

from uuid import UUID

from app.core.config import Settings
from app.models.schemas import AskPaperResponse, LLMConfig
from app.services.paper_agent import PaperChatAgent
from app.services.storage import PaperRepository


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
    ) -> AskPaperResponse:
        from app.models.schemas import AgentChatRequest

        request = AgentChatRequest(
            paper_id=paper_id,
            session_id=session_id,
            message=question,
            reasoning_level="balanced",
            strict_citations=True,
            top_k=top_k,
            llm_config=llm_config,
        )
        async for event in self.agent.stream(request):
            if event.event == "final":
                return AskPaperResponse.model_validate(event.payload)
            if event.event == "error":
                raise ValueError(str(event.payload.get("message") or "Agent failed."))
        raise RuntimeError("Agent stream ended without a final response.")
