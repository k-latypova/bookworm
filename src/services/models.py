from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field
import enum
from typing import Literal


class MessageAuthor(enum.Enum):
    CHAT = "chat"
    USER = "user"


class ConversationMessage(BaseModel):
    author: MessageAuthor
    text: str


class Citation(BaseModel):
    source_id: int = Field(ge=1)
    passage: str
    page: int | None = Field(default=None, ge=1)
    page_label: str | None = None
    chapter_title: str | None = None
    section_title: str | None = None
    chapter_path: list[str] = Field(default_factory=list)


class RAGAnswer(BaseModel):
    text: str
    citations: list[Citation] = Field(default_factory=list)


class BookResponse(BaseModel):
    """Pydantic model for returning book data after creation"""
    id: int
    title: str
    author: str
    isbn: Optional[str] = None
    publisher: Optional[str] = None
    publication_year: Optional[int] = None
    cover_image_url: Optional[str] = None
    language: Optional[str] = None
    page_count: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    file_location: str

class BookUploadResponse(BookResponse):
    indexed: bool

class BookListQuery(BaseModel):
    """Pydantic model for querying paginated list of books"""
    page: int = Field(1, ge=1)
    page_size: int = Field(10, ge=1)
    sort_by: Literal["created_at", "title", "author" ] = "created_at"
    sort_reverse: bool = False



class MessageCreateModel(BaseModel):
    """Pydantic model for a user message based on the book"""
    text: str = Field(pattern=r"\S", description="Question containing at least one non-whitespace character.")
    book_id: int

class MessageResponse(BaseModel):
    """Pydantic model to return as response to message creation"""
    id: int
    text: str
    author: MessageAuthor
    book_id: int
    created_at: datetime
    citations: list[Citation] = Field(default_factory=list)

class PaginatedResponse(BaseModel):
    """Pydantic model to return paginated list"""
    pages_num: int
    page: int
    page_size: int
    total_items: int

class MessagesListResponse(PaginatedResponse):
    """Pydantic model to return paginated list of messages"""
    items: list[MessageResponse]

class BooksListResponse(PaginatedResponse):
    """Pydantic model to return paginated list of books"""
    items: list[BookResponse]


class MessagesListQuery(BaseModel):
    """Pydantic model for querying paginated list of messages for a book"""
    book_id: int
    page: int = 1
    page_size: int = 10
