#!/usr/bin/env python3
"""Ce que l'API a VU du marché reste écrit — daté, sourcé, sur la durée.

## D'où vient ce module

Deux besoins indépendants se rejoignent, et c'est leur rencontre qui le
justifie :

1. **la rétention** est demandée : les données de marché et les backtests
   doivent être conservés dans la durée plutôt que recollectés à chaque
   exécution ;
2. **la priorité n°1 de la revue externe** — la provenance — est mesurée comme
   cassée EN AMONT : `docs/research/provenance-des-decisions.md` établit que les
   prix horodatés vus par les agents sont stockés **0 fois sur 155**.

Une seule archive répond aux deux.

## ⚠️ Ce qu'il ne fait PAS, et c'est ce qui le rend sans risque

- il **n'entre dans aucun calcul**. Rien ne lit cette table aujourd'hui : le
  chemin de lecture reste Binance/Kraken/CoinGecko. Une archive branchée en
  lecture le jour même de son écriture serait un changement de source pour des
  chiffres affichés, sans qu'aucune mesure ne le couvre ;
- il **ne touche à aucun chiffre publié**. `backtest_progress.json` et
  `backtest_results.json` restent gelés et font foi. Cette archive commence
  aujourd'hui et décrit le flux LIVE ;
- il **ne fait échouer aucune requête**. Archiver est un effet de bord ; une
  panne de base ne doit jamais empêcher de répondre à un visiteur. Même règle
  que le journal de progression des agents, et pour la même raison.

## Pourquoi une table SQL et pas une base vectorielle

La question a été posée en revue. Réponse détaillée dans
`docs/vector-database-decision.md` ; en une ligne : ce sont des **nombres**
interrogés **par date et par actif**, ce qu'un index B-tree sert exactement et
ce qu'une recherche par similarité ne sert pas. Accumuler des séries
numériques rend SQL *plus* approprié, pas moins.
"""

from __future__ import annotations

import os
from typing import Dict, Iterable, Optional

import requests

# Court, et volontairement : l'archivage se fait pendant qu'un visiteur
# attend sa réponse. Mieux vaut renoncer à écrire une ligne que de faire
# patienter quelqu'un pour un effet de bord.
TEMPS_MAX_S = 5

# ⚠️⚠️ L'ARMEMENT — et il a été ajouté après un vrai dégât, pas par prudence.
#
# La première version n'exigeait que `SUPABASE_URL` + `SUPABASE_SERVICE_KEY`.
# Or `backend/` charge `.env` à l'import : sur la machine de l'auteur, ces
# deux variables SONT posées. Conséquence constatée en relisant la table de
# production : **la suite de tests hors ligne écrivait dans la base réelle**.
# Des lignes datées `2099-01-01` à 110,00 — des fixtures — ont atterri à côté
# des vraies cotations, dans une table dont l'argument est justement d'être
# une archive fiable.
#
# Le remède n'est pas une variable de plus : c'est le même frontière que
# `prechauffage`. **Seul `api.main()` arme l'archive.** Les tests, les scripts
# d'analyse et un `import` quelconque ne l'arment jamais — donc ils ne peuvent
# pas écrire, même avec toutes les clés du monde dans l'environnement.
#
# C'est la troisième fois que ce dépôt paie « le poste de l'auteur a les clés,
# donc le test part sur le réseau » : après les budgets partagés et l'assistant.
_armee = False


def armer() -> None:
    """Autorise l'écriture. Appelée par `api.main()`, et par rien d'autre."""
    global _armee
    _armee = True


def disponible() -> bool:
    """L'archive écrit-elle ? Il faut l'ARMEMENT **et** la configuration.

    L'ordre du `and` n'est pas indifférent : l'armement d'abord, parce que
    c'est lui qui distingue un serveur d'une suite de tests.
    """
    return bool(_armee
                and os.environ.get("SUPABASE_URL")
                and os.environ.get("SUPABASE_SERVICE_KEY"))


def lignes_du_jour(prix, caps: Optional[Dict[str, float]], source: str) -> list:
    """Traduit un instantané en lignes archivables.

    ⚠️ Seule la **dernière cotation** de la fenêtre est archivée, et non les
    181 lignes de l'historique. Réécrire toute la fenêtre à chaque appel
    ferait 181 lignes par jour pour en gagner une seule nouvelle : la clé
    primaire les dédoublonne, mais le trafic, lui, serait bien réel. L'archive
    se construit un jour à la fois, comme la série qu'elle décrit.
    """
    if prix is None or len(prix) == 0:
        return []
    derniere = prix.index[-1]
    quote_date = derniere.date().isoformat() if hasattr(derniere, "date") else str(derniere)

    lignes = []
    for ticker in prix.columns:
        valeur = prix[ticker].iloc[-1]
        # Un NaN n'est pas une cotation : c'est un trou, et l'archiver
        # fabriquerait une observation qui n'a pas eu lieu (principe n°1).
        if valeur is None or valeur != valeur or float(valeur) <= 0:
            continue
        cap = (caps or {}).get(ticker)
        lignes.append({
            "quote_date": quote_date,
            "ticker": str(ticker),
            "close": float(valeur),
            "market_cap": float(cap) if cap and cap == cap and cap > 0 else None,
            "source": source,
        })
    return lignes


def archiver(lignes: Iterable[dict]) -> int:
    """Écrit les lignes, sans jamais lever. Rend le nombre écrit.

    `Prefer: resolution=merge-duplicates` fait de l'appel un **upsert** sur la
    clé primaire `(quote_date, ticker)` : deux collectes le même jour ne
    créent pas deux vérités, et une reprise après incident est sans effet de
    bord. C'est ce qui rend l'archivage rejouable.
    """
    lignes = list(lignes)
    if not lignes or not disponible():
        return 0
    base = os.environ["SUPABASE_URL"].rstrip("/")
    cle = os.environ["SUPABASE_SERVICE_KEY"]
    try:
        reponse = requests.post(
            f"{base}/rest/v1/market_daily",
            headers={
                "apikey": cle,
                "Authorization": f"Bearer {cle}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
            json=lignes, timeout=TEMPS_MAX_S)
    except requests.RequestException as erreur:
        print(f"[Archive] Écriture abandonnée ({type(erreur).__name__}). "
              "La collecte, elle, a réussi.")
        return 0
    if reponse.status_code >= 400:
        # ⚠️ Le CORPS de la réponse n'est jamais journalisé : PostgREST y
        # renvoie des noms de colonnes, parfois un fragment de requête. Même
        # règle que `budget_partage`.
        print(f"[Archive] Écriture refusée (HTTP {reponse.status_code}).")
        return 0
    return len(lignes)


def archiver_instantane(prix, caps: Optional[Dict[str, float]],
                        source: str = "binance+kraken") -> int:
    """Le point d'entrée unique. Ne lève jamais.

    Le `except` large est délibéré et documenté : ce module est appelé depuis
    le chemin qui sert les visiteurs. Une forme de données inattendue doit
    coûter une ligne d'archive, jamais une réponse HTTP.
    """
    try:
        return archiver(lignes_du_jour(prix, caps, source))
    except Exception as erreur:  # noqa: BLE001 — voir la docstring
        print(f"[Archive] Ignorée ({type(erreur).__name__}: {erreur}).")
        return 0
