"""Bounded, session-local context. Only fresh retrieval supplies document facts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.models.schemas import AgentMessage
from app.services.evidence_builder import format_item_tag

Intent = Literal[
    "document_comparison", "document_qa", "follow_up", "conversation_operation", "clarify"
]

_ORDINAL = re.compile(
    r"第\s*([一二三四五六七八九十两]|\d{1,3})\s*(?:个(?!字|字符)|项|点|条|种|步)"
    r"|\b(?:the )?(first|second|third|fourth|fifth) (?:one|item|point|method|step)\b",
    re.I,
)
_LIST = re.compile(r"^\s*(?:\*\*)?(\d{1,3}|[一二三四五六七八九十])[.、．)）]\s*(.+)$")
_TAG = re.compile(r"\[(?:p\.?\s*\d+|Page\s+\d+|(?:§[^\]¶]*?·\s*)?[¶L]\d+(?:[-–][¶L]?\d+)?)\]", re.I)
_FOLLOW_UP = re.compile(
    r"^(?:那么?|所以|请问|请)?\s*(?:它|该方法|这个(?:方法|模型|模块|公式|机制)|这些|上述|上面|刚才|前面|再详细|继续解释)"
    r"|\b(?:its|this method|that approach|these methods|how does it|why does it|elaborate on that)\b",
    re.I,
)
_TABLE = re.compile(
    r"(?:刚才|上面|上次|上(?:一)?轮|前面|之前|上述|回答|回复|讨论).{0,30}(?:整理|列|转|做|汇总|改|排|制|用).{0,8}表"
    r"|(?:previous|last|above|your) (?:answer|reply|response).{0,30}\btable\b",
    re.I,
)
_EARLY = re.compile(r"最早|最初|一开始|第[一1]轮|\bfirst (?:turn|question|answer)\b", re.I)


@dataclass(frozen=True)
class ConversationContext:
    query: str
    history: str = ""
    intent: Intent = "document_qa"
    focus: str = ""
    previous: AgentMessage | None = None
    clarification: str = ""
    reference_ids: tuple[UUID, ...] = ()


def _number(value: str) -> int:
    if value.isdecimal():
        return int(value)
    if value in "一二三四五六七八九十":
        return "一二三四五六七八九十".index(value) + 1
    if value == "两":
        return 2
    return ("first", "second", "third", "fourth", "fifth").index(value.lower()) + 1


def _topic(text: str) -> str:
    text = re.sub(r"^(?:第 \d+ 页|原位锚点 .*?)相关片段显示：", "", text)
    return " ".join(_TAG.sub("", text).replace("**", "").split())[:160]


def _resolve_item(answer: str, index: int) -> str:
    numbered = []
    bullets = []
    for line in answer.splitlines():
        match = _LIST.match(line)
        if match and _number(match[1]) == index:
            numbered.append(match[2])
        if re.match(r"^\s*[-*•]\s+", line):
            bullets.append(line.strip()[1:].strip())
        # Rows produced by format_previous_answer.
        if line.startswith(f"| {index} | ") and line.endswith(" |"):
            numbered.append(line.split(" | ", 1)[1][:-2])
    if numbered:
        return numbered[0] if len(numbered) == 1 else ""
    if 1 <= index <= len(bullets):
        return bullets[index - 1]
    return ""


def _resolve_references(question: str, answer: AgentMessage) -> tuple[str, tuple[UUID, ...]]:
    items = []
    refs = []
    for ordinal in _ORDINAL.finditer(question):
        line = _resolve_item(answer.content, _number(ordinal[1] or ordinal[2]))
        topic = _topic(line)
        if not topic or len(items) >= 4:
            return "", ()
        items.append(topic)
        # A shared page number cannot identify one of several chunks on that page.
        for tag in _TAG.findall(line):
            matches = [c.chunk_id for c in answer.citations if format_item_tag(c) == tag]
            if len(matches) == 1:
                refs.append(matches[0])
    return " / ".join(items), tuple(dict.fromkeys(refs))[:4]


def build_context(question: str, messages: list[AgentMessage]) -> ConversationContext:
    # Ignore unanswered questions left by failed or cancelled runs.
    turns = [
        (a, b)
        for a, b in zip(messages, messages[1:], strict=False)
        if a.role == "user" and b.role == "assistant"
    ]
    recent = turns[-3:]
    earlier = turns[:-3]
    # An extractive digest keeps the first question and recent older topics.
    digest = [
        f"Earlier: {q.content[:90]} / {a.content[:100]}"
        for q, a in (earlier[:1] + earlier[1:][-4:])
    ]
    history = "\n".join(
        digest + [f"user: {q.content[:240]}\nassistant: {a.content[:640]}" for q, a in recent]
    )
    zh = bool(re.search(r"[\u4e00-\u9fff]", question))
    if _TABLE.search(question) and not re.search(
        r"补充|新增|重新检索|also add|include new", question, re.I
    ):
        if turns:
            return ConversationContext(
                question, history, "conversation_operation", previous=turns[-1][1]
            )
        return ConversationContext(
            question,
            history,
            "clarify",
            clarification=(
                "当前会话还没有回答。请先提问，或提供要整理的内容。"
                if zh
                else "Which answer should I format?"
            ),
        )

    ordinal = _ORDINAL.search(question)
    focus = ""
    refs = ()
    if (
        ordinal
        and (turns or re.match(r"^(?:第|the |what about )", question, re.I))
        and not re.search(r"文中|原文|论文中|第\s*\d+\s*页", question)
    ):
        if turns:
            focus, refs = _resolve_references(question, turns[-1][1])
        if not focus:
            return ConversationContext(
                question,
                history,
                "clarify",
                clarification=(
                    "上一条回答中无法唯一确定这一项。请告诉我它的名称或贴出对应的内容。"
                    if zh
                    else "Which item do you mean? Please share its name or the relevant text."
                ),
            )
    elif turns and _EARLY.search(question):
        focus = _topic(turns[0][0].content)
    elif turns and _FOLLOW_UP.search(question.strip()):
        # Follow the most recent explicit subject across short pronoun-only turns.
        for index in reversed(range(len(turns))):
            q, _ = turns[index]
            if _TABLE.search(q.content) or _FOLLOW_UP.search(q.content):
                continue
            if index and _ORDINAL.search(q.content):
                focus, refs = _resolve_references(q.content, turns[index - 1][1])
            else:
                focus = _topic(q.content)
            break
    if focus:
        return ConversationContext(
            f"{focus} {question}", history, "follow_up", focus, reference_ids=refs
        )
    return ConversationContext(question, history)


def format_previous_answer(previous: AgentMessage, question: str) -> str:
    """Reformat the existing lines without synthesizing facts or new references."""
    if previous.content.startswith(
        ("| 文档 | 分析与原文依据 |", "| # | 上轮回答 |", "| # | Previous answer |")
    ):
        return previous.content
    label = "上轮回答" if re.search(r"[\u4e00-\u9fff]", question) else "Previous answer"
    rows = [f"| # | {label} |", "| --- | --- |"]
    lines = previous.content.splitlines()
    if previous.content.startswith(("基于当前论文中检索到的证据", "基于当前文档中检索到的证据")):
        lines = [re.sub(r"^\d+\. ", "", line) for line in lines if _LIST.match(line)]
    for line in lines:
        if line.strip():
            value = line.strip().replace("\\", "\\\\").replace("|", "\\|")
            rows.append(f"| {len(rows) - 1} | {value} |")
    return "\n".join(rows)
