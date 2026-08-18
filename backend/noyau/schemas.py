"""Les formes que le modèle est OBLIGÉ de renvoyer.

La sortie structurée n'est pas un confort : elle est ce qui empêche une
réponse en prose de se faire passer pour une vue chiffrée. Pydantic valide,
et l'appel échoue bruyamment plutôt que de laisser passer une valeur
approximative.
"""

from __future__ import annotations

from typing import Literal, TypedDict

import pandas as pd
from pydantic import BaseModel, Field, field_validator

from .config import TICKERS

# ==============================================================================
# 1. SCHEMAS PYDANTIC — SORTIE STRUCTUREE OBLIGATOIRE DU LLM
# ==============================================================================
# Le LLM ne doit JAMAIS renvoyer de texte libre : la sortie est contrainte par
# ce schéma via .with_structured_output(). Chaque view est un rendement annuel
# attendu (absolu), exprimé en points de pourcentage plutôt qu'en décimal
# (ex: 15 plutôt que 0.15), pour rester dans la même logique que le papier
# LLM-BLM : un LLM différencie mal des petits nombres décimaux, donc lui
# demander directement "15" plutôt que "0.15" limite le biais de prudence
# qu'on a observé (des valeurs "rondes et sages" plutôt qu'ajustées aux
# données). Converti en décimal juste après réception, voir ai_analyst_node.


class AssetView(BaseModel):
    """Vue de marché (absolue) sur un actif donné."""

    ticker: Literal["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"] = Field(
        description="Le ticker de l'actif concerné par la vue"
    )
    expected_annual_return_pct: float = Field(
        description=(
            "Rendement attendu pour cet actif SUR L'HORIZON PRECISE DANS LE "
            "PROMPT (pas forcément un an, voir les instructions), exprimé en "
            "POINTS DE POURCENTAGE (pas en décimal). Exemple : 15 signifie "
            "+15% attendu sur cet horizon, -10 signifie -10%. Les "
            "cryptomonnaies peuvent avoir des mouvements bien supérieurs à "
            "ceux des actions classiques : n'hésite pas à donner une valeur "
            "élevée si les données fournies le justifient, plutôt que de "
            "rester prudent par défaut."
        ),
        ge=-95.0,
        le=500.0,
    )
    confidence: float = Field(
        description="Niveau de confiance dans cette vue, entre 0 (aucune confiance) et 1 (certitude totale)",
        ge=0.0,
        le=1.0,
    )


class PortfolioViews(BaseModel):
    """Ensemble des vues de marché produites par l'analyste IA (Llama via Groq)."""

    asset_views: list[AssetView] = Field(
        description="Liste des vues, une par actif du portefeuille (BTC, ETH, SOL, XRP)"
    )

    @field_validator("asset_views")
    @classmethod
    def _check_all_tickers_present(cls, v: list[AssetView]) -> list[AssetView]:
        tickers_present = {view.ticker for view in v}
        missing = set(TICKERS) - tickers_present
        if missing:
            raise ValueError(f"Vues manquantes pour les tickers : {missing}")
        return v


# ==============================================================================
# 2. ETAT DU GRAPHE (PortfolioState)
# ==============================================================================


class PortfolioState(TypedDict, total=False):
    # --- Entrées / données de marché ---
    tickers: list[str]
    price_history: pd.DataFrame  # Close uniquement, index = dates, colonnes = tickers
    market_caps: dict[str, float]
    news_context: str

    # --- Fenêtre de dates (optionnelle) ---
    # Absentes : fenêtre glissante par défaut (365 derniers jours jusqu'à
    # aujourd'hui). Renseignées : fenêtre fixe, utilisée par le backtest.
    start_date: str | None  # format "YYYY-MM-DD"
    end_date: str | None  # format "YYYY-MM-DD"

    # --- Sortie du noeud IA ---
    ai_views: dict[str, float]  # {ticker: rendement annuel attendu}
    ai_confidences: dict[str, float]  # {ticker: confiance [0,1]}

    # --- Sortie finale ---
    final_weights: dict[str, float]

    # --- Gestion d'erreurs ---
    error: str | None

    # --- Mode strict (utilisé pour le backtest) ---
    # Si True : toute donnée qui devrait retomber sur du mocké lève une
    # erreur au lieu de continuer silencieusement. Absent ou False par
    # défaut : comportement normal, tolérant, pour un run/démo en direct.
    strict_mode: bool

    # --- Horizon de prédiction (utilisé par le backtest) ---
    # Absent : l'IA prédit un rendement ANNUEL (usage live/test isolé,
    # cohérent avec une évaluation ~1 an plus tard). Renseigné : l'IA prédit
    # un rendement sur ce nombre de jours précis, pour matcher la vraie
    # période de détention entre deux rebalancements de la boucle de
    # backtest. Sans ça, on comparerait une vue "annuelle" à un rendement
    # réalisé sur ~30 jours, deux échelles de temps différentes.
    prediction_horizon_days: int | None

    # --- Aversion au risque (utilisé pour la calibration) ---
    # Absent : utilise RISK_AVERSION_DELTA (valeur fixe par défaut). Fourni :
    # utilise cette valeur à la place, typiquement la sortie de
    # calibrate_risk_aversion_delta().
    risk_aversion_delta: float | None
