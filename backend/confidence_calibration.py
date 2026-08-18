#!/usr/bin/env python3
"""Calibration de la confiance des vues IA — la confiance annoncée prédit-elle
l'erreur réellement commise ?

Le projet repose sur un principe : « la confiance se mesure, elle ne se demande
pas ». Elle vient de la dispersion de N réponses à la même question, jamais
d'une auto-évaluation du modèle, et c'est elle qui pondère les vues dans
Black-Litterman — une vue peu fiable pèse moins dans l'allocation.

Ce pilier n'a jamais été vérifié : rien ne dit qu'une dispersion faible
corresponde à une prédiction juste. Un modèle peut être stablement faux.
C'est ce que ce script teste, sur les 31 périodes de la campagne v2 (la
première à stocker les confiances).

Analyse purement arithmétique : aucun appel de modèle, aucun accès réseau.
Tout vient de `backtest_progress.json` et `backtest_results.json`.

Usage : python3 -m backend.confidence_calibration
"""

from __future__ import annotations

import json
import math
import os
import random
from typing import Dict, List

import numpy as np
from scipy import stats

PROGRESS_FILE = "backtest_progress.json"
RESULTS_FILE = "backtest_results.json"
OUTPUT_FILE = "confidence_calibration.json"

# USDT est un stablecoin : sa vue est toujours ~0, son rendement réalisé
# aussi, et sa dispersion quasi nulle donne une confiance proche de 1. Il
# fabriquerait à lui seul une corrélation « confiance haute = erreur faible »
# qui ne dit rien du pouvoir prédictif du modèle sur les actifs risqués.
# Toute conclusion est donc rapportée deux fois : avec et sans lui.
STABLECOIN = "USDT-USD"

# Nombre de rééchantillonnages du test de permutation. Coût négligeable ici
# (155 observations), et 10 000 suffit pour un p-value au millième près.
N_PERMUTATIONS = 10_000

# Graine fixe : le test doit donner le même p-value d'une exécution à l'autre,
# sinon un chiffre cité dans le rapport devient irreproductible.
SEED = 20260803


class DonneesIncoherentes(RuntimeError):
    """Les deux fichiers ne décrivent pas la même campagne."""


def charger_observations() -> List[Dict]:
    """Croise progression et résultats pour produire une observation par
    couple (période, actif).

    Les confiances ne vivent que dans la progression ; les rendements
    réellement réalisés ne vivent que dans les résultats. Le croisement se
    fait sur la date de rebalancement, et les vues — présentes des deux côtés —
    servent de contrôle : si elles divergent, les deux fichiers viennent de
    campagnes différentes et l'analyse serait un mélange v1/v2.
    """
    for chemin in (PROGRESS_FILE, RESULTS_FILE):
        if not os.path.exists(chemin):
            raise FileNotFoundError(
                f"{chemin} est absent — lancer refresh_backtest_results.py d'abord."
            )

    with open(PROGRESS_FILE) as f:
        progression = json.load(f)
    with open(RESULTS_FILE) as f:
        resultats = json.load(f)
    details = {d["rebalance_date"]: d for d in resultats["period_details"]}

    observations: List[Dict] = []
    for periode in progression:
        date = periode["rebalance_date"]

        if "ai_confidences" not in periode:
            raise DonneesIncoherentes(
                f"Période {date} sans ai_confidences : c'est la signature de la "
                "campagne v1. La calibration exige v2 (voir README.md)."
            )
        if date not in details:
            raise DonneesIncoherentes(
                f"Période {date} présente dans {PROGRESS_FILE} mais absente de "
                f"{RESULTS_FILE} — les deux fichiers sont désynchronisés."
            )

        detail = details[date]
        for actif, confiance in periode["ai_confidences"].items():
            vue = periode["ai_views"][actif]

            # Contrôle de cohérence : la même vue doit figurer des deux côtés.
            vue_resultats = detail["ai_views"][actif]
            if not math.isclose(vue, vue_resultats, rel_tol=1e-9, abs_tol=1e-12):
                raise DonneesIncoherentes(
                    f"{date} / {actif} : vue {vue} dans {PROGRESS_FILE} mais "
                    f"{vue_resultats} dans {RESULTS_FILE}. Campagnes mélangées."
                )

            reel = detail["actual_returns"][actif]
            naive = detail["naive_views"][actif]

            observations.append(
                {
                    "date": date,
                    "actif": actif,
                    "confiance": confiance,
                    "vue": vue,
                    "reel": reel,
                    "naive": naive,
                    "erreur": abs(vue - reel),
                    "erreur_naive": abs(naive - reel),
                    # Une direction n'a de sens que si le mouvement réel est
                    # non nul ; on garde le signe brut, le filtrage se fait
                    # au moment de l'agrégation.
                    "direction_ok": (vue > 0) == (reel > 0),
                }
            )

    if not observations:
        raise DonneesIncoherentes("Aucune observation collectée.")
    return observations


def correlations(confiances: np.ndarray, erreurs: np.ndarray) -> Dict:
    """Corrélations confiance ↔ erreur absolue.

    Une confiance calibrée donne une corrélation NÉGATIVE : plus le modèle est
    sûr, moins il se trompe. Spearman est le juge principal — il ne suppose
    aucune forme de relation, alors que Pearson supposerait une droite, ce que
    la formule 1/(1+5·dispersion) rend improbable.
    """
    pearson = stats.pearsonr(confiances, erreurs)
    spearman = stats.spearmanr(confiances, erreurs)
    return {
        "n": int(len(confiances)),
        "pearson_r": float(pearson.statistic),
        "pearson_p": float(pearson.pvalue),
        "spearman_rho": float(spearman.statistic),
        "spearman_p": float(spearman.pvalue),
    }


def buckets_par_confiance(observations: List[Dict], n_buckets: int = 3) -> List[Dict]:
    """Découpe l'échantillon en tranches de confiance croissante.

    C'est la lecture la plus parlante : si la confiance informe, l'erreur
    moyenne doit décroître d'une tranche à la suivante. Les bornes sont des
    quantiles empiriques et non des seuils ronds — la confiance n'est pas
    uniformément distribuée, des bornes fixes donneraient des tranches vides.
    """
    tries = sorted(observations, key=lambda o: o["confiance"])
    taille = len(tries)
    resultat = []
    for i in range(n_buckets):
        debut = (i * taille) // n_buckets
        fin = ((i + 1) * taille) // n_buckets
        tranche = tries[debut:fin]
        if not tranche:
            continue
        erreurs = [o["erreur"] for o in tranche]
        erreurs_naive = [o["erreur_naive"] for o in tranche]
        # La direction ne se juge que sur des mouvements réels non nuls.
        directionnels = [o for o in tranche if o["reel"] != 0]
        resultat.append(
            {
                "tranche": i + 1,
                "n": len(tranche),
                "confiance_min": tranche[0]["confiance"],
                "confiance_max": tranche[-1]["confiance"],
                "confiance_moyenne": float(np.mean([o["confiance"] for o in tranche])),
                "mae": float(np.mean(erreurs)),
                "mae_naive": float(np.mean(erreurs_naive)),
                # Ce que l'IA fait gagner par rapport à une extrapolation de
                # tendance, dans cette tranche de confiance. Une confiance
                # utile devrait faire croître cet avantage.
                "avantage_naive": float(np.mean(erreurs_naive) - np.mean(erreurs)),
                "direction_correcte": (
                    float(np.mean([o["direction_ok"] for o in directionnels]))
                    if directionnels
                    else None
                ),
            }
        )
    return resultat


def test_permutation(observations: List[Dict]) -> Dict:
    """Le test qui compte : la confiance porte-t-elle une information de TIMING ?

    Une corrélation brute sur l'échantillon groupé est trompeuse. Les cinq
    actifs n'ont ni la même volatilité ni la même confiance moyenne : USDT est
    calme et sûr, SOL est agité et incertain. Une corrélation négative peut
    donc n'être qu'un effet d'actif — « les actifs calmes sont plus prévisibles »
    — sans qu'aucune confiance ne prédise jamais quoi que ce soit dans le temps.

    D'où la permutation À L'INTÉRIEUR de chaque actif : on rebat les confiances
    d'un même actif entre ses 31 périodes. Cela conserve exactement la
    distribution des confiances et l'échelle d'erreur de chaque actif, et ne
    détruit qu'une chose — le lien entre la confiance d'une période donnée et
    l'erreur de CETTE période. Si la corrélation observée survit à cette
    comparaison, la confiance sait effectivement dire « aujourd'hui je suis
    plus fiable que d'habitude ».
    """
    rng = random.Random(SEED)

    par_actif: Dict[str, List[Dict]] = {}
    for o in observations:
        par_actif.setdefault(o["actif"], []).append(o)

    def rho_global(assignations: Dict[str, List[float]]) -> float:
        conf, err = [], []
        for actif, groupe in par_actif.items():
            conf.extend(assignations[actif])
            err.extend(o["erreur"] for o in groupe)
        return float(stats.spearmanr(conf, err).statistic)

    observees = {a: [o["confiance"] for o in g] for a, g in par_actif.items()}
    rho_observe = rho_global(observees)

    tirages = []
    for _ in range(N_PERMUTATIONS):
        melangees = {}
        for actif, groupe in par_actif.items():
            c = [o["confiance"] for o in groupe]
            rng.shuffle(c)
            melangees[actif] = c
        tirages.append(rho_global(melangees))

    tirages_arr = np.array(tirages)
    # Test unilatéral : l'hypothèse à battre est « la confiance réduit
    # l'erreur », soit un rho plus négatif que le hasard.
    p_value = float((tirages_arr <= rho_observe).sum() + 1) / (N_PERMUTATIONS + 1)

    return {
        "rho_observe": rho_observe,
        "rho_null_moyen": float(tirages_arr.mean()),
        "rho_null_ecart_type": float(tirages_arr.std()),
        "p_value_unilateral": p_value,
        "n_permutations": N_PERMUTATIONS,
    }


def analyse_par_actif(observations: List[Dict]) -> Dict[str, Dict]:
    """Corrélation calculée actif par actif, sur ses 31 périodes.

    C'est la lecture la plus propre : à l'intérieur d'un actif, l'échelle
    d'erreur est homogène, donc une corrélation négative ne peut pas être un
    artefact de composition. En contrepartie l'échantillon tombe à 31 points,
    ce qui laisse peu de puissance statistique — un rho non significatif ici
    ne prouve rien, il ne conclut pas.
    """
    par_actif: Dict[str, List[Dict]] = {}
    for o in observations:
        par_actif.setdefault(o["actif"], []).append(o)

    resultat = {}
    for actif, groupe in sorted(par_actif.items()):
        conf = np.array([o["confiance"] for o in groupe])
        err = np.array([o["erreur"] for o in groupe])
        # Un actif dont la confiance ne varie jamais n'a pas de corrélation
        # définie (Spearman diviserait par zéro).
        if float(conf.std()) == 0.0:
            resultat[actif] = {
                "n": len(groupe),
                "confiance_moyenne": float(conf.mean()),
                "mae": float(err.mean()),
                "spearman_rho": None,
                "spearman_p": None,
                "note": "confiance constante — corrélation indéfinie",
            }
            continue
        sp = stats.spearmanr(conf, err)
        resultat[actif] = {
            "n": len(groupe),
            "confiance_moyenne": float(conf.mean()),
            "confiance_ecart_type": float(conf.std()),
            "mae": float(err.mean()),
            "mae_naive": float(np.mean([o["erreur_naive"] for o in groupe])),
            "spearman_rho": float(sp.statistic),
            "spearman_p": float(sp.pvalue),
        }
    return resultat


def confusion_confiance_volatilite(observations: List[Dict]) -> Dict:
    """La confiance mesure-t-elle la fiabilité, ou seulement le calme ?

    Contrôle indispensable : si la confiance ne fait que suivre l'amplitude du
    mouvement attendu, elle est redondante avec une simple mesure de
    volatilité et n'apporte rien que le prior de Black-Litterman ne sache déjà.
    On regarde donc sa corrélation avec |vue| — l'audace de la prédiction —
    et avec |réel| — l'agitation effectivement survenue.
    """
    conf = np.array([o["confiance"] for o in observations])
    ampleur_vue = np.array([abs(o["vue"]) for o in observations])
    ampleur_reelle = np.array([abs(o["reel"]) for o in observations])
    return {
        "vs_ampleur_vue": {
            "spearman_rho": float(stats.spearmanr(conf, ampleur_vue).statistic),
            "spearman_p": float(stats.spearmanr(conf, ampleur_vue).pvalue),
        },
        "vs_ampleur_reelle": {
            "spearman_rho": float(stats.spearmanr(conf, ampleur_reelle).statistic),
            "spearman_p": float(stats.spearmanr(conf, ampleur_reelle).pvalue),
        },
    }


def _correlation_partielle_rangs(a, b, controle) -> tuple:
    """Corrélation de rangs entre a et b, une fois retiré ce que `controle`
    explique déjà de chacun.

    On travaille sur les rangs plutôt que sur les valeurs pour rester cohérent
    avec Spearman : les erreurs de prédiction crypto ont des queues épaisses,
    et une corrélation partielle de Pearson sur valeurs brutes serait dictée
    par deux ou trois périodes extrêmes.
    """
    ra, rb, rc = stats.rankdata(a), stats.rankdata(b), stats.rankdata(controle)
    residu_a = ra - np.polyval(np.polyfit(rc, ra, 1), rc)
    residu_b = rb - np.polyval(np.polyfit(rc, rb, 1), rc)
    resultat = stats.pearsonr(residu_a, residu_b)
    return float(resultat.statistic), float(resultat.pvalue)


def information_residuelle(observations: List[Dict]) -> Dict:
    """LE test décisif : la confiance sait-elle quelque chose que l'audace de
    la vue ne dit pas déjà ?

    Il existe un chemin purement mécanique par lequel une confiance élevée
    s'accompagne d'une erreur faible, sans la moindre compétence prédictive :
    la formule 1/(1+5·dispersion) récompense les réponses resserrées, or un
    modèle qui prédit « à peu près rien » produit des réponses resserrées ET
    une erreur faible dès que le marché ne bouge pas beaucoup. Prudence et
    justesse deviennent indiscernables.

    Pour les séparer, on neutralise |vue| — l'ampleur annoncée — et on regarde
    ce qu'il reste du lien confiance ↔ erreur. S'il ne reste rien, la
    confiance ne mesure pas la fiabilité : elle mesure la timidité.
    """
    conf = np.array([o["confiance"] for o in observations])
    err = np.array([o["erreur"] for o in observations])
    ampleur_vue = np.array([abs(o["vue"]) for o in observations])
    ampleur_reelle = np.array([abs(o["reel"]) for o in observations])

    rho_ampleur = stats.spearmanr(ampleur_vue, err)
    rho_brut = stats.spearmanr(conf, err)
    rho_sans_vue, p_sans_vue = _correlation_partielle_rangs(conf, err, ampleur_vue)
    rho_sans_reel, p_sans_reel = _correlation_partielle_rangs(conf, err, ampleur_reelle)

    return {
        "ampleur_vue_vs_erreur": {
            "spearman_rho": float(rho_ampleur.statistic),
            "spearman_p": float(rho_ampleur.pvalue),
        },
        "confiance_vs_erreur_brut": {
            "spearman_rho": float(rho_brut.statistic),
            "spearman_p": float(rho_brut.pvalue),
        },
        "confiance_vs_erreur_hors_ampleur_vue": {
            "rho_partiel": rho_sans_vue,
            "p": p_sans_vue,
        },
        "confiance_vs_erreur_hors_ampleur_reelle": {
            "rho_partiel": rho_sans_reel,
            "p": p_sans_reel,
        },
    }


def pct(x: float) -> str:
    """Les erreurs se lisent en points de pourcentage, comme dans le rapport."""
    return f"{100 * x:.2f}"


def rapport(resultat: Dict) -> None:
    """Impression lisible — c'est ce texte qui sera relu, pas le JSON."""
    g, s = resultat["global"], resultat["hors_stablecoin"]

    print()
    print("=" * 74)
    print("CALIBRATION DE LA CONFIANCE — campagne v2, 31 périodes × 5 actifs")
    print("=" * 74)
    print()
    print(f"  {resultat['n_observations']} observations · "
          f"MAE globale {pct(resultat['mae_globale'])} pts · "
          f"naïve {pct(resultat['mae_naive_globale'])} pts")
    print()

    print("-- Corrélation confiance ↔ erreur absolue " + "-" * 31)
    print("   (négative = calibrée : plus sûr, moins d'erreur)")
    print()
    for titre, bloc in (("Tous actifs", g), ("Hors USDT", s)):
        print(f"   {titre:<14} n={bloc['n']:>3}   "
              f"Spearman ρ = {bloc['spearman_rho']:+.3f} (p = {bloc['spearman_p']:.3f})   "
              f"Pearson r = {bloc['pearson_r']:+.3f}")
    print()

    print("-- Erreur par tranche de confiance (hors USDT) " + "-" * 26)
    print()
    print(f"   {'tranche':<9}{'n':>4}  {'confiance':>18}   {'MAE':>8}   "
          f"{'MAE naïve':>10}   {'avantage':>9}   {'direction':>9}")
    for b in resultat["buckets_hors_stablecoin"]:
        plage = f"{b['confiance_min']:.2f}–{b['confiance_max']:.2f}"
        direction = (f"{100 * b['direction_correcte']:.1f} %"
                     if b["direction_correcte"] is not None else "n/a")
        avantage = f"{100 * b['avantage_naive']:+.2f} pts"
        print(f"   {b['tranche']:<9}{b['n']:>4}  {plage:>18}   "
              f"{pct(b['mae']):>6} pts   {pct(b['mae_naive']):>8} pts   "
              f"{avantage:>9}   {direction:>9}")
    print()

    print("-- Test de permutation (confiances rebattues dans chaque actif) " + "-" * 9)
    print("   Détruit le lien confiance↔période en gardant l'effet d'actif.")
    print()
    p = resultat["permutation"]
    print(f"   ρ observé      {p['rho_observe']:+.4f}")
    print(f"   ρ sous H0      {p['rho_null_moyen']:+.4f} ± {p['rho_null_ecart_type']:.4f}")
    print(f"   p-value        {p['p_value_unilateral']:.4f} "
          f"({p['n_permutations']} permutations, unilatéral)")
    print()

    print("-- Actif par actif (31 points chacun) " + "-" * 35)
    print()
    print(f"   {'actif':<10}{'confiance':>11}{'σ conf':>9}{'MAE':>10}"
          f"{'MAE naïve':>12}{'ρ':>9}{'p':>8}")
    for actif, a in resultat["par_actif"].items():
        rho = f"{a['spearman_rho']:+.3f}" if a.get("spearman_rho") is not None else "n/a"
        pv = f"{a['spearman_p']:.3f}" if a.get("spearman_p") is not None else "n/a"
        sigma = f"{a.get('confiance_ecart_type', 0):.3f}"
        naive = pct(a["mae_naive"]) + " pts" if "mae_naive" in a else "n/a"
        print(f"   {actif:<10}{a['confiance_moyenne']:>11.3f}{sigma:>9}"
              f"{pct(a['mae']) + ' pts':>10}{naive:>12}{rho:>9}{pv:>8}")
    print()

    print("-- Contrôles de confusion (hors USDT) " + "-" * 35)
    c = resultat["confusion"]
    print(f"   confiance ↔ |vue|   ρ = {c['vs_ampleur_vue']['spearman_rho']:+.3f} "
          f"(p = {c['vs_ampleur_vue']['spearman_p']:.3f})")
    print(f"   confiance ↔ |réel|  ρ = {c['vs_ampleur_reelle']['spearman_rho']:+.3f} "
          f"(p = {c['vs_ampleur_reelle']['spearman_p']:.3f})")
    print()

    print("-- Test décisif : reste-t-il de l'information ? " + "-" * 25)
    print("   La confiance sait-elle quoi que ce soit que |vue| ne dise déjà ?")
    print()
    i = resultat["information_residuelle"]
    print(f"   |vue| ↔ erreur                    ρ = "
          f"{i['ampleur_vue_vs_erreur']['spearman_rho']:+.3f} "
          f"(p = {i['ampleur_vue_vs_erreur']['spearman_p']:.4f})")
    print(f"   confiance ↔ erreur, brut          ρ = "
          f"{i['confiance_vs_erreur_brut']['spearman_rho']:+.3f} "
          f"(p = {i['confiance_vs_erreur_brut']['spearman_p']:.4f})")
    print(f"   confiance ↔ erreur, hors |vue|    ρ = "
          f"{i['confiance_vs_erreur_hors_ampleur_vue']['rho_partiel']:+.3f} "
          f"(p = {i['confiance_vs_erreur_hors_ampleur_vue']['p']:.4f})")
    print(f"   confiance ↔ erreur, hors |réel|   ρ = "
          f"{i['confiance_vs_erreur_hors_ampleur_reelle']['rho_partiel']:+.3f} "
          f"(p = {i['confiance_vs_erreur_hors_ampleur_reelle']['p']:.4f})")
    print()
    print("=" * 74)


def main() -> None:
    observations = charger_observations()
    hors_stable = [o for o in observations if o["actif"] != STABLECOIN]

    conf_tous = np.array([o["confiance"] for o in observations])
    err_tous = np.array([o["erreur"] for o in observations])
    conf_hs = np.array([o["confiance"] for o in hors_stable])
    err_hs = np.array([o["erreur"] for o in hors_stable])

    resultat = {
        "campagne": "v2 (horizon corrigé)",
        "n_periodes": len({o["date"] for o in observations}),
        "n_observations": len(observations),
        "mae_globale": float(err_tous.mean()),
        "mae_naive_globale": float(np.mean([o["erreur_naive"] for o in observations])),
        "global": correlations(conf_tous, err_tous),
        "hors_stablecoin": correlations(conf_hs, err_hs),
        "buckets_tous": buckets_par_confiance(observations),
        "buckets_hors_stablecoin": buckets_par_confiance(hors_stable),
        # La permutation tourne hors stablecoin : inclure USDT ajouterait un
        # actif dont la confiance est quasi constante, ce qui ne fait
        # qu'ajouter du bruit au test sans rien lui apprendre.
        "permutation": test_permutation(hors_stable),
        "par_actif": analyse_par_actif(observations),
        "confusion": confusion_confiance_volatilite(hors_stable),
        "information_residuelle": information_residuelle(hors_stable),
        "observations": observations,
    }

    rapport(resultat)

    # Écriture atomique, comme partout ailleurs dans le projet : un fichier
    # lu par l'API ne doit jamais être surpris à moitié écrit.
    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(resultat, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OUTPUT_FILE)
    print(f"\nÉcrit : {OUTPUT_FILE}\n")


if __name__ == "__main__":
    main()
