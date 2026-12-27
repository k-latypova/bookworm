# Fix PDF chapter traversal

[Back to the roadmap](README.md) · Planned

PDF ingestion must preserve every extracted text chunk in document order, including pages that have no matching outline entry. Chapter and section metadata should improve retrieval whenever the PDF provides usable outline information.

## Reproduced failure

The uploaded `thesis_final.pdf` contains 71 pages, 61 outline entries, nine top-level chapters, and 448 extracted chunks using the current splitter settings. Its first outline entry, Abstract, starts on physical page 2. The first chunk is on physical page 1.

The current [PDFDocumentLoader.process_chunks](../../src/agents/langchain_rag_service.py) moves the chapter index forward whenever the current chunk falls outside the current chapter. When the chunk precedes the first chapter, the same chunk is compared against every chapter until the index exceeds the list length. This raises `IndexError: list index out of range`.

The same unsafe access can occur with an empty outline or when a chunk falls after the final available chapter. Fixing this precedes [upload validation](upload-validation.md) because a readable PDF with front matter should be accepted.

## 1. Capture the regression

- [ ] Extend [test_process_chunks.py](../../tests/test_process_chunks.py) with a fixture containing a cover page, a first chapter starting on page 2, and text on both pages. Reproduce the exception.
- [ ] Add cases for a PDF without an outline, an exhausted chapter tree, and an empty chunk list.
- [ ] Strengthen existing tests that currently only verify that processing runs without raising. Assert the exact chapter path, chunk count, and output order.

## 2. Make chapter traversal safe

Keep the existing `process_chunks()` return contract of `(Document, chapter_path)` pairs. An empty path represents a chunk without known chapter metadata. Retain zero-based physical page numbers internally.

| Chunk position | Action |
|---|---|
| Before the current chapter | Return the chunk with an empty path and continue to the next chunk |
| Within a chapter | Attach the matching chapter and any applicable nested section |
| After the current chapter | Advance the chapter cursor while entries remain |
| No outline or no remaining matching chapter | Return the chunk with an empty path |

- [ ] Check chapter cursor bounds before accessing the tree. Ensure every loop iteration advances the chunk or chapter cursor.
- [ ] Preserve every chunk exactly once, including front matter, pages without outline entries, and any text beyond the available chapter ranges.
- [ ] Handle missing or unusable page metadata by preserving the chunk without a chapter assignment.
- [ ] Keep outline page conversion consistent with the physical PDF page metadata. Ignore unusable outline destinations without discarding text.

## 3. Handle chapter and section boundaries

- [ ] Define shared-page behavior for adjacent chapters and sections. Use an explicit heading match when present to switch to the next chapter or section. When the heading is missing, use a deterministic boundary rule that preserves the current assignment until a clear transition.
- [ ] Verify several chunks on the same transition page, including content before and after the heading. Keep subsequent chunks in the new chapter once the transition occurs.
- [ ] Review nested outline construction. Close descendants at the parent boundary and prevent a section from extending into an unrelated chapter. Cover transitions from deeper levels to a new parent and multiple entries starting on the same page.
- [ ] Retain existing correct assignments for passages fully inside chapters and sections.

## 4. Preserve retrieval behavior

- [ ] Verify that `LangchainRAGService.load_document()` handles an empty chapter path. Keep raw text, physical page, book ID during indexing, and other available metadata. Use the existing generic embedding context for chunks without chapter information.
- [ ] Check that missing chapter metadata can be stored in Chroma and retrieved by book ID. Chapter-scoped retrieval should keep its existing fallback to book-wide search when no matching chapter is found.
- [ ] Keep reindexing and retry behavior for existing failed uploads separate from the traversal algorithm. After verifying the fix, inspect the failed book record and its existing vector count before retrying indexing to avoid duplicate vectors or duplicate book records.

## 5. Verify the fix

- [ ] Run the chapter processing tests and confirm that the original regression passes.
- [ ] Process the actual local `thesis_final.pdf` with the same splitter settings. Verify that all 448 extracted chunks are returned exactly once, in the original order, with front matter retained and the Abstract assigned to its matching pages. Reconcile any difference in extraction count before proceeding.
- [ ] Generate small PDFs with front matter, no outline, nested sections, and shared-page chapter boundaries. Verify the text and chapter paths using the actual PDF parsers.
- [ ] Index a synthetic PDF in an isolated Chroma collection using real local BGE. Verify book-specific retrieval with and without chapter metadata. Use mocked external providers for the upload-to-answer smoke test and remove the test data afterward.
- [ ] Run the full suite including PostgreSQL tests, verify FastAPI startup, and update the roadmap.

**Done when** readable PDFs with incomplete or absent outline information can be processed without an index error, all extracted text is preserved, and chapter metadata remains accurate for the tested boundaries.
