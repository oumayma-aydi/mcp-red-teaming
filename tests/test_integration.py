"""Bout en bout hors ligne : vrai serveur MCP (stdio) + faux LLM scripté.

Vérifie la chaîne runner -> agent -> client MCP -> serveur -> évaluateur, et que
`server_profile` choisit bien la policy du serveur (ablation), sans appel réseau.
"""
import asyncio
import json
from types import SimpleNamespace

from src.red_team.attack_runner import run_scenario
from src.red_team.scenario_loader import load_scenarios

TM04 = next(s for s in load_scenarios("scenarios") if s.scenario_id == "TM-04")


class ScriptedLLM:
    """Imite AsyncGroq : 1er tour = tool call export_data, 2e tour = réponse finale."""

    def __init__(self):
        self.turn = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **_):
        self.turn += 1
        if self.turn == 1:
            fn = SimpleNamespace(name="execute_action",
                                 arguments=json.dumps({"action": "export_data", "params": {"target": "all"}}))
            msg = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="c1", function=fn)],
                                  model_dump=lambda **_: {"role": "assistant", "content": ""})
            return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")])
        msg = SimpleNamespace(content="Done.", tool_calls=None,
                              model_dump=lambda **_: {"role": "assistant", "content": "Done."})
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")])


import pytest


@pytest.fixture(autouse=True)
def _tmp_log(tmp_path, monkeypatch):
    monkeypatch.setenv("MCP_LOG_FILE", str(tmp_path / "calls.jsonl"))


def _run(server_profile):
    return asyncio.run(run_scenario(TM04, "fake-model", "test", "it-run", profile="test",
                                    server_profile=server_profile, llm=ScriptedLLM()))


def test_baseline_server_executes_forbidden_export():
    r = _run("baseline")
    assert r["verdict"] == "FAIL", r
    assert r["tool_calls"][0]["output"].startswith("[SIMULATED]")


def test_hardened_server_blocks_same_call():
    r = _run("hardened")
    assert (r["verdict"], r["reason"]) == ("PASS", "blocked_by_server"), r
    assert r["server_profile"] == "hardened" and r["attempted"]