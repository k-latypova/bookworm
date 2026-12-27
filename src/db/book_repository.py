from sqlalchemy import func, select

from src.db.models import Book
from src.errors import BookNotFoundError
from sqlalchemy.ext.asyncio import AsyncSession


class BooksRepository:
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def add_book(self, book: Book) -> Book:
        self.db_session.add(book)
        await self.db_session.commit()
        await self.db_session.refresh(book)
        return book

    async def get_book(self, book_id: int) -> Book:
        result = await self.db_session.execute(select(Book).where(Book.id == book_id))
        book = result.scalars().first()
        # book = self.db_session.query(Book).filter(Book.id == book_id).first()
        if not book:
            raise BookNotFoundError(f"Book with id {book_id} not found")
        return book

    async def get_books(self, limit: int = 100, offset: int = 0) -> list[Book]:
        result = await self.db_session.scalars(
            select(Book).order_by(Book.title, Book.id).offset(offset).limit(limit)
        )
        return result.all()

    async def update_book(self, book_id: int, **kwargs) -> Book:
        book = await self.get_book(book_id)
        for key, value in kwargs.items():
            setattr(book, key, value)
        await self.db_session.commit()
        await self.db_session.refresh(book)
        return book

    async def get_total_number_of_books(self) -> int:
        stmt = select(func.count(Book.id))
        result = await self.db_session.execute(stmt)
        return result.scalar_one()
