import importlib.util
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from langchain_core.documents import Document
from langchain_core.messages import AIMessage
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.agents.citations import build_sources, cited_answer
from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService
from src.db.message_repository import MessagesRepository
from src.services.messages_service import MessagesService
from src.services.models import MessageCreateModel, MessagesListQuery
from src.settings import Settings, get_settings


def test_sources_use_retrieved_metadata_and_keep_unknown_pages_unknown():
    docs = [
        Document(page_content="Enriched embedding text", metadata={
            "book_id": 7, "page": 0, "page_label": "iii", "raw_text": "Original passage.",
            "chapter_path": ["Chapter 1", "Section 1.2"],
        }),
        Document(page_content="Original passage.", metadata={"book_id": 7, "page": 0}),
        Document(page_content="Legacy text", metadata={"book_id": 7}),
        Document(page_content="Other book", metadata={"book_id": 8, "page": 4}),
    ]
    sources = build_sources(docs, 7)
    assert len(sources) == 2
    assert sources[0].passage == "Original passage."
    assert sources[0].page == 1 and sources[0].page_label == "iii"
    assert sources[0].chapter_title == "Chapter 1"
    assert sources[0].section_title == "Section 1.2"
    assert sources[1].page is None and sources[1].chapter_title is None
    answer = cited_answer("Supported [1]. Again [1]. Unknown [99].", sources)
    assert answer.citations == sources[:1]
    assert "[99]" not in answer.text
    assert cited_answer("Insufficient evidence.", sources).citations == []


@pytest.mark.asyncio
async def test_generation_returns_only_referenced_server_sources():
    docs = [
        Document(page_content="Enriched A", metadata={
            "book_id": 7, "page": 4, "raw_text": "Exact text A", "chapter_title": "Chapter A",
            "section_title": "Section A.1",
        }),
        Document(page_content="Exact text B", metadata={"book_id": 7, "page": 5}),
    ]
    store = MagicMock()
    store.as_retriever.return_value.ainvoke = AsyncMock(return_value=docs)
    service = LangchainRAGService(
        LangchainRAGConfig(), store, None, Settings(_env_file=None, ANTHROPIC_API_KEY="test")
    )
    service.reranker = MagicMock(acompress_documents=AsyncMock(return_value=docs))
    with patch.object(type(service.llm), "ainvoke", new_callable=AsyncMock) as generate:
        generate.return_value = AIMessage(content="A supported answer [1]. Invalid [55].")
        result = await service.query_with_citations("Question?", 7)
    assert result.text == "A supported answer [1]. Invalid ."
    assert len(result.citations) == 1
    assert result.citations[0].page == 5
    assert result.citations[0].passage == "Exact text A"
    assert result.citations[0].section_title == "Section A.1"
    prompt = generate.await_args.args[0].to_string()
    assert "Exact text A" in prompt and "Enriched A" not in prompt
    assert '"source_id": 1' in prompt
    assert "Cite supported claims inline" in prompt


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Needs PostgreSQL")
@pytest.mark.asyncio
async def test_citations_migration_and_history_round_trip():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET search_path TO pg_temp"))
            await conn.execute(text("""
                CREATE TEMP TABLE messages (
                    id serial PRIMARY KEY, book_id integer, text text NOT NULL,
                    author varchar(50) NOT NULL, created_at timestamptz, updated_at timestamptz,
                    page_num integer, chapter_num integer, highlight_start integer, highlight_end integer
                )
            """))
            await conn.execute(text("""
                INSERT INTO messages(book_id,text,author,created_at)
                VALUES(7,'Legacy answer','chat',now())
            """))
            spec = importlib.util.spec_from_file_location(
                "citation_migration", "alembic/versions/c38d6721f4ab_add_message_citations.py"
            )
            migration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(migration)

            def migrate(sync, direction):
                with Operations.context(MigrationContext.configure(sync)):
                    getattr(migration, direction)()

            await conn.run_sync(migrate, "upgrade")
            await conn.commit()
            sources = build_sources([Document(page_content="Evidence", metadata={"book_id": 7, "page": 2})], 7)
            rag = MagicMock()
            rag.query_with_citations = AsyncMock(return_value=cited_answer("Answer [1]", sources))
            async with AsyncSession(conn, expire_on_commit=False) as session:
                service = MessagesService(MessagesRepository(session), AsyncMock(), AsyncMock(return_value=rag))
                pair = await service.process_new_message(MessageCreateModel(book_id=7, text="Question"))
                assert pair[0].citations == []
                assert pair[1].citations == sources
            async with AsyncSession(conn, expire_on_commit=False) as session:
                service = MessagesService(MessagesRepository(session), AsyncMock(), AsyncMock())
                history = await service.get_messages(MessagesListQuery(book_id=7))
                assert history.items[0].citations == []
                assert history.items[-1].citations == sources
                assert history.items[-1].text == "Answer [1]"
            await conn.run_sync(migrate, "downgrade")
            assert await conn.scalar(text("select count(*) from messages")) == 3
    finally:
        await engine.dispose()
