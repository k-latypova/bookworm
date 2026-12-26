import logging
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)
REQUEST_ID = "X-Request-ID"
INTERNAL_ERROR = "Unable to process the message."


async def message_request_id(request: Request, call_next):
    if request.method != "POST" or request.scope["path"] != "/messages":
        return await call_next(request)

    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error("Message request failed request_id=%s error_type=%s",
                     request.state.request_id, type(exc).__name__)
        response = JSONResponse({"detail": INTERNAL_ERROR}, status_code=500)
    response.headers[REQUEST_ID] = request.state.request_id
    return response


def _response(description, example, *, error=False):
    media = {"example": example}
    if error:
        media["schema"] = {
            "type": "object",
            "required": ["detail"],
            "properties": {"detail": {"type": "string"}},
        }
    return {
        "description": description,
        "headers": {REQUEST_ID: {
            "description": "Server-generated identifier for this request.",
            "schema": {"type": "string", "format": "uuid"},
        }},
        "content": {"application/json": media},
    }


# Merge examples into FastAPI's generated success and validation schemas.
MESSAGE_RESPONSES = {
    "200": _response("Question and answer saved together", [
        {"id": 1, "book_id": 15, "author": "user", "text": "What is replication?",
         "created_at": "2026-01-01T12:00:00Z"},
        {"id": 2, "book_id": 15, "author": "chat", "text": "Replication keeps copies of data on multiple nodes.",
         "created_at": "2026-01-01T12:00:01Z"},
    ]),
    "422": _response("Invalid request body", {
        "detail": [{"loc": ["body", "text"], "msg": "Field required", "type": "missing"}],
    }),
}

for status, description, detail in (
    ("404", "Book not found", "Book with id 15 not found"),
    ("409", "No usable passages", "No passages found for book 15. Check its index."),
    ("500", "Database or unexpected application error", INTERNAL_ERROR),
    ("502", "Reranking or generation failed, or the answer was empty", "Unable to generate an answer."),
    ("503", "Chroma connection or search unavailable", "Book search is temporarily unavailable."),
    ("504", "Reranking or generation timed out", "The AI provider timed out."),
):
    MESSAGE_RESPONSES[status] = _response(description, {"detail": detail}, error=True)
