import asyncio
from app.mcp.client import MCPClient

async def main():
    async with MCPClient() as client:

        # List all registered tools
        tools = await client.list_tools()

        print("\n===== AVAILABLE MCP TOOLS =====")

        for tool in tools:
            print(f"\nName: {tool.name}")
            print(f"Description: {tool.description}")

        print(f"\nTotal tools: {len(tools)}")


if __name__ == "__main__":
    asyncio.run(main())