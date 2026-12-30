"""Replay the offline fixture in a temporary folder. The third arm is diagnostic only."""

import asyncio
import io
import json
import re
import runpy
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HEADER = re.compile(r"\borchard\s+study\s*/\s*0[1-6]\b", re.IGNORECASE)


def load_result(folder, name):
    return json.loads(
        (folder / "evaluation/results" / f"{name}.json").read_text("utf8")
    )


async def main():
    script = runpy.run_path(str(ROOT / "evaluation/scripts/run.py"))
    evaluate = script["evaluate"]
    from app.services import paper_agent
    from app.services.embedding import tokenize
    from app.services.retrieval import _STOP_WORDS

    def body_overlap(question, chunks):
        # Only the membership test sees the cleaned text. Do not alter vectors,
        # ranking, evidence text, citations or the original page coordinates.
        terms = set(tokenize(question)) - _STOP_WORDS
        return [
            chunk
            for chunk in chunks
            if terms.intersection(tokenize(HEADER.sub("", chunk.text, count=1)))
        ]

    experiments = [
        ("before-filter", lambda question, chunks: chunks),
        ("offline", paper_agent.offline_evidence),
        ("ignore-sample-header", body_overlap),
    ]
    temp_parent = ROOT / ".tmp"
    temp_parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=temp_parent) as tmp:
        workspace = Path(tmp)
        for rel in [
            "examples/papers/field-study.pdf",
            "evaluation/datasets/questions.json",
        ]:
            target = workspace / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / rel).read_bytes())
        with patch.dict(evaluate.__globals__, {"ROOT": workspace}):
            for name, filter_fn in experiments:
                with (
                    patch.object(paper_agent, "offline_evidence", filter_fn),
                    redirect_stdout(io.StringIO()),
                ):
                    await evaluate(name)
                result = load_result(workspace, name)
                if name != "ignore-sample-header":
                    reference = load_result(ROOT, name)
                    fields = (
                        "query",
                        "ranks",
                        "gold",
                        "cited",
                        "abstained",
                        "fact_present",
                    )
                    for row, expected in zip(
                        result["queries"], reference["queries"], strict=True
                    ):
                        assert all(row[k] == expected[k] for k in fields), row["query"]
                stats = result["summary"]
                print(
                    f"{name}: gold/cards={stats['correct_citations']}/{stats['citations']}, "
                    f"correct abstentions={stats['correct_rejections']}/5, "
                    f"false abstentions={stats['false_rejections']}/15"
                )
                for n in (3, 13, 14, 15, 18, 20):
                    row = result["queries"][n - 1]
                    print(
                        f"  Q{n:02}: gold={row['gold']} cards={row['cited']} "
                        f"abstained={row['abstained']} fact={row['fact_present']}"
                    )


if __name__ == "__main__":
    asyncio.run(main())
