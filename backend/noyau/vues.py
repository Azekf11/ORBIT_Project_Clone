"""Le nœud qui produit les vues : un analyste LLM unique, interrogé N fois.

⚠️ **C'est CE nœud qui a produit les 31 périodes publiées**, pas la chaîne à
dix agents de `agents/`. La formulation exacte pour le rapport est : « un
analyste LLM unique, interrogé dix fois pour mesurer sa dispersion, dont les
vues alimentent Black-Litterman ».

La consistance se MESURE, elle ne se demande pas : elle vient de la dispersion
des N réponses à la même question, jamais d'une auto-évaluation du modèle.
"""

from __future__ import annotations

import time
import traceback

import numpy as np
import pandas as pd
from langchain_groq import ChatGroq

from .config import (
    BACKTEST_N_LLM_SAMPLES,
    CONFIANCE_MAX,
    GROQ_MODEL_NAME,
    LLM_CALL_DELAY_SECONDS,
    LLM_CONFIDENCE_SCALE,
    LLM_SAMPLING_TEMPERATURE,
    MAX_LLM_RETRIES_PER_SAMPLE,
    N_LLM_SAMPLES,
    TICKERS,
    USDT_TICKER,
    GroqDailyQuotaExceeded,
)
from .schemas import PortfolioState, PortfolioViews

# ==============================================================================
# 4. NOEUD 2 : AI Analyst (Llama 3.1 8B via Groq, sortie structurée)
# ==============================================================================

# Nombre de jours de rendements bruts donnés au LLM (en plus des stats
# agrégées), comme le fait le papier LLM-BLM avec ses 2 semaines de
# rendements journaliers. On reste sur 14 jours pour rester proche de leur
# méthode plutôt que de balancer un an complet dans le prompt.
RAW_RETURNS_WINDOW_DAYS = 14


def _build_market_summary(price_history: pd.DataFrame) -> str:
    """
    Construit un résumé chiffré compact pour le prompt : stats agrégées
    (perf 30j, volatilité) ET la série brute des rendements journaliers
    récents, en points de % (ex: -1.17 plutôt que -0.0117), pour donner au
    modèle un vrai motif à analyser plutôt que seulement un chiffre déjà
    condensé.
    """
    returns = price_history.pct_change().dropna()
    lines = []
    for ticker in price_history.columns:
        last_price = price_history[ticker].iloc[-1]
        perf_30j = (
            (price_history[ticker].iloc[-1] / price_history[ticker].iloc[-30] - 1) * 100
            if len(price_history) >= 30
            else float("nan")
        )
        vol_annualisee = returns[ticker].std() * np.sqrt(252) * 100
        raw_recent = [
            round(float(v), 2)
            for v in (returns[ticker].tail(RAW_RETURNS_WINDOW_DAYS) * 100)
        ]
        raw_recent_str = "[" + ", ".join(f"{v:.2f}" for v in raw_recent) + "]"
        lines.append(
            f"- {ticker} : prix actuel ≈ {last_price:.2f} USD, "
            f"performance 30j ≈ {perf_30j:.2f}%, volatilité annualisée ≈ {vol_annualisee:.2f}%\n"
            f"  Rendements journaliers des {RAW_RETURNS_WINDOW_DAYS} derniers jours "
            f"(points de %) : {raw_recent_str}"
        )
    return "\n".join(lines)


def _confidence_from_std(std: float) -> float:
    """
    Convertit un écart-type de rendements (sur N_LLM_SAMPLES réponses) en
    confiance [0,1]. Voir LLM_CONFIDENCE_SCALE plus haut pour le détail du
    choix.
    """
    # Plafonnée : à confiance 1, Idzorek pose Ω = 0 et le prior de marché
    # disparaît. `CONFIANCE_MAX` vaut 0,95 depuis le 2026-08-06 — c'est ICI
    # qu'il mord, au calcul de la confiance depuis la dispersion, jamais au
    # rejeu d'une confiance déjà stockée. Voir le préenregistrement 14.
    return min(1.0 / (1.0 + LLM_CONFIDENCE_SCALE * std), CONFIANCE_MAX)


def ai_analyst_node(state: PortfolioState) -> PortfolioState:
    """
    Interroge Llama 3.1 8B (via Groq) pour obtenir des vues de marché
    structurées (Pydantic), utilisées ensuite comme "views" dans le modèle
    Black-Litterman. Coupure de connaissances : décembre 2023, donc aucune
    fuite du futur possible tant que la période testée reste après cette
    date (voir le docstring en tête de fichier).

    Interroge le modèle N_LLM_SAMPLES fois pour la même question, avec
    LLM_SAMPLING_TEMPERATURE (pas 0, volontairement) : la vue finale est la
    MOYENNE des réponses, la confiance est calculée à partir de leur
    DISPERSION (peu de dispersion = confiance haute), au lieu de demander à
    l'IA de s'auto-évaluer. Inspiré de la méthode du papier LLM-BLM (Lee et
    al.), qui répète chaque question plusieurs dizaines de fois pour la
    même raison. Sans un peu de température ici, les N appels reviennent
    tous identiques (constaté en test réel) et la technique n'a plus de sens.
    """
    if state.get("error"):
        return state  # on ne poursuit pas si le noeud précédent a échoué

    print(
        f"[AI Analyst] Génération des vues de marché via Llama/Groq ({N_LLM_SAMPLES} appels)..."
    )

    try:
        market_summary = _build_market_summary(state["price_history"])

        # LLM_SAMPLING_TEMPERATURE (pas 0) : indispensable pour que les
        # N_LLM_SAMPLES appels produisent une vraie dispersion à mesurer,
        # voir le commentaire détaillé sur la constante plus haut.
        llm = ChatGroq(model=GROQ_MODEL_NAME, temperature=LLM_SAMPLING_TEMPERATURE)
        structured_llm = llm.with_structured_output(PortfolioViews)

        analysis_date = state.get("end_date", "aujourd'hui")

        horizon_days = state.get("prediction_horizon_days")
        horizon_description = (
            f"les {horizon_days} prochains jours" if horizon_days else "l'année à venir"
        )

        prompt = (
            f"Tu fournis une analyse en te plaçant à la date du {analysis_date}. "
            "Tu es un analyste quantitatif spécialisé en cryptomonnaies, chargé de "
            f"prédire le rendement attendu sur {horizon_description} pour chacun "
            f"des actifs suivants : {', '.join(TICKERS)}.\n\n"
            f"Note : {USDT_TICKER} est un stablecoin indexé sur le dollar, son "
            "prix ne varie normalement que de façon minime autour de 1.00 USD "
            "(hors dépeg exceptionnel). Ta vue sur cet actif doit refléter ça, "
            "pas une prédiction de mouvement important comme pour les autres.\n\n"
            "# Etapes\n"
            "1. Analyse la série de rendements journaliers récents de chaque actif "
            "pour repérer une tendance, un motif ou une anomalie.\n"
            "2. Compare chaque actif aux autres pour identifier une force ou "
            "une faiblesse relative (est-ce que l'un se comporte différemment des "
            "autres, ou est-ce qu'ils bougent tous ensemble ?).\n"
            "3. Utilise le contexte macro et de sentiment fourni ci-dessous pour "
            "ajuster ta vue (ne te limite pas à prolonger la tendance récente).\n"
            f"4. Donne un rendement attendu sur {horizon_description}, en points "
            "de pourcentage, et un niveau de confiance pour chaque actif.\n\n"
            f"Données de marché récentes :\n{market_summary}\n\n"
            f"Contexte macro et de sentiment :\n{state['news_context']}\n\n"
            "# Consignes\n"
            "- Base tes calculs sur les données quantitatives fournies.\n"
            "- N'hésite pas à donner une valeur élevée (même au-dessus de 100) si "
            "les données le justifient, plutôt que de rester prudent par défaut.\n"
            "- Réponds uniquement avec les vues structurées demandées, une par "
            "actif, sans aucun texte libre additionnel."
        )

        # Moins d'appels dans la boucle de backtest (détectée via
        # prediction_horizon_days) qu'en test isolé, pour ménager le quota
        # journalier de tokens Groq sur une longue série de rebalancements.
        n_samples = BACKTEST_N_LLM_SAMPLES if horizon_days else N_LLM_SAMPLES

        returns_by_ticker: dict[str, list[float]] = {t: [] for t in TICKERS}
        failed_calls = 0

        for i in range(n_samples):
            values_this_call = None

            for attempt in range(MAX_LLM_RETRIES_PER_SAMPLE):
                try:
                    result: PortfolioViews = structured_llm.invoke(prompt)
                    values_this_call = {}
                    for v in result.asset_views:
                        # Conversion points de % -> décimal (15 reçu -> 0.15
                        # stocké), le reste du pipeline (Black-Litterman,
                        # evaluate_predictions) travaille en décimal.
                        return_decimal = v.expected_annual_return_pct / 100.0
                        returns_by_ticker[v.ticker].append(return_decimal)
                        values_this_call[v.ticker] = (
                            f"{v.expected_annual_return_pct:.2f}%"
                        )
                    break  # succès, pas besoin de retenter
                except Exception as exc:
                    # Limite PAR JOUR (TPD), pas par minute : retenter ne sert
                    # à rien, le message donne des temps d'attente de
                    # plusieurs minutes. On arrête tout de suite plutôt que
                    # de gaspiller 3 tentatives par appel sur tout le reste
                    # de la boucle (constaté en usage réel : 2 périodes
                    # entières perdues à retenter pour rien avant ce fix).
                    if "tokens per day" in str(exc).lower() or "TPD" in str(exc):
                        raise GroqDailyQuotaExceeded(str(exc)) from exc
                    print(
                        f"[AI Analyst] Appel {i + 1}/{n_samples}, tentative "
                        f"{attempt + 1}/{MAX_LLM_RETRIES_PER_SAMPLE} échouée "
                        f"(sortie mal formée, fréquent avec temperature > 0) : {exc}"
                    )
                    time.sleep(LLM_CALL_DELAY_SECONDS)

            if values_this_call is None:
                failed_calls += 1
                print(
                    f"[AI Analyst] Appel {i + 1}/{n_samples} abandonné après "
                    f"{MAX_LLM_RETRIES_PER_SAMPLE} tentatives, ignoré (pas de donnée inventée)."
                )
                continue

            print(f"[AI Analyst] Appel {i + 1}/{n_samples} : {values_this_call}")
            time.sleep(LLM_CALL_DELAY_SECONDS)

        # Si trop d'appels ont échoué, le résultat ne serait plus fiable :
        # on préfère planter plutôt que de moyenner sur un échantillon trop
        # réduit et trop petit sans le signaler.
        successful_calls = n_samples - failed_calls
        if successful_calls < n_samples // 2:
            raise RuntimeError(
                f"Seulement {successful_calls}/{n_samples} appels ont réussi, "
                "trop peu pour un résultat fiable."
            )
        if failed_calls:
            print(
                f"[AI Analyst] {failed_calls}/{n_samples} appels perdus, moyenne calculée sur {successful_calls}."
            )

        ai_views: dict[str, float] = {}
        ai_confidences: dict[str, float] = {}
        for t in TICKERS:
            values = returns_by_ticker[t]
            if not values:
                raise RuntimeError(
                    f"Aucune vue reçue pour {t} après {n_samples} appels."
                )
            mean_return = sum(values) / len(values)
            std_return = float(pd.Series(values).std()) if len(values) > 1 else 0.0
            ai_views[t] = mean_return
            ai_confidences[t] = _confidence_from_std(std_return)

        state["ai_views"] = ai_views
        state["ai_confidences"] = ai_confidences
        state["error"] = None

        print(f"[AI Analyst] Vues moyennées sur {n_samples} appels : {ai_views}")
        print(f"[AI Analyst] Confiances (déduites de la dispersion) : {ai_confidences}")

    except GroqDailyQuotaExceeded:
        raise  # doit remonter tel quel jusqu'à run_backtest_loop, pas juste devenir state["error"]
    except Exception as exc:
        state["error"] = (
            f"[AI Analyst] Echec de la génération ou du parsing des vues IA : {exc}"
        )
        print(state["error"])
        traceback.print_exc()

    return state
