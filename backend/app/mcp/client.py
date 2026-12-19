import logging
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, cast

from mcp import Client, StdioServerParameters
from mcp_types import RequestParamsMeta

logger = logging.getLogger(__name__)
_BACKEND_ROOT = str(Path(__file__).resolve().parents[2])


class MCPClient:
    """
    Manages the connection between NEXORA backend
    and the NEXORA MCP server.
    """

    def __init__(self) -> None:

        self.server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp.server"],
            cwd=_BACKEND_ROOT,
            # The server is NEXORA's own code and reads the same settings
            # (DATABASE_URL and the rest). Without env, the MCP library
            # passes only a few safe variables (PATH, HOME...), which is
            # meant for third-party servers: settings then come only from
            # a .env file, which a container does not have.
            env=dict(os.environ),
        )

        self._client: Client | None = None
        self._exit_stack: AsyncExitStack | None = None

    async def connect(self) -> None:
        """
        Establish the MCP server connection.
        """

        if self._client is not None:
            logger.warning("MCP client is already connected")
            return

        self._exit_stack = AsyncExitStack()

        try:
            self._client = await self._exit_stack.enter_async_context(Client(self.server_params))

            logger.info("Connected to NEXORA MCP server")

        except Exception:
            logger.exception("Failed to connect to MCP server")

            await self._exit_stack.aclose()

            self._exit_stack = None
            self._client = None

            raise

    async def disconnect(self) -> None:
        """
        Close the MCP connection and server subprocess.
        """

        if self._exit_stack is not None:
            await self._exit_stack.aclose()

        self._exit_stack = None
        self._client = None

        logger.info("Disconnected from NEXORA MCP server")

    def _get_client(self) -> Client:
        """
        Return the active MCP client.
        """

        if self._client is None:
            raise RuntimeError("MCP client is not connected. Call connect() first.")

        return self._client

    async def list_tools(self) -> list:
        """
        Discover tools exposed by the MCP server.
        """

        client = self._get_client()

        result = await client.list_tools()

        return result.tools

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None,
    ):
        """
        Execute an MCP tool by name.

        `meta` travels as the request's _meta: out-of-band data such as
        the caller's branch scope, which the model cannot set.
        """

        client = self._get_client()

        logger.info("Calling MCP tool: %s", tool_name)

        result = await client.call_tool(
            tool_name,
            arguments or {},
            # The SDK's type lists only its own keys; ours add the scope.
            meta=cast(RequestParamsMeta | None, meta),
        )

        if result.is_error:
            logger.error(
                "MCP tool execution failed: %s",
                tool_name,
            )

        return result

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):
        await self.disconnect()
