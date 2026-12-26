# from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
# from llama_index.core.response_synthesizers import CompactAndRefine
# from llama_index.core.postprocessor.llm_rerank import LLMRerank
# from llama_index.core.workflow import (
#     Context,
#     Workflow,
#     StartEvent,
#     StopEvent,
#     step,
#     Event
# )

# from llama_index.llms.openrouter import OpenRouter
# from llama_index.embeddings.huggingface import HuggingFaceEmbedding
# from llama_index.core.schema import NodeWithScore

# class RetrieverEvent(Event):
#     """Result of running retrieval"""

#     nodes: list[NodeWithScore]


# class RerankEvent(Event):
#     """Result of running reranking on retrieved nodes"""

#     nodes: list[NodeWithScore]


# class RAGWorkflow(Workflow):
#     @step
#     async def ingest(self, ctx: Context, ev: StartEvent) -> StopEvent | None:
#         pass

#     @step
#     async def retrieve(self, ctx:Context, ev: StartEvent) -> RetrieverEvent | None:
#         pass

#     @step
#     async def rerank(self, ctx: Context, ev: RetrieverEvent) -> RerankEvent | None:
#         pass


#     @step
#     async def synthesize(self, ctx: Context, ev: RerankEvent) -> StopEvent:
#         pass