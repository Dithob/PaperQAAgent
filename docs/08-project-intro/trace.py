"""Trace the v1.0.0 fixture locally without using .env, network services or model keys."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.core.config import Settings
from app.models.schemas import PaperSearchResult
from app.services.embedding import (
    cosine_similarity,
    create_embedding_provider,
    keyword_overlap,
)
from app.services.pdf_service import PdfService
from app.services.retrieval import RetrievalService, offline_evidence
from app.services.storage import InMemoryPaperRepository


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


async def trace():
    cfg = Settings(
        _env_file=None,
        embedding_provider="hash",
        embedding_dimensions=1024,
        paper_storage_dir=".tmp/guide",
        llm_api_key=None,
        openai_api_key=None,
    )
    provider = create_embedding_provider(cfg)
    repo = InMemoryPaperRepository(1024, provider)
    paper = await repo.upsert_paper_from_result(
        PaperSearchResult(title="Orchard study")
    )
    await PdfService(cfg, repo).parse_and_index(
        paper.id, ROOT / "examples/papers/field-study.pdf"
    )
    service = RetrievalService(repo)
    after = load("evaluation/results/offline.json")["queries"]
    before = load("evaluation/results/before-filter.json")["queries"]
    result = []
    for i, (question, gold, fact) in enumerate(
        load("evaluation/datasets/questions.json")
    ):
        vec = await provider.embed_query(question)
        ranked = await repo.search_chunks(
            paper.id, question, len(repo.chunks[paper.id])
        )
        scores = [
            {
                "page": c.page_number,
                "total": c.score,
                "lexical": round(keyword_overlap(question, c.text), 6),
                "cosine": round(cosine_similarity(vec, repo.embeddings[c.id]), 6),
            }
            for c in ranked
        ]
        selected = await service.retrieve(paper.id, question, "fast")
        raw = [c.page_number for c in selected]
        filtered = [c.page_number for c in offline_evidence(question, selected)]
        assert question == before[i]["query"] == after[i]["query"]
        assert raw == before[i]["cited"] and filtered == after[i]["cited"], question
        result.append(
            {
                "number": i + 1,
                "question": question,
                "gold": gold,
                "fact": fact,
                "scores": scores,
                "before": raw,
                "after": filtered,
                "fact_hit": after[i]["fact_present"],
            }
        )
    return result


if __name__ == "__main__":
    data = asyncio.run(trace())
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(data, ensure_ascii=True))
    else:
        ids = [int(s) for s in sys.argv[1:]] or [3, 13, 14, 18]
        for n in ids:
            if not 1 <= n <= len(data):
                raise SystemExit("Question ID must be between 1 and 20")
            row = data[n - 1]
            print(f"\nQ{n:02}  {row['question']}   gold={row['gold']}")
            print("Page     cosine    lexical     hybrid")
            for x in row["scores"]:
                print(
                    f"{x['page']:>4} {x['cosine']:>10.6f} {x['lexical']:>10.6f} {x['total']:>10.6f}"
                )
            print("After top-k and threshold:", row["before"])
            print("After offline filter:", row["after"])
