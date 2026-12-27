import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pymupdf
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
from src.services.models import ConversationMessage, MessageAuthor
from src.settings import Settings


@pytest.mark.asyncio
async def test_haiku_answers_from_reranked_passages(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    settings = Settings(_env_file=None, ANTHROPIC_API_KEY="test-key")
    store = MagicMock()
    docs = [Document(page_content="The ship is blue.")]
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    rerank = AsyncMock(return_value=docs)
    service = LangchainRAGService(LangchainRAGConfig(), store, None, settings)
    service.reranker = MagicMock(acompress_documents=rerank)
    assert service.llm.max_retries == 0
    assert service.llm.model == "claude-haiku-5-5"
    with patch.object(type(service.llm), "ainvoke", new_callable=AsyncMock) as generate:
        generate.return_value = AIMessage(content="Blue.")
        assert await service.query("What color?", 7) == "Blue."
    assert generate.await_count == 1
    rerank.assert_awaited_once_with(docs, "What color?")
    prompt_value = generate.await_args.args[0]
    assert [message.type for message in prompt_value.to_messages()] == ["system", "human"]
    prompt = prompt_value.to_string()
    assert "Conversation history (JSON):\n[]" in prompt
    assert "The ship is blue." in prompt
    assert "What color?" in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("question,rewritten,chapter", [
    ("What are its limitations?", "What are the limitations of attention in chapter 3?", 3),
    ("Explain chapter 4 instead", "Explain attention in chapter 3", 4),
    ("What is replication?", "What is replication?", None),
])
async def test_history_rewrites_search_and_preserves_explicit_scope(question, rewritten, chapter):
    history = [
        ConversationMessage(author=MessageAuthor.USER, text="Explain attention in chapter 3."),
        ConversationMessage(author=MessageAuthor.CHAT, text="Attention assigns weights."),
    ]
    docs = [Document(page_content="A selected passage.", metadata={"book_id": 7})]
    store = MagicMock()
    search = AsyncMock(side_effect=[[], [], docs] if chapter is not None else [docs])
    store.as_retriever.return_value.ainvoke = search
    rerank = AsyncMock(return_value=docs)
    service = LangchainRAGService(
        LangchainRAGConfig(), store, None, Settings(_env_file=None, ANTHROPIC_API_KEY="test-key")
    )
    service.reranker = MagicMock(acompress_documents=rerank)
    with patch.object(type(service.llm), "ainvoke", new_callable=AsyncMock) as generate:
        generate.side_effect = [AIMessage(content=f" {rewritten} "), AIMessage(content="Answer.")]
        assert await service.query(question, 7, history=history) == "Answer."
    assert generate.await_count == 2
    rewrite_prompt, generation_prompt = [call.args[0].to_string() for call in generate.await_args_list]
    assert all(message.text in rewrite_prompt for message in history)
    assert question in rewrite_prompt and question in generation_prompt
    generation_messages = generate.await_args_list[1].args[0].to_messages()
    assert [message.type for message in generation_messages] == ["system", "human"]
    system, human = [message.content for message in generation_messages]
    assert "retrieved book passages as evidence" in system
    assert "Previous answers may contain mistakes" in system
    assert "If the passages do not support the answer, explain what is missing" in system
    encoded_history = human.split("Conversation history (JSON):\n", 1)[1].split(
        "\n\nRetrieved book passages:", 1
    )[0]
    assert json.loads(encoded_history) == [
        message.model_dump(mode="json") for message in history
    ]
    assert "A selected passage." in human
    assert f"Current question:\n{question}" in human
    assert f"Interpreted search query:\n{rewritten}" in human
    assert generate.await_args_list[0].kwargs["max_tokens"] == 256
    assert "max_tokens" not in generate.await_args_list[1].kwargs
    assert all(call.args == (rewritten,) for call in search.await_args_list)
    rerank.assert_awaited_once_with(docs, rewritten)
    options = [call.kwargs["search_kwargs"] for call in store.as_retriever.call_args_list]
    if chapter is not None:
        assert options[0]["filter"] == {"$and": [{"book_id": 7}, {"chapter_number": chapter}]}
        assert options[1]["filter"] == {"book_id": 7}
        assert options[1]["where_document"]["$regex"].endswith(rf"{chapter}\b")
    assert options[-1]["filter"] == {"book_id": 7}


@pytest.mark.asyncio
async def test_shared_rag_keeps_generation_history_local_to_each_request():
    store = MagicMock()
    barrier = asyncio.Barrier(2)
    prompts = {}

    def retriever(search_kwargs):
        book_id = search_kwargs["filter"]["book_id"]
        return MagicMock(ainvoke=AsyncMock(return_value=[
            Document(page_content=f"passage {book_id}", metadata={"book_id": book_id})
        ]))

    async def rerank(docs, query):
        return docs

    async def generate(self, prompt, *args, **kwargs):
        system, human = [message.content for message in prompt.to_messages()]
        if "Rewrite the latest" in system:
            return AIMessage(content="A standalone question")
        book_id = 15 if "passage 15" in human else 16
        await asyncio.wait_for(barrier.wait(), timeout=5)
        prompts[book_id] = human
        return AIMessage(content=f"answer {book_id}")

    store.as_retriever.side_effect = retriever
    service = LangchainRAGService(
        LangchainRAGConfig(), store, None, Settings(_env_file=None, ANTHROPIC_API_KEY="test-key")
    )
    service.reranker = MagicMock(acompress_documents=rerank)
    with patch.object(type(service.llm), "ainvoke", generate):
        answers = await asyncio.gather(*[
            service.query(
                f"question {book_id}", book_id,
                history=[ConversationMessage(author=MessageAuthor.USER, text=f"history {book_id}")],
            )
            for book_id in (15, 16)
        ])
    assert answers == ["answer 15", "answer 16"]
    for book_id, prompt in prompts.items():
        assert f"history {book_id}" in prompt and f"question {book_id}" in prompt
        assert f"history {31 - book_id}" not in prompt
        assert f"passage {31 - book_id}" not in prompt

@pytest.mark.asyncio
@pytest.mark.parametrize("empty_search", [True, False])
async def test_empty_context_skips_generation(empty_search):
    from src.errors import NoBookContextError

    store = MagicMock()
    docs = [] if empty_search else [Document(page_content="A passage")]
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    rerank = AsyncMock(return_value=[])
    service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    service.reranker = MagicMock(acompress_documents=rerank)
    with pytest.raises(NoBookContextError, match="book 15"):
        await service.query("First chapter?", 15)
    assert rerank.await_count == int(not empty_search)
    assert "llm" not in vars(service)

@pytest.mark.asyncio
async def test_first_chapter_legacy_index_keeps_book_filter():
    from src.errors import NoBookContextError

    store = MagicMock()
    rerank = AsyncMock(return_value=[])
    passage = Document(page_content="From chapter 'Chapter 1. Introduction'")
    store.as_retriever.return_value.ainvoke = AsyncMock(side_effect=[[], [passage]])
    service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    service.reranker = MagicMock(acompress_documents=rerank)
    with pytest.raises(NoBookContextError):
        await service.query("What is the main idea of the first chapter?", 15)
    options = store.as_retriever.call_args.kwargs["search_kwargs"]
    assert options["filter"] == {"book_id": 15}
    assert options["where_document"]["$regex"].endswith(r"1\b")


@pytest.mark.asyncio
@pytest.mark.parametrize("with_outline", [False, True])
async def test_index_pdf_with_unassigned_passages(tmp_path, with_outline):
    path = tmp_path / "example.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Cover page")
        pdf.new_page().insert_text((72, 72), "Chapter 1\nUseful content")
        if with_outline:
            pdf.set_toc([[1, "Chapter 1", 2]])
        pdf.save(str(path))

    store = MagicMock()
    store.aadd_documents = AsyncMock()
    service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    await service.save_document(str(path), 7)
    docs = store.aadd_documents.await_args.args[0]
    assert [doc.metadata["page"] for doc in docs] == [0, 1]
    assert all(doc.metadata["book_id"] == 7 for doc in docs)
    assert docs[0].metadata["raw_text"].strip() == "Cover page"
    assert docs[0].page_content.startswith("From this book:")
    outline_keys = {"chapter_path", "chapter_number", "chapter_title", "section_number", "section_title"}
    assert not outline_keys.intersection(docs[0].metadata)
    if with_outline:
        assert docs[1].metadata["chapter_path"] == ["Chapter 1"]
        assert docs[1].metadata["chapter_title"] == "Chapter 1"
        assert docs[1].page_content.startswith("From chapter 'Chapter 1':")
    else:
        assert not outline_keys.intersection(docs[1].metadata)
        assert docs[1].page_content.startswith("From this book:")


@pytest.mark.asyncio
async def test_chapter_query_falls_back_to_unassigned_passages():
    store = MagicMock()
    passage = Document(page_content="From this book:\n\nUseful text", metadata={"book_id": 7})
    search = AsyncMock(side_effect=[[], [], [passage]])
    store.as_retriever.return_value.ainvoke = search
    service = LangchainRAGService(LangchainRAGConfig(), store, None, Settings(_env_file=None))
    assert await service._retrieve("What is chapter 1 about?", 7) == [passage]
    options = [call.kwargs["search_kwargs"] for call in store.as_retriever.call_args_list]
    assert options[0]["filter"] == {"$and": [{"book_id": 7}, {"chapter_number": 1}]}
    assert options[1]["filter"] == {"book_id": 7}
    assert options[2]["filter"] == {"book_id": 7}
    assert "where_document" not in options[2]
