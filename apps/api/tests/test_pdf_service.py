import fitz

from app.core.config import Settings
from app.models.schemas import PaperSearchResult
from app.services.pdf_service import PdfService
from app.services.storage import InMemoryPaperRepository


async def test_parse_and_index_uses_configured_embedding_provider(tmp_path) -> None:
    source = tmp_path / "source.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 740),
        "Results\n\n" + ("The experiment improves retrieval precision. " * 80),
    )
    document.save(source)
    document.close()

    settings = Settings(
        embedding_provider="hash",
        paper_storage_dir=str(tmp_path / "pdfs"),
    )
    repository = InMemoryPaperRepository(embedding_dimensions=1024)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Indexed paper"))

    await PdfService(settings, repository).parse_and_index(paper.id, source)
    detail = await repository.get_paper(paper.id)

    assert detail is not None
    assert detail.parse_status == "ready"
    assert detail.chunks_count >= 1
    assert detail.embedding_provider == "hash"
    assert detail.embedding_model == "stable-hash"
    assert detail.embedding_dimensions == 1024
