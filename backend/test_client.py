
import asyncio

from mcp import Client
from mcp.client.stdio import StdioServerParameters


async def main():

    server = StdioServerParameters(
        command="python",
        args=["test_mcp.py"],
    )

    async with Client(server) as client:

        print("Connected to MCP server!")

        tools = await client.list_tools()

        print("\nAvailable tools:")

        for tool in tools.tools:
            print(tool.name, "-", tool.description)

        result = await client.call_tool("ping", {})

        print("\nTool result:")
        print(result)


if __name__ == "__main__":
    asyncio.run(main())
