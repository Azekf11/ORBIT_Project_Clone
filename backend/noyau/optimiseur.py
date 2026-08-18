"""Black-Litterman et la frontière efficiente — **aucune IA ici**.

C'est le principe central du projet : l'IA produit des opinions chiffrées,
ces mathématiques les transforment en poids. `prior_de_marche` est **le point
unique où l'échelle temporelle du modèle est décidée** ; une seconde
implémentation de ces quatre lignes, même correcte le jour où on l'écrit,
rouvrirait le défaut n°1 du projet à la première divergence.
"""

from __future__ import annotations

import traceback

import numpy as np
import pandas as pd
from pypfopt import risk_models
from pypfopt.black_litterman import BlackLittermanModel, market_implied_prior_returns
from pypfopt.efficient_frontier import EfficientFrontier
from pypfopt.exceptions import OptimizationError

from .config import (
    CRYPTO_DAYS_PER_YEAR,
    CRYPTO_RISK_FREE_RATE,
    RISK_AVERSION_DELTA,
    TAU_BLACK_LITTERMAN,
    USDT_MAX_WEIGHT,
    USDT_TICKER,
)
from .schemas import PortfolioState

# ==============================================================================
# 5. NOEUD 3 : Math Optimizer (Black-Litterman + Efficient Frontier)
# ==============================================================================


def prior_de_marche(
    price_history: pd.DataFrame,
    market_caps: dict[str, float],
    horizon_days: int | None = None,
    risk_aversion: float = RISK_AVERSION_DELTA,
):
    """Covariance calée sur l'horizon, et prior d'équilibre qui en découle.

    **C'est le point unique de la convention d'horizon du projet**, et il
    n'existe que pour ça. Le défaut n°1 corrigé — vues à 30 jours confrontées
    à un prior annualisé — venait de deux échelles temporelles qui vivaient à
    des endroits différents. Une seconde implémentation de ces quatre lignes,
    même correcte le jour où on l'écrit, rouvre exactement ce défaut à la
    première divergence.

    Deux appelants aujourd'hui : `optimizer_node`, qui produit les poids, et
    la route `/api/today`, qui montre l'état de marché du jour sans vue ni
    appel de modèle. Un test épingle qu'ils obtiennent la même chose.

    Sans horizon (usage live/démo), on reste en annualisé sur 365 jours : les
    cryptos cotent tous les jours, les 252 jours ouvrés des marchés actions
    n'ont pas de sens ici.

    Renvoie `(cov_matrix, market_prior)` — une DataFrame et une Series, toutes
    deux indexées par ticker dans l'ordre de la covariance.
    """
    cov_frequency = horizon_days if horizon_days else CRYPTO_DAYS_PER_YEAR

    # Ledoit-Wolf : plus robuste sur peu de données qu'une covariance
    # empirique brute, et peu coûteuse à calculer.
    cov_matrix = risk_models.CovarianceShrinkage(
        price_history, frequency=cov_frequency
    ).ledoit_wolf()

    # Prior de marché implicite (rendements d'équilibre) à partir des
    # capitalisations boursières et de l'aversion au risque. δ est INVARIANT
    # par changement d'horizon (δ = E[R]/σ², numérateur et dénominateur se
    # rééchelonnent du même facteur) : π = δ·Σ·w_marché sort donc
    # naturellement à l'horizon de Σ, sans correction supplémentaire.
    market_prior = market_implied_prior_returns(
        market_caps=pd.Series(market_caps),
        risk_aversion=risk_aversion,
        cov_matrix=cov_matrix,
        risk_free_rate=CRYPTO_RISK_FREE_RATE,
    )
    return cov_matrix, market_prior


def optimizer_node(state: PortfolioState) -> PortfolioState:
    """
    Combine le prior de marché (market caps) et les vues du LLM dans un
    modèle Black-Litterman, puis optimise le portefeuille pour maximiser le
    ratio de Sharpe (PyPortfolioOpt).
    """
    if state.get("error"):
        return state

    print("[Optimizer] Calcul Black-Litterman + optimisation...")

    try:
        price_history = state["price_history"]
        market_caps = state["market_caps"]
        ai_views = state["ai_views"]
        ai_confidences = state["ai_confidences"]

        # Configurable via state (utilisé pour la calibration, voir
        # calibrate_risk_aversion_delta) : sinon la valeur fixe par défaut.
        risk_aversion = state.get("risk_aversion_delta", RISK_AVERSION_DELTA)

        # ------------------------------------------------------------------
        # HORIZON DU MODELE — le point méthodologique le plus important.
        #
        # Le défaut historique de ce pipeline : on demandait aux agents une
        # vue à 30 jours, et on la confrontait à un prior d'équilibre
        # ANNUALISE (la covariance l'était, par le défaut frequency=252 de
        # PyPortfolioOpt). Une vue de +5% se retrouvait comparée à un prior
        # de +40% : elle passait pour massivement baissière alors qu'elle est
        # franchement haussière sur son horizon. Constaté en chiffres : le
        # posterior s'effondrait vers +4% quel que soit le contenu des vues.
        #
        # Deux corrections possibles :
        #   A. annualiser les vues avant injection. Rejetée : composer une
        #      vue courte explose (+26% sur 30 j donne +1646% par an), ce qui
        #      n'a aucun sens économique et rend le modèle instable.
        #   B. exprimer TOUT le modèle sur l'horizon de prédiction. Retenue.
        #      Dé-annualiser une covariance est exact sous l'hypothèse de
        #      rendements indépendants : Σ_30j = Σ_journalière × 30. Il
        #      suffit de passer frequency=horizon à PyPortfolioOpt.
        #
        # A noter, et c'est ce qui rend B sans effet de bord : l'aversion au
        # risque delta est INVARIANTE par changement d'horizon. δ = E[R]/σ²,
        # et numérateur comme dénominateur se rééchelonnent du même facteur.
        # La même valeur 2.5 reste donc valable, et π = δ·Σ·w_marché sort
        # naturellement à l'horizon de Σ.
        #
        # Sans horizon fourni (usage live/démo), on reste en annualisé sur
        # 365 jours — les cryptos cotent tous les jours, les 252 jours ouvrés
        # des marchés actions n'ont pas de sens ici.
        #
        # La convention elle-même vit dans `prior_de_marche` : c'est le SEUL
        # endroit du projet où l'échelle temporelle du modèle est décidée. La
        # route `/api/today` l'appelle aussi, pour montrer l'état de marché du
        # jour sans vue ni appel de modèle.
        horizon = state.get("prediction_horizon_days")
        cov_matrix, market_prior = prior_de_marche(
            price_history, market_caps,
            horizon_days=horizon, risk_aversion=risk_aversion,
        )

        # Les vues partent telles quelles : elles sont déjà exprimées sur
        # l'horizon auquel tout le modèle est désormais calé (voir le bloc
        # HORIZON DU MODELE ci-dessus). Plus aucune conversion n'est
        # nécessaire — c'est tout l'intérêt de la correction.

        # Les vues et confiances doivent être alignées sur l'ordre des tickers
        # de la matrice de covariance
        ordered_tickers = list(cov_matrix.columns)
        viewdict = {t: ai_views[t] for t in ordered_tickers}
        confidences_list = [ai_confidences[t] for t in ordered_tickers]

        bl = BlackLittermanModel(
            cov_matrix,
            pi=market_prior,
            absolute_views=viewdict,
            omega="idzorek",
            view_confidences=confidences_list,
            # τ ÉCRIT, plus hérité du défaut 0.05 de PyPortfolioOpt. Même
            # valeur, donc aucun chiffre publié ne bouge — mais un défaut de
            # bibliothèque n'est pas un choix, et l'audit l'a relevé comme tel.
            # Voir TAU_BLACK_LITTERMAN pour ce que τ décide réellement ici
            # (presque rien : Idzorek l'annule dans la moyenne posterior).
            tau=TAU_BLACK_LITTERMAN,
        )

        # La divergence d'Idzorek, RENDUE VISIBLE. α = (1−c)/c vaut 0 à c=1,
        # donc Ω = 0 et le prior est intégralement écrasé par la vue. Tant que
        # CONFIANCE_MAX vaut 1.0 le cas reste possible : il doit au moins se
        # voir dans le journal plutôt que de passer pour un calcul ordinaire.
        certaines = [t for t, c in zip(ordered_tickers, confidences_list, strict=True) if c >= 1.0]
        if certaines:
            print(
                f"[Optimizer] ⚠ confiance 1,000 sur {', '.join(certaines)} : "
                "Ω = 0, la vue est traitée comme une certitude et le prior de "
                "marché est écrasé. Voir CONFIANCE_MAX."
            )

        bl_returns = bl.bl_returns()
        bl_cov = bl.bl_cov()

        # Borne de poids sur USDT : sans ça, un actif à volatilité quasi
        # nulle peut mathématiquement écraser toute l'allocation (il a l'air
        # d'un "repas gratuit" pour un optimiseur mean-variance). Les autres
        # actifs restent librement entre 0 et 100%.
        if USDT_TICKER in ordered_tickers:
            weight_bounds = [
                (0, USDT_MAX_WEIGHT) if t == USDT_TICKER else (0, 1)
                for t in ordered_tickers
            ]
        else:
            weight_bounds = (0, 1)

        ef = EfficientFrontier(bl_returns, bl_cov, weight_bounds=weight_bounds)
        # Important : même taux que celui utilisé pour le prior de marché
        # ci-dessus. Un taux différent entre les deux étapes casserait la
        # cohérence du modèle (le "seuil" de rentabilité ne correspondrait
        # plus à l'alternative cash réellement prise en compte dans le prior).
        try:
            ef.max_sharpe(risk_free_rate=CRYPTO_RISK_FREE_RATE)
        except (ValueError, OptimizationError):
            # Posterior BL entièrement sous le taux sans risque (fenêtre
            # baissière, ValueError du pré-check pypfopt) ou solveur
            # infaisable (OptimizationError, rencontré en usage réel) :
            # max Sharpe n'a pas de solution. Sans repli, la période disparaîtrait
            # du backtest — pour les QUATRE stratégies comparées — et
            # l'échantillon serait biaisé vers les périodes où le modèle
            # est optimiste (biais de survie, relevé en revue). Même règle
            # assumée que compute_markowitz_weights : repli sur le risque
            # minimum, affiché, jamais silencieux.
            print(
                "[Optimizer] max Sharpe infaisable (posterior BL entièrement sous "
                "le taux sans risque), repli min_volatility."
            )
            ef = EfficientFrontier(bl_returns, bl_cov, weight_bounds=weight_bounds)
            ef.min_volatility()
        cleaned_weights = ef.clean_weights()

        state["final_weights"] = dict(cleaned_weights)

        # Diagnostic Black-Litterman, exporté pour l'interface : c'est le
        # coeur du modèle rendu lisible. Trois grandeurs par actif, dans la
        # même unité (rendement annualisé décimal) :
        #   - prior     : le rendement d'équilibre implicite du MARCHE, déduit
        #                 des capitalisations. Ce que le marché "pense" déjà.
        #   - vue       : ce que l'IA affirme, avec sa confiance.
        #   - posterior : la synthèse des deux par Black-Litterman.
        # Le posterior ne suit jamais la vue aveuglément : il s'en approche
        # d'autant plus que la confiance est haute et que la covariance le
        # permet. Montrer les trois côte à côte, c'est montrer le modèle au
        # travail plutôt que d'exiger qu'on lui fasse confiance.
        # Prior, vue et posterior sont maintenant TOUS sur le même horizon
        # (voir le bloc HORIZON DU MODELE) : ils sont directement
        # comparables, ce qui était précisément le défaut corrigé.
        # view_annualized reste exposé à titre indicatif — utile pour dire
        # "cette vue mensuelle équivaut à tant par an" — mais ce n'est plus
        # une grandeur du modèle.
        def _annualized(v: float) -> float:
            if not horizon or horizon <= 0:
                return v
            return float((1.0 + v) ** (365.0 / horizon) - 1.0)

        state["bl_diagnostics"] = {
            "risk_aversion_delta": float(risk_aversion),
            "horizon_days": int(horizon) if horizon else None,
            # Toutes les grandeurs du diagnostic (prior, vue, posterior)
            # sont désormais exprimées sur le MEME horizon, celui des vues.
            "scale": f"horizon {horizon} jours" if horizon else "annualisé (365 j)",
            # La matrice de covariance EXACTE utilisée par l'optimiseur, celle
            # que Ledoit-Wolf a produite sur la fenêtre de lookback.
            #
            # Les volatilités par actif ci-dessous n'en donnent que la
            # diagonale : sans les corrélations, rejouer Black-Litterman hors
            # ligne obligerait à reconstituer R depuis les rendements
            # RÉALISÉS — c'est-à-dire avec du futur par rapport à la période,
            # et sans reproduire le shrinkage. Une sensibilité calculée ainsi
            # parlerait d'une autre matrice que celle qui a décidé des poids.
            #
            # 25 flottants par période. C'est le prix pour que toute la chaîne
            # prior -> Idzorek -> poids se rejoue exactement, sans réseau.
            "covariance": {
                a: {b: float(cov_matrix.loc[a, b]) for b in ordered_tickers}
                for a in ordered_tickers
            },
            "per_asset": {
                t: {
                    "prior": float(market_prior[t]),
                    "view": float(viewdict[t]),
                    "view_annualized": _annualized(float(viewdict[t])),
                    "posterior": float(bl_returns[t]),
                    "confidence": float(ai_confidences[t]),
                    # Déplacement effectif du prior vers la vue, en points de
                    # rendement : la mesure directe de l'influence de l'IA.
                    "shift": float(bl_returns[t] - market_prior[t]),
                    "market_cap": float(market_caps[t]),
                    # Ecarts-types AVANT et APRES incorporation des vues.
                    # Le second est toujours plus petit : c'est la
                    # traduction mathématique de "la vue a réduit
                    # l'incertitude". Les deux permettent de tracer les
                    # densités prior et posterior côte à côte, la
                    # représentation canonique de Black-Litterman.
                    "volatility": float(np.sqrt(cov_matrix.loc[t, t])),
                    "posterior_volatility": float(np.sqrt(bl_cov.loc[t, t])),
                }
                for t in ordered_tickers
            },
        }
        state["error"] = None

        print(f"[Optimizer] Poids finaux : {state['final_weights']}")

    except Exception as exc:
        state["error"] = f"[Optimizer] Echec de l'optimisation Black-Litterman : {exc}"
        print(state["error"])
        traceback.print_exc()

    return state
