from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.core.ingestion import IngestionPipeline
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.vector_stores.types import MetadataFilters, ExactMatchFilter
from llama_index.core.postprocessor import MetadataReplacementPostProcessor, SentenceTransformerRerank


class LLamaRAGConfig:
    LLM_MODEL = "claude-opus-4-8"
    RERANKER_MODEL = "BAAI/bge-reranker-base"
    RERANKER_TOP_N = 5
    RETRIEVAL_K = 20
    CHUNK_SIZE = 512
    CHUNK_OVERLAP = 50


class LlamaRAGService:
    def __init__(self, config: LLamaRAGConfig, vector_store, embedding_model):
        self.config = config
        self.vector_store = vector_store
        self.embedding_model = embedding_model
        self.pipeline = IngestionPipeline(
            transformations=[
                SentenceSplitter(
                    chunk_size=config.CHUNK_SIZE,
                    chunk_overlap=config.CHUNK_OVERLAP,
                ),
                embedding_model,
            ],
            vector_store=vector_store,
        )

    def save_document(self, document):
        docs = self.load_document(document.file_path)
        for doc in docs:
            doc.metadata["book_id"] = document.book_id
        self.pipeline.run(documents=docs)

    def load_document(self, file_path: str):
        reader = SimpleDirectoryReader(input_files=[file_path])
        return reader.load_data()

    async def query(self, query_str: str, book_id: int):
        index = VectorStoreIndex.from_vector_store(self.vector_store)

        filters = MetadataFilters(
            filters=[ExactMatchFilter(key="book_id", value=book_id)]
        )
        postproc = MetadataReplacementPostProcessor(target_metadata_key="window")
        rerank = SentenceTransformerRerank(
            top_n=self.config.RERANKER_TOP_N,
            model=self.config.RERANKER_MODEL,
        )

        query_engine = index.as_query_engine(
            similarity_top_k=self.config.RETRIEVAL_K,
            filters=filters,
            postprocessors=[postproc, rerank],
        )

        response = await query_engine.aquery(query_str)
        return str(response)
