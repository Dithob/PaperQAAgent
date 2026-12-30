from __future__ import annotations

from uuid import UUID

from app.models.schemas import (
    Citation,
    EvidenceItem,
    EvidencePacket,
    GroundedAnswer,
    TextChunk,
)


class EvidenceBuilder:
    def build(self, paper_id: UUID, question: str, chunks: list[TextChunk]) -> EvidencePacket:
        return EvidencePacket(
            paper_id=paper_id,
            question=question,
            items=[
                EvidenceItem(
                    chunk_id=chunk.id,
                    page_number=chunk.page_number,
                    section=chunk.section,
                    bbox=chunk.bbox,
                    locator=chunk.locator,
                    text=chunk.text,
                    score=chunk.score,
                )
                for chunk in chunks
            ],
        )


def format_item_label(item: EvidenceItem | Citation) -> str:
    if item.locator and item.locator.label:
        return item.locator.label
    return f"p.{item.page_number}"


def format_item_tag(item: EvidenceItem | Citation) -> str:
    return f"[{format_item_label(item)}]"


def evidence_to_citations(packet: EvidencePacket) -> list[Citation]:
    return [
        Citation(
            chunk_id=item.chunk_id,
            page_number=item.page_number,
            bbox=item.bbox,
            locator=item.locator,
            text=item.text,
            score=item.score,
        )
        for item in packet.items
    ]


def claims_to_citations(packet: EvidencePacket, answer: GroundedAnswer) -> list[Citation]:
    items = {item.chunk_id: item for item in packet.items}
    seen = set()
    citations: list[Citation] = []
    for claim in answer.claims:
        for chunk_id in claim.evidence_chunk_ids:
            if chunk_id in seen or chunk_id not in items:
                continue
            item = items[chunk_id]
            citations.append(
                Citation(
                    chunk_id=item.chunk_id,
                    page_number=item.page_number,
                    bbox=item.bbox,
                    locator=item.locator,
                    text=item.text,
                    score=item.score,
                )
            )
            seen.add(chunk_id)
    return citations


def _item_sort_key(item: EvidenceItem) -> tuple[int, int, int]:
    loc = item.locator
    return (
        item.page_number,
        (loc.block_start or 0) if loc else 0,
        (loc.line_start or 0) if loc else 0,
    )


def render_grounded_answer(packet: EvidencePacket, answer: GroundedAnswer) -> str:
    if answer.abstained:
        return answer.summary.strip() or "The available evidence is insufficient to answer this question."
    lines = [answer.summary.strip()] if answer.summary.strip() else []
    items = {item.chunk_id: item for item in packet.items}
    for claim in answer.claims:
        matched_items = sorted(
            (items[chunk_id] for chunk_id in claim.evidence_chunk_ids if chunk_id in items),
            key=_item_sort_key,
        )
        tags: list[str] = []
        for item in matched_items:
            tag = format_item_tag(item)
            if tag not in tags:
                tags.append(tag)
        citations = " ".join(tags)
        lines.append(f"{claim.text.strip()} {citations}".strip())
    return "\n\n".join(lines).strip()
