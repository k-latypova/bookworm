from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse

from src.dependencies import get_book_service
from src.errors import BookAssistantError, BookNotFoundError
from src.services.books_service import BookService
from src.services.models import BookListQuery, BookResponse, BooksListResponse, BookUploadResponse

router = APIRouter(prefix="/books", tags=["books"])


class BookUpdateRequest(BaseModel):
    title: Optional[str] = None
    author: Optional[str] = None
    isbn: Optional[str] = None
    publisher: Optional[str] = None
    publication_year: Optional[int] = None
    cover_image_url: Optional[str] = None
    language: Optional[str] = None
    page_count: Optional[int] = None


@router.post("/upload", response_model=BookUploadResponse)
async def upload_book(
    file: UploadFile = File(...),
    book_service: BookService = Depends(get_book_service),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    try:
        return await book_service.add_book(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BookAssistantError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/{book_id}", response_model=BookResponse)
async def get_book(
    book_id: int,
    book_service: BookService = Depends(get_book_service),
):
    try:
        return await book_service.get_book(book_id)
    except BookNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{book_id}/pdf", response_class=FileResponse, responses={200: {"content": {"application/pdf": {}}}})
async def read_pdf(book_id: int, book_service: BookService = Depends(get_book_service)):
    try:
        path = await book_service.get_pdf_path(book_id)
    except BookNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="application/pdf", headers={"X-Content-Type-Options": "nosniff"})


@router.get("/", response_model=BooksListResponse)
async def list_books(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    book_service: BookService = Depends(get_book_service),
):
    return await book_service.list_books(BookListQuery(page=page, page_size=page_size))


@router.patch("/{book_id}", response_model=BookResponse)
async def update_book(
    book_id: int,
    payload: BookUpdateRequest,
    book_service: BookService = Depends(get_book_service),
):
    try:
        return await book_service.update_book(
            book_id,
            **payload.model_dump(exclude_unset=True),
        )
    except BookNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
