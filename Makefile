.DEFAULT_GOAL := help

VENV ?= venv
SYSTEM_PYTHON ?= python
ifeq ($(OS),Windows_NT)
PYTHON ?= $(VENV)/Scripts/python.exe
else
PYTHON ?= $(VENV)/bin/python
endif
NPM ?= npm
HOST ?= 127.0.0.1
PORT ?= 8000
PYTEST_ARGS ?=
CHROMA_CONTAINER ?= bookai-chroma

.PHONY: help venv install install-backend install-frontend backend frontend build test test-postgres test-integration migrate db-current chroma-start chroma-stop

help:
	@echo "Run backend and frontend in separate terminals."
	@echo "make install            Create venv and install backend/frontend dependencies"
	@echo "make backend            Start FastAPI with auto-reload"
	@echo "make frontend           Start the Vite development server"
	@echo "make build              Type-check and build the frontend"
	@echo "make test               Run pytest with optional integration tests disabled"
	@echo "make test-postgres      Run tests including PostgreSQL temporary-table tests"
	@echo "make test-integration   Run all tests including local BGE/Chroma integration"
	@echo "make migrate            Apply Alembic migrations"
	@echo "make db-current         Show the current Alembic revision"
	@echo "make chroma-start       Start the existing local Chroma container"
	@echo "make chroma-stop        Stop the existing local Chroma container"
	@echo "Override PYTHON, PORT, PYTEST_ARGS, or CHROMA_CONTAINER as needed."

venv: $(PYTHON)

$(PYTHON):
	"$(SYSTEM_PYTHON)" -m venv "$(VENV)"

install: install-backend install-frontend

install-backend: venv
	"$(PYTHON)" -m pip install -r requirements.txt
	"$(PYTHON)" -m pip install pytest pytest-asyncio alembic

install-frontend:
	$(NPM) --prefix frontend ci

backend:
	"$(PYTHON)" -m uvicorn src.main:app --reload --host "$(HOST)" --port "$(PORT)"

frontend:
	$(NPM) --prefix frontend run dev

build:
	$(NPM) --prefix frontend run build

test: export RUN_POSTGRES_TESTS = 0
test: export RUN_RAG_INTEGRATION_TESTS = 0
test:
	"$(PYTHON)" -m pytest $(PYTEST_ARGS)

test-postgres: export RUN_POSTGRES_TESTS = 1
test-postgres: export RUN_RAG_INTEGRATION_TESTS = 0
test-postgres:
	"$(PYTHON)" -m pytest $(PYTEST_ARGS)

test-integration: export RUN_POSTGRES_TESTS = 1
test-integration: export RUN_RAG_INTEGRATION_TESTS = 1
test-integration: export HF_HUB_OFFLINE = 1
test-integration:
	"$(PYTHON)" -m pytest $(PYTEST_ARGS)

migrate:
	"$(PYTHON)" -m alembic upgrade head

db-current:
	"$(PYTHON)" -m alembic current

chroma-start:
	docker start "$(CHROMA_CONTAINER)"

chroma-stop:
	docker stop "$(CHROMA_CONTAINER)"
