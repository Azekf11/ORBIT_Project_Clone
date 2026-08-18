"""Les stratégies de comparaison, et le modèle de coût.

Sans elles, un rendement de +36 % ne se juge pas : c'est leur classement qui
transforme un chiffre en résultat. Le modèle de coût n'utilise que la SOMME
frais + glissement — « 0,10 % + 0,05 % » et « 0,15 % tout compris » sont
indiscernables, il n'y a pas deux leviers.

⚠️ `compute_turnover` renvoie la somme des écarts absolus **sans la diviser
par deux** : un transfert de 30 % d'un actif vers un autre y compte 60 %. Les
58,8 % publiés sont dans cette unité.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from pypfopt import risk_models
from pypfopt.efficient_frontier import EfficientFrontier
from pypfopt.exceptions import OptimizationError
from pypfopt.expected_returns import mean_historical_return
from scipy.optimize import minimize

from .config import (
    CRYPTO_DAYS_PER_YEAR,
    CRYPTO_RISK_FREE_RATE,
    USDT_MAX_WEIGHT,
    USDT_TICKER,
)


def compute_markowitz_weights(
    price_history: pd.DataFrame,
    horizon_days: Optional[int] = None,
) -> dict[str, float]:
    """
    Benchmark Markowitz mean-variance CLASSIQUE, volontairement le plus
    proche possible du pipeline Black-Litterman sur tout ce qui n'est pas
    l'espérance de rendement : même covariance (Ledoit-Wolf), même objectif
    (max Sharpe, même taux sans risque), mêmes bornes (USDT plafonné
    pareil). La SEULE différence est l'espérance de rendement : le rendement
    historique moyen de la fenêtre (mean_historical_return), c'est-à-dire
    l'estimateur bruité dont le sujet de stage veut précisément mesurer
    la fragilité, face au prior d'équilibre de marché de Black-Litterman.
    Ne consomme AUCUN appel IA : recalculable à volonté au moment de
    l'évaluation.

    Cas limite documenté : quand TOUTES les espérances historiques sont
    sous le taux sans risque (fenêtre uniformément baissière), max Sharpe
    n'a mathématiquement pas de solution et PyPortfolioOpt lève. La
    stratégie bascule alors sur min_volatility — c'est une REGLE de
    stratégie assumée et affichée, pas une donnée inventée : un gérant
    mean-variance sans espérance positive se replie sur le risque minimum.
    """
    # Même horizon que Black-Litterman : comparer une stratégie calée sur
    # 30 jours à une autre calée sur l'année ferait passer une différence
    # d'ECHELLE pour une différence de MÉTHODE.
    frequency = horizon_days if horizon_days else CRYPTO_DAYS_PER_YEAR
    mu = mean_historical_return(price_history, frequency=frequency)
    cov_matrix = risk_models.CovarianceShrinkage(
        price_history, frequency=frequency
    ).ledoit_wolf()
    ordered_tickers = list(cov_matrix.columns)

    # Mêmes bornes que optimizer_node : USDT plafonné, le reste libre.
    weight_bounds = [
        (0, USDT_MAX_WEIGHT) if t == USDT_TICKER else (0, 1) for t in ordered_tickers
    ]

    ef = EfficientFrontier(mu, cov_matrix, weight_bounds=weight_bounds)
    try:
        # max_sharpe échoue de DEUX façons distinctes, toutes deux
        # rencontrées en usage réel sur des fenêtres baissières : ValueError
        # (pré-check pypfopt : aucun rendement au-dessus du taux sans
        # risque) et OptimizationError (solveur infaisable sur le problème
        # transformé). Même repli documenté pour les deux.
        ef.max_sharpe(risk_free_rate=CRYPTO_RISK_FREE_RATE)
    except (ValueError, OptimizationError):
        print(
            "[Benchmark] Markowitz : max Sharpe infaisable (fenêtre baissière), "
            "repli min_volatility."
        )
        ef = EfficientFrontier(mu, cov_matrix, weight_bounds=weight_bounds)
        ef.min_volatility()
    return dict(ef.clean_weights())


def compute_risk_parity_weights(
    price_history: pd.DataFrame,
    horizon_days: Optional[int] = None,
) -> dict[str, float]:
    """
    Benchmark Risk Parity au sens ERC (Equal Risk Contribution) : les poids
    tels que chaque actif contribue à parts aussi égales que possible au
    risque TOTAL du portefeuille. Aucune espérance de rendement n'entre en
    jeu (le risque est la seule information utilisée) : c'est justement son
    intérêt comme point de comparaison face à Markowitz (tout dans les
    rendements estimés) et Black-Litterman (rendements ancrés au marché).
    Résolu numériquement (SLSQP) en minimisant l'écart quadratique entre
    contributions au risque — PyPortfolioOpt ne fournit pas l'ERC (son HRP
    est une approche différente, hiérarchique).

    Le plafond USDT s'applique ici aussi, et il est STRUCTURANT : un ERC
    sans borne mettrait la quasi-totalité du portefeuille sur le stablecoin
    (volatilité quasi nulle = il faut un poids énorme pour que sa
    contribution au risque rejoigne celle de BTC). Avec la borne, USDT
    sature à 30% et l'égalisation se fait entre les 4 cryptos. Même règle
    pour toutes les stratégies comparées : comparaison équitable.
    """
    # La solution ERC est invariante par changement d'échelle de Σ, mais on
    # passe l'horizon pour rester homogène avec le reste du modèle.
    frequency = horizon_days if horizon_days else CRYPTO_DAYS_PER_YEAR
    cov_matrix = risk_models.CovarianceShrinkage(
        price_history, frequency=frequency
    ).ledoit_wolf()
    ordered_tickers = list(cov_matrix.columns)
    cov_values = cov_matrix.values
    n_assets = len(ordered_tickers)

    def ecart_contributions(w: np.ndarray) -> float:
        # Contribution au risque de l'actif i : w_i * (Sigma w)_i. A
        # l'optimum ERC non contraint, toutes valent variance_totale / n.
        marginal = cov_values @ w
        contributions = w * marginal
        target = (w @ marginal) / n_assets
        return float(((contributions - target) ** 2).sum())

    weight_bounds = [
        (0.0, USDT_MAX_WEIGHT) if t == USDT_TICKER else (0.0, 1.0)
        for t in ordered_tickers
    ]
    result = minimize(
        ecart_contributions,
        x0=np.full(n_assets, 1.0 / n_assets),
        bounds=weight_bounds,
        constraints=[{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}],
        method="SLSQP",
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    if not result.success:
        raise RuntimeError(
            f"Echec de l'optimisation Risk Parity (ERC) : {result.message}"
        )
    return {t: float(w) for t, w in zip(ordered_tickers, result.x, strict=True)}
# Libellés d'affichage des stratégies comparées dans evaluate_backtest_loop.
STRATEGY_LABELS = {
    "ia": "IA (Black-Litterman + LLM)",
    "equal_weight": "Equipondéré",
    "markowitz": "Markowitz mean-variance",
    "risk_parity": "Risk Parity (ERC)",
    # --- Benchmarks passifs, ajoutés après revue méthodologique -----------
    # Battre Markowitz est intéressant ; battre un simple achat-conservation
    # de BTC est BEAUCOUP plus significatif. Sans ces références, une
    # stratégie active peut paraître bonne alors qu'elle détruit simplement
    # moins de valeur qu'une autre stratégie active.
    "btc_hold": "BTC achat-conservation",
    "eth_hold": "ETH achat-conservation",
    "sixty_forty": "60/40 crypto-stable",
    "momentum": "Momentum 30 j",
    # Variante de la stratégie IA qui ne parcourt qu'une fraction du chemin
    # vers les poids cibles. Ajoutée pour RÉPONDRE à une question, pas pour
    # gagner : le turnover de la stratégie IA (~59% par rebalancement) lui
    # coûte près de 3 points de frais, et on voulait savoir si l'écart de
    # rendement brut survivait à des échanges plus rares. Voir le commentaire de
    # PARTIAL_REBALANCE_LAMBDA.
    "ia_partial": "IA — rebalancement partiel",
}

# Frais de transaction appliqués à CHAQUE rebalancement, en fraction du
# notionnel échangé. 0,10 % est le tarif "taker" standard des grandes places
# centralisées (Binance, Kraken) sans remise de volume.
TRANSACTION_FEE_RATE = 0.001

# Fraction du chemin parcouru vers les poids cibles par la variante
# "rebalancement partiel". Le turnover est réduit exactement de ce facteur.
#
# RÉSULTAT DE L'EXPÉRIENCE, à ne pas réinterpréter : réduire le turnover
# réduit AUSSI le rendement brut, de façon monotone (36,06% à plein régime,
# 33,72% à λ=0,85, 31,91% à λ=0,50, 30,66% à λ=0,30 sur la campagne v2). Les
# échanges qu'on retire ne sont donc pas gratuits : les supprimer coûte du
# brut, et réduire l'activité fait baisser coût ET rendement ensemble — le
# second effet domine au barème de 0,15 %.
#
# C'est une ASSOCIATION observée sur un seul chemin de prix, pas une causalité
# établie. Un mécanisme concurrent n'a jamais été écarté : à λ < 1 le
# portefeuille reste partiellement collé aux poids précédents, donc c'est
# peut-être le retard de suivi qui coûte, pas la transaction elle-même. Les
# deux sont indiscernables avec ces données.
#
# λ=0,5 est conservé comme témoin de ce compromis, pas comme une amélioration.
#
# Une politique de "bande morte" (ne rebalancer qu'au-delà d'un écart seuil)
# a également été testée et REJETÉE : son rendement passait de +68% à +23%
# pour une variation de 0,10 du seuil, deux valeurs voisines sautant pourtant
# le même nombre de rebalancements. C'était du surapprentissage sur un
# chemin de prix particulier, pas un signal.
PARTIAL_REBALANCE_LAMBDA = 0.5

# Glissement de cours estimé, en plus des frais. Sur BTC/ETH à ces tailles il
# est négligeable, mais sur XRP ou SOL il ne l'est pas. Valeur volontairement
# prudente : mieux vaut sous-estimer une performance que la surestimer.
SLIPPAGE_RATE = 0.0005


def compute_buy_and_hold_weights(ticker: str, tickers: list[str]) -> dict[str, float]:
    """100 % sur un seul actif — la référence la plus dure à battre en crypto."""
    return {t: (1.0 if t == ticker else 0.0) for t in tickers}


def compute_sixty_forty_weights(tickers: list[str]) -> dict[str, float]:
    """
    60 % crypto majeures (BTC/ETH à parts égales), 40 % stablecoin.

    L'équivalent crypto du portefeuille 60/40 actions-obligations : une
    référence "prudente mais investie" qui ne demande aucune prévision.
    """
    weights = {t: 0.0 for t in tickers}
    majors = [t for t in ("BTC-USD", "ETH-USD") if t in weights]
    for t in majors:
        weights[t] = 0.60 / len(majors)
    if USDT_TICKER in weights:
        weights[USDT_TICKER] = 0.40
    total = sum(weights.values())
    return {t: w / total for t, w in weights.items()} if total else weights


def compute_momentum_weights(
    price_history: pd.DataFrame,
    lookback_days: int,
    tickers: list[str],
) -> dict[str, float]:
    """
    Momentum : on pondère proportionnellement à la performance récente, en
    ignorant les actifs en baisse (momentum "long only", convention usuelle).

    C'est le concurrent le plus honnête de l'IA : une règle mécanique sans
    aucun raisonnement, qui capture pourtant l'essentiel de ce qu'un modèle
    de langage lit dans une série de prix. Si l'IA ne bat pas ça, la valeur
    ajoutée du raisonnement est à démontrer.

    Repli sur le stablecoin quand TOUT baisse : rester investi de force dans
    un marché uniformément baissier ne serait pas du momentum.
    """
    window = price_history.tail(lookback_days + 1)
    perf = {
        t: float(window[t].iloc[-1] / window[t].iloc[0] - 1)
        for t in tickers
        if t in window.columns
    }
    positive = {t: v for t, v in perf.items() if v > 0 and t != USDT_TICKER}
    if not positive:
        return {t: (1.0 if t == USDT_TICKER else 0.0) for t in tickers}
    total = sum(positive.values())
    return {t: positive.get(t, 0.0) / total for t in tickers}


def drift_weights(held: dict[str, float],
                  realized: dict[str, float],
                  tickers: list[str]) -> dict[str, float]:
    """
    Poids après la dérive naturelle des cours, sans aucune transaction.

    Un portefeuille laissé intact ne garde pas ses poids : la part d'un actif
    qui monte grossit toute seule. C'est cette dérive qu'il faut comparer aux
    poids cibles pour connaître le volume réellement échangé — la comparer à
    la cible précédente surestimerait nettement les frais.
    """
    raw = {t: held.get(t, 0.0) * (1 + realized.get(t, 0.0)) for t in tickers}
    total = sum(raw.values())
    if total <= 0:
        return dict(held)
    return {t: v / total for t, v in raw.items()}


def compute_partial_rebalance_weights(
    previous_held: dict[str, float] | None,
    target: dict[str, float],
    previous_realized: dict[str, float],
    tickers: list[str],
    lam: float = PARTIAL_REBALANCE_LAMBDA,
) -> dict[str, float]:
    """
    Ne parcourt qu'une fraction `lam` du chemin entre les poids détenus (après
    dérive) et les poids cibles.

    Stratégie PATH-DEPENDANTE : ses poids à une date dépendent de ceux qu'elle
    détenait à la précédente, contrairement à toutes les autres stratégies
    comparées ici. D'où le passage explicite des poids précédents.
    """
    if not previous_held:
        return dict(target)          # constitution initiale : on va à la cible
    current = drift_weights(previous_held, previous_realized, tickers)
    return {
        t: current.get(t, 0.0) + lam * (target.get(t, 0.0) - current.get(t, 0.0))
        for t in tickers
    }


def compute_turnover(previous: dict[str, float] | None,
                     current: dict[str, float],
                     realized: dict[str, float],
                     tickers: list[str]) -> float:
    """
    Fraction du portefeuille réellement échangée lors d'un rebalancement.

    Subtilité qui compte : on ne compare PAS les poids cibles successifs.
    Entre deux dates, les poids DERIVENT tout seuls avec les cours — un
    portefeuille laissé intact voit sa part de BTC monter si BTC monte. Le
    vrai volume échangé est donc l'écart entre les poids cibles et les poids
    DERIVES, pas entre deux cibles. Ignorer la dérive surestime nettement les
    frais.

    Renvoie la somme des variations absolues : c'est le notionnel total qui
    change de main, sur lequel s'appliquent frais et glissement.
    """
    if previous is None:
        # Première constitution : tout le portefeuille est acheté.
        return sum(abs(current.get(t, 0.0)) for t in tickers)

    drifted = drift_weights(previous, realized, tickers)
    return sum(abs(current.get(t, 0.0) - drifted.get(t, 0.0)) for t in tickers)
