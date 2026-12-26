# AGENTS.md

Purpose: Help AI coding agents become productive quickly in this repository.

## Scope And Priority
- This file applies to the whole repo.
- Write all project plans, roadmaps, and implementation checklists in English, regardless of the conversation language.
- Prefer linking to existing docs over repeating them.
- Source docs to consult first:
  - [README.md](README.md)
  - [CLAUDE.md](CLAUDE.md)

## Fast Start Commands
- Create venv: `python -m venv venv`
- Activate (PowerShell): `venv\Scripts\activate`
- Install deps: `pip install -r requirements.txt`
- Run API locally: `uvicorn src.main:app --reload`
- Apply migrations: `alembic upgrade head`
- Run tests: `pytest`

## Architecture Map
- API entrypoint and routing:
  - [src/main.py](src/main.py)
  - [src/controllers/book_controller.py](src/controllers/book_controller.py)
  - [src/controllers/messages_controller.py](src/controllers/messages_controller.py)
- Dependency wiring and backend selection:
  - [src/dependencies.py](src/dependencies.py)
- Business logic (services):
  - [src/services/books_service.py](src/services/books_service.py)
  - [src/services/messages_service.py](src/services/messages_service.py)
- Data access (repositories + ORM/session):
  - [src/db/book_repository.py](src/db/book_repository.py)
  - [src/db/message_repository.py](src/db/message_repository.py)
  - [src/db/models.py](src/db/models.py)
  - [src/db/session.py](src/db/session.py)
- RAG and vector integrations:
  - [src/agents/langchain_rag_service.py](src/agents/langchain_rag_service.py)
  - [src/services/rag_pipeline.py](src/services/rag_pipeline.py)
  - [src/db/vector_store.py](src/db/vector_store.py)
- Settings and errors:
  - [src/settings.py](src/settings.py)
  - [src/errors.py](src/errors.py)

## Project Conventions
- Keep controllers thin: parse/validate request and map domain errors to HTTP errors.
- Put business rules in services, not controllers.
- Put persistence logic in repositories.
- Use settings from [src/settings.py](src/settings.py); avoid hardcoded paths/URLs.
- Maintain UTC-aware timestamps and preserve current model conventions in [src/db/models.py](src/db/models.py).

## Known Pitfalls
- RAG interface mismatch risk:
  - [src/services/books_service.py](src/services/books_service.py) calls `save_document`.
  - [src/services/messages_service.py](src/services/messages_service.py) calls `query`.
  - Verify selected backend from [src/dependencies.py](src/dependencies.py) implements required methods.
- Vector path naming drift:
  - Runtime setting uses `./vec_storage` in [src/settings.py](src/settings.py).
  - Some docs/scripts mention `vector_storage`; align before changing indexing behavior.
- Migration DB target drift:
  - Alembic URL in [alembic.ini](alembic.ini) can differ from app `database_url`; verify both before migration work.
- Destructive DB helper:
  - [src/db/session.py](src/db/session.py) contains `init_db` that drops/recreates tables. Do not enable casually.
- Notebook vs production code:
  - Notebooks are exploratory: [playground.ipynb](playground.ipynb), [pdf_playground.ipynb](pdf_playground.ipynb), [notebooks/langchain_rag.ipynb](notebooks/langchain_rag.ipynb).
  - Keep production changes inside `src/` with service/repository contracts intact.

## Pre-Change Checklist
- Confirm active RAG backend and method compatibility in [src/dependencies.py](src/dependencies.py).
- Confirm storage path consistency across settings, scripts, and docs.
- Confirm DB targets for both app runtime and Alembic.
- Keep boundary discipline: controller -> service -> repository.
- If API schema changes, update service models and endpoint behavior together.
- Run at least targeted tests and a startup smoke check.

## Testing Notes
- Existing tests include chunk-processing behavior in [tests/test_process_chunks.py](tests/test_process_chunks.py).
- If you change chunking/RAG ingestion logic, update or add tests around these flows.

## Additional References
- App setup, endpoints, and migration commands: [README.md](README.md)
- Team workflow notes and environment reminders: [CLAUDE.md](CLAUDE.md)
- Migration environment wiring: [alembic/env.py](alembic/env.py)
