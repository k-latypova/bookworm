import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest
from cohere.core.api_error import ApiError
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
from src.dependencies import get_db
from src.db.models import Message
from src.errors import BookNotFoundError, ProviderTimeoutError, SearchUnavailableError
from src.main import app
from src.settings import Settings


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = lambda: MagicMock()
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db)


@pytest.mark.parametrize("stage,status", [
    ("invalid", 422), ("missing", 404), ("connect", 503), ("search", 503),
    ("empty_search", 409), ("cohere", 502), ("cohere_timeout", 504),
    ("anthropic", 502), ("anthropic_timeout", 504), ("blank_answer", 502),
    ("rewrite_error", 502), ("rewrite_timeout", 504), ("blank_rewrite", 502),
    ("save", 500),
])
def test_failure_stops_pipeline(client, stage, status, caplog):
    docs = [Document(page_content="private passage")]
    store = MagicMock()
    search = AsyncMock(return_value=docs)
    store.as_retriever.return_value.ainvoke = search
    settings = Settings(_env_file=None, ANTHROPIC_API_KEY="fake", COHERE_API_KEY="fake")
    rag = LangchainRAGService(LangchainRAGConfig(), store, None, settings)
    rerank = AsyncMock(return_value=docs)
    rag.reranker = MagicMock(acompress_documents=rerank)
    request = httpx.Request("POST", "https://example.org")
    with (
        patch("src.dependencies.BooksRepository.get_book") as lookup,
        patch("src.dependencies.MessagesRepository.add_messages") as save,
        patch("src.dependencies.MessagesRepository.get_recent_messages_by_book", return_value=[]) as history,
        patch("src.dependencies.HuggingFaceEmbeddings") as embed,
        patch("src.dependencies.chromadb.HttpClient"),
        patch("src.dependencies.chromadb.PersistentClient"),
        patch("src.dependencies.Chroma", return_value=store) as chroma,
        patch("src.agents.langchain_rag_service.LangchainRAGService", return_value=rag),
        patch.object(type(rag.llm), "ainvoke", new_callable=AsyncMock) as generate,
    ):
        if stage == "missing":
            lookup.side_effect = BookNotFoundError("missing")
        elif stage == "connect":
            chroma.side_effect = ValueError("private diagnostic")
        elif stage == "search":
            search.side_effect = httpx.ConnectError("private diagnostic")
        elif stage == "empty_search":
            search.return_value = []
        elif stage == "cohere":
            rerank.side_effect = ApiError(status_code=500, body="private diagnostic")
        elif stage == "cohere_timeout":
            rerank.side_effect = httpx.ReadTimeout("private diagnostic")
        elif stage == "anthropic":
            generate.side_effect = anthropic.APIConnectionError(request=request)
        elif stage == "anthropic_timeout":
            generate.side_effect = anthropic.APITimeoutError(request=request)
        elif stage == "blank_answer":
            generate.return_value = AIMessage(content="  ")
        elif stage in {"rewrite_error", "rewrite_timeout", "blank_rewrite"}:
            history.return_value = [Message(book_id=15, author="user", text="private history")]
            if stage == "rewrite_error":
                generate.side_effect = anthropic.APIConnectionError(request=request)
            elif stage == "rewrite_timeout":
                generate.side_effect = anthropic.APITimeoutError(request=request)
            else:
                generate.return_value = AIMessage(content="  ")
        elif stage == "save":
            generate.return_value = AIMessage(content="private answer")
            save.side_effect = RuntimeError("private diagnostic")
        payload = {"book_id": 15, "text": " " if stage == "invalid" else "question"}
        result = client.post("/messages", json=payload)
        assert result.status_code == status, result.text
        assert result.headers["X-Request-ID"]
        assert "private" not in result.text
        assert "private" not in caplog.text
        records = [json.loads(r.getMessage()) for r in caplog.records if r.name == "bookworm.messages"]
        final, = [e for e in records if e["event"] == "request_finished"]
        assert final["request_id"] == result.headers["X-Request-ID"]
        assert final["status_code"] == status
        assert final["error_type"]
        assert final["failed_stage"] == {
            "invalid": "validation", "missing": "book_lookup", "connect": "rag_init",
            "search": "retrieval", "empty_search": "retrieval", "cohere": "reranking",
            "cohere_timeout": "reranking", "anthropic": "generation",
            "anthropic_timeout": "generation", "blank_answer": "generation", "save": "persistence",
            "rewrite_error": "query_rewrite", "rewrite_timeout": "query_rewrite",
            "blank_rewrite": "query_rewrite",
        }[stage]
        if stage.endswith("_timeout"):
            assert final["provider"] == ("anthropic" if stage == "rewrite_timeout" else stage.removesuffix("_timeout"))
        if stage in {"rewrite_error", "rewrite_timeout", "blank_rewrite"}:
            search.assert_not_awaited()
        if stage != "save":
            assert final["persistence"] == "skipped"
        assert embed.call_count == int(stage not in {"invalid", "missing"})
        assert rerank.await_count == int(stage in {
            "cohere", "cohere_timeout", "anthropic", "anthropic_timeout", "blank_answer", "save"
        })
        assert generate.await_count == int(stage in {
            "anthropic", "anthropic_timeout", "blank_answer", "save",
            "rewrite_error", "rewrite_timeout", "blank_rewrite",
        })
        assert save.await_count == int(stage == "save")


def test_history_does_not_initialize_rag(client):
    with (
        patch("src.dependencies.MessagesRepository.get_total_number_of_messages_for_book", return_value=0),
        patch("src.dependencies.RAGServiceFactory.create_langchain") as factory,
    ):
        result = client.get("/messages", params={"book_id": 15})
        assert result.status_code == 200
        assert result.json()["items"] == []
        factory.assert_not_called()


def test_cohere_disables_retries():
    settings = Settings(_env_file=None, COHERE_API_KEY="fake")
    rag = LangchainRAGService(LangchainRAGConfig(), MagicMock(), None, settings)
    with patch("cohere.ClientV2.rerank") as call:
        rag.reranker.rerank(["passage"], "question")
        assert call.call_args.kwargs["request_options"] == {"max_retries": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["search", "cohere", "anthropic"])
async def test_deadlines_cancel_waiting(stage):
    settings = Settings(
        _env_file=None, ANTHROPIC_API_KEY="fake",
        retrieval_timeout_seconds=0.01 if stage == "search" else 10,
        cohere_timeout_seconds=0.01 if stage == "cohere" else 10,
        anthropic_timeout_seconds=0.01,
    )
    rag = LangchainRAGService(LangchainRAGConfig(), MagicMock(), None, settings)
    docs = [Document(page_content="example")]

    async def hang(*args, **kwargs):
        await asyncio.sleep(5)

    rag._retrieve = hang if stage == "search" else AsyncMock(return_value=docs)
    rag.reranker = MagicMock()
    rag.reranker.acompress_documents = hang if stage == "cohere" else AsyncMock(return_value=docs)
    expected = SearchUnavailableError if stage == "search" else ProviderTimeoutError
    with patch.object(type(rag.llm), "ainvoke", hang), pytest.raises(expected):
        await rag.query("question", 15)
