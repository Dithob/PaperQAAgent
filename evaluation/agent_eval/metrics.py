"""Independent label-based checks. Never score a model's self-reported confidence."""

from __future__ import annotations

import math
import re
from collections import Counter
from statistics import mean

from .dataset import Case, normalized


def ranking(pages, gold, k):
    # One judgement per page. Duplicate returns consume a position without extra credit.
    seen = set()
    hits = []
    for rank, page in enumerate(pages[:k], 1):
        if page in gold and page not in seen:
            hits.append(rank)
            seen.add(page)

    def dcg(positions):
        return sum(1 / math.log2(i + 1) for i in positions)

    return {
        "recall1": int(1 in hits) / len(gold),
        "recall": len(hits) / len(gold),
        "mrr": 1 / hits[0] if hits else 0,
        "ndcg": dcg(hits) / dcg(range(1, min(len(gold), k) + 1)),
    }


def dependencies(steps):
    roots = [n for n in steps if ":D" in n and not n.startswith("supplement_search:")]
    previous = roots
    result = {}
    for name in steps:
        if name in roots:
            result[name] = []
        else:
            result[name] = previous
            previous = [name]
    return result


def check_plan(case, plans, steps, ids):
    initial = [s for s in steps if not s.startswith("supplement_search:")]
    if not plans or plans[0]["steps"] != initial or plans[-1]["steps"] != steps:
        return False
    expanded = False
    for plan in plans:
        names = plan["steps"]
        if plan["source"] != case.source:
            return False
        if (
            names not in (steps, initial)
            or (expanded and names != steps)
            or plan["intent"] != case.intent
        ):
            return False
        expanded = names == steps
        if [t["id"] for t in plan["tasks"]] != names:
            return False
        graph = dependencies(names)
        for task in plan["tasks"]:
            name = task["id"]
            if task["tool"] != name.split(":")[0] or sorted(task["depends_on"]) != sorted(
                graph[name]
            ):
                return False
            if ":D" in name and not name.startswith("supplement_search:"):
                index = int(name.split(":D")[1])
                if task.get("index") != index or task.get("document_id") != str(
                    ids[case.docs[index - 1]]
                ):
                    return False
    return True


def check_tools(case, trace, steps, ids):
    expected = steps
    if case.blocked:
        expected = steps[: steps.index(case.before)]
    elif (
        case.plan == "qa"
        and not any(trace["ranks"].values())
        and trace["terminal"].get("abstained")
    ):
        # The builder terminates an empty evidence packet before generation.
        expected = steps[: steps.index("evidence_builder") + 1]
    graph = dependencies(expected)
    running, done = set(), set()
    calls = []
    for tool in trace["tools"]:
        name = tool["name"]
        if name not in graph:
            return False
        doc = None
        if ":D" in name:
            doc = case.docs[int(name.split(":D")[1]) - 1]
        elif name == "retrieve_passages":
            doc = case.docs[0]
        if tool["phase"] == "started":
            if name in running | done or not set(graph[name]) <= done:
                return False
            running.add(name)
            if doc:
                calls.append(doc)
        else:
            if name not in running or tool["ok"] != (not doc or doc != case.fail_doc):
                return False
            if ":D" in name and tool["doc"] != str(ids[doc]):
                return False
            running.remove(name)
            done.add(name)
    return (
        not running
        and done == set(expected)
        and Counter(calls) == Counter(r["doc"] for r in trace["reads"])
    )


def citations(case, answer, cards, chunks, ids):
    tags = set(re.findall(r"\[(D\d+-\d+|p\.\d+)\]", answer))
    references = set()
    relevant = set()
    located = 0
    supported = set()
    details = []
    for card in cards:
        doc, source = chunks.get(str(card["chunk_id"]), ("?", None))
        page = card["page_number"]
        label = f"{doc}:{page}"
        tag = f"p.{page}" if case.single else card.get("evidence_id")
        valid = bool(
            source
            and doc in case.docs
            and source.page_number == page
            and source.text == card["text"]
            and tag in tags
            and tag not in references
        )
        if valid and not case.single:
            index = case.docs.index(doc) + 1
            valid = (
                card.get("document_id") == str(ids[doc])
                and card.get("document_index") == index
                and tag.startswith(f"D{index}-")
            )
        elif valid:
            valid = card.get("document_id") in (None, str(ids[doc]))
        references.add(tag)
        located += int(valid)
        match = valid and label in case.gold and label not in relevant
        if match:
            relevant.add(label)
            fact = normalized(case.gold[label])
            if any(f"[{tag}]" in line and fact in normalized(line) for line in answer.splitlines()):
                supported.add(label)
        details.append(dict(key=label, tag=tag, valid=valid, match=match, text=card["text"]))
    return dict(
        cards=details,
        located=located,
        correct=len(relevant),
        missing=sorted(case.gold.keys() - relevant),
        supported=len(supported),
        orphan=sorted(tags - references),
    )


def score(case: Case, steps, trace, runner, k):
    terminal = trace["terminal"]
    answer = terminal.get("answer", "")
    checks = {
        "plan": check_plan(case, trace["plans"], steps, runner.ids),
        "tools": check_tools(case, trace, steps, runner.ids),
    }
    evidence = citations(case, answer, terminal.get("citations", []), runner.chunks, runner.ids)
    retrieval = []
    for doc in case.docs:
        gold = {int(key.split(":")[1]) for key in case.gold if key.startswith(doc + ":")}
        if gold and case.searches:
            pages = trace["ranks"].get(doc, [])
            retrieval.append(
                dict(doc=doc, pages=pages, gold=sorted(gold), **ranking(pages, gold, k))
            )
    if case.interrupt:
        recovery = trace["recovery"]
        checks["recovery"] = bool(recovery and all(recovery["checks"].values()) and checks["tools"])
    if not case.blocked:
        checks["answer"] = bool(
            trace["status"] == "succeeded"
            and answer
            and all(normalized(text) in normalized(answer) for text in case.contains)
            and all(normalized(fact) in normalized(answer) for fact in case.gold.values())
            and terminal.get("abstained") == (not case.gold)
        )
        checks["citations"] = (
            not evidence["orphan"]
            and not evidence["missing"]
            and evidence["correct"] == len(evidence["cards"])
        )
        if retrieval:
            checks["retrieval"] = all(item["recall"] == 1 for item in retrieval)
    return dict(
        id=case.id,
        name=case.name,
        question=case.question,
        docs=case.docs,
        previous=case.previous,
        source=case.source,
        simulated_calls=trace.get("simulated_calls", 0),
        expected=steps,
        intent=case.intent,
        gold=case.gold,
        contains=case.contains,
        interrupt=case.interrupt,
        checks=checks,
        passed=all(checks.values()),
        retrieval=retrieval,
        evidence=evidence,
        answer=answer,
        abstained=terminal.get("abstained"),
        status=trace["status"],
        ms=trace["ms"],
        error=trace.get("error"),
        plans=[
            dict(intent=p["intent"], steps=p["steps"], source=p["source"]) for p in trace["plans"]
        ],
        tools=[{k: v for k, v in t.items() if k != "doc"} for t in trace["tools"]],
        reads=trace["reads"],
        recovery=trace["recovery"],
    )


def summarize(rows):
    # Never let repeated recovery scenarios overweight the quality measures.
    quality = [r for r in rows if not r["interrupt"]]
    recovered = [r for r in rows if r["interrupt"]]
    retrieval = [q for r in quality for q in r["retrieval"]]
    metrics = {}

    def rate(name, n, d):
        metrics[name] = {"value": round(n / d, 6) if d else None, "n": n, "d": d}

    for name, group in [
        ("plan", rows),
        ("tools", rows),
        ("recovery", recovered),
        ("answer", quality),
    ]:
        rate(name, sum(r["checks"][name] for r in group), len(group))
    rate("success", sum(r["passed"] for r in rows), len(rows))
    for name in ("recall1", "recall", "mrr", "ndcg"):
        values = [q[name] for q in retrieval]
        metrics[name] = dict(value=round(mean(values), 6) if values else None, d=len(values))
    correct = sum(r["evidence"]["correct"] for r in quality)
    cards = sum(len(r["evidence"]["cards"]) for r in quality)
    gold = sum(len(r["gold"]) for r in quality)
    rate("precision", correct, cards)
    rate("citation_recall", correct, gold)
    rate("location", sum(r["evidence"]["located"] for r in quality), cards)
    rate("support", sum(r["evidence"]["supported"] for r in quality), gold)
    negative = [r for r in quality if not r["gold"] and r["intent"] != "clarify"]
    rate(
        "rejection",
        sum(r["checks"]["answer"] and not r["evidence"]["cards"] for r in negative),
        len(negative),
    )
    covered = total = 0
    for row in quality:
        targets = {key.split(":")[0] for key in row["gold"]}
        returned = {c["key"].split(":")[0] for c in row["evidence"]["cards"] if c["match"]}
        covered += len(targets & returned)
        total += len(targets)
    rate("coverage", covered, total)
    times = sorted(r["ms"] for r in rows if r["ms"] is not None)
    for p in (50, 95):
        metrics["p" + str(p)] = dict(
            value=times[math.ceil(p * len(times) / 100) - 1] if times else None, d=len(times)
        )
    rate(
        "reuse",
        sum(
            r["recovery"]["checks"]["reuse"]
            for r in recovered
            if r["recovery"] and r["checks"]["tools"]
        ),
        len(recovered),
    )
    return metrics
