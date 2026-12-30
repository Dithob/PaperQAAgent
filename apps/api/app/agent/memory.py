"""Memory is user context. Only retrieved document chunks can support a paper claim."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.models.schemas import (
    AgentMessage,
    MemoryCategory,
    MemoryCreate,
    MemoryItem,
    MemoryScope,
    MemoryStatus,
    MemoryUpdate,
)
from app.services.storage import PaperRepository

_SECRET = re.compile(
    r"(?:api[_ -]?key|access[_ -]?token|password|passwd|secret|令牌|密钥|密码|私钥|token)\s*(?:是|为|[=:：]|\s)\s*\S+"
    r"|\bbearer\s+\S+|(?:sk-|gh[pousr]_|github_pat_|AKIA)[a-zA-Z0-9_-]{8,}"
    r"|-----BEGIN [\w ]*PRIVATE KEY-----|://[^/\s:]+:[^/\s@]+@"
    r"|\beyJ[\w-]{8,}\.[\w-]+\.[\w-]+",
    re.I,
)
_COMMAND = re.compile(
    r"^(?:(?:请|帮我|请帮我)?(?:记住|记下|记一下|保存到记忆)(?:以下内容)?|(?:please )?remember\b)[：:，,\s]*",
    re.I,
)
_DIRECTION = re.compile(
    r"^(?:我(?:的)?(?:主要|目前|现在)?研究(?:方向|领域|课题|目标|兴趣)(?:已经|已|现在)?(?:是|为|转向|关注|包括|[:：])"
    r"|我(?:目前|现在|正在)?(?:主要)?研究(?!方向|领域|课题|目标|兴趣|过)|研究方向[:：]"
    r"|my research (?:is|focus|area|direction|interest)|i (?:study|research|work on)\b)",
    re.I,
)
_PREFERENCE = re.compile(
    r"^(?:我(?:的|平时|通常)?(?:技术)?(?:偏好|喜欢|习惯|更喜欢|更关注|更倾向|倾向于|常用)"
    r"|(?:技术)?偏好[:：]|以后|今后|回答时|i prefer\b|always use\b|my (?:technical )?preference)",
    re.I,
)
_DOCUMENT_TASK = re.compile(
    r"请(?:帮我)?(?:分析|对比|比较|总结|解释|列出|阅读)|帮我(?:分析|总结|比较|对比)|"
    r"这篇|本文|这两篇|如何|为什么|有什么|哪些|是否|能否|\b(?:this paper|these papers|can you)\b",
    re.I,
)
_RESEARCH = re.compile(
    r"分析|对比|比较|综述|研究|创新点|消融|实验结果|实验设计|技术路线|\b(?:compare|research|analy[sz]e|ablation|limitations|findings)\b",
    re.I,
)
_PERSONAL = re.compile(
    r"我的研究|我的课题|我的方向|我的偏好|我关注|结合我的|对我|my (?:research|work|preferences|interests|project)",
    re.I,
)
_RECALL = re.compile(
    r"^(?:请问|请列出|你还记得|你记得|告诉我|回顾一下|回顾)?(?:我的?(?:研究方向|研究领域|研究兴趣|技术偏好|偏好|历史研究|研究历史|记忆)|(?:我|我们)?(?:以前|之前|过去|上次|历史上|曾经)(?:都|主要)?(?:研究|讨论|分析|比较|对比|读|看)过?|我主要研究)"
    r"(?:什么|是|了|有|哪些|的|过|吗|呢|内容|论文|主题|方向|技术|多少|还|记得|方面|问题|工作|[？?。！!，,\s])*$"
    r"|^(?:what (?:are|is|was|were) my (?:research (?:focus|direction|interests|history)|(?:technical )?preferences)|what did we (?:discuss|study|research).*|what do you remember about me)\??$",
    re.I,
)
_LABELS = {
    "research_direction": "研究方向",
    "technical_preference": "技术偏好",
    "research_history": "研究记录",
}


def sensitive(text: str) -> bool:
    return bool(_SECRET.search(unicodedata.normalize("NFKC", text)))


def _clean(content: str) -> str:
    content = " ".join(content.split())
    if not 1 <= len(content) <= 800:
        raise ValueError("记忆长度须为 1–800 个字符。")
    if sensitive(content):
        raise ValueError("检测到疑似凭据，请移除后再保存。")
    return content


def _key(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip(" 。.!！")


def _commit(items: list[MemoryItem], item: MemoryItem, *, editing=False) -> MemoryItem:
    for existing in items:
        if existing.id == item.id or existing.category != item.category:
            continue
        if _key(existing.content) != _key(item.content):
            continue
        if editing:
            raise ValueError("同一范围内已存在相同记忆。")
        if existing.status == "active" or existing.status == item.status:
            return existing
        item = existing.model_copy(update={"status": item.status, "updated_at": item.updated_at})
        break
    # An unconfirmed candidate never displaces the current research direction.
    if item.category == "research_direction" and item.status == "active":
        for i, old in enumerate(items):
            if old.category == item.category and old.status == "active" and old.id != item.id:
                items[i] = old.model_copy(
                    update={"status": "superseded", "updated_at": item.updated_at}
                )
    items[:] = [old for old in items if old.id != item.id]
    items.append(item)
    return item


async def save(
    repo: PaperRepository,
    data: MemoryCreate,
    *,
    status: MemoryStatus = "active",
    documents: list[UUID] | None = None,
    evidence: list[UUID] | None = None,
) -> MemoryItem:
    now = datetime.now(UTC)
    item = MemoryItem(
        **data.model_copy(update={"content": _clean(data.content)}).model_dump(),
        status=status,
        id=uuid4(),
        created_at=now,
        updated_at=now,
        source_document_ids=documents or [],
        evidence_ids=evidence or [],
    )
    return await repo.memories.change(item.scope, lambda items: _commit(items, item))


async def edit(
    repo: PaperRepository, scope: MemoryScope, key: UUID, changes: MemoryUpdate | None
) -> MemoryItem | None:
    def mutate(items):
        existing = next((m for m in items if m.id == key), None)
        if not existing:
            raise KeyError(key)
        if changes is None:
            items.remove(existing)
            return None
        patch = changes.model_dump(exclude_none=True)
        if not patch:
            raise ValueError("没有可更新的内容。")
        if "content" in patch:
            patch["content"] = _clean(patch["content"])
        patch["updated_at"] = datetime.now(UTC)
        return _commit(items, existing.model_copy(update=patch), editing=True)

    return await repo.memories.change(scope, mutate)


def recall_question(text: str) -> MemoryCategory | str | None:
    if not _RECALL.search(text.strip()):
        return None
    if re.search(r"偏好|preference", text, re.I):
        return "technical_preference"
    if re.search(r"历史|之前|过去|上次|以前|曾经|did we|history", text, re.I):
        return "research_history"
    if re.search(r"研究|research", text, re.I):
        return "research_direction"
    return "all"


def disclosures(text: str) -> list[tuple[MemoryCategory, str, MemoryStatus]]:
    """Only user declarations can propose profile changes. Never extract from model output."""
    text = text.strip()
    command = _COMMAND.match(text)
    if not command and (
        recall_question(text)
        or _DOCUMENT_TASK.search(text)
        or re.search(r"[?？]|不要记|别记|不保存|不要保存|do not (?:save|remember)", text, re.I)
    ):
        return []
    content = text[command.end() :].strip() if command else text
    result = []
    for part in re.split(
        r"[。；;\n]+|(?<=[.!])\s+(?=[A-Z])|[，,]\s*(?=我(?:的技术偏好|偏好|喜欢|习惯|主要研究|的研究方向)|以后|今后|I prefer)",
        content,
    ):
        part = part.strip()
        if not part:
            continue
        if _DIRECTION.match(part):
            category = "research_direction"
        elif _PREFERENCE.match(part):
            category = "technical_preference"
        elif command:
            category = "research_history"
        else:
            return []
        result.append((category, part, "active" if command else "candidate"))
    return result[:4]


def is_memory_turn(text: str) -> bool:
    return bool(_COMMAND.match(text.strip()) or disclosures(text) or recall_question(text))


def history_topic(text: str) -> bool:
    return bool(
        _RESEARCH.search(text)
        and not sensitive(text)
        and not is_memory_turn(text)
        and not re.search(r"不要记|别记|不保存|不要保存|do not (?:save|remember)", text, re.I)
    )


def _terms(text: str) -> set[str]:
    chunks = re.findall(r"[\u4e00-\u9fff]+|[a-z0-9][a-z0-9_+-]+", text.casefold())
    return {
        unit
        for word in chunks
        for unit in (
            [word[i : i + 2] for i in range(len(word) - 1)] if word[0] >= "\u4e00" else [word]
        )
    }


async def recall(
    repo: PaperRepository, scope: MemoryScope, question: str, *, category: str | None = None
) -> list[MemoryItem]:
    # Filtering is performed in each store before scoring. Never scan another project's memories.
    local = await repo.memories.list(scope, active_only=True)
    personal = (
        await repo.memories.list(MemoryScope(), active_only=True) if scope != MemoryScope() else []
    )
    if any(m.category == "research_direction" for m in local):
        personal = [m for m in personal if m.category != "research_direction"]
    now = datetime.now(UTC)
    query = _terms(question)

    def score(item: MemoryItem):
        terms = _terms(item.content)
        relevance = len(query & terms) / max(1, len(query | terms)) ** 0.5
        days = max(0, (now - item.updated_at).total_seconds() / 86400)
        importance = {
            "research_direction": 1,
            "technical_preference": 0.9,
            "research_history": 0.5,
        }[item.category]
        return (
            0.5 * min(1, relevance)
            + 0.2 * importance
            + 0.15 / (1 + days / 30)
            + 0.15 * (item.scope == scope)
        )

    eligible = [
        m
        for m in local + personal
        if (category in (None, "all", m.category))
        and (
            category
            or m.category != "research_history"
            or query & _terms(m.content)
            or _PERSONAL.search(question)
        )
    ]
    selected = []
    seen = set()
    budget = 1800
    for m in sorted(eligible, key=score, reverse=True):
        key = _key(m.content)
        if key in seen or len(m.content) > budget:
            continue
        seen.add(key)
        selected.append(m)
        budget -= len(m.content)
        if len(selected) == 6:
            break
    return selected


def describe(items: list[MemoryItem]) -> str:
    return "\n".join(f"{_LABELS[m.category]} · {m.content}" for m in items)


def query_hint(text: str, items: list[MemoryItem]) -> str:
    if not _PERSONAL.search(text):
        return ""
    return " ".join(m.content for m in items if m.category != "research_history")[:320]


def document_turns(messages: list[AgentMessage]) -> list[AgentMessage]:
    """Memory commands and their replies must not re-enter prompts via chat history."""
    keep = True
    result = []
    for msg in messages:
        if msg.role == "user":
            keep = not is_memory_turn(msg.content)
        if keep:
            result.append(msg)
    return result
