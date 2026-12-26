# Error handling and logging for POST /messages

[Back to the roadmap](README.md) · Completed

Use a single request ID to identify where a request failed, how long it took, and whether the database saved the question and answer. Give clients a clear error message without exposing internal details.

Keep the successful HTTP 200 response with both messages and save them in one transaction. Retrieval changes, model caching, and live tests with a real book and paid APIs are separate tasks.

## 1. Define the API contract

| Scenario | HTTP | Expected behavior |
|---|---:|---|
| `text` is missing, empty, or contains only whitespace | 422 | Skip retrieval and generation |
| Book not found | 404 | Keep the existing response and skip Chroma |
| Retrieval finds no passages or reranking leaves no usable text | 409 | Keep the existing response and skip Claude |
| Chroma is unavailable during connection or search | 503 | Skip Cohere and Claude |
| Cohere returns an error | 502 | Skip Claude |
| Anthropic returns an error or an empty answer | 502 | Save neither message |
| Cohere or Anthropic times out | 504 | Log the provider and save neither message |
| PostgreSQL fails to read the book or save the pair | 500 | Roll back both inserts on a write failure |
| Unexpected application error | 500 | Return a generic message and log the exception type |

- [x] Keep the `detail` field for API errors and FastAPI's standard validation error structure. Include the `X-Request-ID` header in every response, including errors.
- [x] Document status codes and example responses in OpenAPI. For HTTP 503, use `{"detail":"Book search is temporarily unavailable."}`.

## 2. Handle failures by application layer

- [x] Update the [request model](../../src/services/models.py) to reject blank questions, including spaces, tabs, and line breaks. Preserve formatting in valid questions.
- [x] In [dependency setup](../../src/dependencies.py), defer RAG initialization until the request passes validation and the book is found. The factory currently runs before the controller. Verify that readers can still load message history when Chroma is unavailable.
- [x] Configure finite client timeouts in [settings](../../src/settings.py) and account for built-in SDK retries. Never retry the entire request automatically after a database write failure.
- [x] In the [RAG service](../../src/agents/langchain_rag_service.py), translate known client errors into [domain exceptions](../../src/errors.py). Handle timeouts before general provider errors. Distinguish an empty result from a failed search.
- [x] In the [message service](../../src/services/messages_service.py), save the pair only after receiving a nonempty answer. Keep a single commit and rollback on failure in the [repository](../../src/db/message_repository.py).
- [x] Map exceptions to the table above in the [controller](../../src/controllers/messages_controller.py) or [FastAPI handlers](../../src/main.py). Keep SDK and PostgreSQL exception messages out of client responses. Verify that other routes retain their existing error behavior.

## 3. Add structured logging

- [x] Generate a `request_id` before FastAPI resolves dependencies. Include it in every event for that request and return it to the client. Verify that concurrent requests keep separate IDs.
- [x] Use a monotonic clock to time book lookup, RAG initialization, retrieval, reranking, generation, and persistence. Include embedding time in retrieval when Chroma computes the embedding internally.
- [x] Log the search scope (chapter or book) and result count for each retrieval attempt. Record passage counts before and after Cohere reranking.
- [x] Emit one final event per request with `request_id`, `book_id` when available, `status_code`, `duration_ms`, `failed_stage`, `error_type`, and `persistence`. Distinguish skipped writes, successful commits, rollbacks, and unknown commit outcomes.
- [x] Allow only approved fields in logs. Check application, SDK, SQLAlchemy, and Uvicorn output for API keys, authorization headers, SQL parameters, questions, answers, book excerpts, and raw exceptions. Exclude all of them.

### Example event for a generation timeout

```json
{
  "event": "request_finished",
  "request_id": "example-123",
  "book_id": 15,
  "status_code": 504,
  "duration_ms": 30125,
  "failed_stage": "generation",
  "provider": "anthropic",
  "error_type": "ProviderTimeoutError",
  "persistence": "skipped"
}
```

## 4. Verify the implementation

- [x] Add parameterized FastAPI TestClient tests in `tests/test_messages_controller.py` and `tests/test_message_failures.py` for every scenario in the table. Include client initialization failures and verify the response header.
- [x] Extend the [RAG tests](../../tests/test_haiku.py) and [service tests](../../tests/test_messages.py). Mock external clients, verify call order, and confirm that generation failures leave no messages behind. Keep the rollback test on a temporary PostgreSQL table.
- [x] Capture logs for successful and failed requests. Verify matching request IDs, timings, and counts. Confirm that test secrets and book text stay out of logs even when an exception contains them.
- [x] Set `$env:RUN_POSTGRES_TESTS='1'` in the current PowerShell session to include PostgreSQL tests, then run `venv\Scripts\python.exe -m pytest -q`. Verify application startup and HTTP 200 from `GET /openapi.json`.

**Done when** every scenario can be reproduced without paid API calls, a request ID reveals the failed stage and persistence outcome, and successful requests still return the question followed by the answer.
