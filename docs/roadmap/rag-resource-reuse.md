# Reuse the embedding model and RAG clients

[Back to the roadmap](README.md) · Completed

Load BGE once per FastAPI worker and reuse it for uploads and questions. Keep the library and message history available when Chroma or an AI provider is offline.

## Current behavior

The [dependency factory](../../src/dependencies.py) constructs a new `HuggingFaceEmbeddings` instance and Chroma store each time it builds the LangChain service. Book routes do this even for metadata reads and edits. The message service already waits until it has found the book, but each question creates a new RAG service. Its [cached properties](../../src/agents/langchain_rag_service.py) retain Cohere and Anthropic clients only for that instance.

## 1. Establish a baseline

- [x] Record `rag_init` and `retrieval` durations for the first question and ten subsequent questions against the same indexed book in one worker. Use local BGE and Chroma with mocked provider responses. Record model and client construction counts.
- [x] Add [resource usage tests](../../tests/test_rag_resources.py) and simulate a Chroma outage to identify affected routes.

### Measurements before reuse

On 2026-12-27, revision `5d0cca5`, the [benchmark](../../scripts/benchmark_rag.py) sent 11 sequential requests through one FastAPI TestClient lifespan. Each asked “What is the main idea of the first chapter?” for book 15 and retrieved 20 passages. BGE used locally cached weights and Chroma ran on localhost. PostgreSQL reads and writes, reranking, and generation were mocked.

| Request | RAG initialization (ms) | Retrieval (ms) |
|---|---:|---:|
| 1 | 2709.074 | 1561.178 |
| 2 | 1738.012 | 222.350 |
| 3 | 1680.698 | 196.599 |
| 4 | 1795.052 | 189.259 |
| 5 | 1624.193 | 194.474 |
| 6 | 1701.769 | 254.894 |
| 7 | 3297.646 | 430.461 |
| 8 | 2424.762 | 606.710 |
| 9 | 2513.586 | 238.041 |
| 10 | 1695.697 | 372.350 |
| 11 | 1917.293 | 276.871 |
| **Median of 2–11** | **1766.532** | **246.468** |

Each of `HuggingFaceEmbeddings`, `Chroma`, `SingleAttemptCohereClient`, and `ChatAnthropic` was constructed 11 times. The counts measure Python object creation. They do not measure TCP connections. The two timing columns exclude provider calls and application startup.

The metadata tests document six expected failures. Listing, reading, and editing books each construct BGE and Chroma, and each returns HTTP 500 when the simulated Chroma connection fails. History and validation remain available. Remove the expected-failure branch when these routes are independent of RAG.

To reproduce from the repository root with the same local index, run `venv\Scripts\python.exe -m scripts.benchmark_rag --book-id 15`. Compare runs on the same machine and retain the same question, collection, and sample size.

| Operation | BGE and Chroma | Cohere | Anthropic |
|---|---|---|---|
| Startup, book list, details, metadata edits, message history | Skip | Skip | Skip |
| Invalid question or missing book | Skip | Skip | Skip |
| Valid upload | Acquire | Skip | Skip |
| Question with no matching passages | Acquire | Skip | Skip |
| Question with no usable reranked text | Acquire | Acquire | Skip |
| Question with usable context | Acquire | Acquire | Acquire |

Acquire means initialize on first use and reuse on later calls. Each worker owns its own resources and memory allocation.

## 2. Give FastAPI ownership of shared resources

- [x] Create a lightweight resource manager in the [application lifespan](../../src/main.py). Store it on `app.state` and inject its async accessors through [dependencies](../../src/dependencies.py). Keep the existing backend selection and scope this change to LangChain.
- [x] Initialize BGE and the Chroma store separately so a failed Chroma connection can be retried without reloading the model. Preserve the model ID, collection, embedding configuration, and HTTP or embedded storage settings. Existing vectors must remain searchable.
- [x] Initialize the reranker and LLM only when their stages run. Verify concurrent use and shutdown support for the installed clients. If a client cannot safely be shared, share its supported transport or serialize access to that resource.
- [x] Keep database sessions, repositories, book IDs, search filters, prompts, documents, and traces local to each request. Preserve the existing `save_document` and `query` contracts.

### First comparison after introducing shared resources

The same 11 requests returned 20 passages each. Each tracked constructor ran once. The first request spent 2486.448 ms on initialization and 1298.277 ms on retrieval. Requests 2?11 had a median of 0.0565 ms for acquiring resources and 168.373 ms for retrieval. These are local stage timings with mocked provider responses. Retrieval timing varies between runs.

## 3. Connect uploads and questions

- [x] Give the [book service](../../src/services/books_service.py) a lazy accessor. Acquire indexing resources after upload validation and before writing the file or committing the book, so initialization failures do not leave new partial records.
- [x] Pass the shared accessor through the [message service](../../src/services/messages_service.py) callback. Preserve validation, book lookup, provider timeouts, disabled retries, and atomic message persistence.
- [x] Keep the existing [message diagnostics](../message-processing.md). Measure time spent waiting for resources in `rag_init`. Distinguish first initialization, waiting on another request, and reuse without logging credentials or book content.

## 4. Handle concurrency, recovery, and shutdown

- [x] Protect first use with one shared initialization task published before the first await on the application event loop. Run blocking constructors off the event loop. Simultaneous uploads and questions must share one initialization attempt.
- [x] Apply the configured initialization deadline to each waiter. Shield shared work from individual cancellations and timeouts. Keep track of work still running in a thread so a second request cannot start a duplicate load.
- [x] Publish only fully initialized resources. On failure, release partially created clients, clear the failed task, and allow the next request to retry. Keep the existing 503 response for unavailable search on questions.
- [x] On shutdown, stop new acquisitions, account for pending work, close owned clients exactly once, and release model references. Avoid initializing unused providers during cleanup. Verify that a second application lifespan starts with fresh resources.

## 5. Verify the result

- [x] Test simultaneous first requests for different books, cancellation of one waiter, initialization failure followed by recovery, and shutdown during initialization. Assert separate filters, results, and request IDs.
- [x] Verify that uploads and questions share the same model and collection. Use an isolated test collection for writes. Confirm that a warm request still sees a newly indexed book.
- [x] Repeat the baseline and record cold and median warm durations alongside constructor counts. Check that the model loads once and each required client initializes once per healthy worker.
- [x] Run the full suite with `RUN_POSTGRES_TESTS=1`, start FastAPI, and verify `GET /openapi.json`. Update the runtime documentation and mark the roadmap item complete after verification.

**Done when** repeated and concurrent requests reuse healthy resources, a failed initialization can recover, metadata and history work independently of RAG, and shutdown releases owned clients. The change requires no new database schema or reindexing.

### Final verification (2026-12-27)

- Full suite with PostgreSQL enabled returned 92 passed, with 15 warnings.
- Concurrent requests, cancellation, failure recovery, shutdown, and request isolation passed the automated tests.
- Two synthetic PDFs were uploaded through FastAPI into a unique collection on the local Chroma server. Each question retrieved the correct book, including the book uploaded after the resources were warm. BGE and Chroma were real. The relational repository and provider responses were mocked. Temporary files and the test collection were removed. The check exposed an open PDF handle, which was fixed and verified on a second run.
- FastAPI lifespan startup and the OpenAPI endpoint succeeded.

The final run of the same benchmark retrieved 20 passages per request. Cold initialization took 717.239 ms and cold retrieval took 464.037 ms. Warm medians were 0.0285 ms for resource acquisition and 71.956 ms for retrieval. All four constructor counts were one over 11 requests. Timings vary with machine load. The benchmark excludes real provider response times and database persistence.
