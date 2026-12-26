from llama_index.core.agent.workflow import FunctionAgent, AgentWorkflow
from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.vector_stores.types import MetadataFilters, ExactMatchFilter
from llama_index.core.indices.query.query_transform import HyDEQueryTransform
from llama_index.core.query_engine import TransformQueryEngine
from llama_index.core.tools import QueryEngineTool
from llama_index.core.agent.workflow.workflow_events import AgentWorkflowStartEvent
from llama_index.core.postprocessor import MetadataReplacementPostProcessor, SentenceTransformerRerank


class WorkflowConfig:
    persist_dir = "./vec_storage"
    metadata_key: str = None
    metadata_value: str = None


class BookAssistantWorkflow:
    def __init__(self, config: WorkflowConfig, llm, book_id: int,
                 vector_store):
        self.config = config
        self.vector_store = vector_store
        self._init_index(book_id)
        self.llm = llm
        
        self.workflow = self.__get_workflow()

    def _init_index(self, book_id: int):
        # storage_context = StorageContext.from_defaults(persist_dir=self.config.persist_dir)
        self.index = VectorStoreIndex.from_vector_store(
            self.vector_store,
            index_struct_kwargs={"metadata": {"book_id": book_id}}
        )

        postproc = MetadataReplacementPostProcessor(target_metadata_key="window")
        rerank = SentenceTransformerRerank(
            top_n=5, model="BAAI/bge-reranker-base"
        )

        # Apply metadata filter if specified
        # if self.config.metadata_key and self.config.metadata_value:
        #     filters = MetadataFilters(
        #         filters=[
        #             ExactMatchFilter(
        #                 key="book_id",
        #                 value=book_id
        #             )
        #         ]
        #     )
        self.query_engine = self.index.as_query_engine(
                                                       similarity_top_k=10,
                                                       postprocessors=[postproc, rerank])
    
    def __get_workflow(self):
        hyde_transform = HyDEQueryTransform(llm=self.llm, include_original=True)
        hyde_query_engine = TransformQueryEngine(
            self.query_engine,
            query_transform=hyde_transform,
        )

        book_hyde_tool = QueryEngineTool.from_defaults(
            query_engine=hyde_query_engine,
            name="book_semantic_hyde",
            description="Answer questions about the indexed book using HyDE-enhanced embeddings for improved semantic understanding. Use this for content, themes, events, and explanations grounded in the book.",
            return_direct=False,
        )

        book_tool = QueryEngineTool.from_defaults(
            query_engine=self.query_engine,
            name="book_exact_query",
            description="Answer questions about the indexed book using exact keyword matching. Use this for specific information, direct quotes, or precise data retrieval.",
            return_direct=False
        )

        agent = FunctionAgent(
            name="book_agent",
            description="Agent that answers book questions using either HyDE-enhanced or exact queries based on context.",
            system_prompt="Evaluate the question and decide whether to use HyDE-enhanced queries (for complex/nuanced questions) or exact queries (for specific information). Use book_qa tool for exact queries and HyDE-enhanced queries otherwise. Ground answers in retrieved context.",
            tools=[book_hyde_tool, book_tool],
            llm=self.llm,
        )

        #agent.run("Test Message")

        workflow = AgentWorkflow([agent], root_agent="book_agent")
        # return workflow
        return workflow
    
    async def run(self, msg: str):
        start_event = AgentWorkflowStartEvent(user_msg=msg)
        response = await self.workflow.run(start_event=start_event)
        return response
        


    