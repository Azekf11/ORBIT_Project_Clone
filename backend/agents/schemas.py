"""
================================================================================
CONTRATS DE SORTIE DES AGENTS — agents/schemas.py
================================================================================

Chaque agent renvoie une structure Pydantic, jamais du texte libre. Deux
raisons, les mêmes que dans le pipeline principal :

1. Un LLM à qui on demande "réponds en JSON" finit toujours par renvoyer un
   jour du texte mal formé. Avec .with_structured_output(schéma), c'est le
   fournisseur qui contraint la génération : soit on obtient un objet
   valide, soit on obtient une erreur franche — jamais un à-peu-près qu'on
   croirait valide.
2. Les champs deviennent le contrat entre agents. L'agent mère sait
   exactement ce que lui envoie un agent d'actif, sans avoir à interpréter
   une phrase.

Convention conservée du pipeline principal : les rendements sont exprimés
en POINTS DE POURCENTAGE (15.0 = +15%), pas en décimal (0.15). Un LLM
différencie mal 0.03 de 0.003 ; il différencie très bien 3 de 0.3.
"""

from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field

# ==============================================================================
# Agents de marché (un par actif)
# ==============================================================================

class AssetView(BaseModel):
    """Ce qu'un agent d'actif renvoie à CHACUN de ses N appels d'échantillonnage."""

    rendement_attendu_pct: float = Field(
        description=(
            "Rendement total attendu sur l'horizon demandé, en points de pourcentage "
            "(ex: 8.5 pour +8.5%, -12 pour -12%). Pas en décimal."
        )
    )
    raisonnement: str = Field(
        description="Deux à quatre phrases expliquant CE QUI, dans les données fournies, justifie ce chiffre.",
    )
    risque_principal: str = Field(
        description="En une phrase : le principal élément qui pourrait invalider cette vue.",
    )
    signal: Literal["haussier", "neutre", "baissier"] = Field(
        description="Direction résumée de la vue.",
    )


class AssetAgentReport(BaseModel):
    """Rapport consolidé d'un agent d'actif, après ses N échantillons."""

    ticker: str
    agent: str
    specialite: str
    vue_moyenne_pct: float = Field(description="Moyenne des N échantillons, en points de %.")
    dispersion_pct: float = Field(description="Ecart-type des N échantillons, en points de %.")
    confiance: float = Field(description="Confiance [0,1] déduite de la dispersion, jamais auto-évaluée.")
    signal_majoritaire: str
    raisonnement: str = Field(description="Raisonnement de l'échantillon le plus proche de la moyenne.")
    risque_principal: str
    echantillons_pct: List[float]
    n_echantillons_reussis: int
    provider: str
    modele: str


# ==============================================================================
# Agent macro (contexte partagé)
# ==============================================================================

class MacroBrief(BaseModel):
    """Note de conjoncture produite une fois, puis distribuée à tous les agents d'actif."""

    regime: Literal["risk-on", "neutre", "risk-off"] = Field(
        description="Appétit pour le risque dominant que suggère le contexte fourni.",
    )
    synthese: str = Field(description="Trois à cinq phrases de synthèse macro pour les analystes d'actifs.")
    facteurs_favorables: List[str] = Field(description="2 à 4 éléments qui soutiennent les actifs risqués.")
    facteurs_defavorables: List[str] = Field(description="2 à 4 éléments qui pèsent sur les actifs risqués.")


# ==============================================================================
# Agent mère (chef d'orchestre)
# ==============================================================================

class ArbitrageActif(BaseModel):
    ticker: str
    vue_retenue_pct: float = Field(
        description=(
            "Vue finale retenue pour cet actif, en points de %. Normalement proche de la "
            "vue de l'agent spécialisé ; s'en écarter demande une justification explicite."
        )
    )
    confiance_retenue: float = Field(description="Confiance finale [0,1] pour cet actif.")
    justification: str = Field(description="Une à deux phrases : pourquoi cette vue, et pourquoi cet écart éventuel.")


class ChiefDecision(BaseModel):
    """Décision consolidée de l'agent mère, à partir de tous les rapports reçus."""

    lecture_globale: str = Field(description="Trois à six phrases : la lecture d'ensemble du marché et du portefeuille.")
    arbitrages: List[ArbitrageActif] = Field(description="Un arbitrage par actif, dans l'ordre fourni.")
    desaccords_notables: List[str] = Field(
        description=(
            "Contradictions repérées entre agents ou avec la macro (ex: un agent très "
            "haussier alors que le régime est risk-off). Liste vide si aucune."
        )
    )
    niveau_de_conviction: Literal["faible", "moyen", "fort"] = Field(
        description="Conviction globale sur l'ensemble des vues retenues.",
    )


# ==============================================================================
# Agents auditeurs (ne produisent JAMAIS de vue)
# ==============================================================================

class AuditFinding(BaseModel):
    severite: Literal["info", "avertissement", "critique"]
    titre: str
    detail: str = Field(description="Ce qui a été constaté, chiffres à l'appui.")


class AuditReport(BaseModel):
    """Sortie commune aux trois agents auditeurs."""

    verdict: Literal["conforme", "conforme_avec_reserves", "non_conforme"]
    synthese: str = Field(description="Deux à quatre phrases, compréhensibles par un non-spécialiste.")
    constats: List[AuditFinding] = Field(description="Liste des constats, du plus grave au moins grave.")


class ResultsAnalysis(BaseModel):
    """Sortie de l'agent analyste de résultats (lecture du backtest)."""

    verdict_global: str = Field(description="Une phrase : la conclusion principale du backtest.")
    ce_qui_marche: List[str] = Field(description="2 à 4 constats positifs, chiffrés.")
    ce_qui_marche_moins: List[str] = Field(description="2 à 4 limites ou faiblesses, chiffrées.")
    lecture_par_strategie: List[str] = Field(description="Une ligne par stratégie comparée.")
    recommandations: List[str] = Field(description="2 à 4 pistes concrètes pour la suite du projet.")
