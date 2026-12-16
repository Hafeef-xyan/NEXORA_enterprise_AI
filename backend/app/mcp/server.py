
import logging

from mcp.server import MCPServer

from app.mcp.scope import ScopedRegistrar
from app.mcp.tools.sales_tools import register_sales_tools
from app.mcp.tools.finance_tools import register_finance_tools
from app.mcp.tools.operations_tools import register_operations_tools
from app.mcp.tools.inventory_tools import register_inventory_tools
from app.mcp.tools.hr_tools import register_hr_tools

logger = logging.getLogger(__name__)


def create_mcp_server() -> MCPServer:
    """
    Create and configure the NEXORA MCP server.
    """

    server = MCPServer(
        name="nexora-business-mcp",
        instructions=(
            "NEXORA Business MCP Server. "
            "Provides authorized business operations "
            "through registered MCP tools."
        ),
    )

    # Register business domain tools. Each runs in the caller's branch
    # scope, sent by the API with every call (app/mcp/scope.py).
    scoped = ScopedRegistrar(server)
    register_sales_tools(scoped)
    register_finance_tools(scoped)
    register_operations_tools(scoped)
    register_inventory_tools(scoped)
    register_hr_tools(scoped)
    
    logger.info("NEXORA MCP server initialized")

    return server


mcp = create_mcp_server()


def run_server() -> None:
    """
    Start the MCP server using stdio transport.
    """

    logger.info("Starting NEXORA MCP server")

    mcp.run(transport="stdio")


if __name__ == "__main__":
    run_server()
