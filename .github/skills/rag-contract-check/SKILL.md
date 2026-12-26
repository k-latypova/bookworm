---
name: rag-contract-check
description: "Validate RAG backend contract compatibility before backend edits in BookAI. Use when changing src/dependencies.py, src/services/books_service.py, src/services/messages_service.py, src/services/rag_pipeline.py, or src/agents/langchain_rag_service.py. Checks required methods, detects interface drift, and proposes minimal-safe fixes."
argument-hint: "Optional: scope (langchain|llamaindex|both) and strictness (report-only|propose-fix)"
user-invocable: true
disable-model-invocation: false
---

# RAG Contract Check

## Outcome
Produce a compatibility report that confirms whether the selected RAG backend implements all methods expected by service callers, then provide either:
- pass: no action needed
- fail: minimal fix options ordered by safety

## When To Use
- You modify any RAG backend implementation.
- You change dependency wiring in src/dependencies.py.
- You update service calls in books or messages flows.
- You investigate upload indexing failures or chat query failures.

## Inputs
- Optional backend scope: langchain, llamaindex, or both.
- Optional mode:
  - report-only: detect and explain mismatches
  - propose-fix: include concrete patch plan

## Procedure
1. Identify caller expectations.
- Inspect src/services/books_service.py for the RAG method used during upload/index flow.
- Inspect src/services/messages_service.py for the RAG method used during message/query flow.
- Build required method list from actual call sites.

2. Identify backend factory outputs.
- Inspect src/dependencies.py and map each rag_backend value to the concrete class returned.
- Confirm whether each branch can be selected by runtime settings.

3. Verify backend implementations.
- Inspect src/agents/langchain_rag_service.py and src/services/rag_pipeline.py.
- For each concrete backend class, check whether all required methods exist with compatible signatures.

4. Evaluate contract matrix.
- Build matrix: required method x backend implementation.
- Mark pass/fail per backend.
- Highlight high-risk mismatches where factory can return a backend missing a required method.

5. Branch on result.
- If all required methods exist: return pass report and stop.
- If mismatch exists: propose minimal-safe options in this order.
  1) adapter layer that normalizes method names
  2) add missing method wrapper on backend class
  3) change service call sites only if both methods are intentionally deprecated
- Include regression risk notes for each option.

6. Verify safety before code edits.
- Reconfirm controller-service-repository boundaries remain intact.
- Reconfirm settings-driven backend selection is unchanged unless explicitly intended.

7. Validate outcome.
- Run targeted tests affecting chunking and RAG-related flows in tests/test_process_chunks.py.
- Perform startup smoke check for dependency wiring.
- Report final status: compatible or still mismatched.

## Decision Points
- Scope selection:
  - If user passes scope, constrain checks to that backend.
  - Otherwise check both backend branches from src/dependencies.py.
- Fix strategy:
  - Default to report-only unless user asks for edits.
  - If editing, prefer wrappers/adapters over broad refactors.

## Quality Criteria
- Required methods are derived from current service call sites, not assumptions.
- Every backend selectable by settings is evaluated.
- Report includes exact file locations for each required call and implementation.
- Suggested fixes preserve existing API behavior and minimize regression risk.

## Completion Checklist
- Caller method inventory completed.
- Factory mapping completed.
- Backend method matrix completed.
- Pass/fail status produced for each backend in scope.
- If fail, minimal-safe fix options documented with risk notes.
- Validation commands/tests identified and run when edits are made.

## References
- ../../AGENTS.md
- ../../.github/instructions/backend-boundaries.instructions.md
- ../../src/dependencies.py
- ../../src/services/books_service.py
- ../../src/services/messages_service.py
- ../../src/services/rag_pipeline.py
- ../../src/agents/langchain_rag_service.py
- ../../tests/test_process_chunks.py
