from collections.abc import Awaitable, Callable

from src.agents.langchain_rag_service import LangchainRAGService
from src.errors import ProviderError
from src.message_logging import current_trace, stage
from src.db.book_repository import BooksRepository
from src.db.message_repository import MessagesRepository
from src.services.models import (
    ConversationMessage,
    MessageAuthor,
    MessageCreateModel,
    MessageResponse,
    MessagesListQuery,
    MessagesListResponse,
)
from src.db.models import Message
from src.settings import Settings, get_settings


class MessagesService:
    def __init__(
        self,
        messages_repo: MessagesRepository,
        books_repo: BooksRepository,
        create_rag: Callable[[], Awaitable[LangchainRAGService]],
        settings: Settings | None = None,
    ):
        self.repo: MessagesRepository = messages_repo
        self.books_repo: BooksRepository = books_repo
        self.create_rag = create_rag
        self.settings = settings if settings is not None else get_settings()

    async def get_recent_history(self, book_id: int) -> list[ConversationMessage]:
        limit = self.settings.chat_history_max_messages
        if limit == 0:
            return []
        messages = await self.repo.get_recent_messages_by_book(book_id, limit)
        max_chars = self.settings.chat_history_max_chars_per_message
        return [
            ConversationMessage(author=MessageAuthor(message.author), text=message.text[:max_chars])
            for message in messages
        ]

    def _to_response(self, db_message: Message) -> MessageResponse:
        return MessageResponse(
            id=db_message.id,
            author=MessageAuthor(db_message.author),
            text=db_message.text,
            created_at=db_message.created_at,
            book_id=db_message.book_id,
            citations=db_message.citations or [],
        )

    async def process_new_message(
        self, message: MessageCreateModel
    ) -> list[MessageResponse]:
        if trace := current_trace.get():
            trace.book_id = message.book_id
        with stage("book_lookup"):
            await self.books_repo.get_book(message.book_id)
        with stage("history_lookup") as counts:
            history = await self.get_recent_history(message.book_id)
            counts.result_count = len(history)
        with stage("rag_init"):
            rag = await self.create_rag()
        response = await rag.query_with_citations(message.text, message.book_id, history=history)
        if not response.text.strip():
            raise ProviderError("anthropic")

        db_message = Message(
            book_id=message.book_id,
            text=message.text,
            author=MessageAuthor.USER.value,
        )

        agent_message = Message(
            book_id=message.book_id,
            text=response.text,
            author=MessageAuthor.CHAT.value,
            citations=[citation.model_dump(mode="json") for citation in response.citations],
        )
        with stage("persistence"):
            saved = await self.repo.add_messages([db_message, agent_message])
        return [self._to_response(item) for item in saved]

    async def get_messages(self, query: MessagesListQuery) -> MessagesListResponse:
        total_messages_num = await self.repo.get_total_number_of_messages_for_book(
            query.book_id
        )
        if total_messages_num == 0:
            return MessagesListResponse(
                items=[],
                total_items=0,
                page=query.page,
                page_size=query.page_size,
                pages_num=0,
            )

        offset = (query.page - 1) * query.page_size
        if offset >= total_messages_num:
            raise ValueError("Page number out of range")

        messages = await self.repo.get_messages_by_book(
            query.book_id,
            query.page_size,
            offset,
        )
        message_items = [self._to_response(message) for message in messages]
        return MessagesListResponse(
            items=message_items,
            total_items=total_messages_num,
            page=query.page,
            page_size=query.page_size,
            pages_num=(total_messages_num + query.page_size - 1) // query.page_size,
        )
