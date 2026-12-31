import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.errors import register_error_handlers
from app.api.middleware import RequestContextMiddleware, compile_route_templates
from app.api.routes import (
    admin,
    auth,
    chat,
    data,
    documents,
    employees,
    health,
    insights,
    rag,
    sales,
    speech,
    users,
)
from app.core.config import check_model_keys, settings
from app.core.logging import setup_logging
from app.core.metrics import init_label_sets, track_db_pool, track_document_index
from app.core.production import check_production_settings
from app.core.tracing import configure_tracing, flush_tracing

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


@asynccontextmanager
async def runtime_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Build the agent runtime once at startup and close it on shutdown.

    Startup order matters: the MCP server must be connected before its
    tools are discovered, the tools before the agents, and the agents
    and checkpointer before the supervisor graph. AsyncExitStack closes
    whatever was opened, in reverse order, even if startup fails midway.

    Imports are local so tests can build the app (create_app with a
    fake lifespan) without loading models or starting the MCP server.
    """

    from app.agents.domain_agent import build_domain_agents
    from app.agents.knowledge_agent import KNOWLEDGE_DOMAIN, build_knowledge_agent
    from app.agents.mcp_tools import build_all_domain_tools
    from app.auth.security import check_auth_configuration
    from app.core.metrics import LLM_VERSIONS
    from app.core.shared_store import check_shared_store
    from app.database.migrations import check_schema_current
    from app.llm.versions import (
        load_model_digests,
        model_versions,
        prompt_versions,
        search_versions,
    )
    from app.mcp.client import MCPClient
    from app.orchestration.checkpointer import create_checkpointer
    from app.orchestration.supervisor_graph import build_supervisor_graph
    from app.rag.vector_store import initialize_vector_store
    from app.services.chat_service import ChatService
    from app.services.rag_service import RAGService

    # In production, refuse development-only settings (all named at once).
    check_production_settings(settings)
    # Refuse to start without a usable JWT secret.
    check_auth_configuration()
    # And without the keys of the model APIs in use.
    check_model_keys(settings)
    configure_tracing()
    # The model digests every answer records (app.llm.versions).
    await load_model_digests()
    LLM_VERSIONS.info(
        {"prompts": prompt_versions()["set"], **model_versions(), **search_versions()}
    )
    # With REDIS_URL set, refuse to start without Redis (see shared_store).
    check_shared_store()

    async with AsyncExitStack() as stack:
        # Migrations are a deploy step (alembic upgrade head); refuse
        # to start against a database that has not had them.
        check_schema_current()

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
        app.state.mcp_client = None
        flush_tracing()
        logger.info("NEXORA agent runtime stopping")


def create_app(lifespan: Lifespan = runtime_lifespan) -> FastAPI:
    # The interactive docs and the schema describe every route: useful
    # while developing, a map for attackers in production. The frontend
    # gets its types from `python -m app.cli.export_openapi` instead.
    docs = settings.ENVIRONMENT != "production"
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )

    register_error_handlers(app)

    # Middleware added later wraps the earlier ones. CORS is outermost,
    # so even the 500 produced by RequestContextMiddleware carries CORS
    # headers and the browser can read it.
    app.add_middleware(RequestContextMiddleware)
    # Credentials are allowed for one cookie: the httpOnly refresh
    # token, sent only to /auth. Safe with an explicit origin list
    # (never "*"); every other route uses the bearer token.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    api_routers = (
        health.router,
        auth.router,
        chat.router,
        rag.router,
        data.router,
        admin.router,
        users.router,
        employees.router,
        sales.router,
        documents.router,
        insights.router,
        speech.router,
    )
    for router in api_routers:
        app.include_router(router, prefix=API_PREFIX)

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "message": "Welcome to NEXORA Enterprise AI Platform",
            "version": settings.APP_VERSION,
            "api": API_PREFIX,
            **({"docs": "/docs"} if docs else {}),
        }

    if settings.METRICS_ENABLED:
        from app.database.connection import engine

        track_db_pool(engine.pool)
        track_document_index()
        init_label_sets()

        # Outside /api: the web container forwards only /api, so this is
        # reachable on the internal network (Prometheus) and nowhere else.
        @app.get("/metrics", include_in_schema=False)
        def metrics() -> Response:
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    # Route templates for the request metrics' route label.
    routes = [*(route for router in api_routers for route in router.routes)]
    app.state.route_patterns = compile_route_templates(
        [
            *(f"{API_PREFIX}{route.path}" for route in routes if isinstance(route, APIRoute)),
            *(path for route in app.router.routes if (path := getattr(route, "path", None))),
        ]
    )

    return app


setup_logging(settings.LOG_LEVEL, settings.LOG_JSON)
app = create_app()
