
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.api.routes import health, data, rag
from app.mcp.client import MCPClient


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Startup
    mcp_client = MCPClient()

    await mcp_client.connect()

    app.state.mcp_client = mcp_client

    yield

    # Shutdown
    await mcp_client.disconnect()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan
)


app.include_router(health.router)
app.include_router(data.router)
app.include_router(rag.router, prefix="/api/v1")


@app.get("/")
def root():

    return {
        "message": "Welcome to NEXORA Enterprise AI Platform",
        "version": settings.APP_VERSION
    }
