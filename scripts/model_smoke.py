"""Explicit, metered smoke test using only synthetic content and configured API endpoints."""
import asyncio
import logging
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult
from app.services.embedding import create_embedding_provider
from app.services.paper_agent import PaperChatAgent
from app.services.pdf_service import PdfService
from app.services.storage import InMemoryPaperRepository


async def run():
    settings = Settings(storage_backend="memory", paper_storage_dir=".tmp/cloud-test")
    if not settings.llm_api_key or settings.embedding_provider == "hash":
        raise SystemExit("Configure remote embedding and LLM first")
    repository = InMemoryPaperRepository(settings.embedding_dimensions, create_embedding_provider(settings))
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Synthetic orchard fixture"))
    await PdfService(settings, repository).parse_and_index(paper.id, ROOT / "examples/papers/field-study.pdf")
    print("Indexed", settings.embedding_provider, settings.embedding_dimensions, "dimensions")
    req = AgentChatRequest(paper_id=paper.id, message="What was the retrieval precision? Give one short sentence with page citation.",
                           top_k=2, reasoning_level="fast", stream=True)
    start = perf_counter()
    first = None
    async for event in PaperChatAgent(settings, repository).stream(req):
        if event.event == "token" and first is None:
            first = round(perf_counter() - start, 3)
        if event.event == "error":
            raise SystemExit("Agent error")
        if event.event == "final":
            res = event.payload
            print(res["provider"], "first delta seconds", first, "total seconds",
                  round(perf_counter() - start, 3), "corrected", res["corrected"])
            if "87" not in res["answer"] or "[p.2]" not in res["answer"]:
                raise SystemExit("Fact or page missing")
            print("Fact and page verified")
            return
    raise SystemExit("No final event")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] != ["--live"]:
        raise SystemExit("Pass --live to use your configured providers. Charges may apply.")
    try:
        asyncio.run(run())
    except Exception as exc:
        raise SystemExit(type(exc).__name__) from None
