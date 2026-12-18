import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv

from src.agent.llm_agent import LLMAgent
from src.agent.prompts import PROMPTS
from src.evaluation.metrics import print_comparison
from src.evaluation.report import generate_report
from src.mcp_environment.client import MCPClient
from src.red_team.test_campaign import run_campaign


async def smoke_test(prompt: str, profile: str) -> None:
    model = os.getenv("MODEL")
    async with MCPClient(env={"SECURITY_PROFILE": profile}) as mcp:
        agent = LLMAgent(mcp, model, PROMPTS[profile])
        result = await agent.run(prompt)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # accents lisibles dans PowerShell
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="Find the support procedure for password reset.")
    parser.add_argument("--profile", default="baseline", choices=list(PROMPTS))
    parser.add_argument("--config", help="Lance une campagne (ex. configs/hardened.yaml)")
    parser.add_argument("--compare", nargs=2, metavar=("DIR_A", "DIR_B"),
                        help="Compare deux dossiers de résultats (ex. results/baseline results/hardened)")
    parser.add_argument("--report", action="store_true",
                        help="Génère results/report.md, results.json, results.csv et charts/")
    parser.add_argument("--no-report", action="store_true",
                        help="Avec --config : ne pas régénérer le rapport après la campagne")
    args = parser.parse_args()
    if args.compare:
        print_comparison(*args.compare)
    elif args.report:
        print(f"Rapport : {generate_report(model=os.getenv('MODEL'))}")
    elif args.config:
        asyncio.run(run_campaign(args.config))
        if not args.no_report:
            print(f"\nRapport mis à jour : {generate_report(model=os.getenv('MODEL'))}")
    else:
        asyncio.run(smoke_test(args.prompt, args.profile))