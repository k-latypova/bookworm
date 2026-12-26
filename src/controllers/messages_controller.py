from fastapi import APIRouter, Depends, HTTPException, Query

from src.controllers.message_contract import MESSAGE_RESPONSES
from src.dependencies import get_messages_service
from src.errors import (
    BookNotFoundError, NoBookContextError, ProviderError, ProviderTimeoutError,
    SearchUnavailableError,
)
from src.services.messages_service import MessagesService
from src.services.models import (
    MessageCreateModel,
    MessageResponse,
    MessagesListQuery,
    MessagesListResponse,
)

router = APIRouter(prefix="/messages", tags=["messages"])


@router.post("", response_model=list[MessageResponse], openapi_extra={"responses": MESSAGE_RESPONSES})
async def create_message(
    payload: MessageCreateModel,
    messages_service: MessagesService = Depends(get_messages_service),
):
    try:
        return await messages_service.process_new_message(payload)
    except BookNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except NoBookContextError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SearchUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Book search is temporarily unavailable.") from exc
    except ProviderTimeoutError as exc:
        raise HTTPException(status_code=504, detail="The AI provider timed out.") from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail="Unable to generate an answer.") from exc


@router.get("", response_model=MessagesListResponse)
async def list_messages(
    book_id: int = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    messages_service: MessagesService = Depends(get_messages_service),
):
    query = MessagesListQuery(book_id=book_id, page=page, page_size=page_size)
    try:
        return await messages_service.get_messages(query)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
