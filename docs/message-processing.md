# Message processing, errors, and logging

`POST /messages` accepts a book ID and a question. A successful response contains the saved user message followed by the assistant message. Both messages are committed in one database transaction.

## Request flow

1. Middleware generates a UUID before dependency resolution and returns it in the `X-Request-ID` response header.
2. FastAPI validates the body. Missing, empty, and whitespace-only questions are rejected. Formatting in valid questions is preserved.
3. The message service checks that the book exists in PostgreSQL and loads a bounded, chronological snapshot of its recent messages.
4. The service acquires RAG resources on demand. Each FastAPI worker shares one [resource manager](../src/rag_resources.py) across uploads and questions. The first caller starts initialization and other callers wait for the same task. A Chroma connection failure leaves BGE available for the next attempt. Metadata and history requests skip initialization.
5. If history is available, Claude Haiku rewrites the latest question into a standalone search query. The original question is used when history is empty or disabled.
6. Retrieval searches the selected book using the search query. Explicit chapter references in the original question take precedence over those in the rewrite. Chapter retrieval tries metadata and then the chapter prefix in older indexes, falling back to a search across the book.
7. Cohere reranks the retrieved passages using the search query. Claude Haiku receives the selected passages, the same history snapshot, the original question, and the interpreted query. Its system prompt instructs it to use history to resolve references and support factual claims with the retrieved passages.
8. The repository flushes and commits the original question and answer together. The service returns both saved messages.

Messages use PostgreSQL `TEXT`. The repository attempts rollback when saving fails. A failure during commit can leave its outcome unknown, even after a local rollback.

## Error responses

Application errors use a JSON object with a string `detail` field. Validation errors retain FastAPI's standard `detail` array. The middleware adds `X-Request-ID` to success and error responses for this endpoint. OpenAPI includes response schemas and examples.

| Scenario | HTTP | Behavior |
|---|---:|---|
| Invalid or blank question | 422 | Retrieval and generation are skipped |
| Book not found | 404 | RAG is not initialized |
| No retrieved passages or no usable reranked context | 409 | Final answer generation is skipped |
| Known Chroma connection or retrieval failure, including retrieval timeout | 503 | Downstream AI calls are skipped |
| Known Cohere or Anthropic API error, or an empty rewrite or answer | 502 | The pair is not saved |
| Cohere or Anthropic timeout | 504 | The pair is not saved |
| Database or unexpected application error | 500 | The client receives a generic message |

For example, a search failure returns `{"detail":"Book search is temporarily unavailable."}`. Known SDK errors are translated into domain exceptions and mapped to HTTP errors by the controller. Unexpected exceptions are handled by middleware. Raw SDK and database exception messages are excluded from these client responses.

## Resource lifetime

Cohere and Claude initialize on their first respective calls. The worker reuses the clients until shutdown, when it closes the owned connections. Each request retains its own database session, filters, passages, and prompt. Each initialization waiter has its own deadline. A canceled or timed-out waiter leaves the shared task running. Shutdown rejects new acquisitions, waits for pending initialization, and closes owned clients once. Concurrent shutdown callers await the same cleanup task. Restart the worker to apply configuration changes. Multiple workers each load a separate model.

## Timeouts and retries

These settings can be overridden in `.env`.

| Setting | Default seconds | Scope |
|---|---:|---|
| `RAG_INIT_TIMEOUT_SECONDS` | 120 | Waiting for model and Chroma initialization |
| `RETRIEVAL_TIMEOUT_SECONDS` | 30 | Retrieval, including chapter fallbacks |
| `COHERE_TIMEOUT_SECONDS` | 15 | Reranking |
| `ANTHROPIC_TIMEOUT_SECONDS` | 60 | Per call, including query rewriting and answer generation |

History is limited by `CHAT_HISTORY_MAX_MESSAGES` (8 by default) and `CHAT_HISTORY_MAX_CHARS_PER_MESSAGE` (2000 by default). A zero message limit disables history. Follow-up queries with history make an additional Haiku call for rewriting. The generation prompt uses the original question and the interpreted query as a hint. Both AI calls receive history as JSON containing each message's author and text. The history snapshot and prompts belong to the current request.

Cohere and Anthropic SDK retries are disabled. The application does not automatically retry the complete request after a write failure. Initialization and synchronous work dispatched to threads can continue in the background after the caller stops waiting.

## Structured logs

The `bookworm.messages` logger emits JSON. Request context is stored in a `ContextVar`, with a separate trace object for each request. Timings use `perf_counter()` and are reported in milliseconds.

| Stage | Recorded information |
|---|---|
| `book_lookup` | Book lookup duration |
| `history_lookup` | History read duration and selected message count |
| `rag_init` | Time to acquire RAG resources and the LangChain `resource_access` mode |
| `query_rewrite` | Rewrite duration, provider, and history message count when applicable |
| `search_attempt` | Duration, search scope, and result count |
| `retrieval` | Total retrieval duration and result count |
| `reranking` | Duration, provider, input count, and result count |
| `generation` | Duration and provider |
| `persistence` | Duration of saving the pair |

For `rag_init`, `resource_access` records what the request found when it arrived. `initialize` starts a new initialization attempt, including a retry after failure. `wait` joins an attempt already in progress. `reuse` takes the ready service. A timed-out waiter still reports `wait` with its own `duration_ms` and `error_type`.

Each completed stage emits `stage_finished`. Search scopes are `chapter_number`, `chapter_prefix`, and `book`. Retrieval includes search attempts and query embedding time, so these durations overlap.

One `request_finished` event records the HTTP status, total elapsed time, failure stage, exception type, provider, and persistence outcome. The book ID is included once the message service receives it. An illustrative timeout event follows.

```json
{
  "event": "request_finished",
  "request_id": "88ed3e75-76b9-4896-ae1c-7dc4cf384f1c",
  "book_id": 15,
  "status_code": 504,
  "duration_ms": 30125,
  "failed_stage": "generation",
  "provider": "anthropic",
  "error_type": "ProviderTimeoutError",
  "persistence": "skipped"
}
```

| Persistence outcome | Meaning |
|---|---|
| `skipped` | No save was attempted |
| `committed` | The database acknowledged commit |
| `rolled_back` | A failure before commit was followed by successful rollback |
| `unknown` | Commit was attempted but its success was not confirmed |

To diagnose a request, copy its `X-Request-ID` header and search the server output for that UUID. If persistence is `unknown`, inspect the book's history before retrying to avoid duplicate messages.

The structured logger uses an allowlist of fields and records exception types without exception text or tracebacks. It does not record questions, answers, passages, authorization headers, or API keys. SQLAlchemy runs with `echo=False` and `hide_parameters=True`. These protections describe the application's configuration. Enabling verbose third-party logging requires checking what those libraries emit.

## Implementation and verification

- [Request middleware and OpenAPI contract](../src/controllers/message_contract.py)
- [HTTP error mapping](../src/controllers/messages_controller.py)
- [Request tracing and stage measurements](../src/message_logging.py)
- [Message service](../src/services/messages_service.py) and [repository](../src/db/message_repository.py)
- [RAG implementation](../src/agents/langchain_rag_service.py) and [dependency setup](../src/dependencies.py)
- [Controller tests](../tests/test_messages_controller.py), [failure tests](../tests/test_message_failures.py), [logging tests](../tests/test_message_logging.py), and [persistence tests](../tests/test_messages.py)

Tests cover HTTP responses, stopping the pipeline after failures, deadlines, request ID isolation, log contents, and persistence outcomes. Provider calls are mocked. PostgreSQL tests use temporary tables.

Run the suite from PowerShell with PostgreSQL available.

```powershell
$env:RUN_POSTGRES_TESTS='1'
venv\Scripts\python.exe -m pytest -q
```
