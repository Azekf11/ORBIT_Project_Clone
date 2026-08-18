"""La boucle de backtest et son évaluation.

Elle rejoue les 31 périodes, applique les frais et le glissement, et produit
le tableau comparatif publié. Les chiffres qui en sortent sont **gelés** :
`test_resultats_publies.py` échoue exprès si l'un d'eux change, parce que le
danger historique du projet n'a jamais été de se tromper de calcul mais de
laisser circuler des chiffres périmés.
"""

from __future__ import annotations

import json
import os

import pandas as pd

from .benchmarks import (
    SLIPPAGE_RATE,
    STRATEGY_LABELS,
    TRANSACTION_FEE_RATE,
    compute_buy_and_hold_weights,
    compute_markowitz_weights,
    compute_momentum_weights,
    compute_partial_rebalance_weights,
    compute_risk_parity_weights,
    compute_sixty_forty_weights,
    compute_turnover,
)
from .config import (
    BACKTEST_LOOKBACK_DAYS,
    BACKTEST_N_LLM_SAMPLES,
    LLM_CALL_DELAY_SECONDS,
    TICKERS,
    GroqDailyQuotaExceeded,
)
from .evaluation import compute_naive_baseline_views
from .graphe import build_graph
from .metriques import compute_performance_metrics
from .optimiseur import optimizer_node
from .schemas import PortfolioState
from .sources import fetch_all_prices

# ==============================================================================
# 8. BOUCLE DE BACKTEST (plusieurs rebalancements dans le temps)
# ==============================================================================
# Contrairement à un test isolé (une seule fenêtre), cette boucle enchaîne
# plusieurs dates de rebalancement automatiquement, pour obtenir un vrai
# taux de réussite agrégé plutôt qu'une impression sur 2-3 essais manuels.

# Fenêtre glissante utilisée à CHAQUE rebalancement pour calculer la
# covariance et les vues de l'IA.
#
# ⚠️ DÉCLARÉE dans `config.py` — voir son commentaire : elle l'était aussi
# dans `service/etat.py`, et la copie servait au CALCUL pendant que
# l'étiquette du moteur lisait l'original. Ré-exportée ici pour que
# `bl.BACKTEST_LOOKBACK_DAYS` continue de résoudre : c'est le nom que lisent
# la campagne, les agents et l'identifiant de moteur.

# Espacement entre deux dates de rebalancement (environ mensuel). Volontai-
# rement pas plus fréquent, pour limiter le nombre d'appels IA (chaque
# rebalancement = N_LLM_SAMPLES appels) et le bruit d'échantillon-à-
# échantillon sur des fenêtres trop rapprochées.
BACKTEST_REBALANCE_FREQUENCY_DAYS = 30

# Date la plus ancienne autorisée pour le DEBUT d'une fenêtre de backtest.
# Llama a une coupure de connaissances fin décembre 2023 : toute date
# antérieure risquerait une fuite du futur (voir toutes les discussions
# précédentes à ce sujet). Le noeud IA n'a pas de contrôle direct dessus,
# donc c'est run_backtest_loop qui doit refuser de démarrer avant cette date.
BACKTEST_VALID_START_DATE = "2024-01-01"

# Fichier où la boucle sauvegarde sa progression après CHAQUE période réussie.
# Indispensable maintenant qu'on sait que le quota journalier Groq peut
# couper la boucle en plein milieu (constaté en usage réel) : sans ça, il
# faudrait tout recommencer à zéro chaque jour. Avec ça, on relance le même
# script le lendemain et il reprend juste après la dernière période déjà
# sauvegardée, sans rien recalculer inutilement.
# Surchargeable par variable d'environnement : cela permet de mener une
# NOUVELLE campagne de collecte (après un changement du modèle, par exemple)
# dans un fichier séparé, pendant que l'ancienne continue d'alimenter les
# dashboards. Sans cela, corriger le modèle rendrait le produit vide pendant
# les deux à trois jours que dure une recollecte complète.
BACKTEST_PROGRESS_FILE = os.environ.get("BACKTEST_PROGRESS_FILE", "backtest_progress.json")

# Valeurs candidates testées lors de la calibration de l'aversion au risque.
# Autour de la valeur par défaut (2.5), un peu plus prudent et un peu plus
# audacieux.
CANDIDATE_RISK_AVERSION_DELTAS = [1.5, 2.5, 3.5, 5.0]


def calibrate_risk_aversion_delta(
    validation_start: str,
    validation_end: str,
    candidates: list[float] | None = None,
    lookback_days: int = BACKTEST_LOOKBACK_DAYS,
    rebalance_frequency_days: int = BACKTEST_REBALANCE_FREQUENCY_DAYS,
) -> float:
    """
    Calibre RISK_AVERSION_DELTA sur une période de VALIDATION séparée de la
    période de test, dans le même esprit que le papier LLM-BLM qui calibre
    son hyperparamètre tau sur une période dédiée avant d'évaluer sur une
    période jamais touchée pendant la calibration.

    Point important qui rend ça peu coûteux : delta n'intervient que dans
    l'optimiseur (calcul mathématique pur), jamais dans la génération des
    vues de l'IA. Donc on appelle Llama UNE SEULE FOIS par période de
    validation (comme dans run_backtest_loop), puis on rejoue seulement
    optimizer_node avec chaque delta candidat, sans consommer de quota
    supplémentaire pour chaque valeur testée.

    Choisit le delta qui donne le meilleur rendement de portefeuille moyen
    réalisé sur les périodes de validation.
    """
    candidates = candidates or CANDIDATE_RISK_AVERSION_DELTAS

    if pd.Timestamp(validation_start) < pd.Timestamp(BACKTEST_VALID_START_DATE):
        raise ValueError(
            f"validation_start ({validation_start}) est avant "
            f"{BACKTEST_VALID_START_DATE} : risque de fuite du futur."
        )

    app = build_graph()
    rebalance_dates = pd.date_range(
        validation_start, validation_end, freq=f"{rebalance_frequency_days}D"
    )

    scores: dict[float, list[float]] = {d: [] for d in candidates}

    for i, rebal_date in enumerate(rebalance_dates[:-1]):
        window_end = rebal_date.strftime("%Y-%m-%d")
        window_start = (rebal_date - pd.Timedelta(days=lookback_days)).strftime(
            "%Y-%m-%d"
        )
        next_date = rebalance_dates[i + 1].strftime("%Y-%m-%d")

        print(
            f"\n[Calibration] Période {i + 1}/{len(rebalance_dates) - 1} : {window_start} -> {window_end}"
        )

        state_in: PortfolioState = {
            "tickers": TICKERS,
            "start_date": window_start,
            "end_date": window_end,
            "strict_mode": True,
            "prediction_horizon_days": rebalance_frequency_days,
        }

        try:
            base_result = app.invoke(state_in)
        except GroqDailyQuotaExceeded as exc:
            print(
                f"[Calibration] Quota journalier épuisé ({exc}), calibration arrêtée avec ce qui est déjà fait."
            )
            break
        except Exception as exc:
            print(f"[Calibration] Période ignorée ({exc}).")
            continue

        if base_result.get("error"):
            print(f"[Calibration] Période ignorée ({base_result['error']}).")
            continue

        try:
            # strict=True : cohérent avec le strict_mode du graphe invoqué
            # juste au-dessus. Sans lui, un ticker Binance en échec serait
            # silencieusement omis du DataFrame, puis provoquerait une
            # KeyError HORS de ce try — plantant toute la calibration (et
            # le quota Groq déjà consommé) au lieu du chemin propre
            # "période ignorée" ci-dessous.
            actual_prices = fetch_all_prices(
                TICKERS, window_end, next_date, strict=True
            )
        except Exception as exc:
            print(
                f"[Calibration] Impossible de récupérer les prix réels pour évaluer ({exc}), période ignorée."
            )
            continue

        actual_returns = {
            t: float(actual_prices[t].iloc[-1] / actual_prices[t].iloc[0] - 1)
            for t in TICKERS
        }

        # Rejoue seulement l'optimiseur, pour chaque delta candidat, à
        # partir des MEMES vues IA déjà obtenues ci-dessus (aucun appel
        # supplémentaire à Llama).
        for delta in candidates:
            opt_state = dict(base_result)
            opt_state["risk_aversion_delta"] = delta
            opt_result = optimizer_node(opt_state)
            if opt_result.get("error"):
                continue
            weights = opt_result["final_weights"]
            portfolio_return = sum(
                weights.get(t, 0.0) * actual_returns[t] for t in TICKERS
            )
            scores[delta].append(portfolio_return)

    avg_scores = {
        d: (sum(v) / len(v) if v else float("-inf")) for d, v in scores.items()
    }
    print("\n" + "=" * 60)
    print("RESULTATS DE LA CALIBRATION (rendement moyen réalisé par delta)")
    print("=" * 60)
    for d, avg in avg_scores.items():
        print(
            f"  delta = {d:4.1f} : {avg * 100:+.2f}% en moyenne ({len(scores[d])} période(s))"
        )

    best_delta = max(avg_scores, key=avg_scores.get)
    print(f"\n[Calibration] Meilleur delta trouvé : {best_delta}")
    print("=" * 60)
    return best_delta


def run_backtest_loop(
    start_date: str,
    end_date: str,
    lookback_days: int = BACKTEST_LOOKBACK_DAYS,
    rebalance_frequency_days: int = BACKTEST_REBALANCE_FREQUENCY_DAYS,
    risk_aversion_delta: float | None = None,
) -> list[dict]:
    """
    Enchaîne plusieurs rebalancements entre start_date et end_date. A chaque
    date, réutilise EXACTEMENT le même pipeline (data_fetcher -> ai_analyst
    -> optimizer) qu'un test isolé, via le graphe LangGraph compilé, avec
    strict_mode=True (aucune donnée mockée possible sur toute la boucle).

    risk_aversion_delta : si fourni (typiquement la sortie de
    calibrate_risk_aversion_delta), utilisé à la place de
    RISK_AVERSION_DELTA pour tous les rebalancements de cette boucle.

    Ne calcule PAS encore la performance réalisée ici (voir
    evaluate_backtest_loop plus bas) : cette fonction se contente de
    collecter les poids et vues à chaque date.
    """
    if pd.Timestamp(start_date) < pd.Timestamp(BACKTEST_VALID_START_DATE):
        raise ValueError(
            f"start_date ({start_date}) est avant {BACKTEST_VALID_START_DATE} : "
            "risque de fuite du futur (Llama a une coupure fin 2023). Choisis "
            "une date de départ plus récente."
        )

    app = build_graph()
    rebalance_dates = pd.date_range(
        start_date, end_date, freq=f"{rebalance_frequency_days}D"
    )

    n_calls_estimated = len(rebalance_dates) * BACKTEST_N_LLM_SAMPLES
    minutes_estimated = n_calls_estimated * (1 + LLM_CALL_DELAY_SECONDS) / 60
    print(
        f"[Backtest] {len(rebalance_dates)} périodes prévues, environ "
        f"{n_calls_estimated} appels IA au total, ~{minutes_estimated:.0f} min minimum."
    )

    # Reprise : si une progression existe déjà (run précédent coupé par le
    # quota journalier), on la charge et on saute les périodes déjà faites.
    periods: list[dict] = []
    already_done_dates = set()
    if os.path.exists(BACKTEST_PROGRESS_FILE):
        with open(BACKTEST_PROGRESS_FILE, "r") as f:
            periods = json.load(f)
        already_done_dates = {p["rebalance_date"] for p in periods}
        print(
            f"[Backtest] Progression existante trouvée ({BACKTEST_PROGRESS_FILE}) : "
            f"{len(periods)} période(s) déjà faites, reprise à partir de là."
        )

    for i, rebal_date in enumerate(rebalance_dates):
        window_end = rebal_date.strftime("%Y-%m-%d")

        if window_end in already_done_dates:
            print(
                f"[Backtest] Période {i + 1}/{len(rebalance_dates)} ({window_end}) déjà faite, on saute."
            )
            continue

        window_start = (rebal_date - pd.Timedelta(days=lookback_days)).strftime(
            "%Y-%m-%d"
        )
        next_date = (
            rebalance_dates[i + 1].strftime("%Y-%m-%d")
            if i + 1 < len(rebalance_dates)
            else end_date
        )

        print(
            f"\n[Backtest] Période {i + 1}/{len(rebalance_dates)} : lookback {window_start} -> {window_end}"
        )

        state_in: PortfolioState = {
            "tickers": TICKERS,
            "start_date": window_start,
            "end_date": window_end,
            "strict_mode": True,
            # Important : l'IA doit prédire sur la même durée que celle qui
            # sera vraiment évaluée (jusqu'au prochain rebalancement), pas
            # sur un an, sinon la comparaison prédiction/réalité n'aurait
            # aucun sens (deux échelles de temps différentes).
            "prediction_horizon_days": rebalance_frequency_days,
        }
        if risk_aversion_delta is not None:
            state_in["risk_aversion_delta"] = risk_aversion_delta

        try:
            result = app.invoke(state_in)
        except GroqDailyQuotaExceeded as exc:
            print(
                f"\n[Backtest] Quota journalier Groq épuisé : {exc}\n"
                f"[Backtest] Arrêt de la boucle ici plutôt que de s'acharner sur les "
                f"périodes restantes (elles échoueraient de la même façon). "
                f"{len(periods)} période(s) déjà collectée(s), utilisables telles quelles."
            )
            break
        except Exception as exc:
            print(f"[Backtest] Période {i + 1} : échec ({exc}), ignorée.")
            continue

        if result.get("error"):
            print(f"[Backtest] Période {i + 1} : {result['error']}, ignorée.")
            continue

        periods.append(
            {
                "rebalance_date": window_end,
                "next_date": next_date,
                "weights": result["final_weights"],
                "ai_views": result["ai_views"],
                # Confiances et paramètres de fenêtre stockés DELIBEREMENT :
                # ils permettent de recalculer les poids après une
                # modification du modèle quantitatif sans redemander une
                # seule vue au LLM. Leur absence a imposé une recollecte
                # complète lors de la correction d'échelle temporelle —
                # l'erreur ne se reproduira pas.
                "ai_confidences": result.get("ai_confidences", {}),
                "lookback_days": lookback_days,
                "horizon_days": rebalance_frequency_days,
                "naive_views": compute_naive_baseline_views(
                    result["price_history"], recent_days=rebalance_frequency_days
                ),
            }
        )

        # Sauvegarde immédiate : si le quota journalier coupe la boucle juste
        # après cette période, elle ne sera pas perdue au prochain lancement.
        with open(BACKTEST_PROGRESS_FILE, "w") as f:
            json.dump(periods, f, indent=2)

    print(f"\n[Backtest] {len(periods)}/{len(rebalance_dates)} périodes réussies.")
    return periods
def evaluate_backtest_loop(periods: list[dict], tickers: list[str]) -> dict:
    """
    Pour chaque période collectée par run_backtest_loop, récupère le
    rendement RÉELLEMENT réalisé jusqu'à la prochaine date de rebalancement
    (mêmes sources réelles que le reste du pipeline, jamais mocké), puis
    compare QUATRE stratégies sur exactement les mêmes périodes :
    - le portefeuille piloté par l'IA (Black-Litterman + vues LLM, poids
      collectés pendant le backtest)
    - l'équipondéré (benchmark naïf)
    - Markowitz mean-variance et Risk Parity ERC, les deux benchmarks
      demandés par le sujet de stage. Leurs poids sont recalculés ICI, au
      moment de l'évaluation, sur la MEME fenêtre de lookback que celle
      qu'avait l'IA (aucune fuite du futur : seules des données antérieures
      à la date de rebalancement entrent dans le calcul). Pourquoi à
      l'évaluation et pas à la collecte : ces stratégies ne coûtent aucun
      appel IA, et les recalculer permet d'évaluer aussi les périodes
      collectées AVANT l'ajout de ces benchmarks, sans re-consommer de
      quota Groq.

    Agrège ensuite par stratégie les métriques standards du sujet de stage
    (rendement cumulé, Sharpe, volatilité annualisée, max drawdown), plus
    la qualité prédictive des vues IA (MAE vs baseline naïve, taux de bonne
    direction). Retourne un dict complet (métriques par stratégie, détail
    par période, trous de contiguïté) : c'est la donnée que consomment le
    dashboard web et l'app iOS via backtest_results.json, sans refaire ni
    appel réseau ni calcul.
    """
    if not periods:
        print("[Backtest] Aucune période à évaluer.")
        return {}

    # Tri chronologique indispensable : le mécanisme de reprise de
    # run_backtest_loop peut avoir ajouté des périodes dans le désordre
    # (ex: périodes anciennes complétées APRES les récentes dans le fichier
    # de progression). Le rendement cumulé est un produit, insensible à
    # l'ordre, mais le max drawdown suit le CHEMIN de richesse : dans le
    # désordre, il serait faux.
    periods = sorted(periods, key=lambda p: p["rebalance_date"])

    # Contrôle de contiguïté : le rendement cumulé et le max drawdown
    # supposent des périodes bout à bout. Si le fichier de progression
    # contient des trous (quota Groq coupé avant de tout compléter, périodes
    # ignorées sur erreur), on le dit BRUYAMMENT plutôt que d'afficher des
    # agrégats qui ont l'air continus alors qu'ils collent des intervalles
    # disjoints. On n'interdit pas l'évaluation partielle (elle reste utile
    # en cours de collecte), mais jamais en silence.
    gaps = [
        (periods[i]["next_date"], periods[i + 1]["rebalance_date"])
        for i in range(len(periods) - 1)
        if periods[i]["next_date"] != periods[i + 1]["rebalance_date"]
    ]
    if gaps:
        print(
            f"\n[Backtest] ATTENTION : {len(gaps)} trou(s) entre périodes évaluées "
            f"{gaps} — les agrégats (cumulé, Sharpe, max drawdown) enjambent ces "
            f"trous comme s'ils n'existaient pas. Complète la collecte pour des "
            f"chiffres continus."
        )

    strategy_returns: dict[str, list[float]] = {name: [] for name in STRATEGY_LABELS}
    # Rendements AVANT frais, conservés pour montrer ce que les coûts de
    # transaction retirent réellement à chaque stratégie.
    strategy_returns_gross: dict[str, list[float]] = {name: [] for name in STRATEGY_LABELS}
    turnovers: dict[str, list[float]] = {name: [] for name in STRATEGY_LABELS}
    costs: dict[str, list[float]] = {name: [] for name in STRATEGY_LABELS}
    previous_weights: dict[str, dict[str, float]] = {}
    previous_realized: dict[str, float] = {}
    ai_maes: list[float] = []
    naive_maes: list[float] = []
    hit_rates: list[float] = []
    period_lengths_days: list[int] = []
    period_details: list[dict] = []

    # UNE SEULE récupération de prix pour toute la plage du backtest (du
    # début du lookback le plus ancien à la fin de la dernière période),
    # découpée ensuite par fenêtre. Avant ce prefetch, la boucle faisait 2
    # appels réseau PAR PERIODE (lookback + évaluation), soit 60+ appels
    # Kraken sur un backtest complet : assez pour déclencher un blocage IP
    # prolongé de l'API publique (constaté en usage réel : blocage encore
    # actif après les ~93s de backoff de l'époque). Un appel par source
    # supprime le problème à la racine ; les données sont les mêmes (même
    # série continue, découpée par dates au lieu d'être re-demandée).
    # strict=True : le backtest entier vit sous ce principe, un ticker
    # silencieusement absent fausserait la comparaison.
    global_start = min(
        pd.Timestamp(p["rebalance_date"]) - pd.Timedelta(days=BACKTEST_LOOKBACK_DAYS)
        for p in periods
    ).strftime("%Y-%m-%d")
    global_end = max(pd.Timestamp(p["next_date"]) for p in periods).strftime("%Y-%m-%d")
    print(
        f"[Evaluation] Prefetch des prix {global_start} -> {global_end} (une seule passe réseau)..."
    )
    all_prices = fetch_all_prices(tickers, global_start, global_end, strict=True)

    print("\n" + "=" * 110)
    print("DETAIL PAR PERIODE (rendement réalisé par stratégie)")
    print("=" * 110)

    for p in periods:
        # Fenêtre de lookback identique à celle vue par l'IA à la collecte :
        # sert au calcul des poids Markowitz / Risk Parity, sans fuite du
        # futur (le découpage .loc est borné à la date de rebalancement).
        lookback_start = (
            pd.Timestamp(p["rebalance_date"])
            - pd.Timedelta(days=BACKTEST_LOOKBACK_DAYS)
        ).strftime("%Y-%m-%d")
        lookback_prices = all_prices.loc[lookback_start : p["rebalance_date"]]
        actual_prices = all_prices.loc[p["rebalance_date"] : p["next_date"]]
        actual_returns = {
            t: float(actual_prices[t].iloc[-1] / actual_prices[t].iloc[0] - 1)
            for t in tickers
        }

        horizon = p.get("horizon_days", BACKTEST_REBALANCE_FREQUENCY_DAYS)
        weights_by_strategy: dict[str, dict[str, float]] = {
            "ia": p["weights"],
            "equal_weight": {t: 1.0 / len(tickers) for t in tickers},
            "markowitz": compute_markowitz_weights(lookback_prices, horizon_days=horizon),
            "risk_parity": compute_risk_parity_weights(lookback_prices, horizon_days=horizon),
            "btc_hold": compute_buy_and_hold_weights("BTC-USD", tickers),
            "eth_hold": compute_buy_and_hold_weights("ETH-USD", tickers),
            "sixty_forty": compute_sixty_forty_weights(tickers),
            "momentum": compute_momentum_weights(lookback_prices, horizon, tickers),
            "ia_partial": compute_partial_rebalance_weights(
                previous_weights.get("ia_partial"), p["weights"], previous_realized, tickers
            ),
        }

        for name, weights in weights_by_strategy.items():
            gross = sum(weights.get(t, 0.0) * actual_returns[t] for t in tickers)

            # Frais et glissement, retranchés du rendement de la période.
            # Un backtest sans coûts de transaction flatte systématiquement
            # les stratégies actives : elles rebalancent beaucoup, et c'est
            # gratuit sur le papier seulement. Les stratégies passives
            # (achat-conservation) ont un turnover quasi nul et ne sont donc
            # presque pas pénalisées — ce qui est exactement la réalité.
            turnover = compute_turnover(
                previous_weights.get(name), weights, previous_realized, tickers
            )
            cost = turnover * (TRANSACTION_FEE_RATE + SLIPPAGE_RATE)
            turnovers[name].append(turnover)
            costs[name].append(cost)

            strategy_returns[name].append(gross - cost)
            strategy_returns_gross[name].append(gross)
            previous_weights[name] = weights

        previous_realized = actual_returns

        ai_errors = [abs(p["ai_views"][t] - actual_returns[t]) for t in tickers]
        naive_errors = [abs(p["naive_views"][t] - actual_returns[t]) for t in tickers]
        ai_maes.append(sum(ai_errors) / len(ai_errors))
        naive_maes.append(sum(naive_errors) / len(naive_errors))

        hits = sum((p["ai_views"][t] >= 0) == (actual_returns[t] >= 0) for t in tickers)
        hit_rates.append(hits / len(tickers))

        period_lengths_days.append(
            (pd.Timestamp(p["next_date"]) - pd.Timestamp(p["rebalance_date"])).days
        )

        r = {name: strategy_returns[name][-1] for name in STRATEGY_LABELS}
        # Détail conservé dans le retour : le dashboard web et l'app iOS
        # consomment ces données (courbes de richesse, historique des
        # allocations) sans avoir à refaire aucun appel réseau ni calcul.
        period_details.append(
            {
                "rebalance_date": p["rebalance_date"],
                "next_date": p["next_date"],
                "returns": r,
                "weights": weights_by_strategy,
                "ai_views": p["ai_views"],
                "naive_views": p["naive_views"],
                "actual_returns": actual_returns,
            }
        )
        print(
            f"  {p['rebalance_date']} -> {p['next_date']} : "
            f"IA {r['ia']*100:+7.2f}% | équipondéré {r['equal_weight']*100:+7.2f}% | "
            f"Markowitz {r['markowitz']*100:+7.2f}% | Risk Parity {r['risk_parity']*100:+7.2f}%"
        )

    avg_period_days = sum(period_lengths_days) / len(period_lengths_days)
    periods_per_year = 365.25 / avg_period_days
    metrics_by_strategy = {}
    for name, returns in strategy_returns.items():
        m = compute_performance_metrics(returns, periods_per_year)
        gross = strategy_returns_gross[name]
        wealth_gross = 1.0
        for r in gross:
            wealth_gross *= 1 + r
        m["gross_cumulative_return"] = wealth_gross - 1.0
        m["avg_turnover"] = sum(turnovers[name]) / len(turnovers[name]) if turnovers[name] else 0.0
        m["total_cost"] = sum(costs[name])
        metrics_by_strategy[name] = m

    print("\n" + "=" * 110)
    print(
        f"RESULTATS AGREGES SUR {len(periods)} PERIODES "
        f"(durée moyenne {avg_period_days:.1f} j, annualisation x{periods_per_year:.2f})"
    )
    print("=" * 110)
    header = (f"  {'Stratégie':<28} | {'Net':>8} | {'Brut':>8} | {'Sharpe':>7} | "
              f"{'Vol. ann.':>9} | {'Max DD':>8} | {'Turnover':>8} | {'Frais':>7}")
    print(header)
    print("  " + "-" * (len(header) - 2))
    # Trié par performance nette : le classement est l'information, pas
    # l'ordre de déclaration des stratégies.
    for name in sorted(STRATEGY_LABELS, key=lambda n: -metrics_by_strategy[n]["cumulative_return"]):
        m = metrics_by_strategy[name]
        print(
            f"  {STRATEGY_LABELS[name]:<28} | {m['cumulative_return']*100:+7.2f}% | "
            f"{m['gross_cumulative_return']*100:+7.2f}% | "
            f"{m['sharpe_ratio']:7.2f} | {m['annualized_volatility']*100:8.2f}% | "
            f"{m['max_drawdown']*100:+7.2f}% | {m['avg_turnover']*100:7.1f}% | "
            f"{m['total_cost']*100:6.2f}%"
        )
    print("  " + "-" * (len(header) - 2))
    print(
        f"  MAE moyenne des vues IA        : {sum(ai_maes) / len(ai_maes) * 100:.2f} pts"
    )
    print(
        f"  MAE moyenne baseline naïve     : {sum(naive_maes) / len(naive_maes) * 100:.2f} pts"
    )
    print(
        f"  Taux moyen de bonne direction  : {sum(hit_rates) / len(hit_rates) * 100:.1f}%"
    )
    print("=" * 110)

    return {
        "metrics_by_strategy": metrics_by_strategy,
        "strategy_labels": STRATEGY_LABELS,
        "cost_assumptions": {
            "transaction_fee_rate": TRANSACTION_FEE_RATE,
            "slippage_rate": SLIPPAGE_RATE,
            "note": ("Frais et glissement appliqués au notionnel échangé à "
                     "chaque rebalancement, dérive des poids prise en compte."),
        },
        "period_details": period_details,
        "gaps": gaps,
        "avg_period_days": avg_period_days,
        "mae_ai": sum(ai_maes) / len(ai_maes),
        "mae_naive": sum(naive_maes) / len(naive_maes),
        "hit_rate": sum(hit_rates) / len(hit_rates),
    }


def run_full_backtest(
    start_date: str = BACKTEST_VALID_START_DATE, end_date: str | None = None
) -> None:
    """Point d'entrée pratique : enchaîne run_backtest_loop puis evaluate_backtest_loop."""
    end_date = end_date or pd.Timestamp.today().strftime("%Y-%m-%d")
    periods = run_backtest_loop(start_date, end_date)
    evaluate_backtest_loop(periods, TICKERS)
