import os
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.db.message_repository import MessagesRepository
from src.db.models import Message
from src.services.messages_service import MessagesService
from src.services.models import MessageCreateModel, RAGAnswer
from src.settings import get_settings


def migrate(conn, direction):
    path = Path(__file__).parents[1] / "alembic/versions/f2b14cc97d30_change_message_text_to_text.py"
    spec = spec_from_file_location("message_text_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(conn)):
        getattr(migration, direction)()


@pytest.mark.skipif(os.getenv("RUN_POSTGRES_TESTS") != "1", reason="Needs PostgreSQL")
@pytest.mark.asyncio
async def test_message_exchange_and_migration():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.connect() as conn:
        # Only the session's temporary tables can be resolved by unqualified names.
        await conn.execute(text("SET search_path TO pg_temp"))
        await conn.execute(text("""
            CREATE TEMP TABLE messages (
                id serial PRIMARY KEY, book_id integer, text varchar(1000) NOT NULL, citations json,
                author varchar(50) NOT NULL, created_at timestamptz, updated_at timestamptz,
                page_num integer, chapter_num integer, highlight_start integer, highlight_end integer
            )
        """))
        await conn.run_sync(migrate, "upgrade")
        await conn.run_sync(migrate, "downgrade")
        await conn.run_sync(migrate, "upgrade")
        await conn.commit()

        async with AsyncSession(conn, expire_on_commit=False) as session:
            repo = MessagesRepository(session)
            rag = AsyncMock()
            service = MessagesService(repo, AsyncMock(), AsyncMock(return_value=rag))
            question = MessageCreateModel(book_id=15, text="Глава 1?")
            for size in (1001, 10000):
                answer = "**Ответ**\n".ljust(size, "я")
                rag.query_with_citations.return_value = RAGAnswer(text=answer)
                pair = await service.process_new_message(question)
                assert [m.text for m in pair] == [question.text, answer]
                assert pair[0].id < pair[1].id
            session.expunge_all()
            history = await repo.get_messages_by_book(15)
            assert [m.author for m in history] == ["user", "chat"] * 2
            assert history[-1].text == answer
            with pytest.raises(IntegrityError):
                await repo.add_messages([
                    Message(book_id=15, text="question", author="user"),
                    Message(book_id=15, text=None, author="chat"),
                ])
            assert await repo.get_total_number_of_messages_for_book(15) == 4
            await session.rollback()

        with pytest.raises(DBAPIError, match="Cannot downgrade"):
            await conn.run_sync(migrate, "downgrade")
        await conn.rollback()
        assert await conn.scalar(text("SELECT max(length(text)) FROM messages")) == 10000


@pytest.mark.asyncio
async def test_exchange_uses_one_commit_and_rolls_back_on_failure():
    session = AsyncMock(spec=AsyncSession)
    session.scalars.return_value = MagicMock()
    session.scalars.return_value.all.return_value = []
    session.commit.side_effect = RuntimeError("commit failed")
    repo = MessagesRepository(session)
    rag = AsyncMock()
    rag.query_with_citations.return_value = RAGAnswer(text="answer")
    service = MessagesService(repo, AsyncMock(), AsyncMock(return_value=rag))
    with pytest.raises(RuntimeError, match="commit failed"):
        await service.process_new_message(MessageCreateModel(book_id=15, text="question"))
    session.add_all.assert_called_once()
    assert [m.text for m in session.add_all.call_args.args[0]] == ["question", "answer"]
    session.commit.assert_awaited_once()
    session.rollback.assert_awaited_once()
