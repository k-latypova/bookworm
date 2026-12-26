from src.agents.langchain_rag_service import LangchainRAGService
from src.db.book_repository import BooksRepository
from src.errors import BookNotFoundError
from src.db.message_repository import MessagesRepository
from src.services.models import (
    MessageAuthor,
    MessageCreateModel,
    MessageResponse,
    MessagesListQuery,
    MessagesListResponse,
)
from src.db.models import Message


class MessagesService:
    def __init__(
        self,
        messages_repo: MessagesRepository,
        books_repo: BooksRepository,
        rag_service: LangchainRAGService,
    ):
        self.repo: MessagesRepository = messages_repo
        self.books_repo: BooksRepository = books_repo
        self.rag_service = rag_service

    def _to_response(self, db_message: Message) -> MessageResponse:
        return MessageResponse(
            id=db_message.id,
            author=MessageAuthor(db_message.author),
            text=db_message.text,
            created_at=db_message.created_at,
            book_id=db_message.book_id,
        )

    async def process_new_message(
        self, message: MessageCreateModel
    ) -> list[MessageResponse]:
        await self.books_repo.get_book(message.book_id)
        response = await self.rag_service.query(message.text, message.book_id)

        db_message = Message(
            book_id=message.book_id,
            text=message.text,
            author=MessageAuthor.USER.value,
        )
        db_message = await self.repo.add_message(db_message)

        agent_message = Message(
            book_id=message.book_id,
            text=str(response),
            author=MessageAuthor.CHAT.value,
        )
        agent_message = await self.repo.add_message(agent_message)

        return [self._to_response(db_message), self._to_response(agent_message)]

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
