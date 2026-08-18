"""Comparer la prédiction à ce qui s'est réellement passé.

La baseline naïve n'est pas décorative : sans elle, « erreur moyenne de
18 points » ne veut rien dire. C'est l'écart avec une extrapolation bête qui
donne sa valeur au chiffre.
"""

from __future__ import annotations

import pandas as pd

from .sources import fetch_all_prices

# ==============================================================================
# 6. OUTIL DE COMPARAISON : PREDICTION IA vs BASELINE NAIVE vs REALITE
# ==============================================================================


def compute_naive_baseline_views(
    price_history: pd.DataFrame,
    recent_days: int | None = None,
) -> dict[str, float]:
    """
    Prédiction naïve mécanique : le rendement réellement réalisé sur la
    fenêtre historique elle-même ("la période à venir fera comme celle qui
    vient de passer"), aucun raisonnement, aucun contexte, juste une
    extrapolation directe du passé. C'est proche de ce que fait
    mean_historical_return() dans PyPortfolioOpt (rendement composé sur la
    période, pas une simple moyenne).

    ATTENTION : la première version de cette fonction utilisait la moyenne
    des rendements journaliers x 252, qui peut donner des valeurs
    mathématiquement impossibles (en dessous de -100%) sur une année très
    volatile. Constaté en test réel : -148.99% affiché pour SOL sur 2022,
    ce qui n'a aucun sens (on ne peut pas perdre plus que 100% de sa mise).
    Cette version utilise le rendement composé réel sur la fenêtre, qui reste
    toujours borné correctement.

    recent_days : si fourni, ne calcule le rendement que sur les N derniers
    jours de price_history plutôt que sur toute la fenêtre. Indispensable
    dans la boucle de backtest, où l'IA prédit sur l'horizon du prochain
    rebalancement (ex: 30 jours), pas sur toute la fenêtre de lookback
    (ex: 180 jours) : sans ça, on comparerait une extrapolation sur 180
    jours à une vue sur 30 jours, deux échelles différentes.

    Sert de référence pour répondre à la question "est-ce que Llama fait
    mieux qu'une pure extrapolation de tendance, ou pas vraiment mieux ?".
    """
    window = price_history.tail(recent_days + 1) if recent_days else price_history
    return {
        t: float(window[t].iloc[-1] / window[t].iloc[0] - 1) for t in window.columns
    }


def evaluate_predictions(
    ai_views: dict[str, float],
    tickers: list[str],
    eval_start: str,
    eval_end: str,
    naive_views: dict[str, float] | None = None,
) -> dict[str, dict[str, float]]:
    """
    Compare les rendements annuels prédits par l'IA (et, si fourni, par une
    baseline naïve mécanique) à ce qui s'est réellement passé sur la période
    SUIVANT la fenêtre testée (eval_start -> eval_end), en utilisant la même
    source de prix (Binance) que le reste du pipeline pour une comparaison
    cohérente (pas de mélange de méthodologies entre deux sites différents).

    N'a de sens que si eval_start/eval_end sont déjà dans le passé (le
    résultat réel doit être connu au moment où tu lances le script).
    """
    print(
        f"\n[Evaluation] Récupération des vrais prix {eval_start} -> {eval_end} pour comparaison..."
    )
    # strict=True : l'amont (main) tourne en strict_mode, l'évaluation doit
    # suivre — un ticker silencieusement absent fausserait la comparaison.
    actual_prices = fetch_all_prices(tickers, eval_start, eval_end, strict=True)

    results: dict[str, dict[str, float]] = {}
    ai_abs_errors: list[float] = []
    naive_abs_errors: list[float] = []

    for t in tickers:
        predicted = ai_views[t]
        actual = float(actual_prices[t].iloc[-1] / actual_prices[t].iloc[0] - 1)
        entry = {
            "predicted": predicted,
            "actual": actual,
            "erreur_points": predicted - actual,
            "direction_correcte": (predicted >= 0) == (actual >= 0),
        }
        ai_abs_errors.append(abs(predicted - actual))

        if naive_views is not None:
            naive = naive_views[t]
            entry["naive"] = naive
            entry["naive_erreur_points"] = naive - actual
            naive_abs_errors.append(abs(naive - actual))

        results[t] = entry

    print("\n" + "=" * 90)
    print(f"COMPARAISON PREDICTION IA vs REALITE ({eval_start} -> {eval_end})")
    print("=" * 90)
    for t, r in results.items():
        verdict = "direction OK" if r["direction_correcte"] else "direction RATEE"
        line = (
            f"  {t:10s} | IA {r['predicted']*100:+7.2f}% | "
            f"réel {r['actual']*100:+7.2f}% | écart IA {r['erreur_points']*100:+7.2f} pts"
        )
        if naive_views is not None:
            line += f" | naïf {r['naive']*100:+7.2f}% | écart naïf {r['naive_erreur_points']*100:+7.2f} pts"
        line += f" | {verdict}"
        print(line)
    print("=" * 90)

    if naive_views is not None:
        mae_ai = sum(ai_abs_errors) / len(ai_abs_errors)
        mae_naive = sum(naive_abs_errors) / len(naive_abs_errors)
        print(
            f"Erreur absolue moyenne (MAE) : IA = {mae_ai*100:.2f} pts | Baseline naïve = {mae_naive*100:.2f} pts"
        )
        if mae_ai < mae_naive:
            print(
                "-> L'IA fait mieux que la simple extrapolation de tendance sur ce test."
            )
        elif mae_ai > mae_naive:
            print(
                "-> L'IA fait MOINS bien qu'une simple extrapolation de tendance sur ce test."
            )
        else:
            print(
                "-> L'IA fait exactement pareil qu'une simple extrapolation de tendance sur ce test."
            )
        print("=" * 90)

    return results
