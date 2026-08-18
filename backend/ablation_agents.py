#!/usr/bin/env python3
"""L'ABLATION MULTI-AGENTS — quatre bras, mêmes dates, même code d'évaluation.

## La question

Une architecture multi-agents apporte-t-elle un gain **mesurable** sur un
analyste unique bien échantillonné, une fois les coûts de transaction pris en
compte ? Et à l'intérieur de cette architecture, l'agent mère apporte-t-il
quelque chose qu'une simple lecture des spécialistes ne donnerait pas ?

## Les quatre bras

    A  vues naïves (extrapolation)                     -> BL -> poids
    B  1 analyste LLM, 10 échantillons                 -> BL -> poids   [PUBLIÉ]
    C  macro + 5 spécialistes + agent mère             -> BL -> poids
    D  spécialistes SANS agent mère                    -> BL -> poids

**Le bras D ne coûte pas un appel de modèle.** Il se reconstruit entièrement
depuis les données du bras C, parce que la collecte stocke les vues de chaque
spécialiste AVANT arbitrage. C'est précisément ce pour quoi elle les stocke.

## Une précision qui change la formulation du rapport

Il y a **un seul spécialiste par actif**, pas cinq opinions à moyenner sur le
même actif. Le bras D n'est donc pas « agréger les spécialistes » mais
**court-circuiter l'agent mère** : pour chaque actif, on prend la vue de son
propre spécialiste (déjà la moyenne de ses 3 échantillons) au lieu de la vue
arbitrée. Écrire « moyenne arithmétique des agents » serait faux.

## Pourquoi ce script rejoue Black-Litterman au lieu de lire des poids

Les bras B et C ont leurs poids déjà calculés. Les bras A et D n'existent
qu'en vues : il faut les faire passer par l'optimiseur pour obtenir des poids.

C'est possible **hors ligne** parce que la collecte du bras C stocke les
ENTRÉES du modèle — capitalisations, matrice de covariance exacte, aversion au
risque, horizon.

## Une asymétrie qu'il faut connaître, et le bras B' qui la neutralise

Les bras A, C et D sont **rejoués** par `allocation_pour` avec les entrées
stockées du bras C. Le bras B, lui, entre par ses **poids déjà calculés**,
produits en son temps par `optimizer_node` avec SA covariance et SES
capitalisations — `backtest_progress.json` n'en garde aucune trace.

Les quatre bras ne passent donc PAS par le même chemin, et une version
antérieure de cette docstring affirmait le contraire. Un écart C − B mélange
alors l'effet de l'architecture et celui du millésime des entrées de marché.

D'où le bras **B'** : les vues et confiances stockées du bras B, rejouées par
le chemin exact de A, C et D. Il sert deux fois, et la seconde est décisive :

1. **contrôle d'instrument** — l'écart B' contre B mesure tout ce qui n'est
   PAS les vues ;
2. **plancher de bruit** — à vues identiques, c'est la différence que le
   dispositif fabrique tout seul. **Aucun écart inter-bras inférieur à ce
   plancher n'est interprétable comme un effet d'architecture.**

## Ce que ce dispositif ne peut PAS trancher, chiffré d'avance

Chiffré le 2026-08-04 par `power_analysis.py` (expérience 13 du registre),
qui a remplacé l'estimation « ~1,1 % » qui traînait ici sans être reproductible
par une mesure :

- sur une paire de bras **partageant leurs vues** — proxy `ia` contre
  `ia_partial` —, l'effet minimal détectable à 80 % de puissance vaut
  **1,19 % par période** une fois corrigé de l'autocorrélation
  (1,07 % sans correction), soit **+15,4 % par an composé** ;
- le duel publié IA contre BTC a son propre seuil, bien plus haut parce que
  les deux expositions diffèrent : **1,95 % par période**, contre un écart
  observé de 0,079 % — **vingt-cinq fois moins**.

Et le chiffre qui remet tout le reste à sa place : **sur les 36 duels entre
les 9 stratégies publiées, aucun n'est décidable.** Même BTC contre Momentum,
dont l'écart cumulé saute aux yeux, reste sous son seuil (2,44 % observés pour
7,34 % requis).

Conséquence à écrire avant les résultats : **les duels renverront
« indistinguables », et ce sera une propriété de la taille d'échantillon, pas
une information sur l'architecture.** Le rapport publie donc estimation, IC et
effet minimal détectable ENSEMBLE, jamais un verdict binaire.

## Le garde-fou, avant tout résultat

Le script REFUSE de produire une comparaison s'il n'arrive pas d'abord à
reproduire les chiffres publiés du bras B à partir des rendements réalisés.
Une ablation bâtie sur une comptabilité fausse serait pire qu'aucune ablation.

Usage :
    python3 -m backend.ablation_agents              # tous les bras disponibles
    python3 -m backend.ablation_agents --sans-c     # A et B seuls, avant la collecte
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

sys.path.insert(0, PROJECT_DIR)

from . import black_litterman as bl  # noqa: E402
from .market_cap_sensitivity import allocation_pour  # noqa: E402

PROGRESS_A_B = os.path.join(PROJECT_DIR, "backtest_progress.json")
RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")
CAMPAGNE_C = os.path.join(PROJECT_DIR, "agents_campaign_progress.json")
OUTPUT_FILE = os.path.join(PROJECT_DIR, "ablation_agents.json")

# Tolérance du contrôle de reproduction, en rendement cumulé. Même valeur que
# `robustness_analysis.py` : au-delà, ce n'est plus du bruit de flottant.
TOLERANCE = 1e-9

# Confiance attribuée aux vues naïves du bras A.
#
# RIEN dans le projet ne fixe cette valeur, et il faut l'assumer plutôt que la
# cacher : l'extrapolation naïve est déterministe, elle n'a donc aucune
# dispersion d'où déduire une confiance. Réutiliser celles du bras B
# contaminerait la baseline avec une information issue du LLM.
#
# On balaie donc plusieurs valeurs et on publie la fourchette. Un bras A dont
# le classement dépendrait du choix ne serait pas une baseline mais un
# paramètre libre de plus.
CONFIANCES_BRAS_A = (0.10, 0.30, 0.50, 0.70, 0.90)

LIBELLES = {
    "A_naif": "A — vues naïves (extrapolation)",
    "B_analyste_unique": "B — analyste unique, 10 échantillons [PUBLIÉ]",
    "C_agents_mere": "C — 10 agents avec agent mère",
    "B_prime_rejoue": "B' — mêmes vues que B, chemin des autres bras",
    "D_agents_sans_mere": "D — spécialistes sans agent mère",
}


class DonneesIndisponibles(RuntimeError):
    """Un bras demandé n'a pas les données nécessaires."""


class ModeleDivergent(RuntimeError):
    """La comptabilité reconstituée ne reproduit pas les chiffres publiés."""


# =============================================================================
# Chargement
# =============================================================================

def _charger(chemin: str, quoi: str) -> object:
    if not os.path.exists(chemin):
        raise DonneesIndisponibles(f"{quoi} introuvable : {chemin}")
    with open(chemin) as f:
        return json.load(f)


def charger_bras_c() -> Optional[List[Dict]]:
    """La campagne du bras C, si elle existe et si elle est complète.

    Une campagne partielle n'est pas une erreur — c'est l'état normal pendant
    les deux à trois jours de collecte. Mais l'évaluer donnerait un tableau
    faux sur une fenêtre différente de celle des bras A et B, donc on refuse.
    """
    if not os.path.exists(CAMPAGNE_C):
        print(f"[Bras C] {os.path.basename(CAMPAGNE_C)} absent — seul le bras B "
              "sera évalué.")
        print("         C'est l'état NORMAL d'un environnement qui n'embarque "
              "pas les données")
        print("         de recherche (un conteneur d'exécution, par exemple). "
              "État de la collecte :")
        print("           python3 -m backend.collect_agents_campaign --statut")
        return None
    with open(CAMPAGNE_C) as f:
        periodes = json.load(f)
    attendu = len(_charger(PROGRESS_A_B, "Le bras A/B"))
    if len(periodes) < attendu:
        print(f"[Bras C] {len(periodes)}/{attendu} périodes collectées — "
              "comparaison différée, une fenêtre partielle n'est pas comparable.")
        return None
    return sorted(periodes, key=lambda p: p["rebalance_date"])


# =============================================================================
# Reconstruction des bras qui n'existent qu'en vues
# =============================================================================

def entrees_du_modele(periode: Dict, tickers: List[str]) -> Tuple[Dict, pd.DataFrame, float]:
    """Capitalisations, covariance et aversion au risque, telles que stockées.

    C'est ce bloc qui rend l'ablation possible hors ligne. Sans lui, chaque
    bras reconstruit exigerait Binance, Kraken et CoinGecko — des mois après
    la collecte, sur une machine qui n'a peut-être plus les clés.
    """
    diagnostics = periode.get("bl_diagnostics") or {}
    par_actif = diagnostics.get("per_asset") or {}
    covariance = diagnostics.get("covariance") or {}
    manquants = [t for t in tickers if t not in par_actif or t not in covariance]
    if manquants:
        raise DonneesIndisponibles(
            f"{periode['rebalance_date']} : entrées du modèle absentes pour {manquants}. "
            "Période collectée avant que bl_diagnostics soit stocké — la relancer."
        )

    caps = {t: float(par_actif[t]["market_cap"]) for t in tickers}
    cov = pd.DataFrame(
        [[float(covariance[a][b]) for b in tickers] for a in tickers],
        index=tickers, columns=tickers,
    )
    delta = float(diagnostics.get("risk_aversion_delta") or bl.RISK_AVERSION_DELTA)
    return caps, cov, delta


def vues_des_specialistes(periode: Dict, tickers: List[str]) -> Tuple[Dict, Dict]:
    """Le bras D : la vue de chaque spécialiste, sans passer par l'agent mère.

    Piège d'unités, et il est cher : la chaîne d'agents parle en POINTS DE
    POURCENTAGE, Black-Litterman en DÉCIMAUX. La conversion n'existe qu'à un
    seul endroit dans la collecte, et seulement pour les vues consolidées.
    Ici, il faut la refaire — sinon des vues cent fois trop grandes, et une
    allocation absurde qu'on ne diagnostique qu'après coup.
    """
    specialistes = periode.get("vues_par_specialiste") or {}
    manquants = [t for t in tickers if t not in specialistes]
    if manquants:
        raise DonneesIndisponibles(
            f"{periode['rebalance_date']} : spécialistes absents pour {manquants}."
        )
    vues = {t: float(specialistes[t]["vue_pct"]) / 100.0 for t in tickers}
    confiances = {t: float(specialistes[t]["confiance"]) for t in tickers}
    return vues, confiances


# Facteur (z_{1-α/2} + z_{1-β}) pour α = 5 % bilatéral et une puissance de 80 %.
# 1,96 + 0,84 ≈ 2,8. C'est la constante classique du calcul de puissance sur
# une différence appariée.
FACTEUR_PUISSANCE_80 = 2.8


def effet_minimal_detectable(serie_a: np.ndarray, serie_b: np.ndarray) -> Dict:
    """Le plus petit écart que ce dispositif pourrait distinguer du hasard.

    LE chiffre à publier AVANT les résultats, et le plus important de cette
    analyse. Mesuré sur les données du projet par `power_analysis.py` : 1,19 %
    par période entre deux bras partageant leurs vues (proxy `ia` contre
    `ia_partial`, corrigé de l'autocorrélation), soit +15,4 % par an composé.
    L'écart réellement observé entre l'IA et BTC vaut 0,079 % par période, pour
    un seuil propre à ce duel de 1,95 %.

    Autrement dit : les duels renverront « indistinguables », et ce sera une
    propriété de la taille d'échantillon, pas une information sur
    l'architecture. Un rapport qui pose ce chiffre d'avance transforme un
    résultat nul prévisible en résultat honnête ; un rapport qui aligne six
    « indistinguables » sans lui se fait démonter en une question.

    Calculé sur la DIFFÉRENCE appariée en log-rendements : c'est l'échelle
    additive, celle où l'écart devient une moyenne de différences au lieu d'un
    produit dans lequel la variance de marché se multiplie.
    """
    if len(serie_a) != len(serie_b):
        raise DonneesIndisponibles(
            f"Séries de longueurs différentes ({len(serie_a)} contre "
            f"{len(serie_b)}) : la différence appariée n'a pas de sens."
        )
    n = len(serie_a)
    difference = np.log1p(serie_a) - np.log1p(serie_b)
    ecart_type = float(difference.std(ddof=1))
    mde = FACTEUR_PUISSANCE_80 * ecart_type / np.sqrt(n)
    return {
        "n_periodes": n,
        "ecart_type_difference_log": ecart_type,
        "ecart_observe_log_par_periode": float(difference.mean()),
        "effet_minimal_detectable_par_periode": float(mde),
        # Composé sur une année de 365,25 jours à raison d'une période de 30 j.
        "effet_minimal_detectable_annualise": float((1 + mde) ** (365.25 / 30) - 1),
        "observe_depasse_le_seuil": bool(abs(difference.mean()) >= mde),
    }


def periodes_en_mode_degrade(periodes: List[Dict], tickers: List[str]) -> Dict:
    """Compte les périodes où l'agent mère n'a PAS arbitré.

    Piège trouvé en revue adverse, et il pousse dans le sens de la prédiction.
    `agents/graph.py` retombe sur les vues des spécialistes telles quelles si
    l'agent mère échoue — quota, format, 429 — en marquant
    `source = "specialiste (agent mère indisponible)"`. La collecte accepte
    et stocke la période sans regarder ce champ.

    Sur ces périodes-là, **le bras C EST le bras D**. Les compter comme de
    l'arbitrage contracterait artificiellement l'écart mesuré vers zéro,
    c'est-à-dire exactement vers ce que le préenregistrement prédit. Un
    confondant qui va dans le sens attendu est le plus dangereux de tous.

    On les compte et on les publie. La décision de les exclure ou de les
    déclarer se prend AVANT de voir les résultats, pas après.
    """
    degradees, total = [], 0
    for periode in periodes:
        arbitrages = periode.get("arbitrage_agent_mere") or {}
        sources = [(arbitrages.get(t) or {}).get("source") or "" for t in tickers]
        total += len(tickers)
        touches = [s for s in sources if s.startswith("specialiste (agent mère indisponible")]
        if touches:
            degradees.append({
                "rebalance_date": periode.get("rebalance_date"),
                "n_actifs": len(touches),
            })
    return {
        "n_periodes_touchees": len(degradees),
        "n_couples_actif_periode": sum(d["n_actifs"] for d in degradees),
        "total_couples": total,
        "periodes": degradees,
    }


def profil_agent_mere(periodes: List[Dict], tickers: List[str]) -> Dict:
    """Que FAIT l'agent mère, mesuré plutôt que raconté.

    Observation faite en regardant défiler la collecte : ses vues arbitrées
    tombent presque toujours sur un demi-point (+2,00 ; −1,00 ; +5,00) là où
    celles des spécialistes sont quelconques (+2,67 ; −1,67 ; +5,17). Il
    semble donc **arrondir et rétrécir** plutôt qu'arbitrer finement.

    Si ça se confirme sur les 31 périodes, la conclusion est forte et
    défendable : l'agent mère se comporte comme un opérateur de shrinkage
    déterministe, pas comme un raisonnement. Le mesurer coûte quelques lignes ;
    l'affirmer sans le mesurer serait exactement le genre de récit que ce
    projet s'interdit.

    Le taux d'arrondi n'a de sens que COMPARÉ à celui des spécialistes : sur
    des vues quelconques, quelques-unes tombent rondes par hasard.
    """
    def _est_rond(valeur_pct: float, pas: float = 0.5) -> bool:
        return abs(valeur_pct / pas - round(valeur_pct / pas)) < 1e-9

    attenuations, deltas_confiance = [], []
    ronds_appliquees = ronds_specialistes = total = 0
    mises_a_zero = relevements_de_confiance = 0

    for periode in periodes:
        specialistes = periode.get("vues_par_specialiste") or {}
        arbitrages = periode.get("arbitrage_agent_mere") or {}
        for ticker in tickers:
            spec = specialistes.get(ticker)
            arb = arbitrages.get(ticker)
            if not spec or not arb or arb.get("vue_appliquee_pct") is None:
                continue
            # Deux exclusions, toutes deux relevées en revue adverse.
            #
            # (a) Mode dégradé : sur ces couples l'agent mère n'a pas arbitré,
            #     la « vue appliquée » EST celle du spécialiste. Les compter
            #     gonflerait artificiellement le taux d'accord.
            source = arb.get("source") or ""
            if source.startswith("specialiste (agent mère indisponible"):
                continue
            # (b) Vue quasi nulle : le code fige la vue à celle du spécialiste
            #     sous SEUIL_VUE_NULLE_PTS, et 0,0 compte comme « rond » des
            #     deux côtés. C'est une règle déterministe, pas un arbitrage.
            if "quasi nulle" in source:
                continue
            vue_spec = float(spec["vue_pct"])
            vue_appl = float(arb["vue_appliquee_pct"])
            total += 1
            ronds_appliquees += _est_rond(vue_appl)
            ronds_specialistes += _est_rond(vue_spec)
            if abs(vue_spec) > 1e-9:
                attenuations.append(abs(vue_appl) / abs(vue_spec))
            if abs(vue_appl) < 1e-9 and abs(vue_spec) > 1e-9:
                mises_a_zero += 1

            conf_spec = float(spec["confiance"])
            conf_appl = float(periode["ai_confidences"].get(ticker, conf_spec))
            deltas_confiance.append(conf_appl - conf_spec)
            if conf_appl > conf_spec + 1e-9:
                relevements_de_confiance += 1

    if not total:
        return {"mesurable": False}

    return {
        "mesurable": True,
        "n_vues": total,
        "attenuation_mediane": float(np.median(attenuations)) if attenuations else float("nan"),
        "attenuation_moyenne": float(np.mean(attenuations)) if attenuations else float("nan"),
        "variation_mediane_confiance": float(np.median(deltas_confiance)),
        "part_vues_arrondies": ronds_appliquees / total,
        "part_vues_specialistes_arrondies": ronds_specialistes / total,
        "n_vues_mises_a_zero": mises_a_zero,
        # Doit rester à 0 : le code interdit de relever une confiance. Une
        # valeur non nulle signalerait que la garantie a été contournée.
        "n_relevements_de_confiance": relevements_de_confiance,
    }


def poids_par_periode(periodes: List[Dict], tickers: List[str],
                      vues_de, confiances_de) -> List[Dict[str, float]]:
    """Rejoue l'optimiseur sur chaque période avec les vues fournies.

    `vues_de` et `confiances_de` sont des fonctions (periode) -> dict, ce qui
    permet de traiter les bras A et D par le même chemin. Un chemin unique
    garantit qu'un écart entre bras vient des VUES, pas de deux variantes
    d'optimiseur écrites à deux moments différents.
    """
    tous = []
    for periode in periodes:
        caps, cov, delta = entrees_du_modele(periode, tickers)
        poids = allocation_pour(caps, cov, vues_de(periode), confiances_de(periode), delta)
        tous.append({t: float(poids.get(t, 0.0)) for t in tickers})
    return tous


# =============================================================================
# Comptabilité — identique à celle des chiffres publiés
# =============================================================================

def series(poids_par_bras: Dict[str, List[Dict[str, float]]],
           details: List[Dict], tickers: List[str],
           taux: float) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """Rendements bruts et nets par période, pour chaque bras.

    Reprend exactement la mécanique de `robustness_analysis.series_par_periode`
    — y compris `bl.compute_turnover`, jamais une réimplémentation : la dérive
    des poids est la subtilité qui distingue un turnover juste d'un turnover
    surestimé, et le projet l'a déjà payée une fois.
    """
    bruts = {nom: [] for nom in poids_par_bras}
    nets = {nom: [] for nom in poids_par_bras}
    precedents: Dict[str, Dict[str, float]] = {}
    realise_precedent: Dict[str, float] = {}

    for i, detail in enumerate(details):
        realise = detail["actual_returns"]
        for nom, poids_du_bras in poids_par_bras.items():
            poids = poids_du_bras[i]
            brut = sum(poids.get(t, 0.0) * realise[t] for t in tickers)
            turnover = bl.compute_turnover(precedents.get(nom), poids, realise_precedent, tickers)
            bruts[nom].append(brut)
            nets[nom].append(brut - turnover * taux)
            precedents[nom] = poids
        realise_precedent = realise

    return ({n: np.array(v) for n, v in bruts.items()},
            {n: np.array(v) for n, v in nets.items()})


def turnover_moyen(poids_du_bras: List[Dict[str, float]], details: List[Dict],
                   tickers: List[str]) -> float:
    precedent = None
    realise_precedent: Dict[str, float] = {}
    valeurs = []
    for i, detail in enumerate(details):
        valeurs.append(bl.compute_turnover(precedent, poids_du_bras[i], realise_precedent, tickers))
        precedent = poids_du_bras[i]
        realise_precedent = detail["actual_returns"]
    return float(np.mean(valeurs))


def controler(bruts: Dict[str, np.ndarray], nets: Dict[str, np.ndarray],
              publie: Dict) -> None:
    """Refuse de continuer si le bras B ne reproduit pas les chiffres publiés.

    Le bras B EST la stratégie `ia` déjà évaluée. Si notre comptabilité ne la
    retrouve pas au flottant près, elle est fausse — et les bras C et D
    qu'elle produirait le seraient aussi, sans qu'on puisse le voir.
    """
    attendu = publie["metrics_by_strategy"]["ia"]
    ecarts = []
    for serie, cle in ((nets["B_analyste_unique"], "cumulative_return"),
                       (bruts["B_analyste_unique"], "gross_cumulative_return")):
        obtenu = float(np.prod(1.0 + serie) - 1.0)
        if abs(obtenu - attendu[cle]) > TOLERANCE:
            ecarts.append(f"ia.{cle} : {obtenu!r} vs {attendu[cle]!r}")
    if ecarts:
        raise ModeleDivergent(
            "Le bras B ne reproduit pas les chiffres publiés :\n  " + "\n  ".join(ecarts)
            + "\nToute comparaison bâtie sur cette comptabilité serait fausse."
        )
    print("[Contrôle] Le bras B reproduit exactement la stratégie publiée. ✓")


# =============================================================================
# Assemblage
# =============================================================================

def construire_les_bras(sans_c: bool = False) -> Tuple[Dict, List[Dict], List[str]]:
    """Les poids de chaque bras disponible, période par période."""
    progression = sorted(_charger(PROGRESS_A_B, "Le bras A/B"),
                         key=lambda p: p["rebalance_date"])
    resultats = _charger(RESULTS_FILE, "Les résultats publiés")
    tickers = list(resultats["tickers"])
    details = resultats["period_details"]

    bras: Dict[str, List[Dict[str, float]]] = {
        # Le bras B est déjà calculé : ses poids SONT ceux du rapport.
        "B_analyste_unique": [{t: float(p["weights"].get(t, 0.0)) for t in tickers}
                              for p in progression],
    }

    periodes_c = None if sans_c else charger_bras_c()
    if periodes_c:
        dates_b = [p["rebalance_date"] for p in progression]
        dates_c = [p["rebalance_date"] for p in periodes_c]
        if dates_b != dates_c:
            raise DonneesIndisponibles(
                "Les bras B et C ne portent pas sur les mêmes dates : "
                "l'écart mesuré parlerait du calendrier, pas de l'architecture."
            )
        bras["C_agents_mere"] = [{t: float(p["weights"].get(t, 0.0)) for t in tickers}
                                 for p in periodes_c]
        bras["D_agents_sans_mere"] = poids_par_periode(
            periodes_c, tickers,
            vues_de=lambda p: vues_des_specialistes(p, tickers)[0],
            confiances_de=lambda p: vues_des_specialistes(p, tickers)[1],
        )
        # Le bras B REJOUÉ : ses propres vues et confiances, mais le chemin
        # d'optimisation des autres bras. C'est lui qui neutralise l'asymétrie
        # de construction, et c'est contre LUI qu'il faut comparer C et D.
        vues_b = {p["rebalance_date"]: p for p in progression}
        bras["B_prime_rejoue"] = poids_par_periode(
            periodes_c, tickers,
            vues_de=lambda p: {t: float(vues_b[p["rebalance_date"]]["ai_views"][t])
                               for t in tickers},
            confiances_de=lambda p: {
                t: float(vues_b[p["rebalance_date"]]["ai_confidences"][t]) for t in tickers},
        )

        # Le bras A a besoin d'une covariance et de capitalisations : elles ne
        # sont stockées que dans le bras C. La covariance est une propriété du
        # MARCHÉ, pas du bras — la même vaut donc pour les quatre, et c'est ce
        # qui garantit que l'écart mesuré vient des vues.
        naives = {p["rebalance_date"]: p.get("naive_views") for p in progression}
        for confiance in CONFIANCES_BRAS_A:
            bras[f"A_naif_c{confiance:.2f}"] = poids_par_periode(
                periodes_c, tickers,
                vues_de=lambda p: {t: float(naives[p["rebalance_date"]][t]) for t in tickers},
                confiances_de=lambda p, c=confiance: {t: c for t in tickers},
            )

    return bras, details, tickers


def plancher_de_bruit(bras: Dict, details: List[Dict], tickers: List[str],
                      taux: float) -> Optional[Dict]:
    """L'écart que le dispositif fabrique à VUES IDENTIQUES.

    Le bras B entre par ses poids stockés ; B' rejoue ses propres vues et
    confiances par le chemin de A, C et D. À vues identiques, tout écart entre
    les deux vient du millésime des entrées de marché et du chemin
    d'optimisation — pas des vues.

    C'est le contrôle le plus convaincant que cette expérience puisse ajouter,
    et il ne coûte pas un appel de modèle. **Aucun écart inter-bras inférieur
    à ce plancher n'est interprétable comme un effet d'architecture.**
    """
    if "B_prime_rejoue" not in bras:
        return None
    bruts, nets = series(
        {k: bras[k] for k in ("B_analyste_unique", "B_prime_rejoue")},
        details, tickers, taux,
    )
    mde = effet_minimal_detectable(nets["B_analyste_unique"], nets["B_prime_rejoue"])
    ecarts = [
        ecart_allocation(a, b)
        for a, b in zip(bras["B_analyste_unique"], bras["B_prime_rejoue"], strict=True)
    ]
    return {
        "ecart_allocation_median": float(np.median(ecarts)),
        "ecart_allocation_max": float(np.max(ecarts)),
        "ecart_rendement_net_log_par_periode": mde["ecart_observe_log_par_periode"],
        "lecture": (
            "Écart obtenu à vues et confiances IDENTIQUES : c'est le bruit "
            "propre du dispositif. Tout écart inter-bras inférieur ne dit rien "
            "de l'architecture."
        ),
    }


def ecart_allocation(a: Dict[str, float], b: Dict[str, float]) -> float:
    """Part du portefeuille qui change de ligne entre deux allocations.

    Demi-somme des écarts absolus. À NE PAS confondre avec la convention de
    turnover du backtest, qui ne divise pas par deux (voir README.md).
    """
    return 0.5 * sum(abs(a.get(t, 0.0) - b.get(t, 0.0)) for t in set(a) | set(b))



def detail_par_periode(bras: Dict, details: List[Dict], tickers: List[str],
                       bruts: Dict[str, np.ndarray],
                       nets: Dict[str, np.ndarray]) -> List[Dict]:
    """Ce qui s'est passé À CHAQUE PÉRIODE, bras par bras.

    **Un tableau de scores finaux ne s'explique pas.** « C fait +41 %, D fait
    +34 % » ne dit ni quand l'écart s'est creusé, ni s'il tient à deux
    périodes sur trente et une — et c'est précisément la question que le
    jackknife a déjà rendue décisive sur le bras publié : douze périodes sur
    trente et une y inversent le signe à elles seules.

    On garde donc, pour chaque date : le rendement brut, le net, le turnover
    et les poids. C'est volumineux, et c'est le prix de pouvoir répondre
    « pourquoi » sans relancer une collecte de plusieurs jours.
    """
    lignes = []
    for i, d in enumerate(details):
        ligne = {
            "rebalance_date": d["rebalance_date"],
            "next_date": d["next_date"],
            "bras": {},
        }
        for nom, poids in bras.items():
            # `bl.compute_turnover` et RIEN D'AUTRE. Une première version de
            # cette fonction comparait deux poids CIBLES successifs : c'était
            # faux, pas seulement dupliqué. Entre deux dates les poids dérivent
            # avec les cours, et le volume réellement échangé est l'écart entre
            # la cible et les poids DÉRIVÉS. Ignorer la dérive surestime
            # nettement le turnover — donc les frais — et le chiffre serait
            # parti dans le livrable sans qu'aucun test ne bronche.
            precedent = poids[i - 1] if i > 0 else None
            realise_precedent = details[i - 1]["actual_returns"] if i > 0 else {}
            ligne["bras"][nom] = {
                "rendement_brut": float(bruts[nom][i]),
                "rendement_net": float(nets[nom][i]),
                "turnover": float(bl.compute_turnover(
                    precedent, poids[i], realise_precedent, tickers)),
                "poids": {t: round(float(poids[i].get(t, 0.0)), 6) for t in tickers},
            }
        lignes.append(ligne)
    return lignes


def duels_entre_bras(nets: Dict[str, np.ndarray]) -> Dict[str, Dict]:
    """Chaque paire de bras : écart observé, intervalle de confiance, seuil.

    **Publier un classement sans ces trois nombres serait la faute que tout le
    reste du dépôt combat.** Un bras devant un autre de 7 points cumulés peut
    parfaitement être indistinguable du bruit sur 31 périodes — c'est déjà le
    cas de TOUS les duels entre les neuf stratégies publiées
    (`power_analysis.py`), sans exception.

    Le bootstrap vient de `robustness_analysis.duel` et le seuil de
    `effet_minimal_detectable` : aucune statistique n'est réimplémentée ici.
    Deux implémentations de la même mesure finissent par donner deux chiffres,
    et c'est le mode de défaillance documenté du projet.
    """
    import backend.robustness_analysis as rob

    sortie = {}
    noms = sorted(nets)
    for a, b in itertools.combinations(noms, 2):
        resultat = rob.duel(nets, a, b)
        seuil = effet_minimal_detectable(nets[a], nets[b])
        ecart = resultat["avantage_log_par_periode"]
        sortie[f"{a} vs {b}"] = {
            **resultat,
            "effet_minimal_detectable_par_periode":
                seuil["effet_minimal_detectable_par_periode"],
            # LA lecture, et la seule qui protège d'un verdict binaire : un
            # écart sous le seuil ne dit rien de l'architecture.
            "depasse_le_seuil": bool(
                abs(ecart) >= seuil["effet_minimal_detectable_par_periode"]),
        }
    return sortie


def comparer(sans_c: bool = False) -> Dict:
    bras, details, tickers = construire_les_bras(sans_c=sans_c)
    periodes_c = None if sans_c else charger_bras_c()
    resultats = _charger(RESULTS_FILE, "Les résultats publiés")
    taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE

    bruts, nets = series(bras, details, tickers, taux)
    controler(bruts, nets, resultats)

    # Annualisation calée sur la DURÉE RÉELLE moyenne des périodes, comme
    # `fee_sensitivity.py` : la dernière période est plus courte que 30 jours,
    # et supposer 12,17 périodes par an fausserait Sharpe et volatilité.
    durees = [
        (pd.Timestamp(d["next_date"]) - pd.Timestamp(d["rebalance_date"])).days
        for d in details
    ]
    periodes_par_an = 365.25 / (sum(durees) / len(durees))

    tableau = []
    for nom in bras:
        metriques = bl.compute_performance_metrics(list(nets[nom]), periodes_par_an)
        tableau.append({
            "bras": nom,
            "libelle": LIBELLES.get(nom, nom),
            "rendement_brut": float(np.prod(1.0 + bruts[nom]) - 1.0),
            "rendement_net": float(np.prod(1.0 + nets[nom]) - 1.0),
            "sharpe": metriques["sharpe_ratio"],
            "max_drawdown": metriques["max_drawdown"],
            "turnover_moyen": turnover_moyen(bras[nom], details, tickers),
        })
    tableau.sort(key=lambda r: r["rendement_net"], reverse=True)

    # Puissance mesurée sur la paire la plus SERRÉE disponible : deux bras qui
    # partagent leurs vues bornent par le bas l'écart-type inter-bras, donc
    # donnent le seuil de détection le plus favorable. Publier le plus
    # favorable est la lecture honnête — si même lui est trop grossier, tous
    # les autres le sont.
    reference = "B_prime_rejoue" if "B_prime_rejoue" in bras else None
    puissance = (effet_minimal_detectable(nets["B_analyste_unique"], nets[reference])
                 if reference else None)

    return {
        "genere_le": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "n_periodes": len(details),
        "profil_agent_mere": (profil_agent_mere(periodes_c, tickers)
                              if periodes_c else {"mesurable": False}),
        # Le chiffre le plus important du rapport, et il se calcule AVANT
        # tout résultat : ce que ce dispositif ne peut pas trancher.
        "puissance": puissance,
        "plancher_de_bruit": plancher_de_bruit(bras, details, tickers, taux),
        "mode_degrade": (periodes_en_mode_degrade(periodes_c, tickers)
                         if periodes_c else None),
        "taux_tout_compris": taux,
        "bras_disponibles": sorted(bras),
        "confiances_bras_a": list(CONFIANCES_BRAS_A),
        "classement": tableau,
        # Le détail que le relecteur exige : de quoi expliquer un écart, pas
        # seulement le constater.
        "detail_par_periode": detail_par_periode(bras, details, tickers, bruts, nets),
        "duels": duels_entre_bras(nets),
        "avertissement": (
            "Le classement décrit UN chemin historique. Sur 31 périodes, "
            "l'effet minimal détectable vaut 1,19 % par période entre deux "
            "bras partageant leurs vues — +15,4 % par an composé — et 1,95 % "
            "sur le duel IA contre BTC (mesuré par power_analysis.py). Un duel "
            "« indistinguable » est donc ATTENDU, et ne renseigne pas sur "
            "l'architecture. Publier estimation, IC et effet minimal "
            "détectable ensemble, jamais un verdict binaire."
        ),
    }


class RapportAppauvri(RuntimeError):
    """On s'apprêtait à remplacer un rapport riche par un rapport pauvre."""


def enregistrer(rapport: Dict, chemin: str = OUTPUT_FILE, force: bool = False) -> None:
    """Écrit le rapport — en REFUSANT de perdre des bras au passage.

    **Le chemin de perte de données le plus court du projet, et il est
    garanti atteignable.** `agents_campaign_progress.json` est hors
    versionnement : un clone frais ne l'a donc JAMAIS. Sur cette machine,
    `python3 -m backend.ablation_agents` construisait le seul bras B et écrasait
    tranquillement un rapport à cinq bras — plusieurs jours de quota Groq —
    sans un message et avec un code de sortie 0.

    On compare donc les bras qu'on s'apprête à écrire à ceux déjà sur disque.
    Écrire moins que ce qui existe demande `--force`, c'est-à-dire une
    intention.
    """
    existants = set()
    if os.path.exists(chemin):
        try:
            with open(chemin) as f:
                existants = set(json.load(f).get("bras_disponibles") or [])
        except (OSError, ValueError):
            existants = set()

    perdus = existants - set(rapport.get("bras_disponibles") or [])
    if perdus and not force:
        raise RapportAppauvri(
            f"{os.path.basename(chemin)} contient déjà {len(existants)} bras, et "
            f"ce rapport n'en a que {len(rapport.get('bras_disponibles') or [])}.\n"
            f"Bras qui seraient PERDUS : {sorted(perdus)}\n\n"
            "La campagne du bras C est probablement absente de cette machine — "
            "c'est le cas de tout clone frais, puisqu'elle est hors "
            "versionnement.\n"
            "  État de la collecte :  python3 -m backend.collect_agents_campaign --statut\n"
            "  Écraser volontairement : python3 -m backend.ablation_agents --force"
        )

    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rapport, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def afficher(rapport: Dict) -> None:
    n_bras = len(rapport["bras_disponibles"])
    print("=" * 78)
    # Le titre dit COMBIEN de bras, parce qu'un rapport à un seul bras sous un
    # titre « ablation multi-agents » se lit comme un résultat d'ablation.
    print(f"ABLATION — {n_bras} bras sur {rapport['n_periodes']} périodes, "
          f"frais {rapport['taux_tout_compris'] * 100:.3f} %")
    if n_bras == 1:
        print("⚠  UN SEUL BRAS : ce n'est pas une ablation, c'est le bras "
              "publié seul.")
    print("=" * 78)
    print(f"{'Bras':<46}{'Net':>10}{'Brut':>10}{'Turnover':>10}")
    print("-" * 78)
    for ligne in rapport["classement"]:
        print(f"{ligne['libelle'][:45]:<46}"
              f"{ligne['rendement_net'] * 100:>9.2f}%"
              f"{ligne['rendement_brut'] * 100:>9.2f}%"
              f"{ligne['turnover_moyen'] * 100:>9.1f}%")
    profil = rapport.get("profil_agent_mere") or {}
    if profil.get("mesurable"):
        print()
        print("CE QUE FAIT L'AGENT MÈRE — mesuré, pas raconté")
        print("-" * 78)
        print(f"  Atténuation médiane des vues     : {profil['attenuation_mediane']:.2f}")
        print(f"  Variation médiane de confiance   : {profil['variation_mediane_confiance']:+.2f}")
        print(f"  Vues arbitrées sur un demi-point : "
              f"{profil['part_vues_arrondies']:.0%}  "
              f"(spécialistes : {profil['part_vues_specialistes_arrondies']:.0%})")
        print(f"  Vues ramenées à zéro             : {profil['n_vues_mises_a_zero']}"
              f"/{profil['n_vues']}")
        print(f"  Confiances relevées              : "
              f"{profil['n_relevements_de_confiance']} (doit être 0)")
        print("-" * 78)
        if profil["part_vues_arrondies"] > 2 * max(profil["part_vues_specialistes_arrondies"], 0.05):
            print("  Lecture : l'agent mère arrondit nettement plus que ses spécialistes.")
            print("  Il se comporte davantage comme un opérateur de shrinkage que")
            print("  comme un arbitrage — à confronter au bras D.")
    print("=" * 78)
    print(rapport["avertissement"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare les bras de l'ablation multi-agents.")
    parser.add_argument("--sans-c", action="store_true",
                        help="Ignore la campagne du bras C, même si elle existe.")
    parser.add_argument("--force", action="store_true",
                        help="Autorise l'écrasement d'un rapport contenant plus de bras.")
    args = parser.parse_args()

    try:
        rapport = comparer(sans_c=args.sans_c)
    except (DonneesIndisponibles, ModeleDivergent) as exc:
        print(f"\nERREUR : {exc}\n", file=sys.stderr)
        raise SystemExit(1) from None

    afficher(rapport)
    try:
        enregistrer(rapport, force=args.force)
    except RapportAppauvri as exc:
        print(f"\nREFUS D'ÉCRITURE\n\n{exc}\n", file=sys.stderr)
        raise SystemExit(2) from None
    print(f"\nÉcrit dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
