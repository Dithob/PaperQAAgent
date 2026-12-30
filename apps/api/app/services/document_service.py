from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import UploadFile
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import Settings
from app.models.schemas import BlockType, ChunkLocator, DocumentFormat, Paper, PdfPage, TextChunk
from app.services.embedding import EmbeddingProvider, create_embedding_provider, validate_embedding
from app.services.pdf_service import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    PDF_MAGIC,
    PdfService,
    _looks_like_section,
)
from app.services.storage import PaperRepository, make_chunk, make_page

ZIP_MAGIC = b"PK\x03\x04"
OLE2_DOC_MAGIC = b"\xd0\xcf\x11\xe0"
MAX_DOCX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
TEXT_LINES_PER_PAGE = 160
DOCX_BLOCKS_PER_PAGE = 24

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

FORMAT_EXTENSIONS: dict[str, DocumentFormat] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "txt",
}

FORMAT_DEFAULT_EXT: dict[DocumentFormat, str] = {
    "pdf": ".pdf",
    "docx": ".docx",
    "markdown": ".md",
    "txt": ".txt",
}

FORMAT_MIME_TYPES: dict[DocumentFormat, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "markdown": "text/markdown",
    "txt": "text/plain",
}


@dataclass(frozen=True)
class _DocxBlock:
    index: int
    block_type: BlockType
    section: str | None
    text: str
    level: int | None = None
    rows: list[list[str]] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "index": self.index,
            "type": self.block_type,
            "text": self.text,
        }
        if self.section:
            payload["section"] = self.section
        if self.level is not None:
            payload["level"] = self.level
        if self.rows is not None:
            payload["rows"] = self.rows
        return payload


def infer_upload_format(filename: str | None, content_type: str | None) -> DocumentFormat:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".doc":
        raise ValueError("Legacy .doc format is not supported. Please save as .docx or .pdf.")
    if suffix:
        if suffix not in FORMAT_EXTENSIONS:
            raise ValueError(
                "Unsupported document format. Upload PDF (.pdf), Word (.docx), Markdown (.md), or Text (.txt)."
            )
        return FORMAT_EXTENSIONS[suffix]

    lowered_ct = (content_type or "").split(";")[0].strip().lower()
    if lowered_ct in {"application/pdf", "application/x-pdf"}:
        return "pdf"
    if lowered_ct == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return "docx"
    if lowered_ct in {"text/markdown", "text/x-markdown"}:
        return "markdown"
    if lowered_ct == "text/plain":
        return "txt"
    raise ValueError(
        "Unsupported document format. Upload PDF (.pdf), Word (.docx), Markdown (.md), or Text (.txt)."
    )


class DocumentParseError(ValueError):
    """The uploaded document cannot be read before embedding starts."""


class DocumentService:
    """Multi-format ingestion & indexing service for Purper (PDF, DOCX, Markdown, TXT)."""

    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.storage_path = settings.storage_path
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.pdf_service = PdfService(settings, repository)

    async def save_upload(
        self,
        paper: Paper,
        upload: UploadFile,
        doc_format: DocumentFormat,
    ) -> Path:
        if doc_format == "pdf":
            return await self.pdf_service.save_upload(paper, upload)

        ext = FORMAT_DEFAULT_EXT[doc_format]
        target = self.storage_path / f"{paper.id}{ext}"
        temp_target = target.with_suffix(".uploading")
        digest = hashlib.sha256()
        total = 0
        first_bytes = b""
        has_nul = False
        try:
            with temp_target.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    total += len(chunk)
                    if total > self.settings.max_upload_bytes:
                        raise ValueError("Document upload exceeds the configured size limit.")
                    if len(first_bytes) < 16:
                        first_bytes += chunk[: 16 - len(first_bytes)]
                    if doc_format in {"markdown", "txt"} and b"\x00" in chunk:
                        has_nul = True
                    digest.update(chunk)
                    output.write(chunk)

            if total == 0:
                raise ValueError("Uploaded file is empty.")

            if doc_format == "docx":
                if first_bytes.startswith(OLE2_DOC_MAGIC):
                    raise ValueError("Legacy .doc format is not supported. Please save as .docx or .pdf.")
                if not first_bytes.startswith(ZIP_MAGIC):
                    raise ValueError("Uploaded file is not a valid Word (.docx) document.")
                _validate_docx_archive(temp_target)
            elif doc_format in {"markdown", "txt"}:
                if has_nul or first_bytes.startswith((PDF_MAGIC, ZIP_MAGIC, OLE2_DOC_MAGIC, b"\x89PNG")):
                    raise ValueError("Uploaded text document contains binary content.")
                _decode_text_file(temp_target)

            temp_target.replace(target)
        except Exception:
            temp_target.unlink(missing_ok=True)
            raise

        try:
            await self.repository.set_pdf_asset(
                paper.id,
                str(target),
                upload.filename,
                digest.hexdigest(),
                total,
                mime_type=FORMAT_MIME_TYPES[doc_format],
            )
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return target

    async def parse_and_index(
        self,
        paper_id: UUID,
        file_path: str | Path,
        doc_format: DocumentFormat | None = None,
    ) -> None:
        resolved_format = doc_format or FORMAT_EXTENSIONS.get(Path(file_path).suffix.lower(), "pdf")
        if resolved_format == "pdf":
            await self.pdf_service.parse_and_index(paper_id, file_path)
            return

        await self.repository.set_parse_status(paper_id, "parsing")
        try:
            provider = create_embedding_provider(self.settings)
            path = Path(file_path)
            try:
                if resolved_format == "docx":
                    pages, chunks = _parse_docx_pages_and_chunks(paper_id, path)
                else:
                    pages, chunks = _parse_text_pages_and_chunks(paper_id, path, resolved_format)
            except ValueError as exc:
                raise DocumentParseError(str(exc)) from exc
            except (zipfile.BadZipFile, RuntimeError, LookupError) as exc:
                raise DocumentParseError("Unreadable document content.") from exc

            if not chunks:
                raise DocumentParseError("No extractable text. Provide a document with readable text content.")

            vectors = await self._embed_chunks(provider, [chunk.text for chunk in chunks])
            embeddings = {
                chunk.id: validate_embedding(vector, self.settings.embedding_dimensions)
                for chunk, vector in zip(chunks, vectors, strict=True)
            }
            await self.repository.replace_pages_and_chunks(paper_id, pages, chunks, embeddings)
            await self.repository.set_embedding_metadata(
                paper_id,
                provider=self.settings.embedding_provider,
                model=provider.model,
                dimensions=provider.dimensions,
                version=provider.version,
            )
        except Exception:
            await self.repository.set_parse_status(paper_id, "failed")
            raise

    async def _embed_chunks(
        self, provider: EmbeddingProvider, texts: list[str]
    ) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.settings.embedding_batch_size):
            vectors.extend(
                await provider.embed_documents(
                    texts[start : start + self.settings.embedding_batch_size]
                )
            )
        return vectors


def _validate_docx_archive(path: Path) -> None:
    try:
        with zipfile.ZipFile(path, "r") as archive:
            names = set(archive.namelist())
            if "word/document.xml" not in names:
                raise ValueError("Uploaded file is not a valid Word (.docx) document.")
            total_uncompressed = sum(info.file_size for info in archive.infolist())
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ValueError("Word (.docx) uncompressed content exceeds safety limit.")
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid Word (.docx) document.") from exc


def _safe_parse_xml(xml_bytes: bytes) -> ET.Element:
    header_probe = xml_bytes[:4096].upper()
    if b"<!ENTITY" in header_probe or b"<!DOCTYPE" in header_probe:
        raise ValueError("XML entity declarations are not permitted in Word documents.")
    try:
        return ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError("Corrupted XML structure inside Word (.docx) document.") from exc


def _extract_heading_styles(archive: zipfile.ZipFile) -> dict[str, int]:
    if "word/styles.xml" not in archive.namelist():
        return {}
    root = _safe_parse_xml(archive.read("word/styles.xml"))
    heading_map: dict[str, int] = {}
    for style in root.findall(f"{W_NS}style"):
        style_id = style.attrib.get(f"{W_NS}styleId")
        if not style_id:
            continue
        name_el = style.find(f"{W_NS}name")
        style_name = (name_el.attrib.get(f"{W_NS}val") if name_el is not None else "") or ""
        level = _heading_level_from_label(style_name) or _heading_level_from_label(style_id)
        if level is None:
            p_pr = style.find(f"{W_NS}pPr")
            outline = p_pr.find(f"{W_NS}outlineLvl") if p_pr is not None else None
            if outline is not None:
                raw_lvl = outline.attrib.get(f"{W_NS}val", "")
                if raw_lvl.isdigit() and 0 <= int(raw_lvl) <= 5:
                    level = int(raw_lvl) + 1
        if level is not None:
            heading_map[style_id] = level
    return heading_map


def _heading_level_from_label(label: str) -> int | None:
    cleaned = label.strip().lower()
    if not cleaned:
        return None
    if cleaned in {"title", "标题"}:
        return 1
    match = re.match(r"^(?:heading|标题|h)\s*[-_]?\s*([1-6])$", cleaned)
    if match:
        return int(match.group(1))
    return None


def _iter_body_elements(container: ET.Element):
    for child in container:
        if child.tag in {f"{W_NS}p", f"{W_NS}tbl"}:
            yield child
        elif child.tag == f"{W_NS}sdt":
            content = child.find(f"{W_NS}sdtContent")
            if content is not None:
                yield from _iter_body_elements(content)


def _extract_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []

    def walk(node: ET.Element) -> None:
        if node.tag == f"{W_NS}del":
            return
        if node.tag == f"{W_NS}t" and node.text:
            parts.append(node.text)
            return
        if node.tag == f"{W_NS}tab":
            parts.append("\t")
            return
        if node.tag in {f"{W_NS}br", f"{W_NS}cr"}:
            parts.append("\n")
            return
        for sub in node:
            walk(sub)

    walk(p_elem)
    lines = [" ".join(line.split()) for line in "".join(parts).splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _parse_docx_blocks(path: Path) -> list[_DocxBlock]:
    _validate_docx_archive(path)
    with zipfile.ZipFile(path, "r") as archive:
        heading_styles = _extract_heading_styles(archive)
        doc_root = _safe_parse_xml(archive.read("word/document.xml"))

    body = doc_root.find(f"{W_NS}body")
    if body is None:
        return []

    blocks: list[_DocxBlock] = []
    current_section: str | None = None
    next_index = 1

    for elem in _iter_body_elements(body):
        if elem.tag == f"{W_NS}p":
            text = _extract_paragraph_text(elem)
            if not text:
                continue
            p_pr = elem.find(f"{W_NS}pPr")
            heading_level: int | None = None
            is_list = False
            if p_pr is not None:
                p_style = p_pr.find(f"{W_NS}pStyle")
                if p_style is not None:
                    style_val = p_style.attrib.get(f"{W_NS}val", "")
                    heading_level = heading_styles.get(style_val) or _heading_level_from_label(style_val)
                if heading_level is None:
                    outline = p_pr.find(f"{W_NS}outlineLvl")
                    if outline is not None:
                        raw_lvl = outline.attrib.get(f"{W_NS}val", "")
                        if raw_lvl.isdigit() and 0 <= int(raw_lvl) <= 5:
                            heading_level = int(raw_lvl) + 1
                if p_pr.find(f"{W_NS}numPr") is not None:
                    is_list = True

            if heading_level is None and not is_list and "\n" not in text and _looks_like_section(text):
                heading_level = 2

            if heading_level is not None:
                current_section = text[:120]
                blocks.append(
                    _DocxBlock(
                        index=next_index,
                        block_type="heading",
                        section=current_section,
                        text=text,
                        level=heading_level,
                    )
                )
            else:
                blocks.append(
                    _DocxBlock(
                        index=next_index,
                        block_type="list" if is_list else "paragraph",
                        section=current_section,
                        text=text,
                    )
                )
            next_index += 1

        elif elem.tag == f"{W_NS}tbl":
            rows: list[list[str]] = []
            for tr in elem.findall(f"{W_NS}tr"):
                row_cells: list[str] = []
                for tc in tr.findall(f"{W_NS}tc"):
                    cell_paras = [
                        _extract_paragraph_text(p)
                        for p in tc.findall(f".//{W_NS}p")
                    ]
                    cell_text = " / ".join(part for part in cell_paras if part)
                    row_cells.append(cell_text)
                if any(cell.strip() for cell in row_cells):
                    rows.append(row_cells)
            if not rows:
                continue
            table_text = "\n".join(" | ".join(cell for cell in row) for row in rows)
            blocks.append(
                _DocxBlock(
                    index=next_index,
                    block_type="table",
                    section=current_section,
                    text=table_text,
                    rows=rows,
                )
            )
            next_index += 1

    return blocks


def _parse_docx_pages_and_chunks(paper_id: UUID, path: Path) -> tuple[list[PdfPage], list[TextChunk]]:
    blocks = _parse_docx_blocks(path)
    if not blocks:
        raise ValueError("No extractable text. Word (.docx) document contains no readable paragraphs or tables.")

    # Partition blocks into logical sections/pages for storage in pdf_pages
    page_groups: list[list[_DocxBlock]] = []
    current_group: list[_DocxBlock] = []
    for block in blocks:
        is_major_heading = block.block_type == "heading" and (block.level or 2) <= 2
        if current_group and (
            len(current_group) >= DOCX_BLOCKS_PER_PAGE
            or (is_major_heading and len(current_group) >= 4)
        ):
            page_groups.append(current_group)
            current_group = []
        current_group.append(block)
    if current_group:
        page_groups.append(current_group)

    pages: list[PdfPage] = []
    chunks: list[TextChunk] = []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", " ", ""],
    )

    for page_num, group in enumerate(page_groups, start=1):
        group_section = next((b.section for b in group if b.section), None)
        structured_payload = json.dumps(
            {
                "format": "docx",
                "section": group_section,
                "blocks": [b.to_payload() for b in group],
            },
            ensure_ascii=False,
        )
        pages.append(make_page(paper_id, page_num, 0.0, 0.0, structured_payload))

        # Group contiguous blocks into retrieval chunks while preserving exact block_start..block_end
        pending: list[_DocxBlock] = []
        pending_len = 0

        def flush_pending(
            current_page: int = page_num,
            fallback_section: str | None = group_section,
        ) -> None:
            nonlocal pending, pending_len
            if not pending:
                return
            b_start = pending[0].index
            b_end = pending[-1].index
            label = f"¶{b_start}" if b_start == b_end else f"¶{b_start}-{b_end}"
            section = next((b.section for b in reversed(pending) if b.section), fallback_section)
            has_table = any(b.block_type == "table" for b in pending)
            b_type: BlockType = "table" if has_table else pending[0].block_type
            combined_text = "\n\n".join(b.text for b in pending).strip()
            if combined_text:
                chunks.append(
                    make_chunk(
                        paper_id=paper_id,
                        page_number=current_page,
                        section=section,
                        bbox=None,
                        text=combined_text,
                        locator=ChunkLocator(
                            kind="docx_block",
                            label=label,
                            section=section,
                            page=current_page,
                            block_start=b_start,
                            block_end=b_end,
                            block_type=b_type,
                        ),
                    )
                )
            pending = []
            pending_len = 0

        for block in group:
            if block.block_type in {"heading", "table"} and pending:
                flush_pending()
            block_len = len(block.text)
            if block_len > CHUNK_SIZE:
                flush_pending()
                label = f"¶{block.index}"
                for part in splitter.split_text(block.text):
                    clean_part = part.strip()
                    if not clean_part:
                        continue
                    chunks.append(
                        make_chunk(
                            paper_id=paper_id,
                            page_number=page_num,
                            section=block.section,
                            bbox=None,
                            text=clean_part,
                            locator=ChunkLocator(
                                kind="docx_block",
                                label=label,
                                section=block.section,
                                page=page_num,
                                block_start=block.index,
                                block_end=block.index,
                                block_type=block.block_type,
                            ),
                        )
                    )
                continue
            if pending and (pending_len + block_len + 2) > CHUNK_SIZE:
                flush_pending()
            pending.append(block)
            pending_len += block_len + 2
            if block.block_type == "table":
                # Tables have their own anchor in the Word reader.
                flush_pending()

        flush_pending()

    return pages, chunks


def _decode_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Text file encoding is not supported. Please save as UTF-8.")


def _parse_text_pages_and_chunks(
    paper_id: UUID,
    path: Path,
    doc_format: DocumentFormat,
) -> tuple[list[PdfPage], list[TextChunk]]:
    content = _decode_text_file(path)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = normalized.split("\n")
    if not any(line.strip() for line in raw_lines):
        raise ValueError("No extractable text. Uploaded text document contains only whitespace.")

    pages: list[PdfPage] = []
    for idx in range(0, len(raw_lines), TEXT_LINES_PER_PAGE):
        page_num = (idx // TEXT_LINES_PER_PAGE) + 1
        line_slice = raw_lines[idx : idx + TEXT_LINES_PER_PAGE]
        payload = json.dumps(
            {
                "format": doc_format,
                "line_offset": idx + 1,
                "lines": line_slice,
            },
            ensure_ascii=False,
        )
        pages.append(make_page(paper_id, page_num, 0.0, 0.0, payload))

    chunks: list[TextChunk] = []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", " ", ""],
    )

    current_section: str | None = None
    in_code_fence = False
    buffer: list[tuple[int, str]] = []
    buffer_chars = 0

    def flush_buffer() -> None:
        nonlocal buffer, buffer_chars
        # Trim leading and trailing blank lines so line_start..line_end wraps real text
        start_i = 0
        end_i = len(buffer) - 1
        while start_i <= end_i and not buffer[start_i][1].strip():
            start_i += 1
        while end_i >= start_i and not buffer[end_i][1].strip():
            end_i -= 1
        trimmed = buffer[start_i : end_i + 1]
        buffer = []
        buffer_chars = 0
        if not trimmed:
            return
        l_start = trimmed[0][0]
        l_end = trimmed[-1][0]
        logical_page = ((l_start - 1) // TEXT_LINES_PER_PAGE) + 1
        label = f"L{l_start}" if l_start == l_end else f"L{l_start}-{l_end}"
        text = "\n".join(line for _, line in trimmed).strip()
        if not text:
            return
        chunks.append(
            make_chunk(
                paper_id=paper_id,
                page_number=logical_page,
                section=current_section,
                bbox=None,
                text=text,
                locator=ChunkLocator(
                    kind="text_lines",
                    label=label,
                    section=current_section,
                    page=logical_page,
                    line_start=l_start,
                    line_end=l_end,
                ),
            )
        )

    for line_no, line in enumerate(raw_lines, start=1):
        stripped = line.strip()
        if doc_format == "markdown" and stripped.startswith("```"):
            in_code_fence = not in_code_fence

        heading_title: str | None = None
        if not in_code_fence:
            if doc_format == "markdown":
                md_match = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
                if md_match:
                    heading_title = md_match.group(2).strip()[:120]
            elif stripped and _looks_like_section(stripped):
                heading_title = stripped[:120]

        if (line_no - 1) % TEXT_LINES_PER_PAGE == 0:
            flush_buffer()
        if heading_title:
            flush_buffer()
            current_section = heading_title

        if len(line) > CHUNK_SIZE:
            flush_buffer()
            logical_page = ((line_no - 1) // TEXT_LINES_PER_PAGE) + 1
            for part in splitter.split_text(line):
                clean_part = part.strip()
                if not clean_part:
                    continue
                chunks.append(
                    make_chunk(
                        paper_id=paper_id,
                        page_number=logical_page,
                        section=current_section,
                        bbox=None,
                        text=clean_part,
                        locator=ChunkLocator(
                            kind="text_lines",
                            label=f"L{line_no}",
                            section=current_section,
                            page=logical_page,
                            line_start=line_no,
                            line_end=line_no,
                        ),
                    )
                )
            continue

        # Prefer breaking on blank lines once buffer is moderately full, or hard break at CHUNK_SIZE
        if buffer and (
            (buffer_chars + len(line) + 1 > CHUNK_SIZE)
            or (not stripped and not in_code_fence and buffer_chars >= int(CHUNK_SIZE * 0.68))
        ):
            flush_buffer()

        buffer.append((line_no, line))
        buffer_chars += len(line) + 1

    flush_buffer()
    return pages, chunks
