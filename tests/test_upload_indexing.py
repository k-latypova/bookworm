from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pypdf import PdfWriter

from src.db.book_repository import BooksRepository
from src.services.books_service import BookService
from src.settings import get_settings


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, "initialization", "indexing"])
async def test_upload_survives_search_failure(tmp_path, failure):
    pdf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(pdf)

    def persist(book):
        book.id = 7
        book.created_at = book.updated_at = datetime.now(timezone.utc)
        return book

    repo = AsyncMock(spec=BooksRepository)
    repo.add_book.side_effect = persist
    rag = AsyncMock()
    acquire = AsyncMock(return_value=rag)
    if failure == "initialization":
        acquire.side_effect = RuntimeError("model unavailable")
    elif failure == "indexing":
        rag.save_document.side_effect = RuntimeError("index unavailable")
    settings = get_settings().model_copy(update={"files_path": str(tmp_path)})
    result = await BookService(repo, settings, acquire).add_book("example.pdf", pdf.getvalue())

    repo.add_book.assert_awaited_once()
    assert result.id == 7
    assert result.indexed == (failure is None)
    assert result.page_count == 1
    assert Path(result.file_location).read_bytes() == pdf.getvalue()
