from datetime import datetime, timezone

from sqlalchemy import Column, ForeignKey, Integer, String, Text, DateTime, JSON
from sqlalchemy.ext.declarative import declarative_base
import enum

Base = declarative_base()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class AuthorType(enum.Enum):
    USER = "user"
    CHAT = "chat"
    


class Book(Base):
    __tablename__ = "books"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    title = Column(String(255), nullable=False, index=True)
    author = Column(String(255), nullable=True, index=True)
    file_location = Column(String(512), nullable=False, index=False)
    isbn = Column(String(20), unique=True, index=True, nullable=True)
    publisher = Column(String(255), nullable=True)
    publication_year = Column(Integer, nullable=True)
    cover_image_url = Column(Text, nullable=True)
    language = Column(String(50), nullable=True)
    page_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    def __repr__(self) -> str:
        return f"<Book(id={self.id}, title='{self.title}', author='{self.author}')>"


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    book_id = Column(Integer, ForeignKey("books.id"))
    text = Column(Text, nullable=False)
    citations = Column(JSON, nullable=True)
    author = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    page_num = Column(Integer, nullable=True)
    chapter_num = Column(Integer, nullable=True)
    highlight_start = Column(Integer, nullable=True)
    highlight_end = Column(Integer, nullable=True)

