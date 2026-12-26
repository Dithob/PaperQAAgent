from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.schemas import EvidencePacket, GroundedAnswer


@dataclass(frozen=True)
class CitationVerification:
    ok: bool
    cited_pages: list[int]
    missing_citations: bool
    detail: str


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
        # Strict mode requires every claim to be grounded. Non-strict mode only
        # requires that the answer is not entirely ungrounded, mirroring the
        # page-level verifier where any grounded citation is enough.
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
        cited_pages = sorted({int(match) for match in re.findall(r"\[p\.(\d+)\]", answer)})
        evidence_pages = {item.page_number for item in packet.items}
        has_any_citation = bool(cited_pages)
        all_pages_known = all(page in evidence_pages for page in cited_pages)
        ok = has_any_citation and all_pages_known
        if not strict and has_any_citation:
            ok = True
        if not packet.items:
            return CitationVerification(
                ok=False,
                cited_pages=[],
                missing_citations=True,
                detail="No evidence chunks were available.",
            )
        if ok:
            return CitationVerification(
                ok=True,
                cited_pages=cited_pages,
                missing_citations=False,
                detail="Answer includes page citations grounded in retrieved evidence.",
            )
        if not has_any_citation:
            detail = "Answer did not include page citations."
        else:
            detail = "Answer cited pages outside the retrieved evidence."
        return CitationVerification(
            ok=False,
            cited_pages=cited_pages,
            missing_citations=not has_any_citation,
            detail=detail,
        )
