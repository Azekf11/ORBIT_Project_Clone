"""
================================================================================
AGENTS AUDITEURS — agents/auditors.py
================================================================================

Trois agents de contrôle qui ne produisent JAMAIS de vue de marché. C'est
ce qui leur permet d'utiliser Gemini même en mode backtest : ils ne peuvent
pas faire fuiter le futur dans une décision d'allocation, puisqu'ils ne
décident rien. Ils constatent.

  1. AUDITEUR DES DONNEES — les prix utilisés sont-ils propres ? (trous,
     doublons, ordre chronologique, fraîcheur, valeurs aberrantes, peg de
     l'USDT). C'est le "est-ce que tout est bien ordonné et cohérent".

  2. AUDITEUR DES CALCULS — les chiffres produits en aval tiennent-ils
     debout ? (somme des poids, bornes respectées, cohérence entre le signe
     des vues et celui des poids, plausibilité des vues face à la
     volatilité observée). C'est le "recheck des calculs".

  3. ANALYSTE DES RESULTATS — que raconte le backtest, en français
     compréhensible ? C'est la partie "explainable" exigée par le
     sujet de stage.

PRINCIPE DE CONSTRUCTION, valable pour les trois : les VERIFICATIONS sont
déterministes (du Python, des comparaisons chiffrées), et le modèle
n'intervient QU'ENSUITE, pour interpréter et rédiger à partir de constats
déjà établis. Un LLM à qui on demanderait "vérifie ces données" inventerait
des problèmes ou en manquerait ; un LLM à qui on donne la liste des écarts
mesurés produit une lecture fiable. Le contrôle appartient au code, la
pédagogie au modèle.
"""

from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .config import AUDIT_TEMPERATURE, ProviderPolicy
from .llm import call_structured
from .schemas import AuditReport, ResultsAnalysis

# Un stablecoin qui s'écarte de plus de 2% de la parité n'est plus un
# stablecoin : c'est un évènement de marché qui mérite d'être signalé.
USDT_PEG_TOLERANCE = 0.02

# Au-delà de 40% de variation en une seule journée, on soupçonne une erreur
# de données plutôt qu'un vrai mouvement (même en crypto).
RENDEMENT_JOURNALIER_SUSPECT = 0.40

# Une vue à plus de 3 écarts-types du mouvement typique de l'actif sur
# l'horizon considéré est possible, mais mérite d'être signalée.
SEUIL_VUE_EXTREME_SIGMA = 3.0

#: Le verdict que la pire sévérité constatée AUTORISE.
#:
#: C'est la même règle que celle qui borne l'agent mère : le modèle explique,
#: il ne décide pas de ce que le code peut décider. Les constats sont produits
#: par des contrôles déterministes ; le verdict n'en est qu'une lecture, donc
#: il se calcule.
VERDICT_PAR_SEVERITE = {
    "critique": "non_conforme",
    "avertissement": "conforme_avec_reserves",
    "info": "conforme",
}


def verdict_deterministe(constats: List[Dict]) -> str:
    """Le verdict que les constats justifient, et rien de plus.

    **Le défaut que ça corrige a été constaté sur une vraie collecte**, le
    2026-08-05 : l'auditeur des calculs a rendu « non_conforme » sur onze
    périodes d'affilée alors que les contrôles déterministes ne produisaient
    QUE des constats `info` — poids sommant à 1,000000, USDT sous son plafond,
    aucune vue extrême, aucune concentration au-delà de 80 %. Rejoué hors
    ligne sur les allocations du log, six périodes sur six : rien à signaler.

    Le verdict était donc une opinion du modèle sur une liste où rien ne
    l'appuyait — et le prompt lui interdit pourtant explicitement d'inventer
    un constat. Un audit qui crie au loup à chaque période ne vaut pas mieux
    qu'un audit qui ne crie jamais : dans les deux cas il cesse d'être lu.

    Ce que le modèle garde : la SYNTHÈSE et la hiérarchisation, qui demandent
    de la langue et ne se calculent pas. Ce qu'il perd : le pouvoir de décider
    d'une gravité que les données ne montrent pas.
    """
    severites = {str(c.get("severite", "info")) for c in constats}
    for severite in ("critique", "avertissement"):
        if severite in severites:
            return VERDICT_PAR_SEVERITE[severite]
    return VERDICT_PAR_SEVERITE["info"]


def _verdict_borne(report: AuditReport, constats: List[Dict], agent: str) -> AuditReport:
    """Remplace le verdict du modèle par celui que les constats justifient.

    Le désaccord est AFFICHÉ plutôt qu'avalé : c'est une mesure de la fiabilité
    du modèle auditeur, et elle a sa place dans le rapport.
    """
    attendu = verdict_deterministe(constats)
    if report.verdict != attendu:
        print(f"   [{agent}] verdict du modèle « {report.verdict} » non étayé par "
              f"les constats → ramené à « {attendu} ».")
        return report.model_copy(update={"verdict": attendu})
    return report


# ==============================================================================
# 1. AUDITEUR DES DONNEES
# ==============================================================================

def check_data_integrity(prices: pd.DataFrame, as_of_date: str) -> List[Dict]:
    """Vérifications déterministes sur la table de prix réellement utilisée."""
    constats: List[Dict] = []

    def add(severite: str, titre: str, detail: str) -> None:
        constats.append({"severite": severite, "titre": titre, "detail": detail})

    add("info", "Périmètre analysé",
        f"{prices.shape[0]} jours de cotation, {prices.shape[1]} actifs "
        f"({', '.join(prices.columns)}), du {prices.index.min().date()} au {prices.index.max().date()}.")

    if not prices.index.is_monotonic_increasing:
        add("critique", "Dates en désordre",
            "L'index des prix n'est pas chronologiquement croissant : tout calcul de "
            "rendement ou de drawdown serait faux.")
    if prices.index.has_duplicates:
        dups = prices.index[prices.index.duplicated()]
        add("critique", "Dates en double",
            f"{len(dups)} date(s) apparaissent plusieurs fois, la première étant {dups[0].date()}.")

    gaps = prices.index.to_series().diff().dt.days.dropna()
    trous = gaps[gaps > 1]
    if len(trous):
        add("avertissement", "Jours manquants",
            f"{len(trous)} interruption(s) dans la série, la plus longue de "
            f"{int(trous.max())} jours. Les cryptos cotant 7j/7, un jour absent est une "
            "donnée manquante, pas une fermeture de marché.")
    else:
        add("info", "Continuité", "Aucun jour manquant : la série est continue jour par jour.")

    manquants = int(prices.isna().sum().sum())
    if manquants:
        add("critique", "Valeurs absentes", f"{manquants} valeur(s) NaN dans la table de prix.")

    # Fraîcheur : l'écart entre la dernière cotation et la date d'analyse.
    retard = (pd.Timestamp(as_of_date) - prices.index.max()).days
    if retard > 2:
        add("avertissement", "Données en retard",
            f"La dernière cotation date du {prices.index.max().date()}, soit {retard} jours "
            f"avant la date d'analyse ({as_of_date}).")

    # Mouvements journaliers invraisemblables (erreur de données probable).
    returns = prices.pct_change().dropna()
    for ticker in prices.columns:
        extremes = returns[ticker][returns[ticker].abs() > RENDEMENT_JOURNALIER_SUSPECT]
        if len(extremes):
            pire = extremes.abs().idxmax()
            add("avertissement", f"Variation journalière extrême sur {ticker}",
                f"{len(extremes)} journée(s) au-delà de "
                f"±{RENDEMENT_JOURNALIER_SUSPECT * 100:.0f}%, la plus forte le "
                f"{pire.date()} ({returns[ticker][pire] * 100:+.1f}%).")

    # Contrôle spécifique du stablecoin : son peg EST la donnée à surveiller.
    if "USDT-USD" in prices.columns:
        usdt = prices["USDT-USD"]
        ecart_max = float((usdt - 1.0).abs().max())
        if ecart_max > USDT_PEG_TOLERANCE:
            jour = (usdt - 1.0).abs().idxmax()
            add("avertissement", "Décrochage de l'USDT",
                f"Ecart maximum à la parité de {ecart_max * 100:.2f}% le {jour.date()} "
                f"(prix {float(usdt[jour]):.4f}).")
        else:
            add("info", "Peg USDT tenu",
                f"L'USDT est resté dans une bande de ±{ecart_max * 100:.2f}% autour de 1.00 USD.")

    return constats


def run_data_auditor(*, policy: ProviderPolicy, prices: pd.DataFrame, as_of_date: str) -> AuditReport:
    print("[Agent Auditeur Données] Contrôle de la table de prix...")
    constats = check_data_integrity(prices, as_of_date)
    lignes = "\n".join(f"  [{c['severite']}] {c['titre']} : {c['detail']}" for c in constats)

    prompt = (
        "Tu es l'agent auditeur des données d'un système de gestion de portefeuille crypto. "
        "Tu ne donnes JAMAIS d'avis sur les marchés ni sur l'allocation : tu juges "
        "uniquement la qualité des données utilisées.\n\n"
        "Des contrôles automatiques ont déjà été exécutés. Voici leurs constats bruts :\n"
        f"{lignes}\n\n"
        "MISSION\n"
        "Rends un verdict sur la fiabilité de ces données pour un calcul de portefeuille : "
        "'conforme' si rien n'entrave le calcul, 'conforme_avec_reserves' s'il y a des "
        "points à surveiller sans conséquence bloquante, 'non_conforme' si un constat "
        "critique rend les calculs douteux.\n"
        "Reprends les constats en les hiérarchisant et en les expliquant à quelqu'un qui "
        "n'est pas spécialiste des données de marché. N'invente aucun constat qui ne "
        "figure pas ci-dessus : tu ne vois que ce qui t'est transmis."
    )
    report = call_structured(
        prompt=prompt, schema=AuditReport, policy=policy, produces_views=False,
        agent_name="auditeur_donnees", temperature=AUDIT_TEMPERATURE,
    )
    report = _verdict_borne(report, constats, "auditeur_donnees")
    print(f"[Agent Auditeur Données] Verdict : {report.verdict}")
    return report


# ==============================================================================
# 2. AUDITEUR DES CALCULS
# ==============================================================================

def check_calculations(
    *,
    weights: Dict[str, float],
    consolidated_views: Dict[str, Dict[str, float]],
    prices: pd.DataFrame,
    horizon_days: int,
    usdt_max_weight: float,
    profil_risque: Optional[str] = None,
) -> List[Dict]:
    """
    Recalcule indépendamment ce qui doit l'être et compare. Ne fait confiance
    à aucune valeur produite en amont : tout est revérifié depuis les prix.

    `profil_risque` branche en plus le garde-fou de `risk_guard` : ses bornes
    (volatilité, perte de scénario, concentration effective) deviennent des
    constats d'audit. Sans ce branchement, l'auditeur vérifierait la somme des
    poids pendant qu'un portefeuille hors limites passerait sans remarque —
    l'audit contrôlerait la forme, pas le fond.
    """
    constats: List[Dict] = []

    def add(severite: str, titre: str, detail: str) -> None:
        constats.append({"severite": severite, "titre": titre, "detail": detail})

    total = sum(weights.values())
    if abs(total - 1.0) > 1e-4:
        add("critique", "Somme des poids incorrecte",
            f"Les poids totalisent {total:.6f} au lieu de 1.000000 : le portefeuille "
            "n'est pas entièrement investi ou l'optimiseur a mal convergé.")
    else:
        add("info", "Somme des poids", f"Les poids totalisent {total:.6f}, conforme.")

    negatifs = {t: w for t, w in weights.items() if w < -1e-9}
    if negatifs:
        add("critique", "Poids négatifs",
            f"Vente à découvert détectée sur {negatifs}, alors que le mandat est "
            "strictement long (bornes 0 à 1).")

    usdt = weights.get("USDT-USD", 0.0)
    if usdt > usdt_max_weight + 1e-6:
        add("critique", "Plafond USDT dépassé",
            f"USDT pèse {usdt * 100:.2f}% alors que le plafond est de {usdt_max_weight * 100:.0f}%.")
    else:
        add("info", "Plafond USDT",
            f"USDT pèse {usdt * 100:.2f}%, sous le plafond de {usdt_max_weight * 100:.0f}%.")

    # Plausibilité des vues face à la volatilité RELLEMENT observée : une
    # vue de +80% sur 30 jours pour un actif à 40% de volatilité annualisée
    # est un signal d'alerte, pas une conviction.
    returns = prices.pct_change().dropna()
    for ticker, info in consolidated_views.items():
        if ticker not in returns.columns:
            continue
        sigma_horizon = float(returns[ticker].std() * np.sqrt(horizon_days)) * 100
        vue = float(info["vue_pct"])
        if sigma_horizon > 0 and abs(vue) > SEUIL_VUE_EXTREME_SIGMA * sigma_horizon:
            add("avertissement", f"Vue extrême sur {ticker}",
                f"Vue de {vue:+.2f}% sur {horizon_days} jours alors que le mouvement "
                f"typique de l'actif sur cette durée est de ±{sigma_horizon:.2f}% "
                f"(soit {abs(vue) / sigma_horizon:.1f} écarts-types).")

    # Cohérence direction des vues / direction des poids : l'actif le plus
    # pondéré ne devrait pas être celui sur lequel on est le plus baissier.
    if consolidated_views and weights:
        plus_pondere = max(weights, key=lambda t: weights[t])
        vue_du_plus_pondere = consolidated_views.get(plus_pondere, {}).get("vue_pct")
        if vue_du_plus_pondere is not None and vue_du_plus_pondere < 0 and plus_pondere != "USDT-USD":
            add("avertissement", "Poids et vue en désaccord",
                f"{plus_pondere} est l'actif le plus pondéré ({weights[plus_pondere] * 100:.1f}%) "
                f"alors que la vue retenue sur lui est négative ({vue_du_plus_pondere:+.2f}%). "
                "Ce n'est pas nécessairement une erreur (Black-Litterman arbitre aussi selon "
                "le risque et le prior de marché), mais cela mérite d'être compris.")

    concentration = max(weights.values()) if weights else 0.0
    if concentration > 0.80:
        gagnant = max(weights, key=lambda t: weights[t])
        add("avertissement", "Portefeuille très concentré",
            f"{gagnant} représente {concentration * 100:.1f}% du portefeuille : "
            "la diversification est faible.")

    # ------------------------------------------------------------------
    # Bornes de risque du profil, via le garde-fou déterministe
    # ------------------------------------------------------------------
    # L'audit vérifiait la FORME (somme des poids, bornes structurelles) mais
    # rien du FOND : un portefeuille dont la volatilité ou la perte de
    # scénario dépassent ce que le profil autorise passait sans remarque.
    #
    # Import différé : `risk_guard` tire `risk`, donc pandas et scipy. Les
    # charger au démarrage du module ralentirait toute la chaîne d'agents
    # alors que ce bloc ne sert que si un profil est fourni.
    if profil_risque:
        try:
            import backend.risk_guard as risk_guard

            limites = risk_guard.PROFILS.get(profil_risque)
            if limites is None:
                add("avertissement", "Profil de risque inconnu",
                    f"Profil {profil_risque!r} inconnu : les bornes de risque n'ont "
                    f"pas pu être vérifiées (attendu : {', '.join(risk_guard.PROFILS)}).")
            else:
                import backend.risk as risk

                rapport = None
                try:
                    rapport = risk.risk_report(prices, weights, horizon_days=horizon_days)
                except risk.DonneesInsuffisantes as exc:
                    add("info", "Bornes de marché non vérifiables",
                        f"Historique insuffisant pour la volatilité et les scénarios "
                        f"({exc}). Seules les bornes structurelles ont été contrôlées.")

                verdict = risk_guard.evaluate(weights, limites, rapport_risque=rapport)
                if verdict.conforme:
                    add("info", "Bornes de risque respectées",
                        f"L'allocation tient dans toutes les limites du profil "
                        f"« {limites.nom} ».")
                for violation in verdict.violations:
                    # Une borne de risque franchie est critique, pas un
                    # avertissement : c'est précisément ce que le garde-fou
                    # existe pour empêcher.
                    add("critique", f"Limite de risque dépassée — {violation.contrainte}",
                        violation.message)
        except ImportError as exc:
            add("info", "Garde-fou de risque indisponible",
                f"Module de risque non importable ({exc}) : bornes non vérifiées.")

    return constats


def run_calculation_auditor(
    *,
    policy: ProviderPolicy,
    weights: Dict[str, float],
    consolidated_views: Dict[str, Dict[str, float]],
    prices: pd.DataFrame,
    horizon_days: int,
    usdt_max_weight: float,
    profil_risque: Optional[str] = None,
) -> AuditReport:
    print("[Agent Auditeur Calculs] Revérification indépendante des chiffres...")
    constats = check_calculations(
        weights=weights, consolidated_views=consolidated_views, prices=prices,
        horizon_days=horizon_days, usdt_max_weight=usdt_max_weight,
        profil_risque=profil_risque,
    )
    lignes = "\n".join(f"  [{c['severite']}] {c['titre']} : {c['detail']}" for c in constats)
    poids_txt = ", ".join(f"{t} {w * 100:.2f}%" for t, w in weights.items())
    vues_txt = ", ".join(f"{t} {v['vue_pct']:+.2f}% (confiance {v['confiance']:.2f})"
                         for t, v in consolidated_views.items())

    prompt = (
        "Tu es l'agent auditeur des calculs d'un système de gestion de portefeuille. "
        "Tu ne donnes JAMAIS d'avis sur la direction des marchés : tu vérifies la "
        "cohérence interne de ce qui a été calculé.\n\n"
        f"ALLOCATION PRODUITE : {poids_txt}\n"
        f"VUES RETENUES : {vues_txt}\n\n"
        "Des contrôles automatiques indépendants ont été exécutés à partir des prix "
        "bruts. Voici leurs constats :\n"
        f"{lignes}\n\n"
        "MISSION\n"
        "Rends un verdict sur la solidité de ces calculs ('conforme', "
        "'conforme_avec_reserves' ou 'non_conforme'), puis explique les constats de "
        "façon compréhensible, du plus grave au moins grave. Explique notamment, quand "
        "c'est le cas, pourquoi une allocation peut sembler contre-intuitive par rapport "
        "aux vues : Black-Litterman combine les vues avec un prior de marché et une "
        "matrice de covariance, il ne suit donc pas mécaniquement la vue la plus haussière. "
        "N'invente aucun constat absent de la liste ci-dessus."
    )
    report = call_structured(
        prompt=prompt, schema=AuditReport, policy=policy, produces_views=False,
        agent_name="auditeur_calculs", temperature=AUDIT_TEMPERATURE,
    )
    report = _verdict_borne(report, constats, "auditeur_calculs")
    print(f"[Agent Auditeur Calculs] Verdict : {report.verdict}")
    return report


# ==============================================================================
# 3. ANALYSTE DES RESULTATS
# ==============================================================================

def run_results_analyst(
    *,
    policy: ProviderPolicy,
    backtest_results: Optional[Dict],
) -> Optional[ResultsAnalysis]:
    """
    Lit les résultats du backtest déjà évalué (backtest_results.json) et en
    produit une lecture en français. Purement post-hoc : aucune décision ne
    dépend de cet agent, il explique ce qui a déjà été mesuré.
    """
    if not backtest_results:
        print("[Agent Analyste Résultats] Aucun backtest évalué disponible, agent sauté.")
        return None

    print("[Agent Analyste Résultats] Lecture des résultats du backtest...")
    metrics = backtest_results.get("metrics_by_strategy", {})
    labels = backtest_results.get("strategy_labels", {})

    lignes = []
    for cle, m in metrics.items():
        lignes.append(
            f"  {labels.get(cle, cle)} : rendement cumulé {m['cumulative_return'] * 100:+.2f}%, "
            f"Sharpe {m['sharpe_ratio']:.2f}, volatilité annualisée "
            f"{m['annualized_volatility'] * 100:.1f}%, pire baisse "
            f"{m['max_drawdown'] * 100:.1f}%"
        )

    trous = backtest_results.get("gaps") or []
    prompt = (
        "Tu es l'agent analyste de résultats d'un projet de recherche en gestion "
        "quantitative. Tu commentes un backtest DEJA calculé : tu n'as aucune décision à "
        "prendre, ton rôle est de le rendre compréhensible et de ne rien enjoliver.\n\n"
        f"PERIMETRE : {backtest_results.get('n_periods_collected')} périodes de "
        f"rebalancement évaluées sur {backtest_results.get('n_periods_planned')} prévues, "
        f"durée moyenne {backtest_results.get('avg_period_days', 0):.1f} jours.\n"
        + (f"ATTENTION : la collecte est incomplète, il y a {len(trous)} trou(s) dans la "
           f"chronologie ({trous}). Les agrégats enjambent ces trous.\n" if trous else "")
        + "\nRESULTATS PAR STRATEGIE\n" + "\n".join(lignes) + "\n\n"
        f"QUALITE PREDICTIVE DES VUES IA\n"
        f"  Erreur absolue moyenne des vues IA : {backtest_results.get('mae_ai', 0) * 100:.2f} points\n"
        f"  Erreur absolue moyenne d'une extrapolation naïve de tendance : "
        f"{backtest_results.get('mae_naive', 0) * 100:.2f} points\n"
        f"  Taux de bonne direction : {backtest_results.get('hit_rate', 0) * 100:.1f}% "
        f"(50% = hasard)\n\n"
        "MISSION\n"
        "Analyse ces résultats avec honnêteté intellectuelle. Distingue bien deux choses "
        "différentes : la QUALITE DE PREDICTION des vues (erreur moyenne, taux de bonne "
        "direction) et la PERFORMANCE DU PORTEFEUILLE (qui dépend aussi de la construction "
        "Black-Litterman et des contraintes). Une stratégie peut très bien surperformer "
        "sans que ses prédictions soient bonnes, et c'est une nuance essentielle à "
        "expliquer si les chiffres le montrent.\n"
        "Commente aussi le comportement de Markowitz par rapport aux autres : la "
        "littérature lui reproche sa sensibilité aux estimations bruitées de rendement, "
        "regarde si les chiffres le confirment ici.\n"
        "Termine par des recommandations concrètes pour la suite du projet."
    )
    analysis = call_structured(
        prompt=prompt, schema=ResultsAnalysis, policy=policy, produces_views=False,
        agent_name="analyste_resultats", temperature=AUDIT_TEMPERATURE,
    )
    print("[Agent Analyste Résultats] Analyse produite.")
    return analysis
