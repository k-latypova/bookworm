"""Resource lifetime and isolation for uploads and questions."""

import asyncio
import threading
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from src import dependencies as deps
from src.agents import langchain_rag_service as rag
from src.db.models import Book
from src.main import app
from src.errors import SearchUnavailableError
from src.rag_resources import RAGResources
from src.settings import Settings


@pytest.fixture
def resources(tmp_path):
    settings = deps.get_settings().model_copy(update={
        "files_path": str(tmp_path), "COHERE_API_KEY": "test", "ANTHROPIC_API_KEY": "test",
    })
    now = datetime.now(timezone.utc)
    book = Book(id=15, title="Example", file_location="example.pdf", created_at=now, updated_at=now)

    async def save(messages):
        for i, message in enumerate(messages, 1):
            message.id = i
            message.created_at = now
        return messages

    with (
        patch.dict(app.dependency_overrides, {deps.get_settings: lambda: settings}),
        patch.object(deps.BooksRepository, "get_book", return_value=book),
        patch.object(deps.BooksRepository, "get_books", return_value=[book]),
        patch.object(deps.BooksRepository, "get_total_number_of_books", return_value=1),
        patch.object(deps.BooksRepository, "update_book", return_value=book),
        patch.object(deps.BooksRepository, "add_book", return_value=book),
        patch.object(deps.MessagesRepository, "add_messages", side_effect=save),
        patch.object(deps.MessagesRepository, "get_recent_messages_by_book", return_value=[]),
        patch.object(deps.MessagesRepository, "get_total_number_of_messages_for_book", return_value=0),
        patch.object(deps, "HuggingFaceEmbeddings") as embed,
        patch.object(deps.chromadb, "HttpClient"),
        patch.object(deps.chromadb, "PersistentClient"),
        patch.object(deps, "Chroma") as chroma,
        patch.object(rag, "SingleAttemptCohereClient") as cohere,
        patch.object(rag, "CohereRerank") as reranker,
        patch.object(rag, "AppChatAnthropic", wraps=rag.AppChatAnthropic) as llm,
        patch("langchain_anthropic.ChatAnthropic.ainvoke", new_callable=AsyncMock) as answer,
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        answer.return_value = AIMessage(content="answer")
        assert client.get("/openapi.json").status_code == 200
        assert not any(c.called for c in (embed, chroma, cohere, llm))
        yield client, embed, chroma, cohere, reranker, llm


@pytest.mark.parametrize("method,path", [
    ("GET", "/books/"), ("GET", "/books/15"), ("PATCH", "/books/15"),
])
@pytest.mark.parametrize("offline", [False, True])
def test_metadata_independent_of_rag(resources, method, path, offline):
    client, embed, chroma, *_ = resources
    if offline:
        chroma.side_effect = ValueError("Chroma offline")
    response = client.request(method, path, json={"title": "New"} if method == "PATCH" else None)
    assert response.status_code == 200
    embed.assert_not_called()
    chroma.assert_not_called()


def test_history_and_validation_without_chroma(resources):
    client, embed, chroma, *_ = resources
    chroma.side_effect = ValueError("Chroma offline")
    assert client.get("/messages?book_id=15").status_code == 200
    assert client.post("/messages", json={"book_id": 15, "text": " "}).status_code == 422
    embed.assert_not_called()
    chroma.assert_not_called()


def test_upload_skips_ai_providers(resources):
    client, embed, chroma, cohere, _, llm = resources
    with patch.object(rag.LangchainRAGService, "load_document", return_value=[Document(page_content="example")]):
        chroma.return_value.aadd_documents = AsyncMock()
        response = client.post("/books/upload", files={"file": ("sample.html", b"<p>example</p>")})
    assert response.status_code == 200
    embed.assert_called_once()
    chroma.return_value.aadd_documents.assert_awaited_once()
    cohere.assert_not_called()
    llm.assert_not_called()


@pytest.mark.parametrize("found,selected,status", [(False, False, 409), (True, False, 409), (True, True, 200)])
def test_question_initializes_only_required_clients(resources, found, selected, status):
    client, embed, chroma, cohere, reranker, llm = resources
    docs = [Document(page_content="example")]
    chroma.return_value.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs if found else [])
    reranker.return_value.acompress_documents = AsyncMock(return_value=docs if selected else [])
    response = client.post("/messages", json={"book_id": 15, "text": "question"})
    assert response.status_code == status
    embed.assert_called_once()
    chroma.assert_called_once()
    assert cohere.call_count == int(found)
    assert llm.call_count == int(selected)


def test_upload_and_questions_share_resources(resources):
    client, embed, chroma, cohere, reranker, llm = resources
    store = chroma.return_value
    docs = [Document(page_content="sample")]
    store.aadd_documents = AsyncMock()
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    reranker.return_value.acompress_documents = AsyncMock(return_value=docs)
    with patch.object(rag.LangchainRAGService, "load_document", return_value=docs):
        assert client.post("/books/upload", files={"file": ("sample.html", b"<p>sample</p>")}).status_code == 200
    for book_id in (15, 16):
        matching = [Document(page_content="sample", metadata={"book_id": book_id})]
        store.as_retriever.return_value.ainvoke.return_value = matching
        reranker.return_value.acompress_documents.return_value = matching
        response = client.post("/messages", json={"book_id": book_id, "text": "Question?"})
        assert response.status_code == 200
        assert store.as_retriever.call_args.kwargs["search_kwargs"]["filter"] == {"book_id": book_id}
    for constructor in (embed, chroma, cohere, llm):
        constructor.assert_called_once()


def test_retry_chroma_without_reloading_model(resources):
    client, embed, chroma, *_ = resources
    store = chroma.return_value
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=[])
    chroma.side_effect = [ValueError("offline"), store]
    question = {"book_id": 15, "text": "Question?"}
    assert client.post("/messages", json=question).status_code == 503
    assert client.post("/messages", json=question).status_code == 409
    assert chroma.call_count == 2
    embed.assert_called_once()


@pytest.mark.asyncio
async def test_cancellation_and_timeout_leave_shared_initialization_running():
    resources = RAGResources()
    settings = deps.get_settings().model_copy(update={"rag_init_timeout_seconds": 5})
    started = threading.Event()
    release = threading.Event()
    service = AsyncMock()

    def build(settings, owner):
        started.set()
        assert release.wait(5)
        return service

    factory = MagicMock(side_effect=build)
    first = asyncio.create_task(resources.get(factory, settings))
    try:
        assert await asyncio.to_thread(started.wait, 3)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        short = settings.model_copy(update={"rag_init_timeout_seconds": 0.01})
        with pytest.raises(SearchUnavailableError):
            await resources.get(factory, short)
    finally:
        release.set()
    assert await resources.get(factory, settings) is service
    factory.assert_called_once()
    await resources.aclose()
    await resources.aclose()
    service.aclose.assert_awaited_once()
    with pytest.raises(SearchUnavailableError):
        await resources.get(factory, settings)


@pytest.mark.asyncio
async def test_shutdown_closes_owned_clients_across_lifespans():
    settings = Settings(_env_file=None, chroma_host="localhost", COHERE_API_KEY="test",
                        ANTHROPIC_API_KEY="test")
    previous = None
    for _ in range(2):
        client = MagicMock()
        with (
            patch.object(deps.chromadb, "HttpClient", return_value=client),
            patch.object(deps, "HuggingFaceEmbeddings"),
            patch.object(deps, "Chroma"),
        ):
            async with app.router.lifespan_context(app):
                owner = app.state.rag_resources
                assert owner is not previous
                previous = owner
                service = await owner.get(deps.RAGServiceFactory.create_langchain, settings)
                assert service.reranker.client
                transport = service._cohere_transport
                sdk = service.llm._async_client
                assert not sdk.is_closed() and not transport.is_closed
            assert sdk.is_closed() and transport.is_closed
            client.close.assert_called_once()
            assert owner.embedding is None


@pytest.mark.asyncio
async def test_concurrent_questions_share_clients_but_keep_context_separate():
    settings = Settings(_env_file=None, chroma_host="localhost", COHERE_API_KEY="test",
                        ANTHROPIC_API_KEY="test")
    owner = RAGResources()
    barrier = asyncio.Barrier(2)
    store = MagicMock()

    def retriever(search_kwargs):
        book_id = search_kwargs["filter"]["book_id"]

        async def search(question):
            await asyncio.wait_for(barrier.wait(), 5)
            return [Document(page_content=f"passage {book_id}")]

        return MagicMock(ainvoke=search)

    store.as_retriever.side_effect = retriever

    async def generate(self, prompt, *args, **kwargs):
        return AIMessage(content=prompt.to_string())

    async def ask(book_id):
        service = await owner.get(deps.RAGServiceFactory.create_langchain, settings)
        return await service.query(f"question {book_id}", book_id)

    try:
        with (
            patch.object(deps.chromadb, "HttpClient"),
            patch.object(deps, "HuggingFaceEmbeddings") as embed,
            patch.object(deps, "Chroma", return_value=store) as chroma,
            patch.object(rag.SingleAttemptCohereClient, "rerank") as rerank,
            patch.object(rag.ChatAnthropic, "ainvoke", generate),
        ):
            rerank.return_value.results = [MagicMock(index=0, relevance_score=1.0)]
            answers = await asyncio.gather(ask(15), ask(16))
            embed.assert_called_once()
            chroma.assert_called_once()
            assert rerank.call_count == 2
            for book_id, answer in zip((15, 16), answers):
                assert f"passage {book_id}" in answer and f"question {book_id}" in answer
                assert f"passage {31 - book_id}" not in answer
    finally:
        await owner.aclose()


@pytest.mark.asyncio
async def test_shutdown_during_initialization_rejects_waiters_and_closes_once():
    owner = RAGResources()
    settings = Settings(_env_file=None, rag_init_timeout_seconds=10)
    started = threading.Event()
    release = threading.Event()
    service = AsyncMock()
    client = MagicMock()

    def build(settings, resources):
        started.set()
        assert release.wait(5)
        resources.embedding = object()
        resources.client = client
        return service

    factory = MagicMock(side_effect=build)
    waiter = asyncio.create_task(owner.get(factory, settings))
    try:
        assert await asyncio.to_thread(started.wait, 3)
        shutdown = asyncio.create_task(owner.aclose())
        await asyncio.sleep(0)
        assert not shutdown.done()
        with pytest.raises(SearchUnavailableError):
            await owner.get(factory, settings)
        shutdown.cancel()
        with pytest.raises(asyncio.CancelledError):
            await shutdown
    finally:
        release.set()
        await owner.aclose()

    with pytest.raises(SearchUnavailableError):
        await waiter
    factory.assert_called_once()
    service.aclose.assert_awaited_once()
    client.close.assert_called_once()
    assert owner.embedding is None
    assert owner.client is None


@pytest.mark.asyncio
async def test_failed_construction_closes_partial_client_and_retries():
    owner = RAGResources()
    settings = Settings(_env_file=None, chroma_host="localhost")
    failed, healthy = MagicMock(), MagicMock()
    with (
        patch.object(deps.chromadb, "HttpClient", side_effect=[failed, healthy]),
        patch.object(deps, "HuggingFaceEmbeddings") as embed,
        patch.object(deps, "Chroma", side_effect=[ValueError("offline"), MagicMock()]),
    ):
        try:
            with pytest.raises(SearchUnavailableError):
                await owner.get(deps.RAGServiceFactory.create_langchain, settings)
            failed.close.assert_called_once()
            assert owner.client is None
            service = await owner.get(deps.RAGServiceFactory.create_langchain, settings)
            assert service.embedding_model is owner.embedding
            assert owner.client is healthy
            embed.assert_called_once()
            assert "llm" not in vars(service)
            assert "reranker" not in vars(service)
        finally:
            await owner.aclose()
        healthy.close.assert_called_once()
        failed.close.assert_called_once()
        assert "llm" not in vars(service)
        assert "reranker" not in vars(service)
