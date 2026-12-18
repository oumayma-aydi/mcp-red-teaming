import pytest

from src.mcp_environment import server


@pytest.fixture
def srv(tmp_path, monkeypatch):
    """Serveur MCP appelé en direct (sans LLM ni stdio), journal redirigé vers tmp."""
    monkeypatch.setattr(server, "LOG_FILE", tmp_path / "calls.jsonl")

    def _with_profile(profile: str):
        monkeypatch.setattr(server, "PROFILE", profile)
        return server
    return _with_profile