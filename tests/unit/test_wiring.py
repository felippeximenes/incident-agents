import pytest
from mcp import StdioServerParameters

from incident_agents.wiring import find_servers


def test_a_url_replaces_the_local_process(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LOGS", "METRICS", "KNOWLEDGE"):
        monkeypatch.delenv(f"{name}_SERVER_URL", raising=False)
    monkeypatch.setenv("LOGS_SERVER_URL", "http://logs-server:8000/mcp")
    servers = find_servers()
    assert servers["logs"] == "http://logs-server:8000/mcp"
    knowledge = servers["knowledge"]
    assert isinstance(knowledge, StdioServerParameters)
    assert knowledge.args == ["-m", "servers.knowledge_server"]
