# BookWorm roadmap

The first goal is to upload a PDF, ask a question, verify the answer against a cited page, and ask a follow-up that uses the previous exchange.

Work through the milestones in order. Check off each task once its behavior has been verified. Keep proposals for later releases under **Later ideas** until they're scheduled.

## 1. Stabilize the backend

- [x] Implement [error handling and structured logging for POST /messages](../message-processing.md).
- [ ] Verify the current upload, indexing, retrieval, and message history flow using a sample PDF and an isolated database and vector collection. Record any failures.
- [ ] Pin runtime and test dependencies and verify installation in a clean Python environment.
- [ ] Make Alembic create the schema on an empty PostgreSQL database. Test the upgrade path on a copy of existing data.
- [ ] Standardize on the working LangChain path or make both backends implement `save_document` and `query`. Test every selectable backend.
- [x] [Reuse the embedding model and RAG clients](rag-resource-reuse.md). Keep metadata and history requests independent of AI initialization.
- [x] Align book pagination across the controller and service. Test the second page and invalid inputs.
- [x] [Fix PDF chapter traversal](pdf-chapter-traversal.md). Preserve text before the first chapter, without outlines, and on shared chapter pages.
- [ ] [Validate file type, size, and filename before saving uploads](upload-validation.md).
- [ ] Track indexing status and support retries without duplicating chunks.
- [x] Allow messages longer than 1,000 characters in PostgreSQL and test saving a long answer.
- [x] Save each question and answer in one transaction and verify rollback on failure.
- [ ] Delete a book together with its file, vectors, and dependent messages.
- [ ] Automate the upload-to-answer test with deterministic AI responses. Verify retrieval stays within the selected book.
- [ ] Update the [setup guide](../../README.md), environment example, and verification script to match the active backend, API routes, and vector storage settings.

**Milestone check** — A clean installation can index a sample PDF, answer a question, and return the saved conversation after a restart.

## 2. Make answers verifiable and conversational

- [x] Return citations with the supporting passage, PDF page, and available chapter and section titles.
- [x] [Use recent conversation history to resolve follow-up questions within the same book](conversational-memory.md).
- [ ] Support questions scoped to a chapter or section.
- [ ] Tell the reader when the retrieved passages don't support an answer.
- [ ] Build a small evaluation set with expected source pages, follow-ups, and unanswerable questions.
- [ ] Measure whether including neighboring chunks improves answers and citation accuracy.
- [ ] Stream responses and handle interrupted requests.
- [ ] Add chapter and whole-book summaries with sources.

**Milestone check** — A reader can verify an answer on the cited page and ask a follow-up without repeating the subject.

## 3. Build the reading interface

See the [frontend implementation plan](frontend.md).

- [ ] Build a library with uploads, indexing progress, retry, metadata editing, and deletion.
- [ ] Add a PDF reader with chapter navigation and saved reading position.
- [ ] Show the book's conversation in a chat sidebar.
- [ ] Open cited pages and highlight supporting passages.
- [ ] Let readers ask about selected text and save highlights and notes.

**Milestone check** — A reader can upload a book, read it, ask about a passage, follow a citation, and resume reading later.

## 4. Prepare for deployment

- [ ] Add authentication and enforce ownership of books, files, vectors, and conversations. Test access across users.
- [ ] Move indexing to a background worker with recoverable jobs.
- [ ] Add Docker Compose and continuous integration for setup, migrations, tests, and startup.
- [ ] Remove raw book passages from logs. Add structured error reporting, monitoring, and AI usage and cost tracking.
- [ ] Back up and test restoring PostgreSQL, uploaded files, and vector indexes together.

**Milestone check** — A deployment can recover from a failed indexing job and a backup restore while keeping users' libraries isolated.

## Later ideas

- [ ] Evaluate Neo4j for questions that require tracing relationships across chapters. Compare results with the existing retrieval evaluation set.
