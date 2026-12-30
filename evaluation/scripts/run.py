"""Deterministic offline ranking ablation and full Agent assessment on a synthetic PDF."""
import argparse
import asyncio
import json
import statistics
from unittest.mock import patch
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult
from app.services.citation_verifier import CitationVerifier
from app.services.embedding import cosine_similarity, create_embedding_provider, keyword_overlap
from app.services.evidence_builder import EvidenceBuilder
from app.services.paper_agent import PaperChatAgent
from app.services.pdf_service import PdfService
from app.services.storage import InMemoryPaperRepository


def ms(start):
    return round((perf_counter() - start) * 1000, 3)


async def evaluate(name, output_dir):
    settings = Settings(_env_file=None, embedding_provider="hash", embedding_dimensions=1024,
                        storage_backend="memory", llm_api_key=None, openai_api_key=None,
                        paper_storage_dir=".tmp/evaluation")
    provider = create_embedding_provider(settings)
    repo = InMemoryPaperRepository(embedding_dimensions=1024, embedding_provider=provider)
    paper = await repo.upsert_paper_from_result(PaperSearchResult(title="Orchard study"))
    start = perf_counter()
    await PdfService(settings, repo).parse_and_index(paper.id, ROOT / "examples/papers/field-study.pdf")
    parse_ms = ms(start)
    chunks = repo.chunks[paper.id]
    assert len(chunks) == 6
    rows = []
    questions = json.loads((ROOT / "evaluation/datasets/questions.json").read_text(encoding="utf8"))
    for query, gold, fact in questions:
        v = await provider.embed_query(query)
        lex = sorted(chunks, key=lambda c: keyword_overlap(query, c.text), reverse=True)
        vec = sorted(chunks, key=lambda c: cosine_similarity(v, repo.embeddings[c.id]), reverse=True)
        start = perf_counter()
        hybrid = await repo.search_chunks(paper.id, query, len(chunks))
        search_ms = ms(start)
        ranks = {k: next((i for i, c in enumerate(order, 1) if c.page_number == gold), None)
                 for k, order in [("keyword", lex), ("hash", vec), ("hybrid", hybrid)]}
        req = AgentChatRequest(paper_id=paper.id, message=query, reasoning_level="fast",
                               strict_citations=True, stream=True)
        start = perf_counter()
        stream = [event async for event in PaperChatAgent(settings, repo).stream(req)]
        total = ms(start)
        assert stream[-1].event == "final"
        res = stream[-1].payload
        pages = [item["page_number"] for item in res["citations"]]
        rows.append(dict(query=query, gold=gold, ranks=ranks, cited=pages, abstained=res["abstained"],
                         fact_present=bool(fact and fact in res["answer"]), search_ms=search_ms,
                         agent_ms=total))
    valid = [r for r in rows if r["gold"]]
    negative = [r for r in rows if not r["gold"]]
    metrics = {}
    for method in ("keyword", "hash", "hybrid"):
        ranks = [r["ranks"][method] for r in valid]
        metrics[method] = {f"recall@{k}": round(statistics.mean(i <= k for i in ranks), 4) for k in (1, 3)}
        metrics[method]["mrr"] = round(statistics.mean(1 / i for i in ranks), 4)
    verifier = CitationVerifier()
    packet = EvidenceBuilder().build(paper.id, "Test", [chunks[1]])
    cases = ["Valid [p.2]", "Outside [p.99]", "No citation", "Mixed [p.2] [p.1]", "False value 99 percent [p.2]"]
    checks = [dict(text=t, unchecked=True, relaxed=verifier.verify(t, packet, False).ok,
                   strict=verifier.verify(t, packet, True).ok) for t in cases]
    summary = dict(answerable=len(valid), negative=len(negative), parse_ms=parse_ms, ranking=metrics,
                   search_median_ms=statistics.median(r["search_ms"] for r in rows),
                   agent_median_ms=statistics.median(r["agent_ms"] for r in rows),
                   fact_hits=sum(r["fact_present"] for r in valid),
                   correct_citations=sum(r["gold"] in r["cited"] for r in rows),
                   citations=sum(len(r["cited"]) for r in rows),
                   correct_rejections=sum(r["abstained"] for r in negative),
                   false_rejections=sum(r["abstained"] for r in valid))
    print(summary)
    out = output_dir / f"{name}.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(dict(summary=summary, verification=checks, queries=rows),
                              ensure_ascii=False, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".tmp/agent-ablation")
    args = parser.parse_args()
    with patch("app.agent.single_document.offline_evidence", lambda question, chunks: chunks):
        asyncio.run(evaluate("before-filter", args.output_dir))
    asyncio.run(evaluate("offline", args.output_dir))
