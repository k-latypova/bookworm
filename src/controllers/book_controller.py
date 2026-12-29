from typing import Optional
import logging

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse
from src.controllers.upload_contract import UPLOAD_DESCRIPTION, UPLOAD_RESPONSES
from src.controllers.upload_reader import read_upload
from src.services.upload_policy import validate_filename, validate_upload_input
from src.settings import Settings, get_settings

from src.dependencies import get_book_service
from src.errors import (
    BookNotFoundError, InvalidUploadError,
    UnsupportedUploadError, UploadTooLargeError, UnreadableUploadError,
)
from src.services.books_service import BookService
from src.services.models import BookListQuery, BookResponse, BooksListResponse, BookUploadResponse

router = APIRouter(prefix="/books", tags=["books"])
logger = logging.getLogger(__name__)


class BookUpdateRequest(BaseModel):
    title: Optional[str] = None
    author: Optional[str] = None
    isbn: Optional[str] = None
    publisher: Optional[str] = None
    publication_year: Optional[int] = None
    cover_image_url: Optional[str] = None
    language: Optional[str] = None
    page_count: Optional[int] = None


@router.post(
    "/upload",
    response_model=BookUploadResponse,
    description=UPLOAD_DESCRIPTION,
    responses=UPLOAD_RESPONSES,
)
async def upload_book(
    file: UploadFile = File(...),
    book_service: BookService = Depends(get_book_service),
    settings: Settings = Depends(get_settings),
):
    try:
        validate_filename(file.filename)
        content = await read_upload(file, settings.max_upload_bytes)
        validate_upload_input(file.filename, content, settings.max_upload_bytes)
        return await book_service.add_book(file.filename, content, media_type=file.content_type)
    except UnreadableUploadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UnsupportedUploadError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except InvalidUploadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Book upload failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Unable to save the uploaded book.") from exc
    finally:
        await file.close()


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
