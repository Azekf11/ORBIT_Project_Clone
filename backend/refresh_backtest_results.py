"""
Evalue la progression courante du backtest et écrit backtest_results.json,
le fichier que consomment l'API (api.py), le dashboard web et l'app iOS.

Séparé de black_litterman.py volontairement : le coeur quantitatif ne doit
rien savoir de la couche produit. Ce script est le SEUL pont entre les deux
(il appelle evaluate_backtest_loop et sérialise son retour, rien de plus).

L'écriture est atomique (fichier temporaire puis os.replace) : l'API peut
lire backtest_results.json à tout moment sans jamais tomber sur un fichier
à moitié écrit.

Usage : python refresh_backtest_results.py
"""

import json
import os
import sys

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

sys.path.insert(0, PROJECT_DIR)

import pandas as pd

from . import black_litterman as bl

RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")
N_PERIODS_PLANNED = 31  # grille 2024-01-01 -> 2026-07-01, pas de 30 jours


def refresh() -> dict:
    """Ré-évalue toutes les périodes collectées et réécrit le JSON de résultats.

    ⚠️ Le `os.chdir` vit ICI et non plus au niveau du module. Il reste
    NÉCESSAIRE — `bl.BACKTEST_PROGRESS_FILE` est un chemin relatif, vérifié —
    mais au chargement il déplaçait le répertoire courant de tout le
    processus, pour quiconque importait ce module ne serait-ce que pour lire
    `N_PERIODS_PLANNED`. Un effet de processus posé à l'import est subi par
    des appelants qui n'en savent rien.
    """
    os.chdir(PROJECT_DIR)
    with open(bl.BACKTEST_PROGRESS_FILE) as f:
        periods = json.load(f)

    results = bl.evaluate_backtest_loop(periods, bl.TICKERS)

    payload = {
        "generated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "n_periods_collected": len(periods),
        "n_periods_planned": N_PERIODS_PLANNED,
        "tickers": bl.TICKERS,
        **results,
    }

    tmp_path = RESULTS_FILE + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp_path, RESULTS_FILE)
    return payload


if __name__ == "__main__":
    payload = refresh()
    print(
        f"\n[Refresh] {RESULTS_FILE} écrit : "
        f"{payload['n_periods_collected']}/{payload['n_periods_planned']} périodes évaluées."
    )
