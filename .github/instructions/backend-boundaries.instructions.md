---
applyTo: "src/**/*.py"
description: "Use when editing backend API flow, services, repositories, or dependency wiring in BookAI. Enforces controller-service-repository boundaries and project-specific backend guardrails."
---

# Backend Boundaries

## Layering Rules
- Preserve the architecture flow: controller -> service -> repository.
- Keep request/response parsing and HTTP concerns in controllers.
- Keep business rules and orchestration in services.
- Keep database persistence details in repositories.
- Do not bypass services from controllers to call repositories directly unless an existing module pattern already requires it.

## Controller Rules
- Controllers should stay thin and delegate behavior to services.
- Map domain/application errors to HTTP errors at the controller boundary.
- Avoid embedding persistence logic, vector-store logic, or long business workflows in controllers.
- Update endpoint schema behavior together with service-level models when response or request shape changes.

## Service Rules
- Services are the source of business behavior.
- Validate domain-level invariants in services, not in repositories.
- Use settings from src/settings.py and injected dependencies; avoid hardcoded runtime paths, URLs, or credentials.
- When touching RAG paths, verify backend compatibility with methods expected by service callers.

## Repository Rules
- Repositories own ORM/session access and query composition.
- Keep repository methods focused on data access and model persistence.
- Avoid placing HTTP handling or cross-module workflow logic in repositories.

## Dependency Wiring Rules
- Prefer dependency injection through src/dependencies.py.
- Keep backend selection logic centralized and compatible with service interfaces.
- If changing RAG backend wiring, verify both upload/index flow and message/query flow continue to work.

## Guardrails For Risky Areas
- Before migration work, verify runtime database URL and Alembic URL target the intended database.
- Be careful with destructive helpers in src/db/session.py; do not enable table reset behavior casually.
- Keep notebook experiments in notebook paths and keep production logic in src/.

## Validation Checklist
- For endpoint changes: test controller behavior and schema mapping.
- For service changes: run affected unit tests and check cross-layer contracts.
- For repository changes: verify read/write paths used by controllers still behave as expected.
- For RAG changes: verify backend-specific method compatibility used by both books and messages flows.

## Reference Files
- AGENTS.md
- README.md
- CLAUDE.md
- src/dependencies.py
- src/controllers/book_controller.py
- src/controllers/messages_controller.py
- src/services/books_service.py
- src/services/messages_service.py
- src/db/book_repository.py
- src/db/message_repository.py
- src/settings.py
