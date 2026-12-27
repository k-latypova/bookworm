import asyncio
import json
import threading
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
from src.db.message_repository import MessagesRepository
from src.dependencies import get_messages_service
from src.main import app
from src.errors import SearchUnavailableError
from src.message_logging import current_trace, stage, trace_request
from src.rag_resources import RAGResources
from src.services.messages_service import MessagesService
from src.settings import Settings


def events(caplog, response):
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == "bookworm.messages"]
    return [r for r in records if r["request_id"] == response.headers["X-Request-ID"]]


@pytest.mark.asyncio
async def test_resource_access_is_local_to_each_request(caplog):
    owner = RAGResources()
    started = threading.Event()
    release = threading.Event()
    ids = {}

    def build(settings, resources):
        started.set()
        assert release.wait(5)
        return AsyncMock()

    async def acquire(name, timeout=5):
        with trace_request() as trace:
            ids[name] = trace.request_id
            with stage("rag_init"):
                await owner.get(build, Settings(_env_file=None, rag_init_timeout_seconds=timeout))
            trace.finish(200)

    first = asyncio.create_task(acquire("first"))
    try:
        assert await asyncio.to_thread(started.wait, 3)
        with pytest.raises(SearchUnavailableError):
            await acquire("second", 0.01)
    finally:
        release.set()
        await first
    await acquire("third")
    await owner.aclose()

    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == "bookworm.messages"]
    init = {r["request_id"]: r for r in records if r.get("stage") == "rag_init"}
    assert init[ids["first"]]["resource_access"] == "initialize"
    assert init[ids["second"]]["resource_access"] == "wait"
    assert init[ids["second"]]["error_type"] == "SearchUnavailableError"
    assert init[ids["third"]]["resource_access"] == "reuse"
    assert all("resource_access" not in r for r in records if r["event"] == "request_finished")


@pytest.mark.asyncio
async def test_concurrent_traces_and_persistence(caplog):
    # A barrier ensures the three requests overlap before the first search.
    barrier = asyncio.Barrier(3)
    docs = [Document(page_content="secret excerpt")] * 2

    def service():
        session = AsyncMock(spec=AsyncSession)
        session.scalars.return_value = MagicMock()
        session.scalars.return_value.all.return_value = []
        store = MagicMock()
        store.as_retriever.return_value.ainvoke = AsyncMock(side_effect=[[], [], docs])
        settings = Settings(_env_file=None, ANTHROPIC_API_KEY="secret token")
        rag = LangchainRAGService(LangchainRAGConfig(), store, None, settings)
        rag.reranker = MagicMock(acompress_documents=AsyncMock(return_value=docs[:1]))

        def assign_ids(rows):
            for i, row in enumerate(rows):
                row.id = i + 1
                row.created_at = datetime.now(timezone.utc)

        session.add_all.side_effect = assign_ids

        async def lookup(book_id):
            if book_id == 2:
                session.flush.side_effect = RuntimeError("secret SQL parameters")
            if book_id == 3:
                session.commit.side_effect = RuntimeError("secret database error")
            await asyncio.wait_for(barrier.wait(), timeout=10)

        books = AsyncMock()
        books.get_book.side_effect = lookup
        return MessagesService(MessagesRepository(session), books, AsyncMock(return_value=rag))

    app.dependency_overrides[get_messages_service] = service
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            with patch("langchain_anthropic.ChatAnthropic.ainvoke", new_callable=AsyncMock) as generate:
                generate.return_value = AIMessage(content="secret answer")
                responses = await asyncio.gather(*[
                    client.post("/messages", headers={"Authorization": "Bearer secret header"},
                                json={"book_id": i, "text": "first chapter secret question"})
                    for i in (1, 2, 3)
                ])
    finally:
        app.dependency_overrides.pop(get_messages_service)
    assert current_trace.get() is None
    assert [r.status_code for r in responses] == [200, 500, 500]
    assert len({r.headers["X-Request-ID"] for r in responses}) == 3
    assert "secret" not in caplog.text
    for book, response in enumerate(responses, 1):
        log = events(caplog, response)
        assert all(e["book_id"] == book and e["duration_ms"] >= 0 for e in log)
        assert [e.get("stage") for e in log[:-1]] == [
            "book_lookup", "history_lookup", "rag_init", "search_attempt", "search_attempt",
            "search_attempt", "retrieval", "reranking", "generation", "persistence",
        ]
        assert [(e["scope"], e["result_count"]) for e in log[3:6]] == [
            ("chapter_number", 0), ("chapter_prefix", 0), ("book", 2)
        ]
        assert log[1]["result_count"] == 0
        assert (log[7]["input_count"], log[7]["result_count"]) == (2, 1)
        final = log[-1]
        assert final["event"] == "request_finished"
        assert final["status_code"] == response.status_code
        assert final["persistence"] == {1: "committed", 2: "rolled_back", 3: "unknown"}[book]
        assert final["failed_stage"] == (None if book == 1 else "persistence")
        assert final["error_type"] == (None if book == 1 else "RuntimeError")
