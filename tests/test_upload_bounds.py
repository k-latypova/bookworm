from io import BytesIO
from unittest.mock import AsyncMock, patch
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from src.main import app
from src.dependencies import get_book_service
from src.settings import get_settings
from src.services.books_service import BookService
from src.controllers.upload_reader import read_upload
from src.errors import InvalidUploadError, UploadTooLargeError


@pytest.mark.asyncio
async def test_reader_uses_actual_bytes_not_declared_size():
    file = UploadFile(BytesIO(b"x" * 11), size=1, filename="test.pdf")
    with pytest.raises(UploadTooLargeError):
        await read_upload(file, 10)
    assert file.file.tell() == 11
    await file.close()


@pytest.mark.parametrize("filename,content,status", [
    ("test.html", b"x" * 9, 200), ("test.html", b"x" * 10, 200),
    ("test.html", b"x" * 11, 413), ("test.html", b"", 400),
    ("../test.pdf", b"x", 400), ("test.exe", b"x", 415),
])
def test_api_size_and_filename_validation(tmp_path, filename, content, status):
    settings = get_settings().model_copy(update={"files_path": str(tmp_path), "max_upload_bytes": 10})
    service = AsyncMock()
    service.add_book.return_value = dict(
        id=1, title="Example", author="", created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc), file_location="example.html", indexed=False,
    )
    with patch.dict(app.dependency_overrides, {
        get_book_service: lambda: service, get_settings: lambda: settings,
    }), patch("src.controllers.book_controller.read_upload", wraps=read_upload) as reader, TestClient(app) as client:
        response = client.post("/books/upload", files={"file": (filename, content)})
        assert response.status_code == status, response.text
        if status == 200:
            service.add_book.assert_awaited_once_with(filename, content, media_type="text/html")
        else:
            service.add_book.assert_not_awaited()
        if reader.called:
            assert reader.call_args.args[0].file.closed


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "", " ", "../test.pdf", r"..\test.pdf", "/test.pdf", "C:test.pdf",
    r"\\server\test.pdf", "NUL.pdf", "COM1.PDF", "LPT¹.pdf", "test.pdf.",
    "test.pdf ", "test\x00.pdf", "test\n.pdf", "x" * 219 + ".pdf",
])
async def test_direct_service_rejects_unsafe_names_without_side_effects(tmp_path, name):
    settings = get_settings().model_copy(update={"files_path": str(tmp_path / "uploads")})
    repo, acquire = AsyncMock(), AsyncMock()
    with pytest.raises(InvalidUploadError):
        await BookService(repo, settings, acquire).add_book(name, b"content")
    repo.add_book.assert_not_awaited()
    acquire.assert_not_awaited()
    assert not Path(settings.files_path).exists()


@pytest.mark.asyncio
async def test_direct_service_rejects_oversize_and_preserves_valid_unicode(tmp_path):
    settings = get_settings().model_copy(update={"files_path": str(tmp_path), "max_upload_bytes": 8})
    repo, acquire = AsyncMock(), AsyncMock()
    service = BookService(repo, settings, acquire)
    with pytest.raises(UploadTooLargeError):
        await service.add_book("valid.html", b"123456789")
    repo.add_book.assert_not_awaited()
    acquire.assert_not_awaited()
    assert not list(tmp_path.iterdir())

    def persist(book):
        book.id = 1
        book.created_at = book.updated_at = datetime.now(timezone.utc)
        return book

    repo.add_book.side_effect = persist
    result = await BookService(repo, settings).add_book("Книга с пробелами.HTML", b"<p>x</p>")
    path = Path(result.file_location)
    assert path.is_relative_to(tmp_path.resolve())
    assert path.name.endswith("_Книга с пробелами.html")
    assert path.read_bytes() == b"<p>x</p>"
