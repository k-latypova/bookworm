import logging
import asyncio
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from io import BytesIO

import pypdf

from src.db.book_repository import BooksRepository
from src.db.models import Book
from src.errors import BookNotFoundError
from src.services.models import BookResponse, BookListQuery, BooksListResponse, BookUploadResponse
from src.agents.langchain_rag_service import LangchainRAGService
from src.settings import Settings
from src.errors import InvalidUploadError
from src.services.upload_policy import validate_upload_input
from src.services.document_validation import validate_document

logger = logging.getLogger(__name__)

UPDATABLE_FIELDS = frozenset(
    {
        "title",
        "author",
        "isbn",
        "publisher",
        "publication_year",
        "cover_image_url",
        "language",
        "page_count",
    }
)


class BookService:
    def __init__(
        self,
        repo: BooksRepository,
        settings: Settings,
        create_rag: Callable[[], Awaitable[LangchainRAGService]] | None = None,
    ):
        self.repo = repo
        self.settings = settings
        self.create_rag = create_rag

    def _to_response(self, db_book: Book) -> BookResponse:
        return BookResponse(
            id=db_book.id,
            title=db_book.title,
            author=db_book.author or "",
            isbn=db_book.isbn,
            publisher=db_book.publisher,
            publication_year=db_book.publication_year,
            cover_image_url=db_book.cover_image_url,
            language=db_book.language,
            page_count=db_book.page_count,
            created_at=db_book.created_at,
            updated_at=db_book.updated_at,
            file_location=str(db_book.file_location),
        )

    def _extract_pdf_metadata(self, file_location: str, book: Book) -> None:
        try:
            pdf_reader = pypdf.PdfReader(BytesIO(Path(file_location).read_bytes()))
            metadata = pdf_reader.metadata
            book.page_count = len(pdf_reader.pages)

            if not metadata:
                return

            if metadata.author:
                book.author = metadata.author
            if metadata.title:
                book.title = metadata.title
            if hasattr(metadata, "creation_date") and metadata.creation_date:
                book.publication_year = metadata.creation_date.year
            elif "/CreationDate" in metadata:
                creation_date = metadata["/CreationDate"]
                if isinstance(creation_date, str) and len(creation_date) >= 6:
                    try:
                        book.publication_year = int(creation_date[2:6])
                    except ValueError:
                        pass
        except Exception as exc:
            logger.warning("PDF metadata extraction failed error_type=%s", type(exc).__name__)

    async def add_book(self, filename: str, content: bytes, media_type: str | None = None) -> BookUploadResponse:
        extension = validate_upload_input(filename, content, self.settings.max_upload_bytes)
        await asyncio.to_thread(
            validate_document, content, extension, media_type, self.settings.max_docx_expanded_bytes
        )
        root = Path(self.settings.files_path).resolve()
        stored_name = f"{uuid.uuid4()}_{Path(filename).stem}{extension}"
        path = (root / stored_name).resolve()
        if not path.is_relative_to(root) or len(str(path)) > 512:
            raise InvalidUploadError("Upload storage path exceeds the supported bounds.")
        file_location = str(path)
        root.mkdir(parents=True, exist_ok=True)

        with open(file_location, "wb") as f:
            f.write(content)

        book = Book(
            title="",
            author="",
            file_location=file_location,
        )

        if filename.lower().endswith(".pdf"):
            await asyncio.to_thread(self._extract_pdf_metadata, file_location, book)

        db_book = await self.repo.add_book(book)

        indexed = False
        if self.create_rag:
            try:
                rag_pipeline = await self.create_rag()
                await rag_pipeline.save_document(
                    db_book.file_location,
                    book_id=db_book.id,
                )
                indexed = True
            except Exception as exc:
                logger.error(
                    "RAG indexing failed book_id=%s error_type=%s",
                    db_book.id,
                    type(exc).__name__,
                )

        book_response =  self._to_response(db_book)
        return BookUploadResponse(**book_response.model_dump(), indexed=indexed)

    async def get_book(self, book_id: int) -> BookResponse:
        db_book = await self.repo.get_book(book_id)
        return self._to_response(db_book)

    async def get_pdf_path(self, book_id: int) -> Path:
        book = await self.repo.get_book(book_id)
        path = Path(book.file_location).resolve()
        root = Path(self.settings.files_path).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() != ".pdf" or not path.is_file():
            raise BookNotFoundError("PDF unavailable")
        return path

    async def list_books(self, query: BookListQuery) -> BooksListResponse:
        total_books = await self.repo.get_total_number_of_books()
        offset = (query.page - 1) * query.page_size

        db_books = await self.repo.get_books(query.page_size, offset)
        books =  [self._to_response(book) for book in db_books]
        return BooksListResponse(
            items=books,
            page=query.page,
            page_size=query.page_size,
            total_items=total_books,
            pages_num=(total_books + query.page_size - 1) // query.page_size,
        )

    async def update_book(self, book_id: int, **fields) -> BookResponse:
        updates = {key: value for key, value in fields.items() if key in UPDATABLE_FIELDS}
        if not updates:
            return await self.get_book(book_id)
        return self._to_response(await self.repo.update_book(book_id, **updates))
