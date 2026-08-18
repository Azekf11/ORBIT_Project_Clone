"""
================================================================================
AGENTS DE MARCHE — agents/market_agents.py
================================================================================

Deux familles d'agents ici :

1. L'AGENT MACRO (un seul) : lit le contexte général — taux directeur Fed
   réel (FRED), indice Fear & Greed, actualité — et en tire une note de
   conjoncture. Il tourne EN PREMIER, et sa note est ensuite distribuée à
   tous les agents d'actif : ils raisonnent donc sur le même décor, comme
   une salle de marché où tout le monde a lu le même point du matin.

2. LES AGENTS D'ACTIF (un par ticker) : chacun va chercher SES propres
   prix, calcule SES indicateurs, et produit SA vue avec sa spécialité
   (macro pour BTC, écosystème pour ETH, bêta pour SOL, juridique pour
   XRP, mécanique de peg pour USDT — voir ASSET_PERSONAS dans config.py).

Le point important sur la CONFIANCE : elle n'est jamais demandée au
modèle. Chaque agent pose N fois la même question à température 0.7 et
mesure la dispersion des réponses. Un agent qui répond cinq fois "+8%" est
stable, donc confiant ; un agent qui répond "+2%, +25%, -3%, +14%, +9%"
ne sait pas, et sa confiance chute — même s'il aurait affirmé le contraire
si on le lui avait demandé.
"""

from __future__ import annotations

import statistics
import sys
from typing import Dict, List, Optional

import pandas as pd

from .config import (
    ASSET_PERSONAS,
    AUDIT_TEMPERATURE,
    CONFIANCE_MAX,
    CONFIDENCE_SCALE,
    MIN_SAMPLES_FOR_DISPERSION,
    N_SAMPLES_PER_ASSET,
    PROJECT_DIR,
    SAMPLING_TEMPERATURE,
    ProviderPolicy,
)
from .indicators import (
    compute_asset_indicators,
    compute_relative_strength,
    format_indicators_for_prompt,
)
from .llm import call_structured, models_used_by
from .schemas import AssetAgentReport, AssetView, MacroBrief

# Le coeur quantitatif vit à la racine du projet, pas dans ce package : on
# le rend importable sans transformer tout le projet en package installable.
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from .. import (
    black_litterman as bl,  # noqa: E402  (import différé volontairement, voir ci-dessus)
)


def _confidence_from_dispersion(std_pct: float) -> float:
    """
    Convertit une dispersion (en points de %) en confiance [0,1].

    Même formule que le pipeline principal (_confidence_from_std), mais
    appliquée à des points de % : dispersion nulle -> confiance 1.0,
    dispersion croissante -> confiance qui tend vers 0. PyPortfolioOpt avec
    omega="idzorek" attend une confiance dans cet intervalle, pas une
    variance brute.
    """
    # Même plafond que la chaîne principale : les deux systèmes doivent
    # traiter une dispersion nulle de la même façon, sinon le bras C et
    # le bras B ne seraient plus comparables.
    return float(min(1.0 / (1.0 + CONFIDENCE_SCALE * (std_pct / 100.0)),
                     CONFIANCE_MAX))


# ==============================================================================
# AGENT MACRO
# ==============================================================================

def run_macro_agent(
    *,
    policy: ProviderPolicy,
    as_of_date: str,
    start_date: str,
    is_backtest: bool,
) -> MacroBrief:
    """
    Produit la note de conjoncture partagée.

    Cet agent produces_views=True : sa lecture du régime de marché influence
    les vues des agents d'actif en aval, il est donc soumis à la même règle
    anti-fuite du futur qu'eux (Llama en backtest, Gemini en live).
    """
    print("[Agent Macro] Récupération du contexte réel (FRED, Fear & Greed, actualité)...")
    context = bl.fetch_news_context(
        strict=False,
        start_date=start_date if is_backtest else None,
        end_date=as_of_date if is_backtest else None,
    )

    prompt = (
        f"Tu es l'agent macro d'une équipe de gestion de portefeuille crypto. "
        f"Tu te places à la date du {as_of_date} et tu ne sais RIEN de ce qui s'est "
        f"passé après cette date.\n\n"
        f"Voici le contexte réellement disponible à cette date :\n\n{context}\n\n"
        "Ta mission : produire une note de conjoncture courte que liront ensuite les "
        "analystes spécialisés de chaque actif (BTC, ETH, SOL, XRP, USDT). "
        "Qualifie le régime d'appétit pour le risque, et liste les facteurs favorables "
        "et défavorables aux actifs risqués. Reste factuel : appuie-toi sur les éléments "
        "fournis, n'invente aucune donnée chiffrée qui ne serait pas ci-dessus."
    )

    brief = call_structured(
        prompt=prompt,
        schema=MacroBrief,
        policy=policy,
        produces_views=True,
        agent_name="agent_macro",
        temperature=AUDIT_TEMPERATURE,
    )
    print(f"[Agent Macro] Régime identifié : {brief.regime}")
    return brief


# ==============================================================================
# AGENTS D'ACTIF
# ==============================================================================

def _build_asset_prompt(
    *,
    ticker: str,
    persona: Dict[str, str],
    market_block: str,
    macro: MacroBrief,
    as_of_date: str,
    horizon_days: int,
) -> str:
    return (
        f"Tu es {persona['nom']}, analyste quantitatif spécialisé : {persona['specialite']}.\n"
        f"{persona['angle']}\n\n"
        f"Tu te places à la date du {as_of_date}. Tu ne sais RIEN de ce qui s'est passé "
        f"après cette date : ta vue est une prédiction, pas un souvenir.\n\n"
        f"NOTE DE CONJONCTURE DE L'AGENT MACRO (régime : {macro.regime})\n"
        f"{macro.synthese}\n"
        f"  Facteurs favorables : {'; '.join(macro.facteurs_favorables) or 'aucun signalé'}\n"
        f"  Facteurs défavorables : {'; '.join(macro.facteurs_defavorables) or 'aucun signalé'}\n\n"
        f"{market_block}\n\n"
        f"MISSION\n"
        f"Estime le rendement total attendu de {ticker} sur les {horizon_days} prochains jours, "
        f"en POINTS DE POURCENTAGE (exemple : 8.5 signifie +8,5%, et -12 signifie -12%).\n"
        f"Analyse d'abord les données chiffrées ci-dessus (momentum, volatilité, drawdown, "
        f"force relative), puis confronte-les à la note macro, et seulement ensuite conclus. "
        f"Ton chiffre doit rester cohérent avec la volatilité observée : sur {horizon_days} jours, "
        f"un actif dont la volatilité annualisée est de 60% bouge typiquement de l'ordre de "
        f"±15%, pas de ±150%.\n"
        f"Explique ce qui, dans les données, justifie ton chiffre, et nomme le principal "
        f"risque qui pourrait t'invalider."
    )


def run_asset_agent(
    *,
    ticker: str,
    policy: ProviderPolicy,
    macro: MacroBrief,
    as_of_date: str,
    start_date: str,
    horizon_days: int,
    prices_all: Optional[pd.DataFrame] = None,
) -> AssetAgentReport:
    """
    Fait travailler UN agent d'actif de bout en bout : récupération de ses
    prix, calcul de ses indicateurs, N échantillons de vue, agrégation.

    prices_all : si l'appelant a déjà récupéré les prix de tous les actifs
    (cas normal, une seule passe réseau), on les réutilise. Sinon l'agent
    va chercher les siens lui-même — utile pour le faire tourner isolément
    en test.
    """
    persona = ASSET_PERSONAS[ticker]
    provider = policy.provider_for(produces_views=True)
    print(f"[{persona['nom']}] Analyse de {ticker} ({N_SAMPLES_PER_ASSET} échantillons)...")

    if prices_all is None:
        prices_all = bl.fetch_all_prices([ticker], start_date, as_of_date, strict=True)

    prices = prices_all[ticker].dropna()
    indicators = compute_asset_indicators(prices)
    relative = compute_relative_strength(prices_all, ticker)
    market_block = format_indicators_for_prompt(ticker, prices, indicators, relative)

    prompt = _build_asset_prompt(
        ticker=ticker, persona=persona, market_block=market_block,
        macro=macro, as_of_date=as_of_date, horizon_days=horizon_days,
    )

    # N échantillons de la MEME question : c'est leur DISPERSION qui donnera
    # la confiance, jamais une auto-évaluation du modèle. Sur Groq la
    # dispersion vient de la température qu'on impose ; sur Gemini 3.x elle
    # vient de l'échantillonnage interne du modèle, la température y étant
    # ignorée (voir GEMINI_IGNORES_TEMPERATURE dans config.py). Un
    # échantillon raté n'est pas bloquant tant qu'il en reste assez pour que
    # la dispersion garde un sens.
    samples: List[AssetView] = []
    for i in range(N_SAMPLES_PER_ASSET):
        try:
            view = call_structured(
                prompt=prompt,
                schema=AssetView,
                policy=policy,
                produces_views=True,
                agent_name=f"agent_{ticker}",
                temperature=SAMPLING_TEMPERATURE,
            )
            samples.append(view)
        except Exception as exc:
            print(f"   [{persona['nom']}] échantillon {i + 1} perdu : {str(exc)[:110]}")

            # Abandon dès que le minimum devient INATTEIGNABLE, et pas après
            # coup. Le contrôle `len(samples) < 2` existait déjà, mais après la
            # boucle : avec 3 échantillons dont les deux premiers perdus, le
            # troisième partait quand même alors que le maximum atteignable
            # valait déjà 1. On payait un appel dont on savait le résultat
            # inutilisable — et sur ce palier, un appel se paie en tokens
            # comptés à la minute, donc en 429 pour l'agent suivant.
            restants = N_SAMPLES_PER_ASSET - (i + 1)
            if len(samples) + restants < MIN_SAMPLES_FOR_DISPERSION:
                print(f"   [{persona['nom']}] abandon : "
                      f"{len(samples)} réussi(s) + {restants} restant(s) < "
                      f"{MIN_SAMPLES_FOR_DISPERSION} requis — "
                      f"{restants} appel(s) économisé(s).")
                break

    if len(samples) < MIN_SAMPLES_FOR_DISPERSION:
        raise RuntimeError(
            f"[{persona['nom']}] Seulement {len(samples)} échantillon(s) exploitable(s) sur "
            f"{N_SAMPLES_PER_ASSET} : impossible de mesurer une dispersion, donc impossible "
            "de produire une confiance honnête. Aucune valeur inventée en remplacement."
        )

    values = [s.rendement_attendu_pct for s in samples]
    mean_view = statistics.mean(values)
    dispersion = statistics.stdev(values)

    # Le raisonnement présenté à l'humain est celui de l'échantillon le plus
    # proche de la moyenne : c'est le plus représentatif de la vue retenue,
    # plutôt qu'un premier échantillon choisi arbitrairement.
    representative = min(samples, key=lambda s: abs(s.rendement_attendu_pct - mean_view))
    signals = [s.signal for s in samples]
    signal_majoritaire = max(set(signals), key=signals.count)

    report = AssetAgentReport(
        ticker=ticker,
        agent=persona["nom"],
        specialite=persona["specialite"],
        vue_moyenne_pct=round(mean_view, 3),
        dispersion_pct=round(dispersion, 3),
        confiance=round(_confidence_from_dispersion(dispersion), 4),
        signal_majoritaire=signal_majoritaire,
        raisonnement=representative.raisonnement,
        risque_principal=representative.risque_principal,
        echantillons_pct=[round(v, 2) for v in values],
        n_echantillons_reussis=len(samples),
        provider=provider,
        # Modèle réellement utilisé (lu dans le journal d'appels), pas le
        # modèle attitré : une bascule de quota a pu changer le répondant.
        modele=models_used_by(f"agent_{ticker}"),
    )
    print(
        f"   [{persona['nom']}] vue {report.vue_moyenne_pct:+.2f}% "
        f"(dispersion {report.dispersion_pct:.2f}, confiance {report.confiance:.2f}, "
        f"signal {report.signal_majoritaire})"
    )
    return report
