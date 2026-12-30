from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse
from uuid import UUID

import fitz
import httpx
from fastapi import UploadFile
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import Settings
from app.models.schemas import BoundingBox, ChunkLocator, Paper
from app.services.embedding import EmbeddingProvider, create_embedding_provider, validate_embedding
from app.services.storage import PaperRepository, make_chunk, make_page
from app.services.url_security import validate_outbound_url

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
MAX_REDIRECTS = 5
PDF_MAGIC = b"%PDF-"


@dataclass(frozen=True)
class _TextBlock:
    start: int
    end: int
    section: str | None
    bbox: BoundingBox


class PdfService:
    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.storage_path = settings.storage_path
        self.storage_path.mkdir(parents=True, exist_ok=True)

    async def save_upload(self, paper: Paper, upload: UploadFile) -> Path:
        target = self.storage_path / f"{paper.id}.pdf"
        temp_target = target.with_suffix(".uploading")
        digest = hashlib.sha256()
        total = 0
        first_bytes = b""
        try:
            with temp_target.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    total += len(chunk)
                    if total > self.settings.max_upload_bytes:
                        raise ValueError("PDF upload exceeds the configured size limit.")
                    if len(first_bytes) < len(PDF_MAGIC):
                        first_bytes += chunk[: len(PDF_MAGIC) - len(first_bytes)]
                    digest.update(chunk)
                    output.write(chunk)
            if not first_bytes.startswith(PDF_MAGIC):
                raise ValueError("Uploaded file is not a valid PDF.")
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
                mime_type="application/pdf",
            )
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return target

    async def download_pdf(self, paper: Paper, pdf_url: str) -> Path:
        target = self.storage_path / f"{paper.id}.pdf"
        temp_target = target.with_suffix(".downloading")
        current_url = validate_outbound_url(pdf_url, self.settings.allow_private_urls)
        digest = hashlib.sha256()
        total = 0
        first_bytes = b""
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.request_timeout_seconds),
                follow_redirects=False,
            ) as client:
                for _ in range(MAX_REDIRECTS + 1):
                    async with client.stream("GET", current_url) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if not location:
                                raise ValueError("PDF download redirect did not include a location.")
                            current_url = validate_outbound_url(
                                urljoin(current_url, location), self.settings.allow_private_urls
                            )
                            continue
                        response.raise_for_status()
                        content_length = response.headers.get("content-length")
                        if content_length and int(content_length) > self.settings.max_download_bytes:
                            raise ValueError("PDF download exceeds the configured size limit.")
                        with temp_target.open("wb") as output:
                            async for chunk in response.aiter_bytes(1024 * 1024):
                                total += len(chunk)
                                if total > self.settings.max_download_bytes:
                                    raise ValueError("PDF download exceeds the configured size limit.")
                                if len(first_bytes) < len(PDF_MAGIC):
                                    first_bytes += chunk[: len(PDF_MAGIC) - len(first_bytes)]
                                digest.update(chunk)
                                output.write(chunk)
                        content_type = response.headers.get("content-type", "")
                        if not first_bytes.startswith(PDF_MAGIC) and "pdf" not in content_type.lower():
                            raise ValueError(f"URL did not return a PDF: {content_type}")
                        break
                else:
                    raise ValueError("PDF download exceeded the redirect limit.")
            temp_target.replace(target)
        except Exception:
            temp_target.unlink(missing_ok=True)
            raise
        try:
            await self.repository.set_pdf_asset(
                paper.id,
                str(target),
                Path(urlparse(current_url).path).name or "downloaded.pdf",
                digest.hexdigest(),
                total,
                mime_type="application/pdf",
            )
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return target

    async def parse_and_index(self, paper_id: UUID, pdf_path: str | Path) -> None:
        await self.repository.set_parse_status(paper_id, "parsing")
        pages = []
        chunks = []
        embeddings = {}
        try:
            provider = create_embedding_provider(self.settings)
            with fitz.open(str(pdf_path)) as document:
                for page_index, page in enumerate(document, start=1):
                    page_text = page.get_text("text").strip()
                    pages.append(
                        make_page(
                            paper_id=paper_id,
                            page_number=page_index,
                            width=float(page.rect.width),
                            height=float(page.rect.height),
                            text=page_text,
                        )
                    )
                    chunks.extend(self._chunks_for_page(paper_id, page_index, page))
            if not chunks:
                raise ValueError("No extractable text. Use a text PDF or apply OCR first.")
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

    def _chunks_for_page(self, paper_id: UUID, page_number: int, page: fitz.Page):
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            separators=["\n\n", "\n", " ", ""],
        )
        blocks = page.get_text("blocks")
        section = None
        text_parts: list[str] = []
        records: list[_TextBlock] = []

        for block in sorted(blocks, key=lambda item: (item[1], item[0])):
            if len(block) < 5:
                continue
            x0, y0, x1, y1, text = block[:5]
            clean = " ".join(str(text).split())
            if not clean:
                continue
            if _looks_like_section(clean):
                section = clean[:120]
            bbox = BoundingBox(
                x0=float(x0),
                y0=float(y0),
                x1=float(x1),
                y1=float(y1),
                page_width=float(page.rect.width),
                page_height=float(page.rect.height),
            )
            if text_parts:
                text_parts.append("\n\n")
            start = sum(len(part) for part in text_parts)
            text_parts.append(clean)
            records.append(_TextBlock(start, start + len(clean), section, bbox))

        full_text = "".join(text_parts).strip()
        if not full_text:
            return
        search_from = 0
        for text in splitter.split_text(full_text):
            clean_text = text.strip()
            start = full_text.find(clean_text, max(0, search_from - CHUNK_OVERLAP - 32))
            if start < 0:
                start = full_text.find(clean_text)
            if start < 0:
                continue
            end = start + len(clean_text)
            overlaps = [record for record in records if record.start < end and record.end > start]
            bbox = _union_bboxes([record.bbox for record in overlaps])
            selected_section = next((record.section for record in overlaps if record.section), section)
            yield make_chunk(
                paper_id=paper_id,
                page_number=page_number,
                section=selected_section,
                bbox=bbox,
                text=clean_text,
                locator=ChunkLocator(
                    kind="pdf_bbox",
                    label=f"p.{page_number}",
                    section=selected_section,
                    page=page_number,
                ),
            )
            search_from = start + max(1, len(clean_text) - CHUNK_OVERLAP)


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


def _looks_like_section(text: str) -> bool:
    if len(text) > 90:
        return False
    lowered = text.lower().strip()
    common = (
        "abstract",
        "摘要",
        "introduction",
        "引言",
        "background",
        "related work",
        "method",
        "methods",
        "方法",
        "experiment",
        "experiments",
        "实验",
        "results",
        "结果",
        "discussion",
        "讨论",
        "conclusion",
        "结论",
        "references",
        "参考文献",
    )
    if lowered in common:
        return True
    if lowered[:2].isdigit() and "." in lowered[:5]:
        return True
    return text.isupper() and len(text.split()) <= 8


def _union_bboxes(boxes: list[BoundingBox]) -> BoundingBox | None:
    if not boxes:
        return None
    return BoundingBox(
        x0=min(box.x0 for box in boxes),
        y0=min(box.y0 for box in boxes),
        x1=max(box.x1 for box in boxes),
        y1=max(box.y1 for box in boxes),
        page_width=boxes[0].page_width,
        page_height=boxes[0].page_height,
    )
