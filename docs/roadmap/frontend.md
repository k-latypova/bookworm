# Frontend implementation plan

Related milestone: [Build the reading interface](README.md#3-build-the-reading-interface).

## Product goal

BookWorm is designed for thoughtful, independent reading of nonfiction books. Readers can use the assistant to clarify a concept, follow an argument across chapters, examine the evidence for a claim, or check their own interpretation against the text. For example, after reading a chapter, a reader might ask, “Which observation led the author to this conclusion?” and revisit the relevant pages.

Build a desktop-first PDF reader with book uploads, optional discussion, and eventually citations that open the original pages. Support a local, single-user workflow for the first release.

## Proposed stack

- React, TypeScript, and Vite in a new `frontend/` directory alongside the FastAPI backend.
- React Router for library and book routes, TanStack Query for API state and caching, and local React state for forms and reader controls.
- Tailwind CSS for responsive styling and accessible UI components.
- PDF.js through React-PDF when the PDF delivery endpoint is available.
- Markdown rendering with raw HTML disabled for assistant messages.
- Vitest and Testing Library for component tests, Playwright for browser workflows.
- Generate API types from FastAPI's OpenAPI schema. Use a Vite development proxy and a configurable API base URL or same-origin reverse proxy for deployment. Keep provider credentials on the server.

## User experience

| Screen | Route | Main interactions |
|---|---|---|
| Library | `/` | Browse books, upload PDFs, edit metadata, open a book |
| Reader workspace | `/books/:bookId?page=12` | Read the PDF, resume a page, open the optional discussion panel |

Open the book at its saved position with the discussion panel collapsed. The reader toolbar opens the panel directly. A compact selector above the composer defaults to the whole book and also offers the current chapter (when known) and current PDF page. Choosing the discussion action on selected text opens the same panel with the passage quoted. Show the resolved scope before sending and keep it with the saved exchange so turning pages preserves what an earlier question referred to. Closing the panel restores focus to the reading position. On narrow screens, switch between reading and discussion.

### Agreed reader design

- Place a persistent “На полях” button beside “Оглавление”. On desktop, give the page about two thirds of the width when the panel is open. Use a muted highlight for the selected passage.
- Preserve the PDF's typography. Use a book-style serif for quoted passages and a slightly more compact interface typeface for reader questions and assistant replies.
- Show the scope next to the draft, with the chapter title, page number or excerpt where applicable. Keep the chosen scope stable while the reader turns pages. A whole-book question can draw on later chapters.
- Test the transition from a chapter question to a passage discussion and back to the same line of the PDF. Check that the reader can identify the scope before sending each question.

## Current API and integration constraints

| Capability | Current contract | Frontend implication |
|---|---|---|
| List books | `GET /books/?page=1&page_size=12` | Read the total page count from the response and request additional pages on navigation. |
| Upload | `POST /books/upload`, multipart field `file` | Wait for the synchronous indexing request. Show an indeterminate processing state after upload. |
| Book details | `GET /books/{book_id}` | Handle missing metadata and 404. |
| Edit metadata | `PATCH /books/{book_id}` | Edit supported fields and refresh cached library and details. |
| History | `GET /messages?book_id=...&page=...&page_size=...` | Messages are sorted oldest first. Use pagination metadata to load the latest page and older messages, preserving scroll position. |
| Ask | `POST /messages` with `book_id` and `text` | Returns the saved user/assistant pair after generation. Display a pending question and reconcile with returned IDs. |
| PDF delivery, citations, indexing status, deletion | API support needed | Schedule these with the corresponding backend roadmap work. |

See the [message contract and error behavior](../message-processing.md). Display actionable errors and the request ID where available. Keep the question draft on failure. Disable duplicate submissions while pending and avoid automatic retries of message or upload mutations. After an ambiguous network or server failure, refresh library or history before offering a retry. The current backend can save a book before indexing fails, and message commits may have an uncertain outcome.

## Implementation milestones

### 1. Application foundation

- [ ] Initialize the frontend, TypeScript configuration, routing, styling and API client.
- [ ] Establish a shared shell, typography, keyboard focus, loading and error states.
- [ ] Define typed book and message contracts from OpenAPI and configure development proxying.
- [ ] Verify the active backend upload-to-answer flow with an isolated sample book.

### 2. Library and upload

- [ ] Build the library grid, pagination, empty state and book navigation.
- [ ] Add PDF upload with file selection/drop, validation feedback and pending state.
- [ ] Add metadata editing and missing-cover/title fallbacks.
- [ ] Refresh the library after successful or ambiguous uploads.

### 3. Discussion panel

- [ ] Load book metadata and paginated conversation independently.
- [ ] Implement a question composer, pending response state, Markdown answers and copy action.
- [ ] Handle 404, 409, 422, 500, 502, 503, 504 and network failures with appropriate recovery actions.
- [ ] Scope drafts, history, pending requests and query keys by book ID. Reconcile requests safely when switching books.
- [ ] Verify upload, question, answer and history restoration after reload.

### 4. PDF reader (first usable release) and subsequent citation support

- [ ] Add a backend PDF endpoint that resolves files by book ID, supports range requests where needed and returns an appropriate content type. Do not expose server filesystem paths as browser URLs.
- [ ] Add PDF rendering, outline navigation, page controls, zoom and text selection.
- [ ] Store the reading position per book in local storage and support page deep links.
- [ ] Add structured citations to persisted assistant messages, with one-based PDF page numbers and supporting text.
- [ ] Link citations to reader pages and highlight matching passages where text-layer alignment permits.
- [ ] Extend the message API to accept, apply during retrieval, and persist the chosen book, chapter, page or passage context. Treat existing messages as book-wide. Verify each scope against a sample PDF before enabling its control.

### 5. Library lifecycle and polish

- [ ] Integrate durable indexing status, recoverable indexing jobs, retry and deletion once the backend contracts exist.
- [ ] Add responsive layouts, accessibility checks and browser performance checks for long PDFs and conversations.
- [ ] Add highlights and notes with persistence, coordinated with the reader milestone in the roadmap.
- [ ] Verify the production build and same-origin deployment. Coordinate authentication and ownership with the deployment milestone.

## Acceptance criteria

- First release: a reader opens an uploaded PDF, asks a book-wide question without selecting text, closes the panel and continues reading at the same position. Refresh restores the conversation and page. Failed requests preserve the draft.
- Reader release: a reader can open a PDF, navigate to a cited source page, and resume the previous reading position. Follow-ups use the selected book's conversation once supported by the backend.
- Test coverage includes empty and paginated libraries, upload errors, message ordering, long and failed responses, navigation between books, and ambiguous mutation outcomes. Browser tests use deterministic API fixtures, with a separate smoke test against the running backend.

## Decisions to confirm before implementation

- Interface language and whether localization is required in the first release.
- Whether to introduce authentication before external deployment or retain the initial local-only workflow.
