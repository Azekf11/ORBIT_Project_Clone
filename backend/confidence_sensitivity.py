#!/usr/bin/env python3
"""SENSIBILITÉ DU PORTEFEUILLE À LA CONFIANCE ACCORDÉE AUX VUES.

## Pourquoi c'est le trou le plus attaquable du projet

Trois faits, établis séparément, qui deviennent gênants une fois réunis :

1. les confiances observées valent **0,90 à 0,98** — quasiment le maximum ;
2. la calibration a démontré qu'elles sont **non informatives** : une fois
   l'ampleur de la vue neutralisée, ρ = −0,046 (p = 0,61). Elles mesurent la
   timidité de la réponse, pas sa fiabilité ;
3. dans Black-Litterman, la confiance décide de **l'arbitrage entre le prior
   de marché et la vue**. À 0,95, le prior ne pèse presque plus.

Le portefeuille publié repose donc massivement sur un nombre dont on sait
qu'il ne mesure pas ce qu'il prétend. Ce script chiffre l'ampleur du problème
au lieu de la deviner.

## Ce qu'il mesure

À vues CONSTANTES, on balaie la confiance de 0,05 à 0,95 et on regarde :

- l'allocation obtenue, et son écart à l'allocation publiée ;
- la concentration (nombre effectif d'actifs) ;
- **la part du chemin prior → vue effectivement parcourue par le posterior**,
  qui dit en un nombre à quel point le prior est écrasé ;
- et, quand les 31 périodes sont disponibles, le rendement et le turnover.

## Ce qu'il peut et ne peut pas faire, selon les données présentes

Black-Litterman a besoin d'une covariance et de capitalisations. Le bras A
(`backtest_progress.json`) **ne les stocke pas** : ses 31 périodes ne portent
que des vues, des confiances et des poids. Le balayage y est donc impossible
hors ligne — c'est une contrainte de données, pas un défaut de code.

Deux sources fournissent ces entrées :

| Source | Périodes | Statut |
|---|---|---|
| `agents_report.json` | 1 (la dernière exécution) | disponible tout de suite |
| `agents_campaign_progress.json` | 31 | quand la collecte du bras C est finie |

Le script prend la plus riche des deux disponibles et le dit. Sur une seule
date, il produit une illustration ; sur 31, un résultat.

Usage :
    python3 -m backend.confidence_sensitivity
    python3 -m backend.confidence_sensitivity --une-date   # force la source courte
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

sys.path.insert(0, PROJECT_DIR)

from pypfopt import EfficientFrontier  # noqa: E402
from pypfopt.black_litterman import (  # noqa: E402
    BlackLittermanModel,
    market_implied_prior_returns,
)
from pypfopt.exceptions import OptimizationError  # noqa: E402

from . import black_litterman as bl  # noqa: E402
from . import risk  # noqa: E402

AGENTS_FILE = os.path.join(PROJECT_DIR, "agents_report.json")
CAMPAGNE_FILE = os.path.join(PROJECT_DIR, "agents_campaign_progress.json")
PROGRESS_FILE = os.path.join(PROJECT_DIR, "backtest_progress.json")
RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")
OUTPUT_FILE = os.path.join(PROJECT_DIR, "confidence_sensitivity.json")

# Niveaux balayés. Bornés à [0,05 ; 0,95] : Idzorek dégénère aux extrêmes —
# à 0 l'incertitude de la vue est infinie, à 1 elle est nulle et la matrice
# devient singulière.
NIVEAUX = (0.05, 0.10, 0.20, 0.30, 0.50, 0.70, 0.90, 0.95)

# Régime réellement observé dans la campagne publiée, pour situer le balayage.
REGIME_OBSERVE = (0.90, 0.98)


class DonneesIndisponibles(RuntimeError):
    """Les entrées du modèle manquent pour faire ce calcul."""


# =============================================================================
# Le solveur — un seul chemin, partagé avec le reste du projet
# =============================================================================

def resoudre(caps: Dict[str, float], cov: pd.DataFrame, vues: Dict[str, float],
             confiances: Dict[str, float], delta: float) -> Dict:
    """Prior → Idzorek → max Sharpe, en renvoyant AUSSI le prior et le posterior.

    `market_cap_sensitivity.allocation_pour` fait le même calcul mais ne rend
    que les poids. Ici il faut le prior et le posterior pour mesurer à quel
    point la vue écrase le prior — un test vérifie que les deux fonctions
    donnent les mêmes poids, pour qu'elles ne divergent jamais en silence.
    """
    tickers = list(cov.columns)

    prior = market_implied_prior_returns(
        market_caps=pd.Series({t: caps[t] for t in tickers}),
        risk_aversion=delta,
        cov_matrix=cov,
        risk_free_rate=bl.CRYPTO_RISK_FREE_RATE,
    )
    modele = BlackLittermanModel(
        cov, pi=prior,
        absolute_views={t: vues[t] for t in tickers},
        omega="idzorek",
        view_confidences=[confiances[t] for t in tickers],
    )
    posterior = modele.bl_returns()

    bornes = [
        (0, bl.USDT_MAX_WEIGHT) if t == bl.USDT_TICKER else (0, 1) for t in tickers
    ] if bl.USDT_TICKER in tickers else (0, 1)

    ef = EfficientFrontier(posterior, modele.bl_cov(), weight_bounds=bornes)
    try:
        ef.max_sharpe(risk_free_rate=bl.CRYPTO_RISK_FREE_RATE)
    except (ValueError, OptimizationError):
        ef = EfficientFrontier(posterior, modele.bl_cov(), weight_bounds=bornes)
        ef.min_volatility()

    return {
        "poids": dict(ef.clean_weights()),
        "prior": {t: float(prior[t]) for t in tickers},
        "posterior": {t: float(posterior[t]) for t in tickers},
    }


def part_du_chemin_vers_la_vue(prior: Dict[str, float], vue: Dict[str, float],
                               posterior: Dict[str, float]) -> float:
    """Fraction du trajet prior → vue que le posterior a réellement parcourue.

    Mesurée en norme L2 sur l'ensemble des actifs, PAS actif par actif :
    Black-Litterman est multivarié, une vue sur un actif déplace les autres
    par la covariance, et le ratio par actif prend alors des valeurs absurdes
    (jusqu'à 1800 % constaté). La mesure globale, elle, est bornée et lisible.

    0 = le posterior est resté sur le prior (la vue a été ignorée).
    1 = le posterior est allé jusqu'à la vue (le prior a été écrasé).
    """
    tickers = list(prior)
    ecart_total = np.array([vue[t] - prior[t] for t in tickers])
    ecart_parcouru = np.array([posterior[t] - prior[t] for t in tickers])
    norme = np.linalg.norm(ecart_total)
    if norme < 1e-12:
        return float("nan")  # la vue coïncide avec le prior : rien à parcourir
    return float(np.dot(ecart_parcouru, ecart_total) / norme ** 2)


# =============================================================================
# Sources de données
# =============================================================================

def _periode_depuis_agents_report(chemin: str) -> List[Dict]:
    with open(chemin) as f:
        rapport = json.load(f)
    diagnostics = rapport.get("bl_diagnostics") or {}
    if not diagnostics.get("per_asset"):
        raise DonneesIndisponibles(
            f"{chemin} ne porte pas de bl_diagnostics : relancer "
            "`python3 -m backend.refresh_bl_diagnostics` (réseau requis)."
        )
    consolidees = rapport["vues_consolidees"]
    return [{
        "rebalance_date": rapport.get("date_analyse"),
        "ai_views": {t: v["vue_pct"] / 100.0 for t, v in consolidees.items()},
        "ai_confidences": {t: v["confiance"] for t, v in consolidees.items()},
        "weights": rapport.get("allocation", {}),
        "bl_diagnostics": diagnostics,
    }]


def choisir_la_source(forcer_une_date: bool = False) -> Tuple[List[Dict], str, bool]:
    """La source la plus riche disponible, et si elle couvre les 31 périodes.

    Le balayage exige les ENTRÉES du modèle — capitalisations et covariance —
    que seul le bras C stocke par période. Sur une seule date, on obtient une
    illustration ; sur 31, un résultat. Le script doit dire lequel des deux il
    produit, sinon la lecture est faussée.
    """
    if not forcer_une_date and os.path.exists(CAMPAGNE_FILE):
        with open(CAMPAGNE_FILE) as f:
            campagne = json.load(f)
        with open(PROGRESS_FILE) as f:
            attendu = len(json.load(f))
        if len(campagne) >= attendu:
            return (sorted(campagne, key=lambda p: p["rebalance_date"]),
                    f"campagne du bras C ({len(campagne)} périodes)", True)
        print(f"[Source] Bras C incomplet ({len(campagne)}/{attendu}) — "
              "repli sur la dernière exécution des agents.")

    if not os.path.exists(AGENTS_FILE):
        raise DonneesIndisponibles(
            "Aucune source ne porte les entrées du modèle. Il faut soit "
            f"{AGENTS_FILE}, soit la campagne complète du bras C."
        )
    return _periode_depuis_agents_report(AGENTS_FILE), "dernière exécution des agents (1 date)", False


def entrees(periode: Dict, tickers: List[str]) -> Tuple[Dict, pd.DataFrame, float]:
    diagnostics = periode["bl_diagnostics"]
    par_actif = diagnostics["per_asset"]
    covariance = diagnostics.get("covariance")
    if not covariance:
        raise DonneesIndisponibles(
            f"{periode.get('rebalance_date')} : matrice de covariance absente.\n"
            "Les volatilités par actif n'en donnent que la DIAGONALE. "
            "Reconstituer les corrélations depuis les rendements réalisés "
            "utiliserait du futur par rapport à la période testée, et ne "
            "reproduirait pas le shrinkage de Ledoit-Wolf : la sensibilité "
            "parlerait d'une autre matrice que celle qui a décidé des poids.\n"
            "Pour débloquer :  python3 -m backend.refresh_bl_diagnostics\n"
            "  (réseau requis, aucun appel de modèle, quelques secondes — il "
            "réécrit les diagnostics avec la covariance complète.)"
        )
    caps = {t: float(par_actif[t]["market_cap"]) for t in tickers}
    cov = pd.DataFrame(
        [[float(covariance[a][b]) for b in tickers] for a in tickers],
        index=tickers, columns=tickers,
    )
    delta = float(diagnostics.get("risk_aversion_delta") or bl.RISK_AVERSION_DELTA)
    return caps, cov, delta


# =============================================================================
# Balayage
# =============================================================================

def ecart_allocation(a: Dict[str, float], b: Dict[str, float]) -> float:
    """Distance entre deux allocations, en « part du portefeuille déplacée ».

    Demi-somme des écarts absolus : 0,68 se lit « 68 % du portefeuille a
    changé de ligne ». À ne pas confondre avec la convention de turnover du
    backtest, qui ne divise PAS par deux (voir README.md).
    """
    return 0.5 * sum(abs(a.get(t, 0.0) - b.get(t, 0.0)) for t in set(a) | set(b))


def balayer(periodes: List[Dict], tickers: List[str]) -> List[Dict]:
    """Une entrée par niveau de confiance, agrégée sur toutes les périodes."""
    reference = []  # allocations aux confiances RÉELLEMENT mesurées
    for periode in periodes:
        caps, cov, delta = entrees(periode, tickers)
        reference.append(resoudre(caps, cov, periode["ai_views"],
                                  periode["ai_confidences"], delta))

    lignes = []
    for niveau in NIVEAUX:
        allocations, ecarts, parts, effectifs = [], [], [], []
        for i, periode in enumerate(periodes):
            caps, cov, delta = entrees(periode, tickers)
            solution = resoudre(caps, cov, periode["ai_views"],
                                {t: niveau for t in tickers}, delta)
            allocations.append(solution["poids"])
            ecarts.append(ecart_allocation(solution["poids"], reference[i]["poids"]))
            parts.append(part_du_chemin_vers_la_vue(
                solution["prior"], periode["ai_views"], solution["posterior"]))
            effectifs.append(risk.concentration(solution["poids"])["nombre_effectif_actifs"])

        lignes.append({
            "confiance": niveau,
            "ecart_a_lallocation_publiee": float(np.mean(ecarts)),
            "part_du_chemin_vers_la_vue": float(np.nanmean(parts)),
            "nombre_effectif_actifs": float(np.mean(effectifs)),
            "allocation_moyenne": {
                t: float(np.mean([a.get(t, 0.0) for a in allocations])) for t in tickers
            },
            "allocations": allocations,
        })
    return lignes


def confiances_observees(periodes: List[Dict], tickers: List[str]) -> Dict:
    valeurs = [c for p in periodes for c in p["ai_confidences"].values()]
    return {
        "minimum": float(np.min(valeurs)),
        "maximum": float(np.max(valeurs)),
        "moyenne": float(np.mean(valeurs)),
        "n": len(valeurs),
    }


# =============================================================================
# Performance — seulement si les 31 périodes sont là
# =============================================================================

def performance_par_niveau(lignes: List[Dict], tickers: List[str]) -> None:
    """Ajoute rendement et turnover à chaque niveau, quand c'est calculable.

    Les rendements réalisés viennent de `backtest_results.json`, qui les
    stocke par période et par actif. Aucun réseau n'est nécessaire.
    """
    with open(RESULTS_FILE) as f:
        details = json.load(f)["period_details"]
    taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE

    for ligne in lignes:
        allocations = ligne["allocations"]
        if len(allocations) != len(details):
            return  # une seule date : rien à chaîner
        bruts, turnovers = [], []
        precedent, realise_precedent = None, {}
        for i, detail in enumerate(details):
            poids = allocations[i]
            realise = detail["actual_returns"]
            bruts.append(sum(poids.get(t, 0.0) * realise[t] for t in tickers))
            turnovers.append(bl.compute_turnover(precedent, poids, realise_precedent, tickers))
            precedent, realise_precedent = poids, realise
        nets = [b - tv * taux for b, tv in zip(bruts, turnovers, strict=True)]
        ligne["rendement_brut"] = float(np.prod(1.0 + np.array(bruts)) - 1.0)
        ligne["rendement_net"] = float(np.prod(1.0 + np.array(nets)) - 1.0)
        ligne["turnover_moyen"] = float(np.mean(turnovers))


# =============================================================================
# Assemblage
# =============================================================================

def performance_des_confiances_mesurees(
    periodes: List[Dict], tickers: List[str],
) -> Dict | None:
    """Le portefeuille RÉELLEMENT produit par les confiances mesurées.

    **C'est le témoin qui manquait, et sans lui le balayage ne répond pas à sa
    propre question.** Les niveaux balayés imposent une confiance UNIFORME à
    tous les actifs de toutes les périodes ; la campagne, elle, porte une
    confiance par couple actif-période, déduite de la dispersion. Comparer les
    deux, c'est demander : *la dispersion mesurée porte-t-elle une information
    utile au portefeuille ?* — question distincte de celle de la calibration,
    qui demandait si elle prédit l'erreur d'une vue.

    La comptabilité est identique à celle de `performance_par_niveau` : mêmes
    rendements réalisés, même barème, même convention de turnover. Sans cette
    identité, la comparaison ne voudrait rien dire.
    """
    with open(RESULTS_FILE) as f:
        details = json.load(f)["period_details"]
    if len(periodes) != len(details):
        return None  # une seule date : rien à chaîner

    taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE
    bruts, turnovers = [], []
    precedent, realise_precedent = None, {}
    for detail, periode in zip(details, periodes, strict=True):
        poids = periode.get("weights") or {}
        if not poids:
            return None
        realise = detail["actual_returns"]
        bruts.append(sum(poids.get(t, 0.0) * realise[t] for t in tickers))
        turnovers.append(bl.compute_turnover(precedent, poids, realise_precedent, tickers))
        precedent, realise_precedent = poids, realise
    nets = [b - tv * taux for b, tv in zip(bruts, turnovers, strict=True)]
    return {
        "rendement_brut": float(np.prod(1.0 + np.array(bruts)) - 1.0),
        "rendement_net": float(np.prod(1.0 + np.array(nets)) - 1.0),
        "turnover_moyen": float(np.mean(turnovers)),
    }


def analyser(forcer_une_date: bool = False) -> Dict:
    periodes, libelle_source, complet = choisir_la_source(forcer_une_date)
    with open(RESULTS_FILE) as f:
        tickers = list(json.load(f)["tickers"])

    lignes = balayer(periodes, tickers)
    mesurees_perf = None
    if complet:
        performance_par_niveau(lignes, tickers)
        mesurees_perf = performance_des_confiances_mesurees(periodes, tickers)

    observees = confiances_observees(periodes, tickers)
    ecart_max = max(x["ecart_a_lallocation_publiee"] for x in lignes)

    for ligne in lignes:
        ligne.pop("allocations")  # détail par période : lourd et peu lisible

    return {
        "genere_le": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": libelle_source,
        "n_periodes": len(periodes),
        "resultat_ou_illustration": "résultat" if complet else "illustration",
        "niveaux": list(NIVEAUX),
        "regime_observe": {"min": REGIME_OBSERVE[0], "max": REGIME_OBSERVE[1]},
        "confiances_mesurees": observees,
        "performance_des_confiances_mesurees": mesurees_perf,
        "balayage": lignes,
        "ecart_maximal": ecart_max,
        "lecture": (
            "La confiance ne règle pas un détail : elle décide de l'arbitrage "
            "entre le prior de marché et la vue du modèle. Le portefeuille "
            "publié se situe dans le régime 0,90-0,98, où le prior ne pèse "
            "presque plus — alors que la calibration a démontré que ces "
            "confiances ne mesurent pas la fiabilité des vues."
        ),
    }


def enregistrer(rapport: Dict, chemin: str = OUTPUT_FILE) -> None:
    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rapport, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def afficher(rapport: Dict) -> None:
    print("=" * 78)
    print("SENSIBILITÉ DU PORTEFEUILLE À LA CONFIANCE")
    print("=" * 78)
    print(f"  Source     : {rapport['source']}")
    print(f"  Portée     : {rapport['resultat_ou_illustration'].upper()} "
          f"sur {rapport['n_periodes']} période(s)")
    mesurees = rapport["confiances_mesurees"]
    print(f"  Mesurées   : {mesurees['minimum']:.2f} à {mesurees['maximum']:.2f} "
          f"(moyenne {mesurees['moyenne']:.3f}, n={mesurees['n']})")
    print("=" * 78)

    avec_perf = "rendement_net" in rapport["balayage"][0]
    entete = f"{'Confiance':>10}{'Écart alloc.':>14}{'Chemin vers la vue':>20}{'Actifs eff.':>13}"
    if avec_perf:
        entete += f"{'Net':>9}{'Turnover':>10}"
    print(entete)
    print("-" * 78)
    for ligne in rapport["balayage"]:
        marque = " ←" if REGIME_OBSERVE[0] <= ligne["confiance"] <= REGIME_OBSERVE[1] else ""
        texte = (f"{ligne['confiance']:>10.2f}"
                 f"{ligne['ecart_a_lallocation_publiee'] * 100:>13.1f}%"
                 f"{ligne['part_du_chemin_vers_la_vue'] * 100:>19.1f}%"
                 f"{ligne['nombre_effectif_actifs']:>13.2f}")
        if avec_perf:
            texte += (f"{ligne['rendement_net'] * 100:>8.1f}%"
                      f"{ligne['turnover_moyen'] * 100:>9.1f}%")
        print(texte + marque)
    print("-" * 78)
    # ⚠ Le marqueur situe la campagne PUBLIÉE (bras B, 0,90-0,98), qui n'est
    # pas nécessairement la source du balayage. Depuis que celui-ci tourne sur
    # le bras C — confiances mesurées de 0,40 à 1,00 — les deux régimes
    # cohabitent à l'écran, et ne pas les nommer inviterait exactement la
    # confusion que ce projet pourchasse.
    print("← = régime de confiance de la campagne PUBLIÉE (bras B)")

    mesure = rapport.get("performance_des_confiances_mesurees")
    if mesure:
        meilleur = max(rapport["balayage"], key=lambda x: x["rendement_net"])
        print()
        print("LE TÉMOIN — les confiances RÉELLEMENT mesurées, une par couple "
              "actif-période :")
        print(f"{'  mesurées':>10}{'':>14}{'':>20}{'':>13}"
              f"{mesure['rendement_net'] * 100:>8.1f}%"
              f"{mesure['turnover_moyen'] * 100:>9.1f}%")
        ecart = (mesure["rendement_net"] - meilleur["rendement_net"]) * 100
        print(f"  Écart au meilleur niveau uniforme (confiance "
              f"{meilleur['confiance']:.2f}) : {ecart:+.2f} pt sur "
              f"{rapport['n_periodes']} périodes.")
        # Une seule expression littérale par phrase : coupée par une
        # concaténation, elle disparaît de la source et le test qui la cherche
        # ne protège plus rien. Piège déjà payé trois fois dans ce projet — et
        # attrapé ici par le test au moment même de l'écrire.
        print("  ⚠ Rapporté par période, cet écart reste très au-dessous du seuil de détection du plan")
        print("    (voir power_analysis) : il décrit CE chemin de prix, il ne tranche rien.")
    print("=" * 78)
    print(rapport["lecture"])
    if rapport["resultat_ou_illustration"] == "illustration":
        print("\nATTENTION : une seule date. C'est une illustration de l'ampleur, "
              "pas un résultat.\nLe balayage sur 31 périodes attend la fin de la "
              "collecte du bras C.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Mesure la dépendance du portefeuille à la confiance des vues."
    )
    parser.add_argument("--une-date", action="store_true",
                        help="Force la source courte, même si la campagne existe.")
    args = parser.parse_args()

    try:
        rapport = analyser(forcer_une_date=args.une_date)
    except DonneesIndisponibles as exc:
        print(f"\nERREUR : {exc}\n", file=sys.stderr)
        raise SystemExit(1) from None

    afficher(rapport)
    enregistrer(rapport)
    print(f"\nÉcrit dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
