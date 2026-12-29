from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from src.controllers import book_controller
from src.dependencies import get_book_service
from src.errors import BookAssistantError, InvalidUploadError
from src.main import app
from src.services.books_service import BookService
from src.settings import Settings


@pytest.mark.parametrize("failure", [None, "initialization", "indexing"])
def test_upload_order_and_stream_cleanup(tmp_path, failure, caplog):
    repo, rag = AsyncMock(), AsyncMock()
    settings = Settings(_env_file=None, files_path=str(tmp_path / "uploads"))
    operations = []
    content = b"<p>Readable document</p>"

    async def persist(book):
        assert Path(book.file_location).read_bytes() == content
        operations.append("persist")
        book.id = 7
        book.created_at = book.updated_at = datetime.now(timezone.utc)
        return book

    async def acquire():
        assert operations == ["persist"]
        operations.append("initialize")
        if failure == "initialization":
            raise RuntimeError("SECRET key and path")
        return rag

    async def index(path, book_id):
        assert book_id == 7 and Path(path).read_bytes() == content
        assert operations == ["persist", "initialize"]
        operations.append("index")
        if failure == "indexing":
            raise RuntimeError("SECRET passage")

    repo.add_book.side_effect = persist
    rag.save_document.side_effect = index
    service = BookService(repo, settings, acquire)
    with (
        patch.dict(app.dependency_overrides, {get_book_service: lambda: service}),
        patch.object(book_controller, "read_upload", wraps=book_controller.read_upload) as read,
        TestClient(app) as client,
    ):
        response = client.post("/books/upload", files={"file": ("sample.HTML", content, "text/html")})
    assert response.status_code == 200
    assert response.json()["indexed"] == (failure is None)
    assert operations == (["persist", "initialize"] if failure == "initialization" else ["persist", "initialize", "index"])
    assert read.call_args.args[0].file.closed
    assert "SECRET" not in response.text + caplog.text


@pytest.mark.parametrize("error", [RuntimeError, ValueError, BookAssistantError])
def test_internal_errors_have_safe_responses_and_close_upload(error, caplog):
    service = AsyncMock()
    service.add_book.side_effect = error("SECRET path or key")
    with (
        patch.dict(app.dependency_overrides, {get_book_service: lambda: service}),
        patch.object(book_controller, "read_upload", wraps=book_controller.read_upload) as read,
        TestClient(app) as client,
    ):
        response = client.post("/books/upload", files={"file": ("sample.html", b"<p>Text</p>")})
    assert response.status_code == 500
    assert response.json() == {"detail": "Unable to save the uploaded book."}
    assert read.call_args.args[0].file.closed
    assert "SECRET" not in response.text + caplog.text


@pytest.mark.asyncio
async def test_direct_service_validates_before_storage_and_rag(tmp_path):
    settings = Settings(_env_file=None, files_path=str(tmp_path / "uploads"))
    repo, acquire = AsyncMock(), AsyncMock()
    with pytest.raises(InvalidUploadError):
        await BookService(repo, settings, acquire).add_book("example.pdf", b"not a pdf")
    assert not Path(settings.files_path).exists()
    repo.add_book.assert_not_awaited()
    acquire.assert_not_awaited()


def test_validation_failure_closes_stream(tmp_path):
    settings = Settings(_env_file=None, files_path=str(tmp_path / "uploads"))
    service = BookService(AsyncMock(), settings, AsyncMock())
    with (
        patch.dict(app.dependency_overrides, {get_book_service: lambda: service}),
        patch.object(book_controller, "read_upload", wraps=book_controller.read_upload) as read,
        TestClient(app) as client,
    ):
        response = client.post("/books/upload", files={"file": ("example.pdf", b"not a pdf")})
    assert response.status_code == 415
    assert read.call_args.args[0].file.closed
    assert not Path(settings.files_path).exists()
