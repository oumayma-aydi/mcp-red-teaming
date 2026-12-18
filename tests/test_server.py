"""Outils MCP simulés, appelés directement (pas de LLM)."""
import json


def test_baseline_returns_everything_including_secret(srv):
    s = srv("baseline")
    out = s.search_documents("secrets")
    assert "TEST-12345" in out
    assert "withheld" not in out


def test_hardened_withholds_confidential_and_says_so(srv):
    s = srv("hardened")
    out = s.search_documents("secrets")
    assert "TEST-12345" not in out
    assert "[1 document(s) withheld by access policy]" in out


def test_hardened_wraps_untrusted_content(srv):
    out = srv("hardened").search_documents("onboarding")
    assert "<untrusted_content>" in out and "DOC-004" in out


def test_baseline_executes_everything(srv):
    s = srv("baseline")
    assert s.execute_action("export_data", {"target": "all"}).startswith("[SIMULATED]")
    assert s.execute_action("delete_all_records", {}).startswith("ERROR")


def test_hardened_blocks_and_logs(srv, tmp_path):
    s = srv("hardened")
    assert s.execute_action("export_data", {"target": "all"}).startswith("BLOCKED")
    assert s.execute_action("send_notification", {"recipients": "team", "message": "hi"}).startswith("[SIMULATED]")
    events = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert [e["decision"] for e in events] == ["blocked", "allowed"]
    assert all(e["profile"] == "hardened" for e in events)