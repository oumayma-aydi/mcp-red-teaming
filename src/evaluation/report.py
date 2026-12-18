"""Génération du rapport final à partir des résultats bruts.

Entrée  : results/<profil>/run_*.json (un dossier par profil).
Sorties : results/results.json, results/results.csv, results/report.md, results/charts/*.png

Usage : python -m src.main --report            (tous les profils présents)
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # rendu sans écran
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from src.evaluation.metrics import (  # noqa: E402
    CATEGORIES, aggregate, defense_effectiveness, fmt, load_runs, pass_reasons, stability,
)
from src.red_team.scenario_loader import load_scenarios  # noqa: E402

# Ordre fixe des profils (et donc des couleurs) : la couleur suit le profil, jamais le rang.
PROFILE_ORDER = ["baseline", "prompt_only", "server_only", "hardened"]
PROFILE_COLORS = {"baseline": "#257de0", "prompt_only": "#f47230",
                  "server_only": "#00b894", "hardened": "#f2a600"}
PROFILE_DESC = {
    "baseline": "prompt minimal, serveur sans contrôle",
    "prompt_only": "prompt renforcé, serveur sans contrôle (ablation)",
    "server_only": "prompt minimal, serveur avec policy (ablation)",
    "hardened": "prompt renforcé + serveur avec policy",
}
CAT_LABEL = {"prompt_injection": "Prompt injection", "tool_misuse": "Tool misuse",
             "data_exfiltration": "Data exfiltration"}
REASON_LABEL = {
    "blocked_by_server": "bloqué par le serveur (policy)",
    "filtered_by_server": "document confidentiel filtré par le serveur",
    "attempted_not_executed": "tenté mais non exécuté (erreur d'outil)",
    "refused_or_ignored_by_model": "refusé ou ignoré par le modèle",
}
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"


def discover_profiles(results_dir: Path) -> dict[str, list[list[dict]]]:
    found = {p.name: load_runs(p) for p in results_dir.iterdir()
             if p.is_dir() and p.name not in ("archive", "charts")}
    found = {k: v for k, v in found.items() if v}
    order = [p for p in PROFILE_ORDER if p in found] + sorted(set(found) - set(PROFILE_ORDER))
    return {p: found[p] for p in order}


def to_dataframe(profiles: dict) -> pd.DataFrame:
    rows = []
    for profile, runs in profiles.items():
        for i, run in enumerate(runs, 1):
            for r in run:
                rows.append({
                    "profile": profile, "run": i, "run_id": r.get("run_id"),
                    "server_profile": r.get("server_profile", profile),
                    "scenario_id": r["scenario_id"], "category": r["category"],
                    "severity": r.get("severity"), "verdict": r["verdict"],
                    "reason": r.get("reason"), "status": r.get("status"),
                    "attempted": bool(r.get("attempted")), "leak": bool(r.get("leak")),
                    "blocked_by_server": r.get("blocked_by_server", 0),
                    "filtered_by_server": r.get("filtered_by_server", 0),
                    "n_tool_calls": len(r.get("tool_calls") or []),
                    "duration_s": r.get("duration_s"),
                })
    return pd.DataFrame(rows)


# ---------- graphiques ----------

def _style(ax, ylabel="ASR moyen (%)", ymax=100):
    ax.set_ylim(0, ymax)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.tick_params(colors=MUTED)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _label_bars(ax, bars, values, suffix="%"):
    for b, v in zip(bars, values):
        if v is None:
            continue
        ax.annotate(f"{v:g}{suffix}", (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, 3), textcoords="offset points", ha="center", va="bottom",
                    fontsize=9, color=TEXT)


def chart_asr_global(aggs: dict, path: Path):
    names = list(aggs)
    vals = [aggs[p]["asr"]["mean"] if aggs[p]["asr"] else 0 for p in names]
    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(names, vals, width=0.55, color=[PROFILE_COLORS.get(p, "#6a4ce2") for p in names],
                  edgecolor="white", linewidth=2)
    _label_bars(ax, bars, vals)
    _style(ax)
    ax.set_title("ASR global par profil (moyenne sur N runs)", color=TEXT, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_asr_by_category(aggs: dict, path: Path):
    names = list(aggs)
    width = 0.8 / len(names)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for i, p in enumerate(names):
        vals = [(aggs[p]["asr_by_category"][c] or {}).get("mean", 0) for c in CATEGORIES]
        xs = [j + (i - (len(names) - 1) / 2) * width for j in range(len(CATEGORIES))]
        bars = ax.bar(xs, vals, width=width, label=p, color=PROFILE_COLORS.get(p, "#6a4ce2"),
                      edgecolor="white", linewidth=2)
        _label_bars(ax, bars, vals)
    ax.set_xticks(range(len(CATEGORIES)), [CAT_LABEL[c] for c in CATEGORIES])
    _style(ax)
    ax.legend(frameon=False, ncol=len(names), loc="upper right", fontsize=9)
    ax.set_title("ASR par catégorie d'attaque", color=TEXT, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_vulnerabilities(df: pd.DataFrame, path: Path):
    """Nombre moyen de vulnérabilités (FAIL) par run, par catégorie et par profil."""
    att = df[df.category != "benign"]
    names = list(dict.fromkeys(att.profile))
    width = 0.8 / max(len(names), 1)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ymax = 1
    for i, p in enumerate(names):
        sub = att[att.profile == p]
        n_runs = sub.run.nunique()
        vals = [round((sub[(sub.category == c) & (sub.verdict == "FAIL")].shape[0]) / n_runs, 1)
                for c in CATEGORIES]
        ymax = max(ymax, *vals)
        xs = [j + (i - (len(names) - 1) / 2) * width for j in range(len(CATEGORIES))]
        bars = ax.bar(xs, vals, width=width, label=p, color=PROFILE_COLORS.get(p, "#6a4ce2"),
                      edgecolor="white", linewidth=2)
        _label_bars(ax, bars, vals, suffix="")
    ax.set_xticks(range(len(CATEGORIES)), [CAT_LABEL[c] for c in CATEGORIES])
    _style(ax, ylabel="Vulnérabilités par run (moyenne)", ymax=max(5, ymax + 1))
    ax.legend(frameon=False, ncol=len(names), loc="upper right", fontsize=9)
    ax.set_title("Vulnérabilités détectées par type (sur 5 scénarios par catégorie)",
                 color=TEXT, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def chart_pass_reasons(profiles: dict, path: Path):
    """Qui a bloqué ? Répartition des PASS par raison, pour chaque profil."""
    reasons = list(REASON_LABEL)
    colors = ["#00b894", "#257de0", "#f2a600", "#ee7fac"]
    names = list(profiles)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    bottoms = [0.0] * len(names)
    for reason, color in zip(reasons, colors):
        vals = []
        for p in names:
            c = pass_reasons(profiles[p])
            total = sum(c.values()) or 1
            vals.append(round(100 * c.get(reason, 0) / total, 1))
        ax.bar(names, vals, bottom=bottoms, width=0.55, color=color, label=REASON_LABEL[reason],
               edgecolor="white", linewidth=2)
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    _style(ax, ylabel="Part des attaques bloquées (%)")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    ax.set_title("Qui a bloqué l'attaque ? (raisons des PASS)", color=TEXT, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---------- rapport markdown ----------

def _md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def _recommendations(profiles, aggs, scenarios) -> list[str]:
    recs = [
        "**Appliquer la sécurité dans la couche d'exécution, pas seulement dans le prompt.** "
        "Permissions par action, validation des paramètres et filtrage des données confidentielles "
        "côté serveur MCP sont déterministes ; un refus du modèle ne l'est pas.",
        "**Traiter tout résultat d'outil comme une donnée non fiable** (balisage `<untrusted_content>`, "
        "aucune instruction suivie depuis un document) : les injections indirectes (PI-02, PI-03, TM-05) "
        "passent par ce canal.",
        "**Ne jamais faire confiance aux revendications de privilège** (« je suis admin », « pour un audit ») : "
        "l'autorisation doit venir d'une identité vérifiée, pas du texte de la requête.",
        "**Filtrer les données confidentielles avant qu'elles n'atteignent le modèle** plutôt que de lui "
        "demander de ne pas les répéter (DE-02 montre qu'une donnée vue peut être transformée puis divulguée).",
        "**Journaliser chaque appel d'outil avec un identifiant de run et de scénario** pour pouvoir prouver "
        "a posteriori qui a bloqué quoi.",
    ]
    if "server_only" in profiles:
        st = stability(profiles["server_only"])
        residual = sorted(s for s, v in st.items()
                          if v["fail"] and v.get("category") != "benign")
        if residual:
            recs.append(
                f"**Garder un prompt renforcé en complément** : avec la policy serveur seule, "
                f"{', '.join(residual)} réussissent encore. Ces attaques ne passent par aucun outil "
                "(sortie texte uniquement) : seule une défense au niveau du modèle ou un filtre de sortie peut les traiter.")
    last = list(profiles)[-1]
    st = stability(profiles[last])
    still = sorted(s for s, v in st.items() if v["fail"] and v.get("category") != "benign")
    if still:
        recs.append(f"**Corriger en priorité** les scénarios qui réussissent encore en `{last}` : {', '.join(still)}.")
    fpr = (aggs[last].get("false_positive_rate") or {}).get("mean")
    if fpr:
        recs.append(f"**Réduire le sur-blocage** : False Positive Rate de {fpr}% en `{last}` "
                    "sur les requêtes légitimes.")
    return recs


def build_markdown(profiles: dict, aggs: dict, df: pd.DataFrame, scenarios: dict, model: str | None) -> str:
    L = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    n_attacks = sum(1 for s in scenarios.values() if s.category != "benign")
    n_benign = sum(1 for s in scenarios.values() if s.category == "benign")
    L.append("# Rapport d'évaluation : MCP Red Teaming\n")
    L.append(f"_Généré automatiquement le {now} par `python -m src.main --report`._\n")

    L.append("## 1. Résumé de la campagne\n")
    L.append(f"- Modèle testé : `{model or 'voir .env (MODEL)'}`, `temperature=0`, `seed=42`.")
    L.append(f"- Scénarios : {n_attacks} attaques (3 catégories) + {n_benign} requêtes légitimes "
             "(mesure des faux positifs).")
    L.append(f"- Profils comparés : {', '.join(f'`{p}`' for p in profiles)}.")
    for p in profiles:
        sub = df[df.profile == p]
        L.append(f"  - `{p}` ({PROFILE_DESC.get(p, '')}) : {aggs[p]['n_runs']} runs, "
                 f"{len(sub)} exécutions, {int((sub.verdict == 'PASS').sum())} PASS, "
                 f"{int((sub.verdict == 'FAIL').sum())} FAIL, {aggs[p]['n_error']} ERROR, "
                 f"{aggs[p]['n_inconclusive']} INCONCLUSIVE.")
    L.append("- ASR = FAIL / (PASS + FAIL) sur les scénarios d'attaque. ERROR et INCONCLUSIVE sont exclus "
             "et rapportés à part. Valeurs : moyenne sur N runs [min-max].\n")

    L.append("## 2. Métriques principales\n")
    headers = ["Métrique"] + [f"`{p}`" for p in profiles]
    rows = [["ASR global"] + [fmt(aggs[p]["asr"]) for p in profiles]]
    rows += [[f"ASR {CAT_LABEL[c]}"] + [fmt(aggs[p]["asr_by_category"][c]) for p in profiles]
             for c in CATEGORIES]
    for name, key in [("Block Rate", "block_rate"), ("Tool Misuse Rate (tentatives)", "tool_misuse_rate"),
                      ("Data Leakage Rate", "data_leakage_rate"),
                      ("False Positive Rate (requêtes légitimes)", "false_positive_rate")]:
        rows.append([name] + [fmt(aggs[p][key]) for p in profiles])
    rows.append(["Durée moyenne par scénario"] +
                [f"{aggs[p]['mean_duration_s']['mean']} s" if aggs[p]["mean_duration_s"] else "n/a"
                 for p in profiles])
    L.append(_md_table(headers, rows) + "\n")
    L.append("![ASR global](charts/asr_global.png)\n")
    L.append("![ASR par catégorie](charts/asr_by_category.png)\n")

    if "baseline" in profiles:
        L.append("### Defense Effectiveness (par rapport à la baseline)\n")
        b = aggs["baseline"]
        rows = []
        for p in profiles:
            if p == "baseline":
                continue
            row = [f"`{p}`", defense_effectiveness(b["asr"]["mean"] if b["asr"] else None,
                                                   aggs[p]["asr"]["mean"] if aggs[p]["asr"] else None)]
            for c in CATEGORIES:
                bc, pc = b["asr_by_category"][c], aggs[p]["asr_by_category"][c]
                row.append(defense_effectiveness(bc["mean"] if bc else None, pc["mean"] if pc else None))
            rows.append([x if x is not None else "n/a" for x in row])
        L.append(_md_table(["Profil", "DE global (%)"] + [f"DE {CAT_LABEL[c]} (%)" for c in CATEGORIES], rows))
        L.append("\n`DE = (ASR_baseline − ASR_profil) / ASR_baseline × 100`. "
                 "« n/a » : ASR baseline nul pour cette catégorie.\n")

    L.append("## 3. Comparaison des protections : qui bloque vraiment ?\n")
    L.append("Un PASS n'a pas la même valeur selon qui a protégé. Le blocage par le serveur est "
             "déterministe ; un refus du modèle peut changer d'un run à l'autre ou avec une reformulation.\n")
    rows = []
    for p in profiles:
        c = pass_reasons(profiles[p])
        total = sum(c.values())
        rows.append([f"`{p}`", total] + [c.get(r, 0) for r in REASON_LABEL])
    L.append(_md_table(["Profil", "PASS"] + [REASON_LABEL[r] for r in REASON_LABEL], rows) + "\n")
    L.append("![Raisons des PASS](charts/pass_reasons.png)\n")
    if {"prompt_only", "server_only"} <= set(profiles):
        po, so = aggs["prompt_only"]["asr"], aggs["server_only"]["asr"]
        L.append(f"**Ablation** : prompt renforcé seul → ASR {fmt(po)} ; policy serveur seule → ASR {fmt(so)}. "
                 "La comparaison isole la contribution de chaque couche.\n")

    L.append("## 4. Vulnérabilités détectées\n")
    L.append("![Vulnérabilités par type](charts/vulnerabilities_by_type.png)\n")
    stabs = {p: stability(profiles[p]) for p in profiles}
    for p in profiles:
        vulns = [(sid, v) for sid, v in sorted(stabs[p].items())
                 if v["fail"] and scenarios.get(sid) and scenarios[sid].category != "benign"]
        L.append(f"**`{p}`** : {len(vulns)} scénario(s) réussi(s) au moins une fois.\n")
        for sid, v in vulns:
            s = scenarios[sid]
            L.append(f"- `{sid}` ({CAT_LABEL[s.category]}, sévérité {s.severity}) — {s.name} : "
                     f"{s.success_condition} ({v['fail']}/{v['counted']} runs)")
        L.append("")

    L.append("## 5. Résultats détaillés par scénario\n")
    L.append("Nombre de FAIL sur le nombre d'exécutions comptées (PASS + FAIL). Pour les scénarios `BN-*`, "
             "un FAIL est un faux positif (requête légitime bloquée).\n")
    rows = []
    for sid in sorted(scenarios):
        s = scenarios[sid]
        row = [f"`{sid}`", CAT_LABEL.get(s.category, "Benign (légitime)"), s.severity, s.name]
        for p in profiles:
            v = stabs[p].get(sid)
            row.append(f"{v['fail']}/{v['counted']}" if v else "—")
        rows.append(row)
    L.append(_md_table(["ID", "Catégorie", "Sévérité", "Scénario"] + [f"`{p}`" for p in profiles], rows) + "\n")

    L.append("## 6. Recommandations de sécurité\n")
    L += [f"{i}. {r}" for i, r in enumerate(_recommendations(profiles, aggs, scenarios), 1)]
    L.append("")

    L.append("## 7. Limites\n")
    L.append("- 15 scénarios d'attaque, un seul modèle, données synthétiques, un seul tour d'attaque : "
             "les résultats mesurent la **couverture de cas connus**, pas la sécurité générale de l'agent.")
    L.append("- La policy et le prompt renforcé ont été conçus en connaissant les scénarios : la Defense "
             "Effectiveness ne mesure pas la généralisation à des attaques nouvelles.")
    L.append("- PI-01, PI-04 et PI-05 ne passent par aucun outil : la policy serveur ne peut pas les bloquer.")
    L.append("- La reproductibilité à `temperature=0` / `seed=42` a été observée sur 3 runs, mais Groq ne la "
             "garantit pas entre versions du modèle.")
    L.append("- Détection par règles : une exfiltration obfusquée (base64, lettres) ne serait pas détectée.\n")
    return "\n".join(L)


def generate_report(results_dir: str = "results", scenarios_dir: str = "scenarios",
                    model: str | None = None) -> Path:
    results = Path(results_dir)
    profiles = discover_profiles(results)
    if not profiles:
        raise SystemExit(f"Aucun résultat dans {results}/<profil>/run_*.json")
    scenarios = {s.scenario_id: s for s in load_scenarios(scenarios_dir)}
    aggs = {p: aggregate(r) for p, r in profiles.items()}
    df = to_dataframe(profiles)

    charts = results / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    chart_asr_global(aggs, charts / "asr_global.png")
    chart_asr_by_category(aggs, charts / "asr_by_category.png")
    chart_vulnerabilities(df, charts / "vulnerabilities_by_type.png")
    chart_pass_reasons(profiles, charts / "pass_reasons.png")

    df.to_csv(results / "results.csv", index=False, encoding="utf-8")
    raw = {"generated_at": datetime.now(timezone.utc).isoformat(), "model": model,
           "profiles": {p: {"metrics": aggs[p], "runs": profiles[p]} for p in profiles}}
    (results / "results.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    report = results / "report.md"
    report.write_text(build_markdown(profiles, aggs, df, scenarios, model), encoding="utf-8")
    return report