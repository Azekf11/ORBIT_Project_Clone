"""Les mesures de performance, avec leurs conventions.

La richesse INITIALE fait partie du chemin : sans le point de départ, une
perte en première période serait invisible du drawdown. C'est le genre de
détail qu'un test épingle parce qu'il ne se voit pas à la relecture.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import CRYPTO_RISK_FREE_RATE


def compute_performance_metrics(
    period_returns: list[float], periods_per_year: float
) -> dict[str, float]:
    """
    Métriques standards demandées par le sujet de stage (Sharpe Ratio,
    Maximum Drawdown, Volatilité) sur une série de rendements PAR PERIODE
    de rebalancement (pas journaliers).

    Annualisation par la durée moyenne REELLE des périodes (~30 jours, mais
    la dernière est plus courte), passée en periods_per_year, plutôt qu'un
    12 forfaitaire : sinon la période tronquée de fin de backtest
    biaiserait légèrement toutes les métriques.

    Sharpe = rendement moyen annualisé / volatilité annualisée, avec le
    même taux sans risque que tout le reste du projet
    (CRYPTO_RISK_FREE_RATE = 0.0, voir le commentaire de la constante).

    ⚠️ **Ce que ce taux à zéro implique, et qu'il faut dire en présentant le
    Sharpe.** L'agent macro récupère le taux directeur Fed réel (FEDFUNDS)
    sur chaque fenêtre : 4,0 à 5,0 % sur la période testée. Prendre 0 flatte
    donc le Sharpe de TOUTES les stratégies, du même montant — le classement
    est intact, l'ordre de grandeur absolu ne l'est pas. « 0,46 » n'est pas
    un Sharpe à taux réel, c'est un Sharpe à taux nul, et les deux ne se
    citent pas de la même façon.

    Max drawdown calculé sur la richesse cumulée AUX DATES de rebalancement
    uniquement : un drawdown intra-période n'est pas visible à cette
    granularité, la valeur est donc un plancher (optimiste). Le biais est
    identique pour les 4 stratégies comparées, donc sans effet sur le
    classement.
    """
    r = pd.Series(period_returns, dtype=float)
    wealth = (1 + r).cumprod()
    # Richesse initiale (1.0) incluse en tête du chemin : sans elle, une
    # perte dès la PREMIERE période serait invisible du max drawdown (le
    # premier point serait à la fois pic et creux), et ce biais ne serait
    # PAS identique entre stratégies — il dépendrait de la position des
    # pertes dans le backtest, donc pourrait inverser un classement.
    wealth_path = pd.concat([pd.Series([1.0]), wealth], ignore_index=True)
    running_max = wealth_path.cummax()
    max_drawdown = float((wealth_path / running_max - 1.0).min())

    vol_annualized = (
        float(r.std() * np.sqrt(periods_per_year)) if len(r) > 1 else float("nan")
    )
    mean_annualized = float(r.mean() * periods_per_year)
    sharpe = (
        (mean_annualized - CRYPTO_RISK_FREE_RATE) / vol_annualized
        if vol_annualized and vol_annualized > 0
        else float("nan")
    )

    cumulative = float(wealth.iloc[-1] - 1.0)

    # ------------------------------------------------------------------
    # Métriques ajoutées après revue : Sortino, Calmar, CVaR
    # ------------------------------------------------------------------
    # Le Sharpe punit la volatilité HAUSSIÈRE au même titre que la baissière,
    # ce qui n'a pas de sens pour un investisseur : personne ne se plaint
    # d'un mois exceptionnellement bon. Le Sortino ne compte que les écarts
    # sous la cible (ici le taux sans risque, comme partout dans le projet).
    sous_cible = r[r < CRYPTO_RISK_FREE_RATE] - CRYPTO_RISK_FREE_RATE
    if len(sous_cible) > 1:
        # Dénominateur sur TOUTES les périodes, pas seulement les négatives :
        # c'est la convention usuelle (« downside deviation »), et diviser
        # par le seul nombre de périodes baissières gonflerait artificiellement
        # le ratio des stratégies qui perdent rarement mais beaucoup.
        deviation_baissiere = float(
            np.sqrt((sous_cible ** 2).sum() / len(r)) * np.sqrt(periods_per_year)
        )
    else:
        deviation_baissiere = 0.0
    sortino = (
        (mean_annualized - CRYPTO_RISK_FREE_RATE) / deviation_baissiere
        if deviation_baissiere > 0
        else float("nan")   # aucune période sous la cible : ratio non défini
    )

    # Calmar : rendement annualisé rapporté à la pire perte subie. Il répond
    # à « combien ai-je gagné par unité de douleur maximale », question plus
    # concrète pour un particulier que la volatilité.
    annualise = (
        (1.0 + cumulative) ** (periods_per_year / len(r)) - 1.0 if len(r) else float("nan")
    )
    calmar = annualise / abs(max_drawdown) if max_drawdown < 0 else float("nan")

    # CVaR sur les rendements de PÉRIODE (30 jours), pas quotidiens.
    #
    # ATTENTION à l'interprétation : sur 31 périodes, le seuil à 95 % tombe
    # entre la 1re et la 2e pire période. Ce "CVaR" est donc à peu près le
    # pire mois observé, pas une espérance de queue estimée. On le calcule
    # parce qu'il est demandé et lisible, mais `n_periodes_dans_la_queue` est
    # publié à côté pour que personne ne le prenne pour une statistique
    # robuste.
    cvar_95, n_queue = _cvar_de_periode(r, 0.95)
    cvar_90, n_queue_90 = _cvar_de_periode(r, 0.90)

    return {
        "cumulative_return": cumulative,
        "annualized_return": annualise,
        "annualized_volatility": vol_annualized,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "downside_deviation": deviation_baissiere,
        "calmar_ratio": calmar,
        "max_drawdown": max_drawdown,
        "cvar_95_periode": cvar_95,
        "cvar_90_periode": cvar_90,
        "n_periodes_dans_la_queue_95": n_queue,
        "n_periodes_dans_la_queue_90": n_queue_90,
    }


def _cvar_de_periode(returns: "pd.Series", level: float) -> tuple[float, int]:
    """CVaR empirique sur des rendements de période, en perte POSITIVE.

    Renvoie aussi le nombre d'observations réellement moyennées : c'est lui
    qui dit si le chiffre veut dire quelque chose. Avec 31 périodes et un
    niveau de 95 %, la queue contient une seule observation — le chiffre est
    alors le pire mois, et il faut le présenter comme tel.
    """
    if len(returns) < 2:
        return float("nan"), 0
    seuil = float(np.quantile(returns.values, 1.0 - level))
    queue = returns[returns <= seuil]
    if queue.empty:
        return float(-seuil), 0
    return float(-queue.mean()), int(len(queue))
