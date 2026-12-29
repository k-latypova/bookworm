from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from unittest.mock import AsyncMock, patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from src.dependencies import get_book_service
from src.main import app
from src.services.books_service import BookService
from src.services.document_validation import validate_document, docx_text
from src.errors import UnreadableUploadError, UnsupportedUploadError, UploadTooLargeError
from src.agents.langchain_rag_service import LangchainRAGService, LangchainRAGConfig
from src.settings import Settings


def pdf_bytes(encrypted=False):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72,72), "Readable text")
        if encrypted:
            return pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
        return pdf.tobytes()


def docx_bytes(xml=None):
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("word/document.xml", xml or '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Word content</w:t></w:r></w:p></w:body></w:document>')
    return stream.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize("filename,content,expected", [
    ("BOOK.PDF", pdf_bytes(), "Readable text"),
    ("BOOK.DOCX", docx_bytes(), "Word content"),
    ("BOOK.HTML", b'<p>Local text</p><script>hidden</script><img src="https://invalid.example/">', "Local text"),
])
async def test_formats_validate_and_load_locally(tmp_path, filename, content, expected):
    extension = "." + filename.split(".")[-1].lower()
    validate_document(content, extension, "application/octet-stream", 100000)
    path = tmp_path / filename
    path.write_bytes(content)
    service = LangchainRAGService(LangchainRAGConfig(), None, None, Settings(_env_file=None))
    with patch("httpx.Client.send", side_effect=AssertionError("network")), patch("httpx.AsyncClient.send", side_effect=AssertionError("network")):
        chunks = await service.load_document(str(path))
    assert chunks and expected in "\n".join(chunk.page_content for chunk in chunks)
    assert "hidden" not in "\n".join(chunk.page_content for chunk in chunks)


@pytest.mark.parametrize("extension,content,media,status", [
    (".pdf", b"not PDF", "application/pdf", 415),
    (".pdf", b"%PDF-1.7\nbroken", "application/pdf", 422),
    (".pdf", pdf_bytes(True), "application/pdf", 422),
    (".pdf", pdf_bytes(), "text/html", 415),
    (".docx", b"not ZIP", None, 415),
    (".docx", b"PKbroken", None, 422),
    (".docx", docx_bytes("<broken"), None, 422),
    (".docx", docx_bytes('<!DOCTYPE a [<!ENTITY x SYSTEM "file:///missing">]><a>&x;</a>'), None, 422),
    (".html", b"plain text", "text/html", 415),
])
def test_invalid_document_api_has_no_side_effects(tmp_path, extension, content, media, status):
    repo, acquire = AsyncMock(), AsyncMock()
    settings = Settings(_env_file=None, files_path=str(tmp_path / "uploads"))
    service = BookService(repo, settings, acquire)
    with patch.dict(app.dependency_overrides, {get_book_service: lambda: service}), TestClient(app) as client:
        response = client.post("/books/upload", files={"file": ("sample" + extension, content, media)})
    assert response.status_code == status, response.text
    repo.add_book.assert_not_awaited()
    acquire.assert_not_awaited()
    assert not (tmp_path / "uploads").exists()


def test_expanded_archive_limit():
    with pytest.raises(UploadTooLargeError):
        docx_text(docx_bytes(), 10)


@pytest.mark.parametrize("kind", ["missing_parts", "duplicate", "encrypted", "crc"])
def test_invalid_docx_archives(kind):
    from zipfile import ZIP_STORED
    from src.errors import InvalidUploadError

    if kind == "missing_parts":
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("other.txt", "not a document")
        content = stream.getvalue()
    elif kind == "duplicate":
        stream = BytesIO(docx_bytes())
        with ZipFile(stream, "a") as archive:
            archive.writestr("word/document.xml", "<invalid/>")
        content = stream.getvalue()
    elif kind == "encrypted":
        content = bytearray(docx_bytes())
        # Set the ZIP encryption bit in local and central entry headers.
        for marker, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            position = 0
            while (position := content.find(marker, position)) != -1:
                content[position + flag_offset] |= 1
                position += len(marker)
        content = bytes(content)
    else:
        stream = BytesIO()
        with ZipFile(stream, "w", ZIP_STORED) as archive:
            archive.writestr("[Content_Types].xml", "original")
            archive.writestr("word/document.xml", "<invalid/>")
        content = stream.getvalue().replace(b"original", b"modified")
    with pytest.raises(InvalidUploadError):
        docx_text(content, 100000)


@pytest.mark.parametrize("media", [None, "application/octet-stream", "APPLICATION/PDF; version=1.7"])
def test_pdf_generic_or_omitted_mime_is_validated(media):
    validate_document(pdf_bytes(), ".pdf", media, 100000)
    with pytest.raises(UnsupportedUploadError):
        validate_document(b"not PDF", ".pdf", media, 100000)


@pytest.mark.asyncio
async def test_direct_service_rejects_mime_before_side_effects(tmp_path):
    repo, acquire = AsyncMock(), AsyncMock()
    settings = Settings(_env_file=None, files_path=str(tmp_path / "uploads"))
    with pytest.raises(UnsupportedUploadError):
        await BookService(repo, settings, acquire).add_book("example.pdf", pdf_bytes(), "text/html")
    repo.add_book.assert_not_awaited()
    acquire.assert_not_awaited()
    assert not (tmp_path / "uploads").exists()
