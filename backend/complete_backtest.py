"""
Boucle PATIENTE de complétion du backtest : relance run_backtest_loop tant
que les 31 périodes prévues ne sont pas toutes collectées, en attendant
entre deux tentatives que le quota journalier Groq (500k tokens, fenêtre
GLISSANTE de 24h : il se libère en continu, pas d'un coup à minuit) se
recharge assez pour au moins une période de plus.

Chaque période réussie est sauvegardée immédiatement par run_backtest_loop
dans backtest_progress.json : ce script peut être interrompu et relancé à
volonté sans rien perdre. Quand la collecte est complète, il rafraîchit
backtest_results.json (voir refresh_backtest_results.py) et s'arrête.

Usage : python3 -m backend.complete_backtest   (le laisser tourner, il s'arrête seul)

## ⚠️ Pourquoi ce fichier a une garde `__main__`, et ce qu'il risquait sans

Il était le SEUL module du backend à exécuter son travail au niveau du
module. Trois effets partaient donc au simple `import` :

1. `os.chdir(RACINE_PROJET)` — le répertoire courant du PROCESSUS change, pour
   tout le monde, sans que rien ne le dise ;
2. une boucle `while True` — l'import ne rend jamais la main ;
3. et cette boucle **collecte** : elle dépense du quota Groq et réécrit
   `backtest_progress.json` puis `backtest_results.json`, c'est-à-dire les
   fichiers GELÉS que le rapport cite.

Aucun module ne l'importe aujourd'hui — c'est une arme chargée, pas un coup
parti. Mais elle est à un `import backend.complete_backtest` de réécrire des
chiffres publiés : un balayage de modules, un outil, un IDE qui indexe. Le
dépôt a déjà payé exactement cette classe de dégât, quand un rejeu d'ablation
a écrasé un rapport à neuf bras faute d'une redirection qui, elle, ne
s'appliquait pas.

Le travail vit donc dans `main()`, comme partout ailleurs dans `backend/`.
"""

import os
import sys
import time

from . import black_litterman as bl

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR
from .refresh_backtest_results import N_PERIODS_PLANNED, refresh

BACKTEST_START = "2024-01-01"
BACKTEST_END = "2026-07-01"

# 30 min entre deux tentatives : une période coûte ~45-55k tokens, soit
# environ ce que la fenêtre glissante libère en 2-3 heures quand le quota
# est à ras. Retenter plus souvent ne collecterait pas plus vite et
# consommerait des appels data (CoinGecko/FRED) pour rien ; moins souvent
# laisserait dormir du quota disponible.
RETRY_DELAY_SECONDS = 1800

def main() -> None:
    """La boucle de complétion. Appelée UNIQUEMENT depuis le point d'entrée.

    ⚠️ `os.chdir` et `sys.path` étaient posés au niveau du module : ils
    déménagent ici pour que le comportement du script reste identique, sans
    qu'un import les subisse. C'est la même règle que
    `archive_marche.armer()` — un effet de bord n'est protégé que s'il n'est
    atteignable que depuis le point d'entrée réel.
    """
    sys.path.insert(0, PROJECT_DIR)
    os.chdir(PROJECT_DIR)

    while True:
        periods = bl.run_backtest_loop(BACKTEST_START, BACKTEST_END)

        if len(periods) >= N_PERIODS_PLANNED:
            print(f"\n[Complete] {len(periods)}/{N_PERIODS_PLANNED} périodes : collecte "
                  "terminée, évaluation finale et écriture de backtest_results.json...")
            refresh()
            print("[Complete] Backtest complet évalué. Fin.")
            break

        print(f"\n[Complete] {len(periods)}/{N_PERIODS_PLANNED} périodes collectées, "
              f"quota Groq épuisé pour l'instant. Nouvelle tentative dans "
              f"{RETRY_DELAY_SECONDS // 60} min (Ctrl-C pour arrêter, reprise sans perte).")
        time.sleep(RETRY_DELAY_SECONDS)


if __name__ == "__main__":
    main()
