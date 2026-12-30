"""Resolve ordered document numbers before retrieval, independently of the reader."""

from __future__ import annotations

import re
from dataclasses import replace
from uuid import UUID

from app.agent.context import ConversationContext, build_context
from app.models.schemas import (
    AgentChatRequest,
    AgentMessage,
    AgentSession,
    DocumentScope,
    ProjectDocument,
)
from app.services.storage import PaperRepository

_NUMBERS = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")
_ENGLISH = (
    "zero",
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
)
_REFERENCE = re.compile(
    r"第\s*([零一二三四五六七八九十两]{1,3}|\d{1,4})\s*(?:篇|份|本)"
    r"|(?<![A-Za-z0-9])(?:D|paper\s*#?|document\s*#?)(\d{1,4})(?![A-Za-z0-9])"
    r"|\b(" + "|".join(_ENGLISH[1:]) + r") (?:paper|document|study)\b",
    re.I,
)
_FOCUS = re.compile(
    r"它|这(?:两|几|一)?篇|这份|该文|前者|后者|具体|继续|再说|原因|为什么|局限|呢[？?]?$|\b(?:it|they|their|these|those|former|latter|why|elaborate)\b",
    re.I,
)
_ALL = re.compile(r"全部|所有|每篇|各篇|重新对比|all (?:papers|documents)", re.I)


async def resolve_scope(
    request: AgentChatRequest, session: AgentSession | None, repository: PaperRepository
) -> list[ProjectDocument]:
    members = {d.id: d for d in await repository.list_documents(request.project_id)}
    scope = request.scope
    if isinstance(scope, DocumentScope):
        if scope.mode == "selected_documents":
            ids = scope.document_ids
        elif scope.mode == "current_document":
            ids = [scope.active_document_id]
        else:
            ids = list(members)
    else:
        ids = session.document_ids if session else []
    if not ids or len(ids) > 12 or not set(ids).issubset(members):
        raise ValueError("请选择此项目中的 1–12 篇文档。")
    return [members[i] for i in ids]


def _number(match: re.Match) -> int:
    if match[3]:
        return _ENGLISH.index(match[3].lower())
    value = match[1] or match[2]
    if value.isdecimal():
        return int(value)
    if value == "两":
        return 2
    return _NUMBERS.index(value) if value in _NUMBERS else 0


def project_context(
    question: str, documents: list[ProjectDocument], messages: list[AgentMessage]
) -> tuple[ConversationContext, list[UUID]]:
    ids = [d.id for d in documents]
    # A changed selection starts a new context window within the same transcript.
    start = next(
        (i + 1 for i in range(len(messages) - 1, -1, -1) if messages[i].document_ids != ids), 0
    )
    history = messages[start:]
    context = build_context(question, history)
    if context.intent == "conversation_operation":
        return context, context.previous.target_ids
    normalized = re.sub(
        r"第([一二三四五六七八九十\d]+)([和、与及])第?([一二三四五六七八九十\d]+)篇",
        r"第\1篇\2第\3篇",
        question,
    )
    indices = list(dict.fromkeys(_number(match) for match in _REFERENCE.finditer(normalized)))
    if any(i < 1 or i > len(ids) for i in indices):
        return ConversationContext(
            question,
            intent="clarify",
            clarification=f"当前范围只有 {len(ids)} 篇，请按上方编号指定文档。",
        ), []
    previous = next((m for m in reversed(history) if m.role == "assistant" and m.target_ids), None)
    targets = [ids[i - 1] for i in indices] if indices else ids
    if (
        not indices
        and previous
        and _FOCUS.search(question)
        and not _ALL.search(question)
        and not re.search(r"对比所选|compare (?:methods|selected)", question, re.I)
    ):
        targets = previous.target_ids
        if re.search(r"前者|former", question, re.I):
            targets = targets[:1]
        elif re.search(r"后者|latter", question, re.I):
            targets = targets[-1:]
        elif len(targets) > 1 and re.search(r"这篇|该文|这份|它的|\bits?\b", question, re.I):
            return ConversationContext(
                question, intent="clarify", clarification="请用“第几篇”指定要继续分析的文档。"
            ), []
    follow_up = bool(indices or (previous and _FOCUS.search(question)))
    if context.intent == "clarify" and not indices:
        return context, []
    topic = ""
    if (
        follow_up
        and previous
        and not re.search(
            r"模型|方法|数据集|参数|局限|实验|成本|指标|精度|model|method|dataset|result|accuracy|precision|limitation",
            question,
            re.I,
        )
    ):
        topic = next(
            (
                m.content[:180]
                for m in reversed(history)
                if m.role == "user"
                and not _REFERENCE.search(m.content)
                and (
                    not _FOCUS.search(m.content) or re.search("对比|比较|compare", m.content, re.I)
                )
            ),
            "",
        )
    focus = (
        "、".join(f"D{ids.index(i) + 1} {documents[ids.index(i)].title[:70]}" for i in targets)
        if follow_up
        else ""
    )
    return replace(
        context,
        intent="follow_up" if follow_up else "document_comparison",
        focus=focus,
        query=f"{question} {topic}".strip(),
    ), targets
