from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.schemas import EvidencePacket, GroundedAnswer

# Match the inline links supported by AgentChat. Compare bounds directly so a
# large span cannot skip unsupported locations or allocate a range of numbers.
_PAGE = re.compile(r"\[(?:p\.?\s*|Page\s+)([0-9]+)\]", re.IGNORECASE)
_BLOCK = re.compile(r"\[(?:§[^\]¶]*?·\s*)?¶([0-9]+)(?:\s*[-–]\s*¶?([0-9]+))?\]")
_LINE = re.compile(r"\[L([0-9]+)(?:\s*[-–]\s*L?([0-9]+))?\]", re.IGNORECASE)


@dataclass(frozen=True)
class CitationVerification:
    ok: bool
    cited_pages: list[int]
    missing_citations: bool
    detail: str


def _number(digits: str) -> int:
    # A model may emit more digits than Python permits in int conversions.
    return int(digits) if len(digits) <= 15 else -1


class CitationVerifier:
    def verify_claims(
        self, answer: GroundedAnswer, packet: EvidencePacket, strict: bool
    ) -> CitationVerification:
        evidence = {item.chunk_id: item for item in packet.items}
        if answer.abstained:
            return CitationVerification(
                ok=True,
                cited_pages=[],
                missing_citations=False,
                detail="Answer explicitly abstained because the evidence was insufficient.",
            )
        if not answer.claims:
            return CitationVerification(
                ok=False,
                cited_pages=[],
                missing_citations=True,
                detail="Structured answer did not contain any grounded claims.",
            )
        missing = [
            claim.text
            for claim in answer.claims
            if not claim.evidence_chunk_ids
            or any(chunk_id not in evidence for chunk_id in claim.evidence_chunk_ids)
        ]
        grounded_count = len(answer.claims) - len(missing)
        if strict and missing:
            return CitationVerification(
                ok=False,
                cited_pages=[],
                missing_citations=True,
                detail=f"{len(missing)} claims were not grounded in the evidence packet.",
            )
        if not strict and grounded_count == 0:
            return CitationVerification(
                ok=False,
                cited_pages=[],
                missing_citations=True,
                detail="No claim in the structured answer was grounded in the evidence packet.",
            )
        cited_pages = sorted(
            {
                evidence[chunk_id].page_number
                for claim in answer.claims
                for chunk_id in claim.evidence_chunk_ids
                if chunk_id in evidence
            }
        )
        detail = (
            "Every structured claim is linked to retrieved evidence chunks."
            if not missing
            else (
                f"{len(missing)} of {len(answer.claims)} claims were not grounded in the "
                "evidence packet."
            )
        )
        return CitationVerification(
            ok=True,
            cited_pages=cited_pages,
            missing_citations=False,
            detail=detail,
        )

    def verify(self, answer: str, packet: EvidencePacket, strict: bool) -> CitationVerification:
        cited_pages = {_number(match) for match in _PAGE.findall(answer)}
        if not packet.items:
            return CitationVerification(False, sorted(cited_pages), True, "No evidence chunks were available.")

        allowed_pages = {
            item.page_number for item in packet.items
            if item.locator is None or item.locator.kind == "pdf_bbox"
        }
        resolved_pages = set(cited_pages)
        all_known = cited_pages <= allowed_pages
        has_any_citation = bool(cited_pages)
        for pattern, kind in ((_BLOCK, "docx_block"), (_LINE, "text_lines")):
            for first, last in pattern.findall(answer):
                has_any_citation = True
                start, end = _number(first), _number(last or first)
                # One clickable label must resolve to one evidence card.
                for item in packet.items:
                    loc = item.locator
                    if not loc or loc.kind != kind:
                        continue
                    if kind == "docx_block":
                        lower, upper = loc.block_start, loc.block_end
                    else:
                        lower, upper = loc.line_start, loc.line_end
                    if lower and lower <= start <= end <= (upper or lower):
                        resolved_pages.add(item.page_number)
                        break
                else:
                    all_known = False

        ok = has_any_citation and (all_known or not strict)
        if ok:
            return CitationVerification(
                ok=True,
                cited_pages=sorted(resolved_pages),
                missing_citations=False,
                detail="Answer includes native citations grounded in retrieved evidence.",
            )
        if not has_any_citation:
            detail = "Answer did not include grounded citations."
        else:
            detail = "Answer cited locations outside the retrieved evidence."
        return CitationVerification(
            ok=False,
            cited_pages=sorted(resolved_pages),
            missing_citations=not has_any_citation,
            detail=detail,
        )
