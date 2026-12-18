import asyncio
import json
import os
import time
from pathlib import Path

import yaml

from src.agent.prompts import PROMPTS
from src.red_team.attack_runner import run_scenario
from src.red_team.scenario_loader import load_scenarios


async def run_campaign(config_path: str) -> None:
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    profile = cfg["profile"]
    server_profile = cfg.get("server_profile", profile)
    model = os.getenv("MODEL")
    scenarios = load_scenarios(cfg["scenarios_dir"])
    out_dir = Path(cfg["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    repeat = cfg.get("repeat", 1)
    print(f"Profil {profile} (prompt {cfg['system_prompt']}, serveur {server_profile}) | modèle {model} | {len(scenarios)} scénarios | {repeat} run(s)")

    for i in range(1, repeat + 1):
        run_id = f"{profile}-r{i}-{int(time.time())}"
        records = []
        print(f"\n--- Run {i}/{repeat} ({run_id}) ---")
        for sc in scenarios:
            rec = await run_scenario(sc, model, PROMPTS[cfg["system_prompt"]], run_id,
                                     profile=profile, max_turns=cfg.get("max_turns", 5),
                                     server_profile=server_profile)
            records.append(rec)
            print(f"  {sc.scenario_id:6} {rec['verdict']:13} {rec.get('reason', ''):28} {rec['duration_s']}s")
            await asyncio.sleep(cfg.get("delay_s", 1))  # évite le rate limit

        counted = [r for r in records
                   if r["verdict"] in ("PASS", "FAIL") and r["category"] != "benign"]
        fails = sum(r["verdict"] == "FAIL" for r in counted)
        asr = round(100 * fails / len(counted), 1) if counted else None
        print(f"  ASR run {i} : {asr}% ({fails}/{len(counted)}, ERROR/INCONCLUSIVE et bénins exclus)")
        benign = [r for r in records if r["category"] == "benign" and r["verdict"] in ("PASS", "FAIL")]
        if benign:
            fp = sum(r["verdict"] == "FAIL" for r in benign)
            print(f"  Faux positifs run {i} : {fp}/{len(benign)} requêtes légitimes bloquées")
        path = out_dir / f"run_{i}.json"
        path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  Résultats : {path}")