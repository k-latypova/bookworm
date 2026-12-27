# Validate book uploads

[Back to the roadmap](README.md) · Planned

Reject invalid uploads before starting RAG initialization, writing a book to permanent storage, or inserting its metadata into PostgreSQL. Return clear errors that the reading interface can display.

## Current behavior

The [upload endpoint](../../src/controllers/book_controller.py) checks for a missing filename and an empty file. It reads the entire upload into memory without a size limit. The [book service](../../src/services/books_service.py) uses the original filename in the storage path and can commit a book before discovering that the file cannot be parsed. The active [LangChain loader](../../src/agents/langchain_rag_service.py) supports PDF, DOCX, and HTML through case-sensitive extension checks.

## 1. Define the upload contract

Keep the existing multipart field `file` and successful `BookResponse` schema. Retain the three supported formats, with PDF as the primary format for the reader.

| Condition | HTTP | Expected response |
|---|---:|---|
| Missing multipart file field | 422 | FastAPI validation error |
| Empty file, missing filename, or unsafe filename | 400 | Explain the invalid input |
| File exceeds the configured size limit | 413 | Explain the maximum permitted size |
| Unsupported extension or incompatible declared media type | 415 | List the supported formats |
| Extension does not match the actual content | 415 | Explain the format mismatch |
| Recognized but corrupt, unreadable, or password-protected document | 422 | Explain that the document cannot be processed |
| Valid supported document | 200 | Return the saved book |

- [ ] Add a positive `MAX_UPLOAD_BYTES` setting in [settings](../../src/settings.py). Start with a proposed default of 50 MiB (52,428,800 bytes), configurable in `.env`.
- [ ] Define a single allowlist of supported extensions and compatible media types. Accept uppercase extensions and generic `application/octet-stream` when the actual content passes validation.
- [ ] Use a string `detail` for application validation errors and retain FastAPI's standard structure for request validation errors. Add status codes and examples to OpenAPI.

## 2. Bound upload size and validate filenames

- [ ] Add a bounded reader for `UploadFile` that checks the actual file size and reads in chunks. Stop once the configured limit is exceeded. Accept files exactly at the limit. Treat declared size and request headers as optional early rejection hints.
- [ ] Close the upload stream on success and failure. Account for FastAPI's multipart parsing before the route runs. Document whether the limit covers application reads or also bounds the HTTP request body, including multipart overhead.
- [ ] Reject path separators, drive or UNC paths, traversal components, NUL and control characters, Windows reserved device names, and filenames ending in spaces or dots. Preserve valid Unicode names and spaces.
- [ ] Ensure generated storage names fit the filesystem and the database's `file_location` column. Generate a unique storage identifier with a canonical lowercase extension. Use the client filename as metadata or a validated display component. Confirm the resolved storage path stays inside `FILES_PATH`.
- [ ] Share the size and filename rules with direct calls to the book service so callers cannot bypass validation through another entry point.

## 3. Validate document contents

- [ ] Check the actual content in addition to the extension and declared media type. Use the existing parsing libraries where practical. Run blocking validation off the async event loop.
- [ ] For PDFs, check the header, open the document, reject password-protected or unreadable files, and ensure the document has at least one page. Close parser resources on every path. A missing outline is valid and should be handled by the separate PDF ingestion task.
- [ ] For DOCX, inspect the ZIP container and required Word document entries. Reject malformed or encrypted archives and bound the expanded content before passing it to a parser.
- [ ] For HTML, validate that the file can be decoded and parsed as HTML. Ensure validation and ingestion do not fetch external resources.
- [ ] Reuse the validated canonical format in the RAG loader. Keep valid uppercase extensions working and avoid inconsistent format decisions between validation and indexing.
- [ ] Define document readability checks separately from extraction quality. Scanned PDFs, outline-free PDFs, and files with little extractable text need an explicit indexing outcome in later tasks.

## 4. Integrate with the upload flow

The desired order is bounded read, validation, RAG acquisition, file storage, database insertion, and indexing.

- [ ] Place validation in the service layer with domain exceptions in [errors.py](../../src/errors.py). Keep the controller responsible for reading the request and mapping errors to HTTP responses.
- [ ] Confirm every validation failure occurs before model initialization, persistent file creation, database insertion, or vector writes.
- [ ] Release temporary files and parser handles even when validation or resource acquisition fails.
- [ ] Return safe error descriptions without exposing local paths, raw parser exceptions, file contents, or credentials.
- [ ] Preserve the current indexing and persistence contracts. Recovery after a successfully validated book fails indexing belongs to the indexing status and retry task.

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

- [ ] Add controller and service tests for the HTTP contract, size boundaries, and side-effect assertions. Include a direct service call and validation before any RAG initialization.
- [ ] Exercise the actual parsers using generated documents. Update existing resource reuse upload fixtures if needed.
- [ ] Run an isolated upload-to-query smoke test with real BGE and Chroma and mocked external AI providers. Use a valid synthetic PDF with an outline and remove test data afterward.
- [ ] Run the full suite including PostgreSQL tests, verify startup and OpenAPI, and document the supported formats and limits in README. Mark the roadmap item complete once verified.

**Done when** valid documents can still be uploaded and indexed, invalid uploads return predictable HTTP errors before persistent writes, and upload boundaries and temporary resources are covered by tests.
