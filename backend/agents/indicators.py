"""
================================================================================
INDICATEURS PAR ACTIF — agents/indicators.py
================================================================================

Calculs DETERMINISTES à partir des prix : aucun modèle de langage ici.

Pourquoi séparer : un LLM est bon pour interpréter et arbitrer, mauvais
pour calculer. On lui mâche donc le travail chiffré (momentum, volatilité,
drawdown, force relative) et on lui demande d'en tirer une lecture. Ces
mêmes chiffres servent aussi aux agents auditeurs pour vérifier que la vue
énoncée n'est pas absurde par rapport aux données réellement disponibles.

Toutes les fenêtres sont bornées à la date d'analyse par l'appelant : ce
module ne voit jamais une donnée postérieure.
"""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

# Nombre de jours de rendements bruts transmis au modèle. Assez pour qu'un
# motif soit visible, assez court pour ne pas noyer le prompt.
RAW_RETURNS_DAYS = 20

# Convention d'annualisation : 365 jours et non 252. Les cryptos se
# négocient tous les jours, week-ends compris — les 252 jours ouvrés des
# marchés actions n'ont pas de sens ici.
CRYPTO_TRADING_DAYS_PER_YEAR = 365


def compute_asset_indicators(prices: pd.Series) -> Dict[str, float]:
    """
    Batterie d'indicateurs pour UN actif, à partir de sa série de prix de
    clôture (index = dates croissantes, bornée à la date d'analyse).

    Chaque indicateur est choisi pour être interprétable par un analyste
    humain comme par un modèle : pas d'oscillateur exotique dont la lecture
    dépendrait de conventions implicites.
    """
    returns = prices.pct_change().dropna()

    def perf_over(days: int) -> float:
        """Performance composée sur les N derniers jours, NaN si historique trop court."""
        if len(prices) <= days:
            return float("nan")
        return float(prices.iloc[-1] / prices.iloc[-days - 1] - 1) * 100

    volatility = float(returns.std() * np.sqrt(CRYPTO_TRADING_DAYS_PER_YEAR) * 100) if len(returns) > 1 else float("nan")

    # Drawdown courant : écart au plus haut atteint sur la fenêtre. Dit
    # quelque chose qu'une performance ne dit pas — un actif peut être en
    # hausse sur 30 jours tout en restant 40% sous son sommet.
    running_max = prices.cummax()
    drawdown_now = float(prices.iloc[-1] / running_max.iloc[-1] - 1) * 100
    max_drawdown = float((prices / running_max - 1).min()) * 100

    # Position dans la fenêtre : 0 = au plus bas de la période, 100 = au plus haut.
    low, high = float(prices.min()), float(prices.max())
    position_range = float((prices.iloc[-1] - low) / (high - low) * 100) if high > low else 50.0

    # Tendance : prix actuel par rapport à sa moyenne mobile 30 jours.
    ma30 = float(prices.tail(30).mean()) if len(prices) >= 30 else float("nan")
    ecart_ma30 = float(prices.iloc[-1] / ma30 - 1) * 100 if ma30 == ma30 else float("nan")

    return {
        "prix_actuel": float(prices.iloc[-1]),
        "perf_7j_pct": perf_over(7),
        "perf_30j_pct": perf_over(30),
        "perf_90j_pct": perf_over(90),
        "perf_fenetre_pct": float(prices.iloc[-1] / prices.iloc[0] - 1) * 100,
        "volatilite_annualisee_pct": volatility,
        "drawdown_actuel_pct": drawdown_now,
        "max_drawdown_fenetre_pct": max_drawdown,
        "position_dans_fenetre_pct": position_range,
        "ecart_moyenne_30j_pct": ecart_ma30,
        "n_points": int(len(prices)),
    }


def compute_relative_strength(prices: pd.DataFrame, ticker: str, reference: str = "BTC-USD") -> Dict[str, float]:
    """
    Force relative d'un actif face à une référence (BTC par défaut).

    Utile parce qu'en crypto presque tout monte et descend ensemble : savoir
    qu'un actif a fait +10% ne dit pas grand-chose si BTC a fait +25% sur la
    même période. C'est l'écart qui porte l'information.
    """
    if ticker == reference or reference not in prices.columns or ticker not in prices.columns:
        return {}

    def rel(days: int) -> float:
        if len(prices) <= days:
            return float("nan")
        perf_actif = prices[ticker].iloc[-1] / prices[ticker].iloc[-days - 1] - 1
        perf_ref = prices[reference].iloc[-1] / prices[reference].iloc[-days - 1] - 1
        return float(perf_actif - perf_ref) * 100

    correlation = float(
        prices[ticker].pct_change().corr(prices[reference].pct_change())
    )
    return {
        "surperformance_30j_vs_btc_pts": rel(30),
        "surperformance_90j_vs_btc_pts": rel(90),
        "correlation_avec_btc": correlation,
    }


def format_indicators_for_prompt(
    ticker: str,
    prices: pd.Series,
    indicators: Dict[str, float],
    relative: Dict[str, float],
) -> str:
    """
    Met les chiffres en forme pour le prompt d'un agent d'actif.

    Les rendements journaliers bruts sont transmis en points de % (-1.17
    plutôt que -0.0117) : même raison que dans le pipeline principal, un
    modèle lit mal les petits décimaux et beaucoup mieux les nombres à
    l'échelle humaine.
    """
    def fmt(value: float, unit: str = "%") -> str:
        return "indisponible" if value != value else f"{value:+.2f}{unit}"

    recent = prices.pct_change().dropna().tail(RAW_RETURNS_DAYS) * 100
    recent_str = "[" + ", ".join(f"{v:.2f}" for v in recent) + "]"

    lines = [
        f"DONNEES DE MARCHE — {ticker}",
        f"  Prix de clôture le plus récent : {indicators['prix_actuel']:.4f} USD",
        f"  Performance 7 jours   : {fmt(indicators['perf_7j_pct'])}",
        f"  Performance 30 jours  : {fmt(indicators['perf_30j_pct'])}",
        f"  Performance 90 jours  : {fmt(indicators['perf_90j_pct'])}",
        f"  Performance sur toute la fenêtre observée : {fmt(indicators['perf_fenetre_pct'])}",
        f"  Volatilité annualisée : {indicators['volatilite_annualisee_pct']:.2f}%",
        f"  Ecart au plus haut de la fenêtre (drawdown actuel) : {fmt(indicators['drawdown_actuel_pct'])}",
        f"  Plus forte baisse subie sur la fenêtre : {fmt(indicators['max_drawdown_fenetre_pct'])}",
        f"  Position dans l'intervalle bas-haut de la fenêtre : {indicators['position_dans_fenetre_pct']:.0f}/100",
        f"  Ecart à la moyenne mobile 30 jours : {fmt(indicators['ecart_moyenne_30j_pct'])}",
    ]
    if relative:
        lines += [
            "  Force relative face à BTC :",
            f"    surperformance 30 jours : {fmt(relative.get('surperformance_30j_vs_btc_pts', float('nan')), ' points')}",
            f"    surperformance 90 jours : {fmt(relative.get('surperformance_90j_vs_btc_pts', float('nan')), ' points')}",
            f"    corrélation des rendements journaliers : {relative.get('correlation_avec_btc', float('nan')):.2f}",
        ]
    lines += [
        f"  Rendements journaliers des {RAW_RETURNS_DAYS} derniers jours (points de %) :",
        f"    {recent_str}",
    ]
    return "\n".join(lines)
