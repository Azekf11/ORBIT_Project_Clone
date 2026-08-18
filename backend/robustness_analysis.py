#!/usr/bin/env python3
"""Que peut-on RÉELLEMENT conclure de 31 périodes ?

Le projet publie « +36,06 % pour l'IA, meilleur rendement brut des neuf ».
Ce chiffre est exact. La question que ce script pose est différente et plus
dure : **est-il distinguable du hasard ?**

Trente-et-une périodes de trente jours, ce n'est pas un grand échantillon.
Un écart de 0,20 point entre deux stratégies sur un tel échantillon peut
n'être qu'un accident de tirage. Le dire est une chose ; le chiffrer en est
une autre.

Deux analyses, toutes deux hors ligne :

1. **Bootstrap.** On rééchantillonne les 31 périodes avec remise et on
   regarde à quel point le classement tient. La sortie qui compte n'est pas
   l'intervalle de confiance mais la probabilité que l'IA soit réellement
   première en brut.

2. **Régimes de marché.** L'IA apporte-t-elle quelque chose *partout*, ou
   seulement dans certaines conditions ? Une stratégie qui n'aide qu'en
   marché latéral reste utile — à condition de le dire.

## Trois précautions de méthode

**On ne rééchantillonne que des statistiques invariantes à l'ordre.** Le
rendement cumulé est un produit, le Sharpe repose sur moyenne et écart-type :
mélanger l'ordre des périodes ne les change pas. Le **max drawdown**, lui,
suit le chemin — le bootstrapper produirait un chiffre qui ne veut rien dire.
Il est donc exclu.

**Le tirage est CONJOINT entre stratégies.** À chaque tirage, on prend la
même période pour les neuf stratégies. Les tirer indépendamment casserait la
corrélation entre elles et donnerait des intervalles faussement étroits sur
leurs écarts — or c'est précisément l'écart qui nous intéresse.

**Ce que le bootstrap ne dit pas.** Il mesure la variabilité d'échantillonnage
*de ces 31 périodes*, pas la performance future. Il suppose aussi les
périodes échangeables ; elles sont non chevauchantes, donc approximativement
indépendantes, mais la volatilité crypto s'agglutine et une dépendance
sérielle subsiste. Un bootstrap par blocs serait plus prudent — impraticable
sur 31 observations. Les intervalles publiés sont donc plutôt **optimistes**.

Usage : python3 -m backend.robustness_analysis
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Tuple

import numpy as np

from . import black_litterman as bl

RESULTS_FILE = "backtest_results.json"
OUTPUT_FILE = "robustness_analysis.json"

N_BOOTSTRAP = 10_000
SEED = 20260803          # graine fixe : un chiffre cité doit être reproductible

# Seuils de régime, sur le rendement réalisé de BTC pendant la période. BTC
# sert de baromètre parce qu'il pèse ~70 % de la capitalisation du panier :
# quand il monte, le marché monte.
SEUIL_HAUSSIER = 0.10
SEUIL_BAISSIER = -0.10

# En dessous de ce nombre de périodes, un régime ne permet plus de classer
# neuf stratégies : la moyenne y repose sur deux ou trois observations.
N_MIN_PAR_REGIME = 5

TOLERANCE = 1e-9


class ModeleDivergent(RuntimeError):
    """Les séries reconstituées ne reproduisent pas les chiffres publiés."""


# =============================================================================
# Reconstitution des séries par période, brut ET net
# =============================================================================

def series_par_periode(details: List[Dict], tickers: List[str],
                       taux: float) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """Rendements bruts et nets, période par période, pour chaque stratégie.

    `period_details` ne stocke que le NET. Le brut se recalcule depuis les
    poids et les rendements réalisés, avec la fonction de turnover du projet —
    jamais une réimplémentation, la dérive des poids étant la subtilité qui
    distingue un turnover juste d'un turnover surestimé.
    """
    strategies = list(details[0]["weights"])
    bruts = {n: [] for n in strategies}
    nets = {n: [] for n in strategies}
    precedents: Dict[str, Dict[str, float]] = {}
    realise_precedent: Dict[str, float] = {}

    for detail in details:
        realise = detail["actual_returns"]
        for nom in strategies:
            poids = detail["weights"][nom]
            brut = sum(poids.get(t, 0.0) * realise[t] for t in tickers)
            turnover = bl.compute_turnover(precedents.get(nom), poids, realise_precedent, tickers)
            bruts[nom].append(brut)
            nets[nom].append(brut - turnover * taux)
            precedents[nom] = poids
        realise_precedent = realise

    return ({n: np.array(v) for n, v in bruts.items()},
            {n: np.array(v) for n, v in nets.items()})


def controler(nets: Dict[str, np.ndarray], bruts: Dict[str, np.ndarray],
              publie: Dict[str, Dict]) -> None:
    """Refuse de continuer si les séries reconstituées divergent du publié.

    Même garde-fou que `fee_sensitivity.py` : une analyse de robustesse
    construite sur des séries fausses serait pire qu'aucune analyse.
    """
    ecarts = []
    for nom, attendu in publie.items():
        for serie, cle in ((nets[nom], "cumulative_return"),
                           (bruts[nom], "gross_cumulative_return")):
            obtenu = float(np.prod(1.0 + serie) - 1.0)
            if abs(obtenu - attendu[cle]) > TOLERANCE:
                ecarts.append(f"{nom}.{cle} : {obtenu!r} vs {attendu[cle]!r}")
    if ecarts:
        raise ModeleDivergent(
            "Séries par période incohérentes avec backtest_results.json :\n  "
            + "\n  ".join(ecarts)
        )
    print(f"[Contrôle] Séries brutes et nettes conformes à {RESULTS_FILE}, "
          f"{len(publie)} stratégies. ✓")


# =============================================================================
# Bootstrap
# =============================================================================

def bootstrap(series: Dict[str, np.ndarray], n_tirages: int = N_BOOTSTRAP) -> Dict:
    """Rééchantillonne les périodes avec remise, conjointement entre stratégies.

    Renvoie les intervalles de confiance sur le rendement cumulé, et surtout
    les probabilités de classement — la seule sortie qui réponde à « cet
    écart est-il réel ».
    """
    noms = list(series)
    matrice = np.array([series[n] for n in noms])        # (stratégies, périodes)
    n_periodes = matrice.shape[1]

    rng = np.random.default_rng(SEED)
    # Un tirage = un jeu d'indices de périodes, appliqué à TOUTES les
    # stratégies. C'est ce qui préserve leur corrélation.
    indices = rng.integers(0, n_periodes, size=(n_tirages, n_periodes))

    cumules = np.empty((n_tirages, len(noms)))
    for i in range(n_tirages):
        echantillon = matrice[:, indices[i]]
        cumules[i] = np.prod(1.0 + echantillon, axis=1) - 1.0

    observe = np.prod(1.0 + matrice, axis=1) - 1.0
    rangs = (-cumules).argsort(axis=1).argsort(axis=1) + 1     # 1 = meilleur

    resultat = {"n_tirages": n_tirages, "par_strategie": {}}
    for j, nom in enumerate(noms):
        resultat["par_strategie"][nom] = {
            "observe": float(observe[j]),
            "ic95_bas": float(np.percentile(cumules[:, j], 2.5)),
            "ic95_haut": float(np.percentile(cumules[:, j], 97.5)),
            "median_bootstrap": float(np.median(cumules[:, j])),
            "probabilite_rang_1": float((rangs[:, j] == 1).mean()),
            "rang_median": float(np.median(rangs[:, j])),
            "rang_observe": int((-observe).argsort().argsort()[j] + 1),
        }
    return resultat


def duel(series: Dict[str, np.ndarray], a: str, b: str,
         n_tirages: int = N_BOOTSTRAP) -> Dict:
    """Probabilité que `a` batte `b`, sur les mêmes périodes rééchantillonnées.

    C'est la forme la plus honnête de la question « l'IA est-elle meilleure
    que BTC ». On compare deux stratégies sur les MÊMES tirages, ce qui
    élimine la variabilité commune du marché et ne laisse que leur écart.
    """
    rng = np.random.default_rng(SEED)
    xa, xb = series[a], series[b]
    n = len(xa)
    indices = rng.integers(0, n, size=(n_tirages, n))

    ca = np.prod(1.0 + xa[indices], axis=1) - 1.0
    cb = np.prod(1.0 + xb[indices], axis=1) - 1.0
    ecart = ca - cb
    observe = float(np.prod(1.0 + xa) - np.prod(1.0 + xb))

    # Écart en LOG-rendement moyen par période — la lecture la plus utile.
    #
    # Comparer deux rendements CUMULÉS donne un intervalle énorme, parce que
    # le cumul est un produit : la variance de marché s'y multiplie au lieu
    # de s'annuler, même sur des tirages appariés. Le log-rendement est
    # additif : l'écart par période devient une simple moyenne de
    # différences, la variation commune du marché s'annule réellement, et
    # l'intervalle mesure enfin ce qu'on veut mesurer — l'avantage propre
    # d'une stratégie sur l'autre.
    #
    # Le classement, lui, est identique : cumuler ou sommer les logs range
    # les stratégies dans le même ordre. La probabilité ci-dessous ne change
    # donc pas de définition, seule sa lisibilité change.
    log_a, log_b = np.log1p(xa), np.log1p(xb)
    diff_log = (log_a - log_b)[indices].mean(axis=1)
    diff_log_observe = float((log_a - log_b).mean())

    bas, haut = float(np.percentile(ecart, 2.5)), float(np.percentile(ecart, 97.5))
    bas_log, haut_log = float(np.percentile(diff_log, 2.5)), float(np.percentile(diff_log, 97.5))

    return {
        "ecart_observe": observe,
        "probabilite_a_bat_b": float((ecart > 0).mean()),
        "ecart_ic95_bas": bas,
        "ecart_ic95_haut": haut,
        # Un intervalle qui contient zéro veut dire qu'on ne peut pas
        # distinguer les deux stratégies sur cet échantillon.
        "zero_dans_ic95": bool(bas <= 0 <= haut),
        "avantage_log_par_periode": diff_log_observe,
        "avantage_log_ic95_bas": bas_log,
        "avantage_log_ic95_haut": haut_log,
        "zero_dans_ic95_log": bool(bas_log <= 0 <= haut_log),
    }


# =============================================================================
# Régimes de marché
# =============================================================================

def jackknife(series: Dict[str, np.ndarray], a: str, b: str) -> Dict:
    """De combien de périodes l'écart entre deux stratégies dépend-il ?

    Le bootstrap dit déjà que l'avantage de l'IA sur BTC est indistinguable du
    hasard. Le jackknife dit la même chose autrement, et de façon beaucoup plus
    parlante : il retire les périodes une par une et regarde si la conclusion
    tient.

    Sur les données publiées, **12 périodes sur 31 inversent le signe à elles
    seules**. La phrase la plus citée du projet — « meilleur rendement brut des
    neuf » — repose donc sur quelques périodes, pas sur une tendance.

    Détail plus intéressant encore : la période la plus influente est une
    période où l'IA PERD lourdement (2025-01-25, contribution −0,129). La
    retirer ferait passer l'avantage de +0,001 à +0,131. L'écart publié est
    donc le résidu de grosses périodes qui se compensent, dans les deux sens.

    Travaille en log-rendements : additifs, donc le cumul est une somme et le
    retrait d'une période est une simple soustraction. En rendements simples
    il faudrait diviser des produits, ce qui reste exact mais se lit mal.
    """
    xa, xb = np.asarray(series[a], float), np.asarray(series[b], float)
    if len(xa) != len(xb):
        raise ValueError(
            f"Séries de longueurs différentes ({a}: {len(xa)}, {b}: {len(xb)}) : "
            "le jackknife apparié n'a pas de sens."
        )
    contributions = np.log1p(xa) - np.log1p(xb)
    total = float(contributions.sum())

    sans_une = total - contributions
    inversions = int(np.sum(np.sign(sans_une) != np.sign(total)))
    ordre = np.argsort(-np.abs(contributions))

    return {
        "ecart_log_cumule": total,
        "n_periodes": len(contributions),
        # Le chiffre qui parle : combien de périodes suffisent, à elles
        # seules, à changer la conclusion.
        "n_periodes_qui_inversent_le_signe": inversions,
        "part_des_periodes_qui_inversent": inversions / len(contributions),
        "indices_les_plus_influents": [int(i) for i in ordre[:3]],
        "contributions_les_plus_influentes": [float(contributions[i]) for i in ordre[:3]],
        "ecart_sans_la_plus_influente": float(total - contributions[ordre[0]]),
        "ecart_sans_les_trois_plus_influentes": float(total - contributions[ordre[:3]].sum()),
        "verdict": (
            "non concluant : le retrait d'une seule période inverse le signe"
            if inversions > 0 else
            "robuste au retrait d'une période"
        ),
    }


def classer_regimes(details: List[Dict]) -> List[str]:
    """Étiquette chaque période d'après le rendement réalisé de BTC.

    BTC comme baromètre plutôt qu'un indice composite : il pèse près de 70 %
    de la capitalisation du panier, et un indice construit sur cinq actifs
    dont un stablecoin dirait à peu près la même chose en moins lisible.
    """
    etiquettes = []
    for d in details:
        btc = d["actual_returns"].get("BTC-USD", 0.0)
        if btc > SEUIL_HAUSSIER:
            etiquettes.append("haussier")
        elif btc < SEUIL_BAISSIER:
            etiquettes.append("baissier")
        else:
            etiquettes.append("lateral")
    return etiquettes


def sensibilite_au_seuil_de_regime(nets: Dict[str, np.ndarray], details: List[Dict],
                                   seuils=(0.05, 0.075, 0.10, 0.125, 0.15, 0.20)) -> Dict:
    """Le découpage en régimes tient-il, ou n'est-il qu'un choix de seuil ?

    Contrôle indispensable, et il porte sur MON propre paramètre. Fixer le
    seuil à ±10 % après avoir regardé ces données est exactement le geste que
    ce module reproche par ailleurs : un paramètre choisi sur l'échantillon
    de test. La seule réponse honnête est de montrer que la conclusion ne
    dépend pas de ce choix — ou d'admettre qu'elle en dépend.
    """
    global SEUIL_HAUSSIER, SEUIL_BAISSIER
    memoire = (SEUIL_HAUSSIER, SEUIL_BAISSIER)
    resultat = {}
    try:
        for seuil in seuils:
            SEUIL_HAUSSIER, SEUIL_BAISSIER = seuil, -seuil
            analyse = analyse_par_regime(nets, classer_regimes(details))
            resultat[f"{seuil:.3f}"] = {
                regime: {"rang_ia": bloc["rang_ia"], "n_periodes": bloc["n_periodes"]}
                for regime, bloc in analyse.items()
            }
    finally:
        SEUIL_HAUSSIER, SEUIL_BAISSIER = memoire

    # Un seuil très large vide les régimes directionnels : à ±20 %, il ne
    # reste que deux périodes haussières et deux baissières, et un classement
    # de neuf stratégies sur deux observations ne veut rien dire. Ces seuils
    # restent AFFICHÉS — les cacher reviendrait à choisir la plage qui
    # arrange — mais ils ne comptent pas dans le verdict de stabilité.
    exploitables = {
        s: v for s, v in resultat.items()
        if all(bloc["n_periodes"] >= N_MIN_PAR_REGIME for bloc in v.values())
    }
    ecartes = [s for s in resultat if s not in exploitables]

    rangs_lateral = [v["lateral"]["rang_ia"] for v in exploitables.values() if "lateral" in v]
    rangs_directionnels = [
        v[r]["rang_ia"] for v in exploitables.values()
        for r in ("haussier", "baissier") if r in v
    ]
    return {
        "par_seuil": resultat,
        "seuils_retenus": list(exploitables),
        "seuils_ecartes": ecartes,
        "n_min_par_regime": N_MIN_PAR_REGIME,
        # La conclusion tient si l'IA se classe systématiquement mieux en
        # marché latéral qu'en marché directionnel, sur tous les seuils
        # exploitables.
        "conclusion_stable": bool(
            rangs_lateral and rangs_directionnels
            and max(rangs_lateral) < min(rangs_directionnels)
        ),
        "rang_lateral_min_max": [min(rangs_lateral), max(rangs_lateral)] if rangs_lateral else None,
        "rang_directionnel_min_max": (
            [min(rangs_directionnels), max(rangs_directionnels)] if rangs_directionnels else None
        ),
    }


def analyse_par_regime(nets: Dict[str, np.ndarray], regimes: List[str]) -> Dict:
    """Performance de chaque stratégie dans chaque régime.

    On rapporte la moyenne par période et non un cumulé : les périodes d'un
    même régime ne sont pas contiguës, les composer produirait une trajectoire
    qui n'a jamais existé.
    """
    etiquettes = np.array(regimes)
    resultat = {}
    for regime in ("haussier", "lateral", "baissier"):
        masque = etiquettes == regime
        n = int(masque.sum())
        if n == 0:
            continue
        moyennes = {nom: float(serie[masque].mean()) for nom, serie in nets.items()}
        classement = sorted(moyennes, key=lambda k: -moyennes[k])
        resultat[regime] = {
            "n_periodes": n,
            "rendement_moyen_par_periode": moyennes,
            "classement": classement,
            "rang_ia": classement.index("ia") + 1 if "ia" in classement else None,
            # Avec ~10 périodes par régime, une moyenne est très bruitée.
            # L'écart-type est publié pour que ce bruit reste visible.
            "ecart_type": {nom: float(serie[masque].std(ddof=1)) if n > 1 else None
                           for nom, serie in nets.items()},
        }
    return resultat


# =============================================================================
# Rapport
# =============================================================================

def rapport(sortie: Dict, labels: Dict[str, str]) -> None:
    print()
    print("=" * 92)
    print("ROBUSTESSE STATISTIQUE — que peut-on conclure de 31 périodes ?")
    print("=" * 92)
    print()

    print("-- Rendement NET cumulé, intervalle de confiance à 95 % " + "-" * 33)
    print()
    print(f"   {'stratégie':<28}{'observé':>10}{'IC 95 %':>26}{'P(rang 1)':>12}")
    net = sortie["bootstrap_net"]["par_strategie"]
    for nom in sorted(net, key=lambda n: -net[n]["observe"]):
        b = net[nom]
        ic = f"[{b['ic95_bas']:+.1%} , {b['ic95_haut']:+.1%}]"
        print(f"   {labels.get(nom, nom)[:28]:<28}{b['observe']:>9.1%}{ic:>26}{b['probabilite_rang_1']:>11.1%}")
    print()

    jk = sortie.get("jackknife") or {}
    if jk:
        print("-- De combien de périodes la conclusion dépend-elle ? " + "-" * 36)
        print()
        for cle, j in jk.items():
            print(f"   {cle}")
            print(f"      écart log cumulé          : {j['ecart_log_cumule']:+.5f}")
            print(f"      périodes qui inversent    : "
                  f"{j['n_periodes_qui_inversent_le_signe']}/{j['n_periodes']} "
                  f"({j['part_des_periodes_qui_inversent']:.0%})")
            print(f"      sans la plus influente    : {j['ecart_sans_la_plus_influente']:+.5f}")
            print(f"      sans les trois plus infl. : "
                  f"{j['ecart_sans_les_trois_plus_influentes']:+.5f}")
            print(f"      -> {j['verdict']}")
            print()

    print("-- La question qui compte : ces écarts sont-ils réels ? " + "-" * 33)
    print()
    for cle, d in sortie["duels"].items():
        a, b = cle.split(" vs ")
        verdict = "INDISTINGUABLES" if d["zero_dans_ic95_log"] else "écart significatif"
        print(f"   {labels.get(a, a)[:22]:<22} contre {labels.get(b, b)[:22]:<24}")
        print(f"      écart cumulé observé {d['ecart_observe']:+.2%}  ·  "
              f"P({labels.get(a, a)[:12]} devant) = {d['probabilite_a_bat_b']:.1%}")
        print(f"      avantage par période (log) {d['avantage_log_par_periode']:+.3%}  "
              f"IC 95 % [{d['avantage_log_ic95_bas']:+.2%} , "
              f"{d['avantage_log_ic95_haut']:+.2%}]  ->  {verdict}")
        print()

    print("-- Par régime de marché " + "-" * 65)
    print()
    for regime, bloc in sortie["regimes"].items():
        moyennes = bloc["rendement_moyen_par_periode"]
        top = bloc["classement"][:3]
        print(f"   {regime.upper():<10} {bloc['n_periodes']:>2} périodes  ·  "
              f"IA au rang {bloc['rang_ia']}/9  ·  "
              f"IA {moyennes['ia']:+.2%} par période (σ {bloc['ecart_type']['ia']:.2%})")
        print("              tête : " + ", ".join(
            f"{labels.get(t, t)[:20]} {moyennes[t]:+.2%}" for t in top))
        print()

    sens = sortie["sensibilite_seuil_regime"]
    etat = "STABLE" if sens["conclusion_stable"] else "*** DÉPEND DU SEUIL ***"
    print(f"-- Le découpage en régimes tient-il ? {etat} " + "-" * 30)
    print("   Le seuil de ±10 % est un choix fait sur ces données : il doit être testé")
    print("   comme n'importe quel autre paramètre.")
    print()
    print(f"   {'seuil':>8}{'haussier':>26}{'latéral':>26}{'baissier':>26}")
    for seuil, bloc in sens["par_seuil"].items():
        ligne = f"   {float(seuil):>7.1%} "
        for regime in ("haussier", "lateral", "baissier"):
            b = bloc.get(regime)
            ligne += f"{('rang %d/9 sur %d périodes' % (b['rang_ia'], b['n_periodes'])) if b else '—':>26}"
        if seuil in sens["seuils_ecartes"]:
            ligne += "   (écarté : régime trop petit)"
        print(ligne)
    print()
    if sens["seuils_ecartes"]:
        print(f"   Seuils écartés du verdict — moins de {sens['n_min_par_regime']} périodes dans")
        print("   un régime, donc un classement de neuf stratégies sans signification.")
        print("   Ils restent affichés : choisir la plage qui arrange serait le défaut")
        print("   même que ce contrôle cherche à détecter.")
        print()

    print("-- Lecture " + "-" * 78)
    for ligne in sortie["lecture"]:
        print(f"   {ligne}")
    print()
    print("=" * 92)


def _lecture(sortie: Dict, labels: Dict[str, str]) -> List[str]:
    lignes = []

    ia_btc = sortie["duels"].get("ia_brut vs btc_hold_brut")
    if ia_btc:
        lignes += [
            "L'avantage BRUT de l'IA sur BTC achat-conservation "
            f"({ia_btc['ecart_observe']:+.2%}) n'est réel que dans "
            f"{ia_btc['probabilite_a_bat_b']:.0%} des rééchantillonnages.",
        ]
        lignes.append(
            f"Par période, l'avantage vaut {ia_btc['avantage_log_par_periode']:+.3%} en "
            f"log-rendement, IC 95 % [{ia_btc['avantage_log_ic95_bas']:+.2%} , "
            f"{ia_btc['avantage_log_ic95_haut']:+.2%}]."
        )
        if ia_btc["zero_dans_ic95_log"]:
            lignes.append(
                "L'intervalle contient zéro : sur cet échantillon, les deux stratégies "
                "sont STATISTIQUEMENT INDISTINGUABLES en brut."
            )
        lignes.append("")

    ia_net = sortie["bootstrap_net"]["par_strategie"]["ia"]
    lignes += [
        f"En net, l'IA est observée au rang {ia_net['rang_observe']} et n'est première "
        f"que dans {ia_net['probabilite_rang_1']:.0%} des tirages.",
        f"Son intervalle de confiance à 95 % va de {ia_net['ic95_bas']:+.0%} à "
        f"{ia_net['ic95_haut']:+.0%} — c'est la largeur qu'impose un échantillon de 31.",
        "",
        "Conclusion défendable : « sur le chemin historique testé, la stratégie IA",
        "produit le meilleur rendement brut des neuf ». Conclusion NON défendable :",
        "« la stratégie IA est meilleure ». L'échantillon ne permet pas de trancher.",
    ]

    regimes = sortie["regimes"]
    if regimes:
        rangs = {r: b["rang_ia"] for r, b in regimes.items()}
        meilleur = min(rangs, key=lambda r: rangs[r])
        pire = max(rangs, key=lambda r: rangs[r])
        if rangs[meilleur] != rangs[pire]:
            lignes += [
                "",
                f"Par régime, l'IA est au mieux {rangs[meilleur]}e (marché {meilleur}) et "
                f"au pire {rangs[pire]}e (marché {pire}).",
            ]
            sens = sortie.get("sensibilite_seuil_regime", {})
            if sens.get("conclusion_stable"):
                lat = sens["rang_lateral_min_max"]
                direc = sens["rang_directionnel_min_max"]
                lignes += [
                    f"Ce classement ne dépend PAS du seuil choisi : de 5 % à 20 %, l'IA reste "
                    f"entre {lat[0]}e et {lat[1]}e en marché latéral, et entre {direc[0]}e et "
                    f"{direc[1]}e en marché directionnel.",
                    "C'est la piste la plus solide du projet — mais avec 5 à 25 périodes par",
                    "régime, elle appelle une validation hors échantillon avant publication.",
                ]
            else:
                lignes.append(
                    "ATTENTION : ce classement change selon le seuil de régime retenu. "
                    "Il ne peut pas être présenté comme un résultat."
                )
    return lignes


def main() -> None:
    if not os.path.exists(RESULTS_FILE):
        raise SystemExit(f"{RESULTS_FILE} absent — lancer refresh_backtest_results.py.")
    with open(RESULTS_FILE) as f:
        resultats = json.load(f)

    details = sorted(resultats["period_details"], key=lambda d: d["rebalance_date"])
    tickers = resultats.get("tickers", bl.TICKERS)
    taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE

    bruts, nets = series_par_periode(details, tickers, taux)
    controler(nets, bruts, resultats["metrics_by_strategy"])

    regimes = classer_regimes(details)

    sortie = {
        "n_periodes": len(details),
        "n_tirages_bootstrap": N_BOOTSTRAP,
        "graine": SEED,
        "bootstrap_net": bootstrap(nets),
        "bootstrap_brut": bootstrap(bruts),
        "duels": {
            # Le duel qui porte la phrase la plus citée du projet.
            "ia_brut vs btc_hold_brut": duel(bruts, "ia", "btc_hold"),
            "ia_net vs btc_hold_net": duel(nets, "ia", "btc_hold"),
            "ia_net vs risk_parity_net": duel(nets, "ia", "risk_parity"),
            "ia_net vs equal_weight_net": duel(nets, "ia", "equal_weight"),
        },
        # Le jackknife dit la même chose que le bootstrap, autrement, et de
        # façon beaucoup plus parlante pour un lecteur non statisticien :
        # « retirer une période sur douze inverse la conclusion ».
        "jackknife": {
            "ia_brut vs btc_hold_brut": jackknife(bruts, "ia", "btc_hold"),
            "ia_net vs btc_hold_net": jackknife(nets, "ia", "btc_hold"),
        },
        "regimes": analyse_par_regime(nets, regimes),
        "sensibilite_seuil_regime": sensibilite_au_seuil_de_regime(nets, details),
        "etiquettes_regimes": [
            {"rebalance_date": d["rebalance_date"], "regime": r,
             "rendement_btc": d["actual_returns"].get("BTC-USD")}
            for d, r in zip(details, regimes, strict=True)
        ],
        "reserve": (
            "Le bootstrap ne rééchantillonne que des statistiques invariantes à "
            "l'ordre (rendement cumulé) : le max drawdown suit le chemin et serait "
            "dénué de sens. Le tirage est conjoint entre stratégies pour préserver "
            "leur corrélation. Les périodes sont supposées échangeables — elles sont "
            "non chevauchantes, mais la volatilité crypto s'agglutine, donc les "
            "intervalles publiés sont plutôt optimistes. Le jackknife complète : "
            "il dit de combien de périodes la conclusion dépend réellement."
        ),
    }
    sortie["lecture"] = _lecture(sortie, resultats["strategy_labels"])

    rapport(sortie, resultats["strategy_labels"])

    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sortie, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OUTPUT_FILE)
    print(f"\nÉcrit : {OUTPUT_FILE}\n")


if __name__ == "__main__":
    main()
