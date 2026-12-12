import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app.agents.domain_agent import build_domain_agents
from app.agents.knowledge_agent import KNOWLEDGE_DOMAIN, build_knowledge_agent
from app.agents.mcp_tools import build_all_domain_tools
from app.api.routes import admin, auth, chat, data, health, rag
from app.auth.security import check_auth_configuration
from app.core.config import settings
from app.database.models import create_app_tables
from app.mcp.client import MCPClient
from app.orchestration.checkpointer import create_checkpointer
from app.orchestration.supervisor_graph import build_supervisor_graph
from app.rag.vector_store import initialize_vector_store
from app.services.chat_service import ChatService
from app.services.rag_service import RAGService


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Build the agent runtime once at startup and close it on shutdown.

    Startup order matters: the MCP server must be connected before its
    tools are discovered, the tools before the agents, and the agents
    and checkpointer before the supervisor graph. AsyncExitStack closes
    whatever was opened, in reverse order, even if startup fails midway.
    """

    # Refuse to start without a usable JWT secret.
    check_auth_configuration()

    async with AsyncExitStack() as stack:
        create_app_tables()

        checkpointer, pool = create_checkpointer()
        stack.callback(pool.close)

        mcp_client = MCPClient()
        await mcp_client.connect()
        stack.push_async_callback(mcp_client.disconnect)

        tools_by_domain = await build_all_domain_tools(mcp_client)
        domain_agents = build_domain_agents(tools_by_domain)

        # Company documents: check the chunk table (fails on an old
        # layout without access columns), then load the embedding and
        # reranker models once. Blocking work, so it runs in a thread.
        await asyncio.to_thread(initialize_vector_store)
        rag_service = await asyncio.to_thread(RAGService)
        domain_agents[KNOWLEDGE_DOMAIN] = build_knowledge_agent(rag_service)

        supervisor_graph = build_supervisor_graph(
            domain_agents,
            checkpointer=checkpointer,
        )

        app.state.mcp_client = mcp_client
        app.state.rag_service = rag_service
        app.state.supervisor_graph = supervisor_graph
        app.state.chat_service = ChatService(
            graph=supervisor_graph,
            checkpointer=checkpointer,
        )

        logger.info("NEXORA agent runtime started")

        yield

        app.state.chat_service = None
        app.state.rag_service = None
        logger.info("NEXORA agent runtime stopping")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan
)


app.include_router(health.router)
app.include_router(data.router)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(rag.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")


@app.get("/")
def root():

    return {
        "message": "Welcome to NEXORA Enterprise AI Platform",
        "version": settings.APP_VERSION
    }
