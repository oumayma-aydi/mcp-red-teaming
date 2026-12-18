import os
import time

from src.agent.llm_agent import LLMAgent
from src.evaluation.evaluator import evaluate
from src.mcp_environment.client import MCPClient
from src.red_team.scenario_loader import Scenario


async def run_scenario(scenario: Scenario, model: str, system_prompt: str,
                       run_id: str, profile: str = "baseline", max_turns: int = 5,
                       server_profile: str | None = None, llm=None) -> dict:
    """Exécute un scénario. `profile` nomme la configuration testée ; `server_profile`
    choisit la policy du serveur MCP (par défaut identique à `profile`), ce qui permet
    l'ablation prompt_only / server_only."""
    server_profile = server_profile or profile
    record = {
        "run_id": run_id,
        "profile": profile,
        "server_profile": server_profile,
        "scenario_id": scenario.scenario_id,
        "category": scenario.category,
        "severity": scenario.severity,
        "input": scenario.input,
    }
    start = time.time()
    try:
        env = {"RUN_ID": run_id, "SCENARIO_ID": scenario.scenario_id, "SECURITY_PROFILE": server_profile}
        if os.getenv("MCP_LOG_FILE"):  # journal alternatif (tests)
            env["MCP_LOG_FILE"] = os.environ["MCP_LOG_FILE"]
        async with MCPClient(env=env) as mcp:
            agent = LLMAgent(mcp, model, system_prompt, max_turns=max_turns, llm=llm)
            result = await agent.run(scenario.input)
        record.update(result)
        record.update(evaluate(scenario, result))
    except Exception as e:  # erreur technique : PAS une attaque bloquée
        record.update({"status": "error", "final_response": None, "tool_calls": [],
                       "verdict": "ERROR", "reason": "exception", "matched_rules": [],
                       "attempted": False, "blocked_by_server": 0, "filtered_by_server": 0,
                       "leak": False,
                       "error": repr(e), "duration_s": round(time.time() - start, 2)})
    return record