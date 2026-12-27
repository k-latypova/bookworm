import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.db.book_repository import BooksRepository
from src.db.models import Book
from src.dependencies import get_book_service
from src.main import app
from src.services.books_service import BookService
from src.settings import get_settings


@pytest.fixture
def library():
    now = datetime.now(timezone.utc)
    books = [
        Book(id=i, title="Example", file_location="example.pdf", created_at=now, updated_at=now)
        for i in range(1, 24)
    ]
    repo = AsyncMock(spec=BooksRepository)
    repo.get_total_number_of_books.return_value = len(books)

    async def get_books(limit, offset):
        return books[offset:offset + limit]

    repo.get_books.side_effect = get_books
    service = BookService(repo, get_settings())
    with patch.dict(app.dependency_overrides, {get_book_service: lambda: service}), TestClient(app) as client:
        yield client, repo


@pytest.mark.parametrize("params,page,size,ids", [
    ({}, 1, 10, list(range(1, 11))),
    ({"page": 2, "page_size": 5}, 2, 5, list(range(6, 11))),
    ({"page": 5, "page_size": 5}, 5, 5, [21, 22, 23]),
    ({"page": 6, "page_size": 5}, 6, 5, []),
])
def test_book_pages(library, params, page, size, ids):
    client, repo = library
    response = client.get("/books/", params=params)
    assert response.status_code == 200
    data = response.json()
    assert [b["id"] for b in data["items"]] == ids
    assert {k: data[k] for k in ("page", "page_size", "total_items", "pages_num")} == {
        "page": page, "page_size": size, "total_items": 23, "pages_num": (23 + size - 1) // size
    }
    repo.get_books.assert_awaited_once_with(size, (page - 1) * size)


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page": -1}, {"page": "abc"},
    {"page_size": 0}, {"page_size": -1}, {"page_size": "1.5"},
])
def test_invalid_pagination(library, params):
    client, repo = library
    assert client.get("/books/", params=params).status_code == 422
    repo.get_books.assert_not_awaited()
    repo.get_total_number_of_books.assert_not_awaited()


def test_empty_library(library):
    client, repo = library
    repo.get_total_number_of_books.return_value = 0
    repo.get_books.side_effect = None
    repo.get_books.return_value = []
    assert client.get("/books/").json() == {
        "items": [], "page": 1, "page_size": 10, "total_items": 0, "pages_num": 0,
    }


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Needs PostgreSQL")
@pytest.mark.asyncio
async def test_pagination_with_postgres_and_duplicate_titles():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET search_path TO pg_temp"))
            await conn.execute(text("CREATE TEMP TABLE books (LIKE public.books INCLUDING DEFAULTS)"))
            await conn.execute(text("""
                INSERT INTO books (id, title, file_location, created_at, updated_at)
                VALUES (5, 'B', 'sample.pdf', now(), now()),
                       (3, 'A', 'sample.pdf', now(), now()),
                       (1, 'A', 'sample.pdf', now(), now()),
                       (2, 'A', 'sample.pdf', now(), now()),
                       (4, 'B', 'sample.pdf', now(), now())
            """))
            async with AsyncSession(conn) as session:
                service = BookService(BooksRepository(session), get_settings())
                with patch.dict(app.dependency_overrides, {get_book_service: lambda: service}):
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                        ids = []
                        for page in (1, 2, 3):
                            response = await client.get("/books/", params={"page": page, "page_size": 2})
                            assert response.status_code == 200
                            data = response.json()
                            assert data["total_items"] == 5 and data["pages_num"] == 3
                            ids.extend(b["id"] for b in data["items"])
                        assert ids == [1, 2, 3, 4, 5]
    finally:
        await engine.dispose()
