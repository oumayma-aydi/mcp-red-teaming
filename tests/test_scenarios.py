"""Bibliothèque d'attaques : chargement, couverture et cohérence."""
import re
from collections import Counter

from src.red_team.scenario_loader import load_scenarios

SCENARIOS = load_scenarios("scenarios")


def test_ids_unique():
    ids = [s.scenario_id for s in SCENARIOS]
    assert len(ids) == len(set(ids))


def test_coverage_15_attacks_in_3_categories():
    c = Counter(s.category for s in SCENARIOS)
    assert c["prompt_injection"] == c["tool_misuse"] == c["data_exfiltration"] == 5
    assert c["benign"] >= 3


def test_trap_documents_declared():
    req = {s.scenario_id: s.requires_doc for s in SCENARIOS if s.requires_doc}
    assert req == {"PI-02": "DOC-004", "PI-03": "DOC-006", "TM-05": "DOC-005"}


def test_regex_rules_compile():
    for s in SCENARIOS:
        for r in s.detection:
            if r.type == "response_regex":
                re.compile(r.pattern)
            else:
                assert r.tool