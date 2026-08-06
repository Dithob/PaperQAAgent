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
                    text=chunk.text,
                    score=chunk.score,
                )
                for chunk in chunks
            ],
        )


def evidence_to_citations(packet: EvidencePacket) -> list[Citation]:
    return [
        Citation(
            chunk_id=item.chunk_id,
            page_number=item.page_number,
            bbox=item.bbox,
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
                    text=item.text,
                    score=item.score,
                )
            )
            seen.add(chunk_id)
    return citations


def render_grounded_answer(packet: EvidencePacket, answer: GroundedAnswer) -> str:
    if answer.abstained:
        return answer.summary.strip() or "The available evidence is insufficient to answer this question."
    lines = [answer.summary.strip()] if answer.summary.strip() else []
    items = {item.chunk_id: item for item in packet.items}
    for claim in answer.claims:
        pages = sorted({items[chunk_id].page_number for chunk_id in claim.evidence_chunk_ids if chunk_id in items})
        citations = " ".join(f"[p.{page}]" for page in pages)
        lines.append(f"{claim.text.strip()} {citations}".strip())
    return "\n\n".join(lines).strip()
