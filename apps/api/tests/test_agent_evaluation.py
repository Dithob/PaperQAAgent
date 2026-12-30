"""Validate the evaluator with deliberately corrupted traces, not just passing examples."""

import asyncio
import math
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from evaluation.agent_eval.dataset import load_dataset  # noqa: E402
from evaluation.agent_eval.metrics import ranking, score, summarize  # noqa: E402
from evaluation.agent_eval.report import compare, render  # noqa: E402
from evaluation.agent_eval.runner import SuiteRunner  # noqa: E402


def test_binary_ranking_respects_cutoff_duplicates_and_missing_documents():
    values = ranking([9, 2, 2, 5], {2, 5}, 3)
    assert values["recall1"] == 0
    assert values["recall"] == 0.5
    assert values["mrr"] == 0.5
    assert values["ndcg"] == pytest.approx(1 / (1 + math.log2(3)))
    assert not any(ranking([], {1}, 5).values())


async def test_real_plans_tools_and_same_page_citations_are_independently_checked():
    suite = load_dataset()
    runner = SuiteRunner()
    await runner.prepare(suite)
    case = next(c for c in suite.cases if c.id == "P05")
    trace = await runner.execute(case)

    def rate(data):
        return score(case, suite.plans[case.plan], data, runner, 5)

    result = rate(trace)
    assert result["passed"] and result["evidence"]["correct"] == 2
    bad = deepcopy(trace)
    bad["plans"][0]["tasks"][2]["depends_on"] = []
    assert not rate(bad)["checks"]["plan"]
    bad = deepcopy(trace)
    bad["reads"].append(bad["reads"][0])
    assert not rate(bad)["checks"]["tools"]
    bad = deepcopy(trace)
    bad["tools"].append(bad["tools"][-1])
    assert not rate(bad)["checks"]["tools"]
    bad = deepcopy(trace)
    bad["terminal"]["citations"][0]["document_id"] = str(runner.ids["B"])
    assert not rate(bad)["checks"]["citations"]
    assert rate(bad)["evidence"]["correct"] == 1
    bad = deepcopy(trace)
    bad["terminal"]["answer"] += " [D3-1]"
    assert rate(bad)["evidence"]["orphan"] == ["D3-1"]
    assert not rate(bad)["passed"]


async def test_full_offline_suite_and_denominators():
    suite = load_dataset()
    runner = SuiteRunner()
    await runner.prepare(suite)
    rows = {}
    for case in suite.cases:
        async with asyncio.timeout(8):
            trace = await runner.execute(case)
        row = score(case, suite.plans[case.plan], trace, runner, 5)
        rows[case.id] = row
        assert row["checks"]["plan"] and row["checks"]["tools"], case.id
        if case.interrupt:
            assert row["checks"]["recovery"], row["recovery"]
            if not case.blocked:
                assert row["recovery"]["checks"]["equivalent"]
    assert rows["P17"]["plans"][0]["source"] == "fallback"
    assert rows["P18"]["plans"][0]["source"] == "model"
    assert rows["P03"]["reads"] == []
    assert rows["R01"]["recovery"]["reads_before"] == 1
    assert len(rows["R01"]["reads"]) == 2
    all_rows = list(rows.values())
    metrics = summarize(all_rows)
    quality = summarize([r for r in all_rows if not r["interrupt"]])
    for key in ("precision", "recall", "citation_recall", "mrr", "ndcg", "rejection"):
        assert metrics[key] == quality[key]
    assert metrics["recovery"]["d"] == 7
    assert metrics["rejection"]["d"] == 6
    assert metrics["recall"]["d"] == 40
    assert metrics["citation_recall"]["d"] == 46


async def test_bad_labels_fail_before_evaluation():
    suite = load_dataset()
    suite.cases[0].gold = {"PDF:1": "fictional value"}
    with pytest.raises(ValueError, match="Q01: gold text missing"):
        await SuiteRunner().prepare(suite)


def test_baseline_and_html_safety():
    base = dict(
        schema=1,
        dataset="version",
        k=5,
        profile="offline",
        cases=[dict(id="Q01", checks={"plan": True}, answer="</script><script>fault()</script>")],
        metrics={"plan": {"value": 1}, "p95": {"value": 10}},
    )
    changed = deepcopy(base)
    changed["cases"][0]["checks"]["plan"] = False
    changed["metrics"]["plan"]["value"] = 0
    changed["metrics"]["p95"]["value"] = 12
    delta = compare(changed, base)
    assert delta["regressions"] == ["plan", "Q01 · plan"]
    assert delta["metrics"]["p95"] == 2
    assert "</script><script>fault" not in render(base)
    with pytest.raises(ValueError, match="Incompatible"):
        compare({**base, "k": 3}, base)
