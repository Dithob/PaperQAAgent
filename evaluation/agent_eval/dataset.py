"""Stable document aliases and page-level relevance judgements (one chunk per page)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation/datasets"
PDF = ROOT / "examples/papers/field-study.pdf"


def normalized(value):
    return " ".join(value.casefold().split())


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Z]\d{2,}$")
    name: str
    docs: list[str] = Field(min_length=1, max_length=12)
    single: bool = False
    question: str = Field(min_length=2)
    previous: str | None = None
    intent: str = "document_comparison"
    plan: str
    gold: dict[str, str]
    contains: list[str] = Field(default_factory=list)
    source: Literal["local", "model", "fallback"] = "local"
    model_tools: list[str] = Field(default_factory=list)
    fail_doc: str | None = None
    interrupt: Literal["restart", "pause", "cancel", "stale", "reconnect"] | None = None
    before: str | None = None
    saved: str | None = None

    @property
    def blocked(self):
        return self.interrupt in ("cancel", "stale")

    @property
    def searches(self):
        return self.plan not in ("format", "clarify")


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    documents: dict[str, list[str]]
    plans: dict[str, list[str]]
    cases: list[Case]

    def validate_labels(self, pages):
        if "PDF" in self.documents:
            raise ValueError("PDF is reserved for the parsed fixture")
        ids = set()
        for case in self.cases:

            def require(valid, reason, case_id=case.id):
                if not valid:
                    raise ValueError(f"{case_id}: {reason}")

            require(case.id not in ids, "duplicate id")
            ids.add(case.id)
            require(
                len(set(case.docs)) == len(case.docs) and set(case.docs) <= pages.keys(),
                "invalid documents",
            )
            require(not case.single or len(case.docs) == 1, "single scope")
            require(
                bool(case.model_tools) == (case.source != "local"), "inconsistent model fixture"
            )
            if case.model_tools:
                require(
                    not (case.interrupt or case.single or case.previous),
                    "mock plan requires an independent project case",
                )
            require(not case.fail_doc or case.fail_doc in case.docs, "fault outside scope")
            steps = self.plans.get(case.plan, [])
            require(steps and len(set(steps)) == len(steps), "unknown or duplicate steps")
            if case.interrupt:
                require(not case.previous, "recovery case must start with a new session")
                require(
                    case.saved in steps
                    and case.before in steps
                    and steps.index(case.saved) < steps.index(case.before),
                    "invalid interruption",
                )
            else:
                require(not case.before and not case.saved, "missing interrupt mode")
            for key, fact in case.gold.items():
                doc, page = key.split(":")
                require(doc in case.docs and int(page) in pages[doc], "gold outside scope")
                require(
                    fact and normalized(fact) in normalized(pages[doc][int(page)]),
                    "gold text missing from " + key,
                )


def load_dataset():
    suite = Dataset.model_validate_json((DATA / "agent.json").read_bytes())
    questions = json.loads((DATA / "questions.json").read_bytes())
    pdf_cases = []
    for i, (question, page, fact) in enumerate(questions, 1):
        if (page is None) != (fact is None):
            raise ValueError(f"Invalid PDF question {i}")
        pdf_cases.append(
            Case(
                id=f"Q{i:02}",
                name="无答案" if not page else "单篇事实" if i <= 12 else "同义改写",
                docs=["PDF"],
                single=True,
                question=question,
                intent="document_qa",
                plan="qa",
                gold={f"PDF:{page}": fact} if page else {},
            )
        )
    suite.cases = pdf_cases + suite.cases
    return suite


def fingerprint(suite):
    canonical = json.dumps(suite.model_dump(), sort_keys=True).encode()
    return hashlib.sha256(canonical + PDF.read_bytes()).hexdigest()
