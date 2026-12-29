# 📚 BookWorm — AI-Powered Book Assistant

[Roadmap and remaining work](docs/roadmap/README.md)

### Development commands

Run `make help` from the repository root to list the available commands. The Makefile requires GNU Make. On Windows it uses `venv/Scripts/python.exe`, and on macOS/Linux it uses `venv/bin/python`. Activation of the virtual environment is optional when using these targets.

| Command | Purpose |
|---|---|
| `make install` | Create the Python environment and install backend, test, migration, and frontend dependencies |
| `make backend` | Start FastAPI on port 8000 with auto-reload |
| `make frontend` | Start Vite in a second terminal |
| `make build` | Type-check and build the frontend |
| `make test` | Run tests with optional database and local RAG integration tests disabled |
| `make test-postgres` | Include PostgreSQL tests using temporary tables |
| `make test-integration` | Include PostgreSQL and real local BGE/Chroma integration tests with mocked AI providers |
| `make migrate` / `make db-current` | Apply migrations or inspect the current database revision |
| `make chroma-start` / `make chroma-stop` | Start or stop the existing `bookai-chroma` Docker container |

PostgreSQL must be available for database tests. The RAG integration tests also need Chroma running and BGE weights already cached. Configure the application in `.env` before starting it or running migrations. `make install` uses the existing requirements file. Dependency completeness and version pinning remain tracked in the roadmap.

For example, run `make test PYTEST_ARGS="tests/test_haiku.py -q"` to select tests. Use `make backend PORT=8002` to change the backend port, and set `BOOKWORM_API_URL` for the frontend proxy accordingly. Variables such as `VENV`, `PYTHON`, `SYSTEM_PYTHON`, `NPM`, and `CHROMA_CONTAINER` can also be overridden.

### Local library interface

Start the API on port 8000, then run `npm ci` and `npm run dev` from `frontend/` with Node.js 22.12 or later. Open the local URL printed by Vite. Its development proxy forwards `/api` requests to FastAPI. Set `BOOKWORM_API_URL` to use another backend address. Run `npm run build` for the type check and production bundle.

BookWorm is a **RAG (Retrieval-Augmented Generation)** application that lets you upload PDF books and interact with them via an AI-powered chat interface. It uses vector embeddings to semantically index book content and an LLM agent to answer questions grounded in the uploaded material.

---

## 🏗️ Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Web Framework** | [FastAPI](https://fastapi.tiangolo.com/) | REST API, request validation, OpenAPI docs |
| **AI / RAG** | [LlamaIndex](https://www.llamaindex.ai/) | RAG pipeline, query engine, agent orchestration |
| **Embeddings** | [HuggingFace Embeddings](https://huggingface.co/sentence-transformers) (`llama-index-embeddings-huggingface`) | Converts text chunks to vector embeddings |
| **Vector Store** | [ChromaDB](https://www.trychroma.com/) | Stores and retrieves semantic embeddings |
| **Relational DB** | [PostgreSQL](https://www.postgresql.org/) + [SQLAlchemy](https://www.sqlalchemy.org/) | Persistent storage for book metadata & chat history |
| **DB Migrations** | [Alembic](https://alembic.sqlalchemy.org/) | Schema versioning and migrations |
| **PDF Parsing** | [pypdf](https://pypdf.readthedocs.io/) | Extracts text content from uploaded PDF files |
| **Settings** | [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) | Environment-based configuration management |
| **ASGI Server** | [Uvicorn](https://www.uvicorn.org/) | High-performance async server for FastAPI |
| **Runtime** | Python 3.11+ | Language runtime |

---

## 📁 Project Structure

```
bookai/
├── src/
│   ├── main.py               # FastAPI app entry point
│   ├── settings.py           # App configuration (reads from .env)
│   ├── dependencies.py       # FastAPI dependency injection
│   ├── data_models.py        # Shared Pydantic models
│   ├── errors.py             # Custom exception classes
│   ├── controllers/
│   │   └── book_controller.py  # /books REST endpoints
│   ├── services/
│   │   ├── books_service.py    # Book upload & management logic
│   │   ├── chat_service.py     # Chat session management
│   │   ├── messages_service.py # Message handling
│   │   ├── rag_pipeline.py     # RAG query pipeline
│   │   └── models.py           # Service-level Pydantic models
│   ├── db/
│   │   ├── models.py           # SQLAlchemy ORM models
│   │   ├── session.py          # DB session management
│   │   ├── book_repository.py  # Book data access layer
│   │   ├── message_repository.py
│   │   └── vector_store.py     # ChromaDB integration
│   └── agents/
│       ├── workflow.py         # LlamaIndex agent workflow
│       └── rag_worflow.py      # RAG-specific workflow steps
├── alembic/                  # Database migration scripts
├── alembic.ini               # Alembic configuration
├── books/                    # Uploaded PDF file storage
├── vector_storage/           # ChromaDB persistent storage
├── requirements.txt          # Python dependencies
├── .env                      # Environment variables (not committed)
└── playground.ipynb          # Jupyter notebook for experimentation
```

---

## ⚙️ Prerequisites

- **Python 3.11+**
- **PostgreSQL** running locally (default: `localhost:5432`)
- A **HuggingFace API token** (for downloading embedding models)
- An **Anthropic API key** for Claude Haiku and a **Cohere API key** for reranking

---

## 🚀 Getting Started

### 1. Clone the repository

```bash
git clone <repository-url>
cd bookai
```

### 2. Create and activate a virtual environment

```powershell
# Windows (PowerShell)
python -m venv venv
venv\Scripts\activate
```

```bash
# macOS / Linux
python -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root (copy the structure below):

```env
# HuggingFace token for downloading embedding models
HF_TOKEN=your_huggingface_token_here

# Answer generation and retrieval reranking
ANTHROPIC_API_KEY=your_anthropic_api_key_here
ANTHROPIC_MODEL=claude-haiku-5-5
COHERE_API_KEY=your_cohere_api_key_here

# PostgreSQL connection URL
DATABASE_URL=postgresql+psycopg://postgres:your_password@localhost:5432/bookai
```

> **Note:** Never commit your `.env` file to source control.

### 5. Set up the database

Ensure PostgreSQL is running and the `bookai` database exists, then apply migrations:

```bash
alembic upgrade head
```

### 6. Start the application

```bash
uvicorn src.main:app --reload
```

The API will be available at **`http://localhost:8000`**.

The `--reload` flag enables hot-reloading during development. For production, omit it.

---

## 📖 API Documentation

FastAPI automatically generates interactive API documentation. Once the server is running, visit:

| Interface | URL | Description |
|---|---|---|
| **Swagger UI** | [`http://localhost:8000/docs`](http://localhost:8000/docs) | Interactive API explorer — try endpoints directly in the browser |
| **ReDoc** | [`http://localhost:8000/redoc`](http://localhost:8000/redoc) | Clean, readable API reference documentation |
| **OpenAPI JSON** | [`http://localhost:8000/openapi.json`](http://localhost:8000/openapi.json) | Raw OpenAPI 3.x schema (useful for code generation) |

### Using a local Chroma server with LangChain

When the embedding model is already cached and Hugging Face is unreachable, start Uvicorn with `HF_HUB_OFFLINE=1` in its environment. A successful upload includes `indexed`. If it is false, the PDF and its library record were saved but indexing did not finish.

If Windows Application Control blocks the embedded Chroma module, the API can connect to a Chroma server. For the existing local Docker container, start Docker Desktop and run `docker start bookai-chroma` before starting Uvicorn. Set these values in `.env` and restart the API.

```dotenv
CHROMA_HOST=127.0.0.1
CHROMA_PORT=8001
```

The server stores new vectors in the Docker volume `bookai_chroma_158`. The original `vec_storage` directory is a separate snapshot. Back up the volume before removing it. Leave `CHROMA_HOST` unset for embedded storage.

### Diagnosing message requests

See [message processing, errors, and logging](docs/message-processing.md) for the implemented request flow, error responses, timeouts, and log fields.

Copy the `X-Request-ID` response header from `POST /messages` and search the server output for that UUID. The `bookworm.messages` logger emits JSON events. Each `stage_finished` event reports elapsed milliseconds. Search attempts are part of retrieval, so their times overlap the retrieval total. Reranking reports input and result counts.

The final `request_finished` event includes the HTTP status, failure stage, error type, and persistence outcome. If `persistence` is `unknown`, check the book's history before retrying. The database may have committed the pair even though the client lost the acknowledgement.

### Available Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/books/upload` | Upload a PDF book for indexing |
| `GET` | `/books/` | List books with `page` (default 1) and `page_size` (default 10) |
| `GET` | `/books/{book_id}` | Get metadata for a specific book |
| `PATCH` | `/books/{book_id}` | Update book metadata (title, author, ISBN, etc.) |

---

## 🔧 Configuration Reference

All settings are managed via `src/settings.py` and can be overridden through environment variables or the `.env` file:

| Setting | Default | Description |
|---|---|---|
| `RAG_INIT_TIMEOUT_SECONDS` | `120` | Maximum wait for model and Chroma initialization on a question |
| `RETRIEVAL_TIMEOUT_SECONDS` | `30` | Total wait for retrieval, including chapter fallbacks |
| `COHERE_TIMEOUT_SECONDS` | `15` | Reranking timeout, SDK retries disabled |
| `ANTHROPIC_TIMEOUT_SECONDS` | `60` | Timeout per rewrite or generation call, SDK retries disabled |
| `CHAT_HISTORY_MAX_MESSAGES` | `8` | Latest messages included in conversation context. Zero disables history |
| `CHAT_HISTORY_MAX_CHARS_PER_MESSAGE` | `2000` | Maximum characters per history message |
| `APP_NAME` | `BookWorm` | Application name shown in API docs |
| `MAX_UPLOAD_BYTES` | `104857600` | Maximum file bytes read by the upload endpoint (100 MiB) |
| `FILES_PATH` | `./books` | Directory where uploaded PDFs are stored |
| `DATABASE_URL` | `postgresql+psycopg://...` | PostgreSQL connection string |
| `VECTOR_STORE_PATH` | `./vector_storage` | ChromaDB persistence directory |
| `VECTOR_COLLECTION_NAME` | `books` | Name of the ChromaDB collection |

See [message processing and conversation history](docs/message-processing.md) for the request flow, additional Haiku calls on follow-ups, and diagnostic logs.

---

## 🧪 Development & Experimentation

The `playground.ipynb` and `pdf_playground.ipynb` Jupyter notebooks are available for interactive experimentation with the RAG pipeline and PDF parsing:

```bash
pip install jupyter
jupyter notebook playground.ipynb
```

---

## 🗄️ Database Migrations

This project uses **Alembic** for schema management.

```bash
# Apply all pending migrations
alembic upgrade head

# Roll back the last migration
alembic downgrade -1

# Generate a new migration after changing ORM models
alembic revision --autogenerate -m "describe your change"

# Check current migration status
alembic current
```


### Upload size and filename rules

Uploads are limited to 100 MiB by default. Set MAX_UPLOAD_BYTES in .env to change the positive byte limit. Files exactly at the limit are accepted. Oversized files return HTTP 413, unsafe or empty filenames return HTTP 400, and unsupported extensions return HTTP 415. Supported extensions are PDF, DOCX and HTML, case-insensitively.

Names containing paths, control characters, Windows reserved device names, trailing spaces or dots are rejected. Valid Unicode names and spaces are preserved with a generated UUID prefix and lowercase extension. File paths must remain inside FILES_PATH.

The limit bounds application reads after multipart parsing. FastAPI may already have spooled the request before the route executes. A server or proxy request-body limit must account for multipart overhead separately. Content and declared media type are checked before saving. Generic or omitted MIME types are accepted only when document validation succeeds. Unreadable or password-protected documents return HTTP 422.


PDF validation uses PyMuPDF and pypdf and accepts documents without an outline. DOCX validation checks the Word archive and extracts paragraphs using defusedxml. MAX_DOCX_EXPANDED_BYTES limits expanded archive content to 200 MiB by default. HTML parsing uses Beautiful Soup locally, discards scripts and styles, and does not fetch external resources. Uppercase file extensions are accepted.

Validation checks document readability. Scanned PDFs and documents with little extractable text can still require OCR or further indexing support.
