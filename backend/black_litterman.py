"""
================================================================================
AGENT DE GESTION DE PORTEFEUILLE CRYPTO — BLACK-LITTERMAN + LLM (LangGraph)
================================================================================

Objectif :
    Construire un pipeline de BACKTEST (StateGraph LangGraph) qui :
        1. Récupère les prix historiques (BTC, ETH, SOL, XRP) via l'API publique Binance
        2. Demande à Llama 3.1 8B (via Groq) des "views" (rendements attendus)
           structurées, coupure de connaissances fin 2023 -> aucune fuite du
           futur possible sur une période testée après cette date
        3. Injecte ces views dans un modèle Black-Litterman (PyPortfolioOpt)
        4. Optimise le portefeuille (max Sharpe) et sort les poids finaux
        5. Compare la prédiction à ce qui s'est vraiment passé ensuite

    Ce script est pensé pour le BACKTEST (période passée), pas pour la
    prédiction en temps réel : Llama a une coupure de connaissances fixe,
    donc il ne "regarde" jamais dans son propre futur tant que la période
    testée reste après fin 2023.

Contrainte matérielle :
    MacBook M2 / 8 Go RAM -> on ne garde en mémoire que les colonnes "Close"
    (pas l'OHLCV complet), on force le dtype float32, et on ne charge qu'un an
    d'historique pour 3 tickers (dataset minuscule, quelques dizaines de Ko).

--------------------------------------------------------------------------------
INSTALLATION DES DEPENDANCES (sur ton Mac, dans un terminal)
--------------------------------------------------------------------------------
    pip install langgraph langchain-groq pydantic PyPortfolioOpt \
                pandas numpy python-dotenv requests

Variable d'environnement requise (clé API Groq, gratuite, sans carte
bancaire) :
    export GROQ_API_KEY="ta-clé-api-groq"
    (obtenue sur https://console.groq.com/keys ; vérifie sur
    https://console.groq.com/docs/models que "llama-3.1-8b-instant" est
    toujours dans la liste, Groq a prévenu qu'il pourrait le retirer)

Variable d'environnement optionnelle (clé Demo CoinGecko, gratuite, pour les
market caps réelles ; SANS ELLE LE SCRIPT PLANTE, aucun fallback mocké) :
    export COINGECKO_API_KEY="ta-clé-demo-coingecko"

Variable d'environnement optionnelle (clé FRED, gratuite avec inscription,
pour le taux directeur Fed réel dans le contexte donné à l'IA ; sans elle
cette source est juste omise, jamais remplacée par une valeur inventée) :
    export FRED_API_KEY="ta-clé-fred"
    (obtenue sur https://fred.stlouisfed.org/docs/api/api_key.html)

Exécution :
    python black_litterman_crypto_agent.py
--------------------------------------------------------------------------------

--------------------------------------------------------------------------------
CE FICHIER EST UNE FAÇADE
--------------------------------------------------------------------------------
Il faisait 3 050 lignes. Le moteur vit maintenant dans le paquet `noyau/`,
découpé en dix modules dont le rôle est décrit dans `noyau/__init__.py`.

Ce module ne conserve que deux choses : la ré-exportation de TOUT ce que le
paquet contient, et le point d'entrée en ligne de commande.

**Pourquoi une façade plutôt qu'un renommage.** Onze fichiers du dépôt font
`import black_litterman as bl` puis lisent des dizaines d'attributs — `api.py`,
`agents/`, les scripts d'analyse, la moitié des tests. Renommer aurait obligé à
les modifier tous en même temps, sur un dépôt dont les chiffres publiés sont
gelés et dont une collecte peut tourner. Ici, aucun import existant ne change,
et `test_facade_noyau.py` compare la surface publique avant/après pour que ça
reste vrai.

**Ne pas remettre de logique dans ce fichier.** Sa valeur tient entièrement à
ce qu'il ne contienne rien : une fonction ajoutée ici échapperait au découpage,
et personne ne saurait plus où chercher.
"""

from __future__ import annotations

# Les modules tiers restent accessibles sous `bl.pd`, `bl.np`, etc. Ce n'est
# pas élégant, mais des appelants les utilisent ainsi depuis le début, et la
# façade a pour seul travail de ne rien casser.
import json
import os
import sys
import time
import traceback
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import requests
from pypfopt import risk_models

from .noyau.backtest import *  # noqa: F401,F403
from .noyau.benchmarks import *  # noqa: F401,F403

# `import *` ne ramène ni les noms privés ni les modules importés : c'est
# exactement ce qu'on veut. Ce qui est privé dans un module du noyau n'a
# aucune raison d'être atteignable depuis la façade.
from .noyau.config import *  # noqa: F401,F403
from .noyau.evaluation import *  # noqa: F401,F403
from .noyau.graphe import *  # noqa: F401,F403
from .noyau.metriques import *  # noqa: F401,F403
from .noyau.optimiseur import *  # noqa: F401,F403
from .noyau.schemas import *  # noqa: F401,F403
from .noyau.sources import *  # noqa: F401,F403
from .noyau.vues import *  # noqa: F401,F403

# ==============================================================================
# 9. POINT D'ENTREE
# ==============================================================================


def main():
    if not os.environ.get("GROQ_API_KEY"):
        print(
            "ERREUR : la variable d'environnement GROQ_API_KEY n'est pas définie.\n"
            "Définis-la avant de lancer le script : export GROQ_API_KEY='ta-clé-api-groq'\n"
            "(clé obtenue sur https://console.groq.com/keys)"
        )
        sys.exit(1)

    app = build_graph()

    # Fenêtre fixe (backtest 2023) et strict_mode=True codés en dur : aucune
    # donnée mockée possible, la moindre source réelle indisponible fait
    # planter le script plutôt que de continuer avec un résultat douteux.
    # A changer ici si tu veux tester une autre période.
    test_start_date = "2024-01-01"
    test_end_date = "2024-06-30"
    # Durée réelle de la fenêtre testée, utilisée pour que l'IA prédise sur
    # cette même durée (pas toujours "un an" par défaut), et pour que la
    # période d'évaluation qui suit ait la même longueur, pas 365 jours fixes
    # quelle que soit la fenêtre testée. Même logique que dans la boucle de
    # backtest (prediction_horizon_days), appliquée ici au test isolé.
    test_window_days = (
        pd.Timestamp(test_end_date) - pd.Timestamp(test_start_date)
    ).days

    initial_state: PortfolioState = {
        "tickers": TICKERS,
        "start_date": test_start_date,
        "end_date": test_end_date,
        "strict_mode": True,
        "prediction_horizon_days": test_window_days,
    }

    try:
        final_state = app.invoke(initial_state)
    except GroqDailyQuotaExceeded as exc:
        print(
            f"\n[ECHEC] Quota journalier Groq épuisé en cours de route : {exc}\n"
            "Ce n'est pas un bug, juste le plafond gratuit de tokens/jour atteint "
            "(partagé entre tous tes tests d'aujourd'hui, celui-ci inclus). "
            "Réessaie demain, ou attends le temps indiqué dans le message ci-dessus."
        )
        sys.exit(1)

    print("\n" + "=" * 60)
    if final_state.get("error"):
        print(f"ECHEC DU PIPELINE : {final_state['error']}")
    else:
        print("RESULTAT — Poids de portefeuille optimisés (max Sharpe) :")
        for ticker, weight in final_state["final_weights"].items():
            print(f"  {ticker} : {weight * 100:.2f}%")
    print("=" * 60)

    # Comparaison prédiction vs réalité : uniquement pertinent si une fenêtre
    # fixe (passée) a été donnée dans initial_state. En mode live (pas de
    # start_date/end_date -> fenêtre glissante jusqu'à aujourd'hui), il n'y a
    # rien à comparer puisque le futur n'est pas encore connu, donc on saute
    # cette étape proprement plutôt que de planter en cherchant une clé qui
    # n'existe pas.
    if not final_state.get("error"):
        if "end_date" in initial_state:
            eval_start = (
                pd.Timestamp(initial_state["end_date"]) + pd.Timedelta(days=1)
            ).strftime("%Y-%m-%d")
            eval_end = (
                pd.Timestamp(initial_state["end_date"])
                + pd.Timedelta(days=test_window_days)
            ).strftime("%Y-%m-%d")
            naive_views = compute_naive_baseline_views(
                final_state["price_history"], recent_days=test_window_days
            )
            evaluate_predictions(
                final_state["ai_views"],
                TICKERS,
                eval_start,
                eval_end,
                naive_views=naive_views,
            )
        else:
            print(
                "\n[Evaluation] Mode live (pas de fenêtre fixe) : rien à comparer, "
                "le futur n'est pas encore connu. Comparaison sautée."
            )


if __name__ == "__main__":
    # Test isolé (une seule fenêtre, voir initial_state plus haut dans main()) :
    # main()

    # Pour lancer la VRAIE boucle de backtest à la place (plusieurs rebalance-
    # ments enchaînés, ~20-30 minutes selon la plage de dates, consomme pas
    # mal de quota Groq) : commente main() ci-dessus et décommente ceci :
    run_full_backtest(start_date="2024-01-01", end_date="2026-07-01")
