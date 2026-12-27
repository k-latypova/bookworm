from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Message
from src.errors import MessageNotFoundError
from src.message_logging import current_trace


class MessagesRepository:
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def add_messages(self, messages: list[Message]) -> list[Message]:
        trace = current_trace.get()
        committing = False
        try:
            self.db_session.add_all(messages)
            await self.db_session.flush()
            # A lost commit acknowledgement cannot be resolved by a local rollback.
            committing = True
            if trace:
                trace.persistence = "unknown"
            await self.db_session.commit()
        except Exception:
            await self.db_session.rollback()
            if trace and not committing:
                trace.persistence = "rolled_back"
            raise
        if trace:
            trace.persistence = "committed"
        return messages

    async def get_message(self, message_id: int) -> Message:
        message = await self.db_session.get(Message, message_id)
        if not message:
            raise MessageNotFoundError(f"Message with id {message_id} not found")
        return message

    async def get_messages_by_book(
        self,
        book_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Message]:
        result = await self.db_session.scalars(
            select(Message)
            .where(Message.book_id == book_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    async def get_recent_messages_by_book(
        self, book_id: int, limit: int
    ) -> list[Message]:
        if limit <= 0:
            return []
        result = await self.db_session.scalars(
            select(Message)
            .where(Message.book_id == book_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        return list(reversed(result.all()))

    async def update_message(self, message_id: int, **kwargs) -> Message:
        message = await self.get_message(message_id)
        for key, value in kwargs.items():
            setattr(message, key, value)
        await self.db_session.commit()
        await self.db_session.refresh(message)
        return message

    async def get_total_number_of_messages_for_book(self, book_id: int) -> int:
        result = await self.db_session.execute(
            select(func.count()).select_from(Message).where(Message.book_id == book_id)
        )
        return result.scalar_one()
