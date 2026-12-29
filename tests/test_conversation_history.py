import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.db.message_repository import MessagesRepository
from src.db.models import Message
from src.services.messages_service import MessagesService
from src.services.models import MessageAuthor, MessageCreateModel, RAGAnswer
from src.settings import Settings, get_settings


@pytest.mark.asyncio
async def test_history_limits_preserve_original_messages():
    repo = AsyncMock(spec=MessagesRepository)
    original = "Привет, мир!"
    repo.get_recent_messages_by_book.return_value = [
        Message(book_id=15, author="user", text=original),
        Message(book_id=15, author="chat", text="Reply"),
    ]
    settings = Settings(_env_file=None, chat_history_max_messages=2, chat_history_max_chars_per_message=6)
    service = MessagesService(repo, AsyncMock(), AsyncMock(), settings)

    history = await service.get_recent_history(15)

    repo.get_recent_messages_by_book.assert_awaited_once_with(15, 2)
    assert [(item.author, item.text) for item in history] == [
        (MessageAuthor.USER, "Привет"), (MessageAuthor.CHAT, "Reply")
    ]
    assert repo.get_recent_messages_by_book.return_value[0].text == original


@pytest.mark.asyncio
async def test_disabled_history_skips_database():
    repo = AsyncMock(spec=MessagesRepository)
    service = MessagesService(repo, AsyncMock(), AsyncMock(), Settings(_env_file=None, chat_history_max_messages=0))
    assert await service.get_recent_history(15) == []
    repo.get_recent_messages_by_book.assert_not_awaited()


@pytest.mark.asyncio
async def test_followup_loads_history_before_rag_and_saves_original_question():
    repo = AsyncMock(spec=MessagesRepository)
    books = AsyncMock()
    rag = AsyncMock()
    rag.query_with_citations.return_value = RAGAnswer(text="New answer")
    repo.get_recent_messages_by_book.return_value = [
        Message(book_id=15, author="user", text="What is attention?"),
        Message(book_id=15, author="chat", text="Attention weights input."),
    ]

    async def create_rag():
        books.get_book.assert_awaited_once_with(15)
        repo.get_recent_messages_by_book.assert_awaited_once_with(15, 2)
        return rag

    async def save(messages):
        for i, message in enumerate(messages, 1):
            message.id = i
            message.created_at = datetime.now(timezone.utc)
        return messages

    repo.add_messages.side_effect = save
    settings = Settings(_env_file=None, chat_history_max_messages=2)
    service = MessagesService(repo, books, create_rag, settings)
    question = MessageCreateModel(book_id=15, text="What are its limitations?")
    response = await service.process_new_message(question)
    args = rag.query_with_citations.await_args
    assert args.args == (question.text, 15)
    assert [item.text for item in args.kwargs["history"]] == ["What is attention?", "Attention weights input."]
    assert [item.text for item in response] == [question.text, "New answer"]
    assert [item.text for item in repo.add_messages.await_args.args[0]] == [question.text, "New answer"]


@pytest.mark.parametrize("override", [
    {"chat_history_max_messages": -1},
    {"chat_history_max_chars_per_message": 0},
])
def test_invalid_history_settings(override):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **override)


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Needs PostgreSQL")
@pytest.mark.asyncio
async def test_recent_history_is_chronological_and_book_specific():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET search_path TO pg_temp"))
            await conn.execute(text("CREATE TEMP TABLE messages (LIKE public.messages INCLUDING DEFAULTS)"))
            timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
            await conn.execute(text("""
                INSERT INTO messages (id, book_id, text, author, created_at, updated_at)
                VALUES (1, 15, 'old question', 'user', :time, :time),
                       (4, 15, 'recent answer', 'chat', :time, :time),
                       (3, 15, 'recent question', 'user', :time, :time),
                       (5, 16, 'other book', 'user', :time, :time),
                       (2, 15, 'old answer', 'chat', :time, :time)
            """), {"time": timestamp})
            async with AsyncSession(conn) as session:
                repo = MessagesRepository(session)
                assert [m.id for m in await repo.get_recent_messages_by_book(15, 2)] == [3, 4]
                assert [m.id for m in await repo.get_recent_messages_by_book(15, 10)] == [1, 2, 3, 4]
                assert [m.id for m in await repo.get_recent_messages_by_book(16, 10)] == [5]
                assert await repo.get_recent_messages_by_book(99, 10) == []
                assert await repo.get_recent_messages_by_book(15, 0) == []
                assert [m.id for m in await repo.get_messages_by_book(15, 2)] == [1, 2]
    finally:
        await engine.dispose()
