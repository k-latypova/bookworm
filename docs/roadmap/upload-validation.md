# Validate book uploads

[Back to the roadmap](README.md) · Planned

Reject invalid uploads before starting RAG initialization, writing a book to permanent storage, or inserting its metadata into PostgreSQL. Return clear errors that the reading interface can display.

## Current behavior

The [upload endpoint](../../src/controllers/book_controller.py) checks for a missing filename and an empty file. It reads the entire upload into memory without a size limit. The [book service](../../src/services/books_service.py) uses the original filename in the storage path and can commit a book before discovering that the file cannot be parsed. Its successful response includes `indexed`, which is false when RAG initialization or indexing fails. The PDF reader can still open that saved book.

The active [LangChain loader](../../src/agents/langchain_rag_service.py) selects PDF, DOCX, and HTML through case-sensitive extension checks. PDF chapter traversal is already fixed. The installed environment lacks the optional `docx2txt` and `unstructured` packages used by the other two loaders. Supporting those formats requires either installing and declaring their dependencies or implementing local text extraction with a shared validator. The latter is the proposed approach for this task.

## 1. Define the upload contract

Keep the existing multipart field `file` and successful `BookUploadResponse` schema, including the `indexed` flag. Retain PDF, DOCX, and HTML as upload formats. The frontend reader currently supports PDF.

| Condition | HTTP | Expected response |
|---|---:|---|
| Missing multipart file field | 422 | FastAPI validation error |
| Empty file, missing filename, or unsafe filename | 400 | Explain the invalid input |
| File exceeds the configured size limit | 413 | Explain the maximum permitted size |
| Unsupported extension or incompatible declared media type | 415 | List the supported formats |
| Extension does not match the actual content | 415 | Explain the format mismatch |
| Recognized but corrupt, unreadable, or password-protected document | 422 | Explain that the document cannot be processed |
| Valid supported document | 200 | Return the saved book |

- [x] Add a positive `MAX_UPLOAD_BYTES` setting in [settings](../../src/settings.py). Use a proposed default of 100 MiB (104,857,600 bytes), configurable in `.env`. The previously uploaded thesis is approximately 61 MiB and would exceed the earlier 50 MiB proposal.
- [x] Define a single allowlist of supported extensions and compatible media types. Accept uppercase extensions and generic `application/octet-stream` when the actual content passes validation.
- [x] Use a string `detail` for application validation errors and retain FastAPI's standard structure for request validation errors. Add status codes and examples to OpenAPI.

The contract is defined in the shared upload policy and OpenAPI response models. MAX_UPLOAD_BYTES defaults to 100 MiB and accepts positive values. Missing media types and application/octet-stream are compatible only when subsequent content validation succeeds. Step 1 documents the target responses. Runtime size, filename, media type, and parser enforcement are implemented in the following steps.

## 2. Bound upload size and validate filenames

- [x] Add a bounded reader for `UploadFile` that checks the actual file size and reads in chunks. Stop once the configured limit is exceeded. Accept files exactly at the limit. Treat declared size and request headers as optional early rejection hints.
- [x] Close the upload stream on success and failure. Enforce the limit on the file bytes read by the application. FastAPI may already have spooled the multipart body before the route runs. Document this boundary and leave a separate server or proxy request-body limit for deployment.
- [x] Reject path separators, drive or UNC paths, traversal components, NUL and control characters, Windows reserved device names, and filenames ending in spaces or dots. Preserve valid Unicode names and spaces.
- [x] Ensure generated storage names fit the filesystem and the database's `file_location` column. Generate a unique storage identifier with a canonical lowercase extension. Use the client filename as metadata or a validated display component. Confirm the resolved storage path stays inside `FILES_PATH`.
- [x] Share the size and filename rules with direct calls to the book service so callers cannot bypass validation through another entry point.

The controller reads in blocks of at most 64 KiB, requesting at most one byte beyond the limit. The actual byte count is authoritative, regardless of declared size. Its finally block closes the upload. The service repeats size and filename validation for direct callers before any permanent writes or RAG acquisition. Storage names retain validated Unicode text and spaces, prefixed with a UUID and a lowercase extension. Resolved paths are checked against FILES_PATH and the database path length.

## 3. Validate document contents

- [x] Check the actual content in addition to the extension and declared media type. Use the existing parsing libraries where practical. Run blocking validation off the async event loop.
- [x] For PDFs, check the header, open the document using the installed parsers, reject password-protected or unreadable files, and ensure the document has at least one page. Close parser resources on every path. Accept missing outlines and front matter using the completed PDF traversal behavior.
- [x] For DOCX, inspect the ZIP container and required Word document entries. Reject malformed or encrypted archives, avoid extraction to disk, and limit expanded content with a proposed `MAX_DOCX_EXPANDED_BYTES` default of 200 MiB. Use a safe XML parser to extract document paragraphs and verify that the archive contains valid Word content.
- [x] For HTML, validate that the file can be decoded and parsed as an HTML document or fragment. Extract text locally and skip script and style contents. Ensure validation and ingestion do not fetch external resources.
- [x] Declare any newly required parser dependencies in the requirements file and verify that all three formats work in the existing environment.
- [x] Reuse the validated canonical format in the RAG loader. Keep valid uppercase extensions working and avoid inconsistent format decisions between validation and indexing.
- [x] Define document readability checks separately from extraction quality. Scanned PDFs, outline-free PDFs, and files with little extractable text need an explicit indexing outcome in later tasks.

Content validation now runs in the book service via asyncio.to_thread before file or database writes. PDFs are checked using PyMuPDF and pypdf. DOCX and HTML share local parsing functions with ingestion. DOCX archives are checked for required Word content, corruption, encryption, duplicate entries, unsafe XML entities, and expansion limits. HTML parsing extracts local text and removes script, style, and template contents without loading linked resources.

MAX_DOCX_EXPANDED_BYTES defaults to 200 MiB. Archive expansion failures return 413. Content or media type mismatches return 415, and unreadable recognized documents return 422. Generic or omitted MIME types still require content validation. Uppercase extensions work for existing stored files as well as new uploads.

Readability validation accepts outline-free and scanned PDFs, and documents with little text. It does not perform OCR or guarantee nonempty retrieval results. Indexing success remains reported through the existing indexed flag. The PostgreSQL-enabled suite returned 174 passed and one skipped integration test.

## 4. Integrate with the upload flow

The desired order is bounded read, validation, file storage, database insertion, RAG acquisition, and indexing. This preserves the current behavior of saving a readable book even when RAG is unavailable.

- [x] Place validation in the service layer with domain exceptions in [errors.py](../../src/errors.py). Keep the controller responsible for reading the request and mapping errors to HTTP responses.
- [x] Confirm every validation failure occurs before model initialization, persistent file creation, database insertion, or vector writes.
- [x] Release temporary files and parser handles even when validation or resource acquisition fails.
- [x] Return safe error descriptions without exposing local paths, raw parser exceptions, file contents, or credentials.
- [x] Preserve the current indexing and persistence contracts, including HTTP 200 with `indexed: false` when a validated book is saved but RAG initialization or indexing fails. Recovery of that book belongs to the indexing status and retry task.

Integration tests verify the sequence of validated file storage, database insertion, RAG acquisition, and indexing. Initialization and indexing failures preserve HTTP 200 with indexed false. The controller closes the upload stream on success and failures. Direct service calls validate before storage or RAG. PDF metadata is read from an in-memory stream off the event loop.

Unexpected upload and persistence failures return a generic HTTP 500 response. Application upload logs record exception types without raw exception messages or paths. The PostgreSQL-enabled suite passed 182 tests, with one optional local RAG integration test skipped. Persistence recovery after ambiguous database failures remains outside this validation task.

## 5. Verify the implementation

Use synthetic files and temporary directories. Mock RAG resources and repository writes when testing rejection paths.

| Test group | Cases |
|---|---|
| Required input | Missing file, empty file, missing filename |
| Size | Below limit, exactly at limit, one byte over limit, missing or misleading declared size |
| Filename | Valid Unicode, uppercase extension, traversal, backslashes, absolute paths, reserved names, long names |
| Format | Valid PDF, DOCX and HTML, unsupported extension, generic media type, mismatched type, renamed non-document |
| Content | Corrupt and encrypted PDF, PDF without outline, malformed DOCX archive, excessive archive expansion, invalid HTML |
| Side effects | No RAG acquisition, saved file, database record, or vector write for rejected uploads |
| Successful upload | Validated file stored inside the configured directory and indexed using the correct book ID |

- [x] Add controller and service tests for the HTTP contract, size boundaries, and side-effect assertions. Include a direct service call and validation before any RAG initialization.
- [x] Exercise the actual parsers using generated documents. Update existing resource reuse upload fixtures if needed.
- [x] Run an isolated upload-to-query smoke test with real BGE and Chroma and mocked external AI providers. Use a valid synthetic PDF with an outline and remove test data afterward.
- [x] Run the full suite including PostgreSQL tests, verify startup and OpenAPI, and document the supported formats and limits in README. Mark the roadmap item complete once verified.

**Done when** valid documents can still be uploaded and indexed, invalid uploads return predictable HTTP errors before persistent writes, and upload boundaries and temporary resources are covered by tests.


### Final verification

The full suite ran with RUN_POSTGRES_TESTS=1, RUN_RAG_INTEGRATION_TESTS=1 and HF_HUB_OFFLINE=1. All 191 tests passed, with 59 dependency and parser warnings.

The local integration test uploaded two generated PDF books through FastAPI, checked indexed=true, queried them with real cached BGE and local Chroma, and verified saved conversation history and book isolation across an application restart. PostgreSQL used isolated temporary tables and Chroma used a unique test collection. The test cleaned up the collection and uploaded files. External AI responses were mocked, so no paid generation or reranking calls were made. Application startup and GET /openapi.json also passed.

Generated DOCX and HTML documents passed local validation and ingestion tests, including uppercase extensions. Additional tests rejected ZIP CRC corruption, duplicate or encrypted archive entries, unsafe XML, MIME mismatches, and excessive archive expansion. Exact size boundaries, direct service validation, stream cleanup and safe error responses passed.
