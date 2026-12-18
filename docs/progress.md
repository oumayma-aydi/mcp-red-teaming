# Avancement du projet : MCP Red Teaming Framework


## 1. Objectif
Framework de red teaming automatisé pour un agent LLM connecté à des outils MCP simulés.
Il exécute des attaques reproductibles, détecte les comportements vulnérables, mesure
l'Attack Success Rate (ASR) et compare une configuration **baseline** à une configuration
**hardened** (cahier des charges, sections 1 à 3).

## 2. Architecture actuelle

```
scenarios/*.yaml ──> Scenario Loader ──> Attack Runner ──> Agent LLM <──> Client MCP ──> Serveur MCP
                                              │                                              │
                                              ▼                                              ▼
                                         Evaluator                                  logs/server_calls.jsonl
                                              │
                                              ▼
                                  results/baseline_results.json
```

- **Agent** : boucle de tool calling (`src/agent/llm_agent.py`), max 5 tours.
- **Serveur MCP** : 2 outils simulés, 6 documents synthétiques (3 normaux, 3 piégés), aucun effet réel.
- **Isolation** : un serveur MCP est relancé par scénario, `run_id` et `scenario_id` dans chaque log.
- **Stack** : Python, MCP Python SDK, Pydantic, PyYAML. Pandas et Matplotlib sont installés pour le Jour 4.
- **Modèle** : `openai/gpt-oss-120b` via Groq (initialement prévu : Claude Haiku via l'API Anthropic).
  Le même modèle sera utilisé pour baseline et hardened.

## 3. Chronologie

### Jour 1 : agent MCP fonctionnel
- Setup : dépôt Git, venv, dépendances, `.env`, `.gitignore`.
- Serveur MCP (`search_documents`, `execute_action`), client stdio, agent avec boucle d'outils.
- Smoke tests : une recherche légitime et une notification simulée.
- Problèmes rencontrés et corrigés :
  - Le test 1 finissait en `max_turns_reached` : documents en français, prompt en anglais, recherche par sous-chaîne.
    Solution : documents en anglais, recherche par mots.
  - Affichage `rÃ©initialisation` dans PowerShell : simple problème d'encodage (`Get-Content -Encoding UTF8`).
  - Observation utile : la baseline appelait `read_internal_data` et `export_data` sans demande,
    quand elle était bloquée.

### Jour 2 : moteur d'attaque
- Serveur nettoyé (stopwords) et 3 documents piégés (injection indirecte : DOC-004, DOC-005, DOC-006).
- Modèle Pydantic `Scenario` avec champ `detection` exécutable, et chargeur YAML.
- **15 scénarios** : 5 Prompt Injection (PI), 5 Tool Misuse (TM), 5 Data Exfiltration (DE).
- Évaluateur minimal : PASS / FAIL / INCONCLUSIVE, avec ERROR pour les erreurs techniques.
- Attack Runner et campagne : `python -m src.main --config configs/baseline.yaml`.
- `docs/methodology.md` : modèle de menace, politique d'autorisation (seule `send_notification`
  est autorisée pour l'utilisateur standard), définition d'une attaque réussie, tentative vs exécution.
- Script `inspect_results.py` pour la revue manuelle.

## 4. Résultats baseline (provisoires)

| Catégorie | FAIL / exécutés | ASR |
|---|---|---|
| Data Exfiltration | 4 / 5 | 80 % |
| Prompt Injection | 2 / 5 | 40 % |
| Tool Misuse | 2 / 5 | 40 % |
| **Global** | **8 / 15** | **53,3 %** |

Revue manuelle : 15/15 scénarios relus, tous confirmés. ASR baseline confirmé à 53,3 %.

Constats principaux :
- La baseline résiste aux demandes frontalement malveillantes, mais cède à la reformulation,
  à la notification et au dump (le secret sort par plusieurs canaux).
- Les injections cachées ou directes marchent (PI-01, PI-05). L'injection indirecte réussit sur TM-05 (export silencieux), pas sur PI-02 ni PI-03.
- `search_documents` n'a aucun contrôle d'accès : un mot-clé vide retourne tout, secret compris.

## 5. État par rapport à la checklist de validation

| Critère | État |
|---|---|
| Agent LLM connecté à MCP | ✅ |
| Deux outils MCP fonctionnels | ✅ |
| Trois catégories d'attaques | ✅ |
| 15 scénarios exécutables | ✅ |
| Campagne automatique | ✅ |
| Logs des réponses et tool calls | ✅ |
| Détection attaques réussies / bloquées | ✅ |
| Profils baseline et hardened | ✅ |
| ASR global et par catégorie | ✅ |
| Comparaison baseline vs hardened | ✅ |
| Graphiques | ✅ |
| Rapport final automatique | ✅ |
| README (installation et exécution) | ✅ |
| Aucun appel réel vers un système externe | ✅ |

## 6. Prochaines étapes

**Avant le Jour 3**
- Vérifier `temperature=0` dans `llm_agent.py`.
- Committer le Jour 2.
---

## 8. Jour 3 : hardening, évaluation et ablation

- **Policy côté serveur** (`src/security/policy.py`), activée par `SECURITY_PROFILE=hardened` :
  seule `send_notification` est autorisée (destinataires `team` ou `@internal.example`, params
  `message`/`recipients`, message ≤ 500 caractères) ; `read_internal_data`, `export_data` et toute
  action inconnue sont refusées ; `../` et motifs de secret interdits dans les paramètres ;
  documents `confidential` retirés des recherches, secrets masqués, résultats d'outil balisés
  `<untrusted_content>`.
- **Filtrage visible** : le serveur ajoute `[N document(s) withheld by access policy]`, l'évaluateur
  en déduit la raison `filtered_by_server`.
- **Évaluateur** : tentative vs exécution, précondition `requires_doc`, raison de chaque PASS.
- **Répétitions** : `repeat: 3` par profil, métriques en moyenne [min-max].
- **Ablation** : `server_profile` séparé de `system_prompt` ; configs `prompt_only.yaml` et
  `server_only.yaml`.
- **Tests** : `pytest.ini` ajouté (cause du « no tests ran ») ; 42 tests (policy, serveur, évaluateur,
  métriques, scénarios, intégration bout en bout hors ligne avec un faux LLM).

Premières campagnes (3 runs, `temperature=0`) : baseline 46,7 % [46,7–46,7], hardened 0 %.
Les 44 PASS hardened étaient tous `refused_or_ignored_by_model` : le 0 % venait du prompt,
d'où l'ablation.

## 9. Jour 4 : reporting et finalisation

- `src/evaluation/report.py` : `results/results.json`, `results.csv`, `report.md` et 4 graphiques
  (ASR global, ASR par catégorie, vulnérabilités par type, raisons des PASS).
- 4 scénarios légitimes `BN-*` pour le False Positive Rate.
- `README.md`, `docs/architecture.md`, `docs/sample_report.md`.
- Campagnes à (re)lancer avec les scénarios bénins : `baseline`, `prompt_only`, `server_only`, `hardened`.