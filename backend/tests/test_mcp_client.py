from app.mcp.client import MCPClient


def test_server_process_gets_the_api_environment(monkeypatch):
    # In a container the settings exist only as environment variables;
    # the MCP server process must see them too, or it cannot start.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/nexora")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")

    env = MCPClient().server_params.env

    assert env is not None
    assert env["DATABASE_URL"] == "postgresql+psycopg://u:p@db:5432/nexora"
    assert env["REDIS_URL"] == "redis://redis:6379/0"
