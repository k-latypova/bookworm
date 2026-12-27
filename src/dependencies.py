import asyncio
import os
from enum import Enum

import chromadb
import httpx
from chromadb.errors import ChromaError

from dotenv import load_dotenv


# # Read .env file manually to set HF_TOKEN
# env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
# try:
#     with open(env_path, 'r') as f:
#         for line in f:
#             if line.startswith('HF_TOKEN='):
#                 token = line.strip().split('=',1)[1]
#                 os.environ['HF_TOKEN'] = token
#                 break
# except FileNotFoundError:
#     pass

from functools import lru_cache

from fastapi import Depends, Request
from neo4j import Driver, GraphDatabase
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from sqlalchemy.ext.asyncio import AsyncSession

from src.errors import SearchUnavailableError
from src.db.book_repository import BooksRepository
from src.db.message_repository import MessagesRepository
from src.db.session import get_db
from src.db.vector_store import create_chroma_vector_store
from src.services.books_service import BookService
from src.services.messages_service import MessagesService
from src.services.rag_pipeline import RAGConfig, RAGPipeline
from src.settings import Settings, get_settings
from llama_index.core import Settings as LlamaSettings
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings


load_dotenv()


class RAGBackend(str, Enum):
    LLAMAINDEX = "llamaindex"
    LANGCHAIN = "langchain"


class RAGServiceFactory:
    @staticmethod
    def create_langchain(settings, resources):
        from src.agents.langchain_rag_service import LangchainRAGConfig, LangchainRAGService

        if resources.embedding is None:
            resources.embedding = HuggingFaceEmbeddings(model_name="BAAI/bge-small-en-v1.5")
        client = None
        try:
            client = (
                chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
                if settings.chroma_host
                else chromadb.PersistentClient(path=settings.vector_store_path)
            )
            store = Chroma(
                client=client,
                collection_name=settings.vector_collection_name,
                embedding_function=resources.embedding,
            )
            service = LangchainRAGService(LangchainRAGConfig(), store, resources.embedding, settings)
        except (ValueError, ChromaError, httpx.HTTPError, OSError) as exc:
            raise SearchUnavailableError() from exc
        else:
            resources.client = client
            return service
        finally:
            if client is not None and resources.client is not client:
                client.close()

    @staticmethod
    def create_llamaindex(settings: Settings):
        config = RAGConfig()
        config.vector_store_path = settings.vector_store_path
        config.collection_name = settings.vector_collection_name
        return RAGPipeline(
            embeddings_model=LlamaSettings.embed_model,
            config=config,
            vector_store=get_vector_store(),
        )


@lru_cache
def get_neo4j_driver() -> Driver:
    return GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
    )


@lru_cache
def _get_embeddings_model():
    return HuggingFaceEmbedding(model_name="BAAI/bge-small-en-v1.5")


def get_vector_store():
    settings = get_settings()
    return create_chroma_vector_store(
        settings.vector_store_path,
        settings.vector_collection_name, 
    )

@lru_cache
def build_rag_pipeline() -> RAGPipeline:
    settings = get_settings()
    config = RAGConfig()
    config.vector_store_path = settings.vector_store_path
    config.collection_name = settings.vector_collection_name
    vector_store = get_vector_store()
    return RAGPipeline(
        embeddings_model=LlamaSettings.embed_model,
        config=config,
        vector_store=vector_store,
    )


def get_rag_accessor(request: Request, settings: Settings = Depends(get_settings)):
    resources = request.app.state.rag_resources

    async def acquire():
        if RAGBackend(settings.rag_backend) == RAGBackend.LANGCHAIN:
            return await resources.get(RAGServiceFactory.create_langchain, settings)
        try:
            async with asyncio.timeout(settings.rag_init_timeout_seconds):
                return await asyncio.to_thread(RAGServiceFactory.create_llamaindex, settings)
        except TimeoutError as exc:
            raise SearchUnavailableError() from exc

    return acquire


def get_book_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    create_rag=Depends(get_rag_accessor),
) -> BookService:
    return BookService(BooksRepository(db), settings, create_rag)


def get_messages_service(
    db: AsyncSession = Depends(get_db),
    create_rag=Depends(get_rag_accessor),
    settings: Settings = Depends(get_settings),
) -> MessagesService:
    return MessagesService(
        messages_repo=MessagesRepository(db),
        books_repo=BooksRepository(db),
        create_rag=create_rag,
        settings=settings,
    )
