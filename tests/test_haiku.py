from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
from src.settings import Settings


@pytest.mark.asyncio
async def test_haiku_answers_from_reranked_passages(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    settings = Settings(_env_file=None, ANTHROPIC_API_KEY="test-key")
    store = MagicMock()
    docs = [Document(page_content="The ship is blue.")]
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    with patch("src.agents.langchain_rag_service.CohereRerank") as reranker:
        rerank = AsyncMock(return_value=docs)
        reranker.return_value.acompress_documents = rerank
        service = LangchainRAGService(LangchainRAGConfig(), store, None, settings)
    assert service.llm.model == "claude-haiku-5-5"
    with patch.object(type(service.llm), "ainvoke", new_callable=AsyncMock) as generate:
        generate.return_value = AIMessage(content="Blue.")
        assert await service.query("What color?", 7) == "Blue."
    rerank.assert_awaited_once_with(docs, "What color?")
    prompt = generate.await_args.args[0].to_string()
    assert "The ship is blue." in prompt
    assert "What color?" in prompt

@pytest.mark.asyncio
@pytest.mark.parametrize("empty_search", [True, False])
async def test_empty_context_skips_generation(empty_search):
    from src.errors import NoBookContextError

    store = MagicMock()
    docs = [] if empty_search else [Document(page_content="A passage")]
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    with patch("src.agents.langchain_rag_service.CohereRerank") as reranker:
        rerank = AsyncMock(return_value=[])
        reranker.return_value.acompress_documents = rerank
        service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    with pytest.raises(NoBookContextError, match="book 15"):
        await service.query("First chapter?", 15)
    assert rerank.await_count == int(not empty_search)
    assert "llm" not in vars(service)

@pytest.mark.asyncio
async def test_first_chapter_legacy_index_keeps_book_filter():
    from src.errors import NoBookContextError

    store = MagicMock()
    passage = Document(page_content="From chapter 'Chapter 1. Introduction'")
    store.as_retriever.return_value.ainvoke = AsyncMock(side_effect=[[], [passage]])
    with patch("src.agents.langchain_rag_service.CohereRerank") as reranker:
        reranker.return_value.acompress_documents = AsyncMock(return_value=[])
        service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    with pytest.raises(NoBookContextError):
        await service.query("What is the main idea of the first chapter?", 15)
    options = store.as_retriever.call_args.kwargs["search_kwargs"]
    assert options["filter"] == {"book_id": 15}
    assert options["where_document"]["$regex"].endswith(r"1\b")
