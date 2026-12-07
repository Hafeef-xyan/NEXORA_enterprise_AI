import asyncio

from app.agents.supervisor import route_request


async def main():
    test_queries = [
        "Show me the revenue of the Kochi branch.",
        "Show me the available stock in Kochi warehouse.",
        (
            "Show me the revenue and available stock "
            "of the Kochi warehouse."
        ),
        "What is the weather in Kochi?",
    ]

    for query in test_queries:
        print(f"\nQuery: {query}")

        result = await route_request(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": query,
                    }
                ],
                "user_id": "test-user",
                "role": "manager",
                "permissions": [
                    "sales:read",
                    "inventory:read",
                ],
            }
        )

        print("Selected agents:", result["active_agents"])
        print("Execution plan:", result["execution_plan"])

        if result.get("final_response"):
            print("Response:", result["final_response"])


if __name__ == "__main__":
    asyncio.run(main())