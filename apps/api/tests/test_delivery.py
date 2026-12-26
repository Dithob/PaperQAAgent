import json
from pathlib import Path
from uuid import uuid4

import fitz
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services.database import reset_repository_cache

SAMPLE = Path(__file__).resolve().parents[3] / "examples/papers/field-study.pdf"


def test_sample_upload_cited_stream_and_session(monkeypatch):
    from app.api.deps import settings_dep

    reset_repository_cache()
    settings = Settings(_env_file=None, storage_backend="memory", embedding_provider="hash",
                        paper_storage_dir=".tmp/test-delivery", llm_api_key=None, openai_api_key=None)
    monkeypatch.setitem(app.dependency_overrides, settings_dep, lambda: settings)
    try:
        with TestClient(app) as client:
            upload = client.post("/api/papers/upload", files={
                "file": ("fixture.pdf", SAMPLE.read_bytes(), "application/pdf")
            })
            assert upload.status_code == 200
            paper = upload.json()["paper"]
            assert paper["parse_status"] == "ready"
            assert paper["embedding_provider"] == "hash"
            response = client.post("/api/agent/chat/stream", json={
                "paper_id": paper["id"], "message": "Retrieval precision?",
                "reasoning_level": "fast", "stream": True
            })
            events = [json.loads(row[6:]) for row in response.text.splitlines()
                      if row.startswith("data: ")]
            assert events[-1]["event"] == "final"
            payload = events[-1]["payload"]
            assert "[p.2]" in payload["answer"] and "87 percent" in payload["answer"]
            assert payload["citations"][0]["page_number"] == 2
            assert payload["citations"][0]["bbox"]
            path = f"/api/agent/sessions/{payload['session_id']}/messages"
            assert len(client.get(path, params={"paper_id": paper["id"]}).json()) == 2
            assert client.get(path, params={"paper_id": str(uuid4())}).status_code == 404
    finally:
        reset_repository_cache()


def test_image_only_pdf_requires_ocr():
    with fitz.open() as document:
        document.new_page()
        data = document.tobytes()
    with TestClient(app) as client:
        response = client.post("/api/papers/upload",
                               files={"file": ("empty.pdf", data, "application/pdf")})
    assert response.status_code == 422
    assert "OCR" in response.json()["detail"]


def test_unknown_paper_does_not_create_session():
    with TestClient(app) as client:
        response = client.post("/api/agent/chat/stream",
                               json={"paper_id": str(uuid4()), "message": "test"})
    assert "Paper not found" in response.text
