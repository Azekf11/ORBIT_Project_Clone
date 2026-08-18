"""
================================================================================
ASSEMBLAGE DU GRAPHE MULTI-AGENTS — agents/graph.py
================================================================================

C'est ici qu'on décrit QUI PARLE A QUI, et dans quel ordre. Le reste du
package contient les agents ; ce fichier est le plan de la salle de marché.

    START
      |
      v
  [collecte_donnees]      (aucun modèle : prix réels + capitalisations)
      |
      v
  [agent_macro]           (lit le contexte, publie la note de conjoncture)
      |
      +----------- éventail parallèle (Send) ------------+
      v            v            v            v           v
  [agent BTC]  [agent ETH]  [agent SOL]  [agent XRP]  [agent USDT]
      |            |            |            |           |
      +----------- regroupement automatique -------------+
      |
      v
  [agent_mere]            (arbitre les 5 vues + la macro)
      |
      v
  [optimiseur]            (Black-Litterman : mathématique pure, zéro modèle)
      |
      +--------- éventail parallèle ---------+
      v                  v                   v
  [auditeur         [auditeur          [analyste
   données]          calculs]           résultats]
      |                  |                   |
      +------------------+-------------------+
      |
      v
     END

Deux mécanismes LangGraph méritent une explication, parce qu'ils sont la
raison pour laquelle ce graphe fonctionne sans se marcher dessus :

1. L'EVENTAIL (Send). Plutôt que d'écrire cinq noeuds presque identiques,
   on déclare UN noeud "agent_actif" et on lui envoie cinq messages, un par
   ticker. LangGraph crée cinq exécutions parallèles du même noeud.

2. LES REDUCTEURS (Annotated[list, operator.add]). Quand cinq agents
   écrivent en même temps dans le même champ d'état, le dernier écraserait
   les autres. En annotant le champ avec operator.add, on dit à LangGraph
   "ne remplace pas, concatène". C'est ce qui rend l'écriture concurrente
   sûre — et c'est l'erreur classique quand on découvre les graphes
   d'agents.
"""

from __future__ import annotations

import operator
import sys
from typing import Annotated, Dict, List, Optional, TypedDict

import pandas as pd
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from . import progress
from .auditors import run_calculation_auditor, run_data_auditor, run_results_analyst
from .chief_agent import consolidate_views, run_chief_agent
from .config import MODE_BACKTEST, PROJECT_DIR, ProviderPolicy
from .market_agents import run_asset_agent, run_macro_agent
from .schemas import AssetAgentReport, ChiefDecision, MacroBrief

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from .. import black_litterman as bl  # noqa: E402


class AgentsState(TypedDict, total=False):
    """
    Etat partagé, unique source de vérité pendant toute l'exécution.

    Les champs annotés avec operator.add sont ceux qu'écrivent des noeuds
    parallèles : eux se concatènent. Tous les autres sont écrits par un
    seul noeud et se remplacent normalement.
    """

    # Entrées
    mode: str
    as_of_date: str
    start_date: str
    horizon_days: int
    tickers: List[str]
    backtest_results: Optional[Dict]

    # Données collectées (aucun modèle impliqué)
    prices: pd.DataFrame
    market_caps: Dict[str, float]

    # Productions des agents
    macro: MacroBrief
    asset_reports: Annotated[List[AssetAgentReport], operator.add]
    chief_decision: ChiefDecision
    consolidated_views: Dict[str, Dict[str, float]]
    weights: Dict[str, float]
    bl_diagnostics: Dict
    audits: Annotated[List[Dict], operator.add]

    # Diagnostic
    errors: Annotated[List[str], operator.add]

    # Interne : ticker visé par une branche de l'éventail
    ticker: str


def build_agents_graph(policy: ProviderPolicy, *, abandon_si_un_specialiste_echoue: bool = False):
    """Construit et compile le graphe. `policy` est capturée par les noeuds.

    `abandon_si_un_specialiste_echoue` — **désactivé par défaut, et ce défaut
    est le bon pour le mode live.**

    En live, un spécialiste tombé se voit à l'écran : le monde des agents
    montre un personnage affaissé et l'arbitre qui travaille avec une opinion
    de moins. C'est une information, et l'allocation produite reste réelle.

    En collecte de backtest, c'est l'inverse. `periode_exploitable` (dans
    `collect_agents_campaign.py`) rejette toute période à laquelle il manque un
    spécialiste — une campagne aux trous invisibles est le défaut que ce projet
    a déjà payé. Donc dès qu'un spécialiste échoue définitivement, la période
    est PERDUE, et tout ce qui suit est du quota dépensé pour un résultat qu'on
    jettera : les spécialistes restants, puis l'agent mère.

    Sur ce palier, ce n'est pas qu'une économie comptable. Groq compte ses
    tokens à la minute et le graphe est sérialisé à un agent à la fois
    (`MAX_CONCURRENT_AGENTS`) : les appels condamnés retardent la période
    suivante et nourrissent les 429 qui la feront échouer à son tour.
    """
    # Mutable partagé par les noeuds de CETTE construction de graphe, pas un
    # état de module : `run()` reconstruit le graphe à chaque période, donc la
    # condamnation d'une période ne peut pas fuir vers la suivante.
    condamnee: Dict[str, Optional[str]] = {"raison": None}

    # ------------------------------------------------------------------
    # Noeud 1 — collecte des données (déterministe, aucun modèle)
    # ------------------------------------------------------------------
    def collecte_donnees(state: AgentsState) -> AgentsState:
        tickers = state["tickers"]
        start, end = state["start_date"], state["as_of_date"]
        progress.debut("collecte", f"{start} → {end}")
        print(f"\n[Collecte] Prix réels {start} -> {end} pour {len(tickers)} actifs...")

        try:
            # strict=True : le principe du projet, aucune source manquante
            # silencieusement remplacée par une valeur inventée.
            prices = bl.fetch_all_prices(tickers, start, end, strict=True)

            # En backtest on estime la capitalisation à la date testée ; en
            # live on prend la capitalisation du jour. Même logique que
            # data_fetcher_node dans le pipeline principal.
            if state["mode"] == MODE_BACKTEST:
                market_caps = bl.fetch_market_caps_coingecko_historical(
                    tickers, prices.iloc[0].to_dict())
            else:
                market_caps = bl.fetch_market_caps_coingecko(tickers)
        except Exception as exc:
            # L'échec reste FATAL — sans prix, rien en aval n'a de sens — mais
            # il est d'abord consigné dans le journal : la bulle du personnage
            # « collecte » doit porter la vraie cause (« Echec Binance... »),
            # pas le générique « interrompu avant d'avoir rendu » que `clore`
            # applique aux agents restés en cours.
            progress.echec("collecte", exc)
            raise

        print(f"[Collecte] {prices.shape[0]} jours de cotation récupérés.")
        progress.fin("collecte", detail=f"{prices.shape[0]} days of quotes")
        return {"prices": prices, "market_caps": market_caps}

    # ------------------------------------------------------------------
    # Noeud 2 — agent macro
    # ------------------------------------------------------------------
    def agent_macro(state: AgentsState) -> AgentsState:
        progress.debut("macro")
        try:
            brief = run_macro_agent(
                policy=policy,
                as_of_date=state["as_of_date"],
                start_date=state["start_date"],
                is_backtest=state["mode"] == MODE_BACKTEST,
            )
        except Exception as exc:
            progress.echec("macro", exc)
            raise
        progress.fin("macro", detail=getattr(brief, "regime", None))
        return {"macro": brief}

    # ------------------------------------------------------------------
    # Eventail — un message par actif
    # ------------------------------------------------------------------
    def dispatch_agents_actifs(state: AgentsState) -> List[Send]:
        """
        Renvoie une liste de Send : LangGraph crée alors une exécution
        parallèle du noeud 'agent_actif' par élément de la liste. Chaque
        exécution reçoit l'état complet plus SON ticker.
        """
        return [Send("agent_actif", {**state, "ticker": t}) for t in state["tickers"]]

    def agent_actif(state: AgentsState) -> AgentsState:
        ticker = state["ticker"]

        if abandon_si_un_specialiste_echoue and condamnee["raison"]:
            # Aucun appel de modèle. La période est déjà perdue ; produire
            # cette vue-là coûterait du quota pour un enregistrement que
            # `periode_exploitable` refusera de toute façon.
            motif = f"période abandonnée avant cet agent ({condamnee['raison']})"
            print(f"   [Agent {ticker}] IGNORÉ — {motif}")
            progress.echec(ticker, motif)
            return {"errors": [f"agent_{ticker}: {motif}"]}

        progress.debut(ticker)
        try:
            report = run_asset_agent(
                ticker=ticker,
                policy=policy,
                macro=state["macro"],
                as_of_date=state["as_of_date"],
                start_date=state["start_date"],
                horizon_days=state["horizon_days"],
                prices_all=state["prices"],
            )
            progress.fin(
                ticker,
                echantillons=report.n_echantillons_reussis,
                vue_pct=report.vue_moyenne_pct,
                dispersion_pct=report.dispersion_pct,
                detail=report.signal_majoritaire,
            )
            # Liste d'un seul élément : le réducteur operator.add les
            # concatènera avec ceux des autres branches parallèles.
            return {"asset_reports": [report]}
        except Exception as exc:
            print(f"   [Agent {ticker}] ECHEC : {str(exc)[:160]}")
            progress.echec(ticker, exc)
            if abandon_si_un_specialiste_echoue and condamnee["raison"] is None:
                condamnee["raison"] = f"{ticker} sans vue exploitable"
                print(f"   >>> PÉRIODE ABANDONNÉE : {condamnee['raison']}. "
                      "Les agents restants et l'arbitre ne seront pas appelés.")
            return {"errors": [f"agent_{ticker}: {exc}"]}

    # ------------------------------------------------------------------
    # Noeud 3 — agent mère
    # ------------------------------------------------------------------
    def agent_mere(state: AgentsState) -> AgentsState:
        if abandon_si_un_specialiste_echoue and condamnee["raison"]:
            # L'arbitrage est le SEUL appel restant qui produise des vues, donc
            # le seul qui coûte encore du quota Groq. Le dépenser pour arbitrer
            # une table incomplète que la collecte rejettera est exactement le
            # gaspillage qu'on vient de supprimer chez les spécialistes.
            motif = f"période abandonnée ({condamnee['raison']})"
            print(f"   [Agent Mère] IGNORÉ — {motif}")
            progress.echec("mere", motif)
            return {"errors": [f"agent_mere: {motif}"]}

        reports = state.get("asset_reports", [])
        if not reports:
            raise RuntimeError(
                "Aucun agent d'actif n'a produit de rapport : impossible d'arbitrer. "
                "Voir les erreurs des agents ci-dessus."
            )
        # Remise dans l'ordre des tickers demandés : l'éventail parallèle
        # rend l'ordre d'arrivée non déterministe, or l'agent mère et
        # l'affichage doivent être reproductibles d'une exécution à l'autre.
        ordre = {t: i for i, t in enumerate(state["tickers"])}
        reports = sorted(reports, key=lambda r: ordre.get(r.ticker, 99))

        progress.debut("mere")
        try:
            decision = run_chief_agent(
                policy=policy,
                macro=state["macro"],
                reports=reports,
                as_of_date=state["as_of_date"],
                horizon_days=state["horizon_days"],
            )
        except Exception as exc:
            # Dégradation assumée : sans arbitrage, on retient les vues des
            # spécialistes telles quelles. Ce n'est pas une valeur inventée
            # — ce sont les vues réellement produites par les agents, juste
            # non arbitrées — mais c'est signalé explicitement dans le
            # rapport pour que personne ne croie l'agent mère passé par là.
            print(f"   [Agent Mère] indisponible ({str(exc)[:120]}) -> vues des spécialistes retenues telles quelles.")
            progress.echec("mere", exc)
            consolidated = {
                r.ticker: {
                    "vue_pct": r.vue_moyenne_pct,
                    "confiance": r.confiance,
                    "source": "specialiste (agent mère indisponible)",
                    "vue_specialiste_pct": r.vue_moyenne_pct,
                }
                for r in reports
            }
            return {"consolidated_views": consolidated, "errors": [f"agent_mere: {exc}"]}

        consolidated = consolidate_views(decision=decision, reports=reports)
        progress.fin("mere", detail=f"{len(consolidated)} views consolidated")
        return {"chief_decision": decision, "consolidated_views": consolidated}

    # ------------------------------------------------------------------
    # Noeud 4 — optimiseur (mathématique pure, réutilise le pipeline existant)
    # ------------------------------------------------------------------
    def optimiseur(state: AgentsState) -> AgentsState:
        """
        Convertit les vues arbitrées en allocation via EXACTEMENT le même
        optimiseur Black-Litterman que le pipeline principal — pas une
        réimplémentation. Si le modèle mathématique change un jour, les deux
        chaînes changent ensemble.

        Conversion d'unité obligatoire : les agents raisonnent en POINTS de
        pourcentage (15 = +15%), optimizer_node attend des DECIMAUX (0.15).
        """
        if abandon_si_un_specialiste_echoue and condamnee["raison"]:
            # Sans arbitrage il n'y a pas de vues consolidées, donc rien à
            # optimiser. On le dit ici plutôt que de laisser un KeyError sur
            # `consolidated_views` remonter : l'appelant lirait « KeyError »
            # là où la cause est « un spécialiste n'a pas pu être mesuré ».
            progress.echec("optimiseur", condamnee["raison"])
            raise RuntimeError(
                f"Période abandonnée en cours de route : {condamnee['raison']}. "
                "Aucune allocation n'est produite — c'est volontaire, une "
                "période incomplète stockée en silence ferait un trou invisible "
                "dans la campagne."
            )

        progress.debut("optimiseur")
        consolidated = state["consolidated_views"]
        bl_state = {
            "price_history": state["prices"],
            "market_caps": state["market_caps"],
            "ai_views": {t: v["vue_pct"] / 100.0 for t, v in consolidated.items()},
            "ai_confidences": {t: v["confiance"] for t, v in consolidated.items()},
            "prediction_horizon_days": state["horizon_days"],
        }
        result = bl.optimizer_node(bl_state)
        if result.get("error"):
            progress.echec("optimiseur", result["error"])
            raise RuntimeError(f"Optimiseur Black-Litterman en échec : {result['error']}")
        progress.fin("optimiseur", detail=f"{len(result['final_weights'])} weights")
        # Le diagnostic prior/vue/posterior part dans le rapport : c'est ce
        # que l'interface affiche pour montrer le modèle au travail.
        return {
            "weights": result["final_weights"],
            "bl_diagnostics": result.get("bl_diagnostics"),
        }

    # ------------------------------------------------------------------
    # Noeuds 5, 6, 7 — les trois auditeurs, en parallèle
    # ------------------------------------------------------------------
    # Les trois auditeurs sont NON BLOQUANTS : l'allocation est déjà
    # calculée quand ils tournent, et perdre tout le rapport parce qu'un
    # commentaire n'a pas pu être rédigé (quota épuisé, par exemple) serait
    # absurde. Leur échec est enregistré comme tel — jamais masqué, jamais
    # remplacé par un faux verdict rassurant.
    def auditeur_donnees(state: AgentsState) -> AgentsState:
        progress.debut("auditeur_donnees")
        try:
            report = run_data_auditor(
                policy=policy, prices=state["prices"], as_of_date=state["as_of_date"],
            )
        except Exception as exc:
            print(f"   [Auditeur Données] indisponible : {str(exc)[:140]}")
            progress.echec("auditeur_donnees", exc)
            return {"errors": [f"auditeur_donnees: {exc}"]}
        progress.fin("auditeur_donnees")
        return {"audits": [{"agent": "auditeur_donnees", "titre": "Data integrity",
                            "rapport": report.model_dump()}]}

    def auditeur_calculs(state: AgentsState) -> AgentsState:
        progress.debut("auditeur_calculs")
        try:
            report = run_calculation_auditor(
                policy=policy,
                weights=state["weights"],
                consolidated_views=state["consolidated_views"],
                prices=state["prices"],
                horizon_days=state["horizon_days"],
                usdt_max_weight=bl.USDT_MAX_WEIGHT,
                # Profil par défaut de la chaîne d'agents. L'audit vérifiait
                # jusqu'ici la forme des chiffres ; avec le profil, il vérifie
                # aussi que l'allocation tient dans des bornes de risque —
                # volatilité, perte de scénario, concentration effective.
                profil_risque=state.get("profil_risque", "modere"),
            )
        except Exception as exc:
            print(f"   [Auditeur Calculs] indisponible : {str(exc)[:140]}")
            progress.echec("auditeur_calculs", exc)
            return {"errors": [f"auditeur_calculs: {exc}"]}
        progress.fin("auditeur_calculs")
        return {"audits": [{"agent": "auditeur_calculs", "titre": "Computation check",
                            "rapport": report.model_dump()}]}

    def analyste_resultats(state: AgentsState) -> AgentsState:
        progress.debut("analyste_resultats")
        try:
            analysis = run_results_analyst(policy=policy, backtest_results=state.get("backtest_results"))
        except Exception as exc:
            print(f"   [Analyste Résultats] indisponible : {str(exc)[:140]}")
            progress.echec("analyste_resultats", exc)
            return {"errors": [f"analyste_resultats: {exc}"]}
        if analysis is None:
            progress.fin("analyste_resultats", detail="no backtest to read")
            return {}
        progress.fin("analyste_resultats")
        return {"audits": [{"agent": "analyste_resultats", "titre": "Backtest reading",
                            "rapport": analysis.model_dump()}]}

    # ------------------------------------------------------------------
    # Câblage
    # ------------------------------------------------------------------
    graph = StateGraph(AgentsState)
    graph.add_node("collecte_donnees", collecte_donnees)
    graph.add_node("agent_macro", agent_macro)
    graph.add_node("agent_actif", agent_actif)
    graph.add_node("agent_mere", agent_mere)
    graph.add_node("optimiseur", optimiseur)
    graph.add_node("auditeur_donnees", auditeur_donnees)
    graph.add_node("auditeur_calculs", auditeur_calculs)
    graph.add_node("analyste_resultats", analyste_resultats)

    graph.add_edge(START, "collecte_donnees")
    graph.add_edge("collecte_donnees", "agent_macro")
    # Eventail : autant d'exécutions d'agent_actif que de tickers.
    graph.add_conditional_edges("agent_macro", dispatch_agents_actifs, ["agent_actif"])
    # Regroupement : LangGraph attend que TOUTES les branches soient
    # terminées avant d'exécuter agent_mere.
    graph.add_edge("agent_actif", "agent_mere")
    graph.add_edge("agent_mere", "optimiseur")
    # Second éventail : les trois auditeurs partent ensemble.
    graph.add_edge("optimiseur", "auditeur_donnees")
    graph.add_edge("optimiseur", "auditeur_calculs")
    graph.add_edge("optimiseur", "analyste_resultats")
    graph.add_edge("auditeur_donnees", END)
    graph.add_edge("auditeur_calculs", END)
    graph.add_edge("analyste_resultats", END)

    return graph.compile()
