from __future__ import annotations

import io
import json
import zipfile
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.models.schemas import ChunkLocator, EvidencePacket
from app.services.citation_verifier import CitationVerifier
from app.services.database import reset_repository_cache


def build_minimal_docx(paragraphs: list[tuple[str | None, str]], table: list[list[str]] | None = None) -> bytes:
    """Create a valid in-memory OOXML .docx archive with headings, paragraphs, and optional table."""
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body_parts: list[str] = []
    for style_id, text in paragraphs:
        p_pr = f'<w:pPr><w:pStyle w:val="{escape(style_id)}"/></w:pPr>' if style_id else ""
        body_parts.append(f"<w:p>{p_pr}<w:r><w:t>{escape(text)}</w:t></w:r></w:p>")
    if table:
        tr_parts: list[str] = []
        for row in table:
            tc_parts = [
                f"<w:tc><w:p><w:r><w:t>{escape(cell)}</w:t></w:r></w:p></w:tc>"
                for cell in row
            ]
            tr_parts.append(f"<w:tr>{''.join(tc_parts)}</w:tr>")
        body_parts.append(f"<w:tbl>{''.join(tr_parts)}</w:tbl>")

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{w_ns}"><w:body>{"".join(body_parts)}</w:body></w:document>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{w_ns}">'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
        "</w:styles>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def test_docx_upload_parses_blocks_tables_and_answers_with_paragraph_citations(monkeypatch) -> None:
    from app.api.deps import settings_dep

    reset_repository_cache()
    settings = Settings(
        _env_file=None,
        storage_backend="memory",
        embedding_provider="hash",
        paper_storage_dir=".tmp/test-purper-docx",
        llm_api_key=None,
        openai_api_key=None,
    )
    monkeypatch.setitem(app.dependency_overrides, settings_dep, lambda: settings)
    docx_bytes = build_minimal_docx(
        [
            ("Heading1", "1. System Architecture"),
            (None, "Purper unifies multi-format ingestion under strict native provenance."),
            ("Heading2", "1.1 Benchmark Summary"),
            (None, "Evaluation was conducted on 120 technical reports with strict verification enabled."),
        ],
        table=[
            ["Format", "Recall", "Latency"],
            ["DOCX", "91 percent", "42 ms"],
        ],
    )
    try:
        with TestClient(app) as client:
            upload = client.post(
                "/api/papers/upload",
                files={
                    "file": (
                        "architecture.docx",
                        docx_bytes,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert upload.status_code == 200, upload.text
            doc = upload.json()["paper"]
            assert doc["doc_format"] == "docx"
            assert doc["parse_status"] == "ready"
            assert doc["chunks_count"] >= 1
            page_payload = json.loads(doc["pages"][0]["text"])
            assert page_payload["format"] == "docx"
            assert any(block["type"] == "table" for block in page_payload["blocks"])

            res = client.post(
                "/api/agent/chat/stream",
                json={
                    "paper_id": doc["id"],
                    "message": "What was the DOCX recall and latency?",
                    "reasoning_level": "fast",
                },
            )
            events = [
                json.loads(line[6:])
                for line in res.text.splitlines()
                if line.startswith("data: ")
            ]
            assert events[-1]["event"] == "final"
            payload = events[-1]["payload"]
            assert "91 percent" in payload["answer"]
            assert "¶" in payload["answer"]
            loc = payload["citations"][0]["locator"]
            assert loc["kind"] == "docx_block"
            assert loc["block_type"] == "table"
            assert loc["label"] == "¶5"
    finally:
        reset_repository_cache()


def test_markdown_upload_tracks_exact_line_numbers_and_cites_line_ranges(monkeypatch) -> None:
    from app.api.deps import settings_dep

    reset_repository_cache()
    settings = Settings(
        _env_file=None,
        storage_backend="memory",
        embedding_provider="hash",
        paper_storage_dir=".tmp/test-purper-md",
        llm_api_key=None,
        openai_api_key=None,
    )
    monkeypatch.setitem(app.dependency_overrides, settings_dep, lambda: settings)
    md_content = (
        b"# Purper Experiment Log\n"
        b"\n"
        b"## Ablation Setup\n"
        b"We evaluated line-grounded markdown indexing on local research notes.\n"
        b"\n"
        b"## Key Observation\n"
        b"Strict grounding reduced unverified claims to 2.4 percent across held-out notes.\n"
    )
    try:
        with TestClient(app) as client:
            upload = client.post(
                "/api/papers/upload",
                files={"file": ("notes.md", md_content, "text/markdown")},
            )
            assert upload.status_code == 200, upload.text
            doc = upload.json()["paper"]
            assert doc["doc_format"] == "markdown"
            assert doc["parse_status"] == "ready"

            res = client.post(
                "/api/agent/chat/stream",
                json={
                    "paper_id": doc["id"],
                    "message": "What did strict grounding reduce unverified claims to?",
                    "reasoning_level": "fast",
                },
            )
            events = [
                json.loads(line[6:])
                for line in res.text.splitlines()
                if line.startswith("data: ")
            ]
            assert events[-1]["event"] == "final"
            payload = events[-1]["payload"]
            assert "2.4 percent" in payload["answer"]
            assert "[L" in payload["answer"]
            locator = payload["citations"][0]["locator"]
            assert locator["kind"] == "text_lines"
            assert locator["line_start"] == 6
            assert locator["line_end"] == 7
    finally:
        reset_repository_cache()


def test_fake_docx_and_binary_txt_are_rejected() -> None:
    with TestClient(app) as client:
        fake_docx = client.post(
            "/api/papers/upload",
            files={
                "file": (
                    "fake.docx",
                    b"not a zip archive",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert fake_docx.status_code == 400

        binary_txt = client.post(
            "/api/papers/upload",
            files={"file": ("corrupt.txt", b"hello\x00binary\x00world", "text/plain")},
        )
        assert binary_txt.status_code == 400

        empty_txt = client.post(
            "/api/papers/upload",
            files={"file": ("blank.txt", b"   \n\t  \n", "text/plain")},
        )
        assert empty_txt.status_code == 422


def test_citation_verifier_validates_docx_blocks_and_text_lines() -> None:
    verifier = CitationVerifier()
    docx_packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="Q",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000001",
                "page_number": 1,
                "locator": ChunkLocator(
                    kind="docx_block",
                    label="¶4-6",
                    page=1,
                    block_start=4,
                    block_end=6,
                ),
                "text": "Paragraph evidence",
            }
        ],
    )
    assert verifier.verify("Supported by paragraph five [¶5].", docx_packet, strict=True).ok is True
    assert verifier.verify("Supported by range [¶4-6].", docx_packet, strict=True).ok is True
    assert verifier.verify("Out of range [¶12].", docx_packet, strict=True).ok is False
    # Page citation must not falsely validate a docx-only evidence item
    assert verifier.verify("Wrong anchor type [p.1].", docx_packet, strict=True).ok is False

    md_packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="Q",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000002",
                "page_number": 1,
                "locator": ChunkLocator(
                    kind="text_lines",
                    label="L10-15",
                    page=1,
                    line_start=10,
                    line_end=15,
                ),
                "text": "Line evidence",
            }
        ],
    )
    assert verifier.verify("Found in lines [L10-15].", md_packet, strict=True).ok is True
    assert verifier.verify("Single line [L12].", md_packet, strict=True).ok is True
    assert verifier.verify("Hallucinated line [L30].", md_packet, strict=True).ok is False

def test_txt_global_lines_survive_page_break_and_session_reload() -> None:
    source = ("\r\n" * 159 + "first line\r\nOrchard harvest reached 310 crates.").encode()
    with TestClient(app) as client:
        upload = client.post("/api/papers/upload", files={"file": ("log.txt", source, "text/plain")})
        paper = upload.json()["paper"]
        assert paper["doc_format"] == "txt"
        assert paper["pdf_asset"]["mime_type"] == "text/plain"
        assert json.loads(paper["pages"][1]["text"])["line_offset"] == 161
        result = client.post(
            f"/api/papers/{paper['id']}/ask", json={"question": "Orchard harvest?"}
        ).json()
        assert "[L161]" in result["answer"]
        assert result["citations"][0]["page_number"] == 2
        history = client.get(
            f"/api/agent/sessions/{result['session_id']}/messages", params={"paper_id": paper["id"]}
        ).json()
        assert history[-1]["citations"] == result["citations"]
        refusal = client.post(
            f"/api/papers/{paper['id']}/ask", json={"question": "Volcanic ash composition?"}
        ).json()
        assert refusal["abstained"] and refusal["confidence"] == 0 and not refusal["citations"]
        assert client.get(f"/files/pdfs/{paper['id']}.txt").status_code == 404


def test_word_invalid_xml_returns_document_error() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml", "<broken>")
    with TestClient(app) as client:
        res = client.post("/api/papers/upload", files={"file": ("broken.docx", buf.getvalue())})
        assert res.status_code == 422
        assert "XML" in res.json()["detail"]


def test_prose_anchor_must_fit_one_clickable_card() -> None:
    packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000", question="Q",
        items=[
            {
                "chunk_id": f"00000000-0000-0000-0000-{page:012d}",
                "page_number": page,
                "text": "Evidence",
                "locator": ChunkLocator(kind="text_lines", label=f"L{start}-{start + 2}",
                                        line_start=start, line_end=start + 2),
            }
            for page, start in enumerate([10, 999], 1)
        ],
    )
    verify = CitationVerifier().verify
    assert verify("[l10–L11]", packet, True).cited_pages == [1]
    assert verify("[L10] [L999]", packet, True).ok
    for bad in ("[L10-999]", "[L12-10]", "[L12-13]", "[L10] [Page 1]", "[L" + "9"*5000 + "]"):
        assert not verify(bad, packet, True).ok
