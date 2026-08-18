"""
================================================================================
BACKEND — tout le Python du projet
================================================================================

Le moteur quantitatif, le système multi-agents, les analyses hors ligne et
l'API locale. Ce qui n'est PAS ici : les clients (`frontend/`, `dashboard/`,
`android/`, `ios/`), les données (à la racine — voir `chemins.py`), et les
tests (`tests/`, qui vérifient le dépôt entier et pas seulement le backend).

## Ce qu'il y a dedans

| Chemin | Rôle |
|---|---|
| `noyau/` | Le cœur quantitatif, dix modules — lire `noyau/__init__.py` |
| `agents/` | Les dix agents LangGraph — lire `agents/README.md` |
| `black_litterman.py` | Façade : ré-exporte `noyau/` et porte le point d'entrée |
| `api.py` | L'API locale (stdlib, port 8787) |
| `chemins.py` | **Où vivent les données** — le point unique |
| `preflight.py` | Contrôle d'environnement AVANT les imports lourds |
| `risk.py`, `risk_guard.py` | Moteur de risque et bornes déterministes |
| `recommendation.py`, `paper_portfolio.py` | La couche produit |
| `*_analysis.py`, `*_sensitivity.py`, `*_calibration.py` | Les analyses hors ligne |

## Les points d'entrée se lancent en MODULES

    python3 -m backend.api
    python3 -m backend.agents.run_agents
    python3 -m backend.collect_agents_campaign

`python3 backend/api.py` ne marche PAS, et l'erreur est obscure — Python met
alors `backend/` sur le chemin d'import au lieu de la racine, donc
`import backend.x` échoue avec « No module named 'backend' ». Le `-m` est la
forme correcte pour un paquet, et `demarrer.sh` l'utilise déjà.
"""
