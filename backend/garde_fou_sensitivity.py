#!/usr/bin/env python3
"""Que coûtent les bornes du garde-fou, et le 45 % est-il un point choisi ?

**Expérience 19**, préenregistrée dans
`experiments/preenregistrements/19-bornes-du-garde-fou.md`. Elle traite la
**priorité n°5** de la revue externe — la dernière restée ouverte — et l'entrée
**C-5** de l'audit des hypothèses, classée en rouge :

> *« `poids_max_par_actif = 45 %` — non sourcé, et la stratégie publiée le
> viole 27 fois sur 31. »*

Deux questions, et elles n'ont rien à voir l'une avec l'autre :

- **Q1, quantitative** : que coûte le garde-fou sur le chemin historique
  publié, et la valeur 45 % occupe-t-elle une position particulière sur la
  courbe ? Un plafond qui se trouverait être un maximum local aurait l'air
  réglé *sur ces données* — c'est l'accusation qu'il faut pouvoir écarter, ou
  reconnaître.
- **Q2, structurelle** : existe-t-il une allocation que `enforce` laisse
  sortir en violant encore les bornes du profil qu'il applique ? C'est la
  moitié « produit » de la priorité, et elle ne se tranche pas en relisant le
  code : le verdict d'après correction est déjà calculé, il suffit de le
  regarder — sur les 31 périodes ET sur un balayage exhaustif du simplexe.

Tout est **hors ligne**. Deux faits le permettent : `period_details` porte les
rendements réalisés par actif, et `enforce` accepte `prices=None`.

⚠️ **Limite déclarée d'avance, et elle borne toute lecture de ce fichier** :
sans prix, seules les contraintes STRUCTURELLES s'appliquent (plafond par
actif, plafond et plancher de refuge, nombre effectif d'actifs). La volatilité
annualisée et le pire scénario de stress exigent une fenêtre de cotations. Ce
qui est mesuré ici est donc un garde-fou **partiel** ; le vrai est au moins
aussi contraignant.

⚠️ **Ce module ne modifie AUCUNE borne.** Changer `poids_max_par_actif` après
avoir vu la courbe serait l'« observation → adaptation → observation » que la
revue interdit. Il lit, il mesure, il écrit son propre JSON.

    python3 -m backend.garde_fou_sensitivity              # la mesure complète
    python3 -m backend.garde_fou_sensitivity --coherence  # Q2 seule, rapide
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import ablation_agents as ablation
from . import black_litterman as bl
from . import chemins
from . import risk_guard as rg

RESULTS_FILE = chemins.chemin("backtest_results.json")
OUTPUT_FILE = chemins.chemin("garde_fou_sensitivity.json")

# La comptabilité doit retrouver les chiffres publiés au flottant près : c'est
# la même barre que le harnais d'ablation, et pour la même raison.
TOLERANCE = 1e-9

# 0,20 est le plancher utile : sous quatre actifs risqués à 20 % plus un refuge
# plafonné, la somme ne peut plus atteindre 1 et le plafond cesse d'être une
# borne pour devenir une contradiction. 1,00 est le témoin « garde-fou
# structurel désactivé » — il doit rendre exactement les chiffres publiés.
PLAFONDS = [round(0.20 + 0.05 * i, 2) for i in range(17)]

# Pas du balayage exhaustif du simplexe pour Q2. 0,05 sur cinq actifs donne
# 10 626 allocations — assez fin pour visiter tous les coins (un actif à 100 %,
# deux à 50 %, …), assez grossier pour tenir en quelques secondes.
PAS_DU_SIMPLEXE = 0.05


class ModeleDivergent(RuntimeError):
    """La comptabilité ne reproduit pas les chiffres publiés."""


# =============================================================================
# Les entrées
# =============================================================================

def _charger(chemin: str, quoi: str) -> object:
    if not os.path.exists(chemin):
        raise FileNotFoundError(f"{quoi} est introuvable : {chemin}")
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def entrees() -> Tuple[List[Dict], List[str], Dict, float]:
    """Les périodes publiées, l'univers, les métriques de référence, le barème.

    Le barème vient du moteur (`bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE`) et
    jamais d'une constante recopiée : le projet a déjà payé un 0,0015 écrit en
    dur dans l'API, qui aurait divergé au premier ajustement.
    """
    resultats = _charger(RESULTS_FILE, "Les résultats publiés")
    return (
        resultats["period_details"],
        list(resultats["tickers"]),
        resultats["metrics_by_strategy"]["ia"],
        bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE,
    )


def poids_publies(details: List[Dict], tickers: List[str]) -> List[Dict[str, float]]:
    """Les poids de la stratégie `ia`, période par période — le point de départ.

    C'est bien la sortie BRUTE de l'optimiseur : le backtest ne passe pas par
    le garde-fou, qui vit dans la couche produit. Toute la contradiction que
    cette expérience mesure tient dans cette phrase.
    """
    return [{t: float(d["weights"]["ia"].get(t, 0.0)) for t in tickers} for d in details]


# =============================================================================
# Q1 — le coût du garde-fou
# =============================================================================

def sous_garde_fou(poids_par_periode: List[Dict[str, float]],
                   limits: rg.RiskLimits) -> Tuple[List[Dict[str, float]], List[Dict]]:
    """Applique `enforce` à chaque période et rend AUSSI ses sorties complètes.

    Les sorties sont rendues avec les poids parce que Q2 se lit dessus : les
    jeter ici obligerait à refaire tout le balayage pour répondre à la seconde
    question, et deux passes qui appellent `enforce` séparément finiraient par
    diverger.

    ⚠️ On rend la sortie ENTIÈRE, et pas seulement le verdict, à cause d'un
    défaut trouvé dans la première version de ce module : compter les périodes
    corrigées en comparant `poids_apres` aux poids PUBLIÉS annonçait 7
    corrections là où il n'y en avait aucune. Les poids publiés somment à
    1 ± 1e-5 (`clean_weights` arrondit à 5 décimales) et `enforce` les
    renormalise d'entrée ; l'écart de renormalisation dépasse `EPSILON` et
    passait pour une correction. `sortie["modifie"]` compare au VRAI point de
    départ — les poids déjà normalisés — et c'est la seule comparaison juste.
    """
    corriges: List[Dict[str, float]] = []
    sorties: List[Dict] = []
    for poids in poids_par_periode:
        sortie = rg.enforce(poids, limits)
        corriges.append({t: float(w) for t, w in sortie["poids_apres"].items()})
        sorties.append(sortie)
    return corriges, sorties


def amplification_de_la_redistribution(sorties: List[Dict]) -> Dict:
    """Combien une ligne quasi nulle peut-elle grossir en recevant l'excédent ?

    La question naît de la mesure : le plafonnement redistribue **au prorata
    des lignes encore sous leur plafond**, et quand ces lignes sont presque
    toutes à zéro, le prorata a un dénominateur minuscule. Une ligne à 3 %
    reçoit alors la quasi-totalité de l'excédent et se retrouve au plafond.

    Ce n'est ni un bug ni une qualité — c'est le comportement écrit, et il est
    gelé. Mais il décide d'une part majeure du portefeuille corrigé, donc tout
    écart de rendement mesuré sous garde-fou doit être lu en le sachant.
    """
    cas = []
    for sortie in sorties:
        avant, apres = sortie["poids_avant"], sortie["poids_apres"]
        gagnantes = [(t, avant.get(t, 0.0), apres[t]) for t in apres
                     if apres[t] - avant.get(t, 0.0) > rg.EPSILON]
        if not gagnantes:
            continue
        t, av, ap = max(gagnantes, key=lambda g: g[2] - g[1])
        cas.append({"actif": t, "avant": av, "apres": ap, "gain": ap - av})
    spectaculaires = [c for c in cas if c["avant"] < 0.05 and c["apres"] > 0.30]
    return {
        "periodes_avec_redistribution": len(cas),
        "gain_maximal_dune_ligne": max((c["gain"] for c in cas), default=0.0),
        "lignes_sous_5pct_portees_au_dessus_de_30pct": len(spectaculaires),
        "exemples": sorted(spectaculaires, key=lambda c: -c["gain"])[:3],
    }


def comptabiliser(jeux: Dict[str, List[Dict[str, float]]], details: List[Dict],
                  tickers: List[str], taux: float) -> Dict[str, Dict[str, float]]:
    """Rendements cumulés et turnover moyen de chaque jeu de poids.

    ⚠️ `ablation.series` est appelée telle quelle — jamais réécrite. Elle
    porte la dérive des poids entre deux rebalancements, la subtilité qui
    distingue un turnover juste d'un turnover surestimé, et le projet l'a déjà
    payée une fois.
    """
    bruts, nets = ablation.series(jeux, details, tickers, taux)
    return {
        nom: {
            "rendement_brut": float(np.prod(1.0 + bruts[nom]) - 1.0),
            "rendement_net": float(np.prod(1.0 + nets[nom]) - 1.0),
            "turnover_moyen": ablation.turnover_moyen(jeux[nom], details, tickers),
        }
        for nom in jeux
    }


def controle_de_fidelite(mesures: Dict[str, float], publie: Dict) -> Dict[str, float]:
    """Refuse de produire quoi que ce soit si le rejeu rate les chiffres publiés.

    Sans ce contrôle, une courbe « coût du garde-fou » parlerait d'une autre
    comptabilité que celle du rapport, et rien ne le dirait. C'est le même
    garde que celui du harnais d'ablation, et il a la même autorité : il LÈVE.
    """
    ecarts = {
        "rendement_net": abs(mesures["rendement_net"] - publie["cumulative_return"]),
        "rendement_brut": abs(mesures["rendement_brut"] - publie["gross_cumulative_return"]),
    }
    if max(ecarts.values()) > TOLERANCE:
        raise ModeleDivergent(
            "Le rejeu ne reproduit pas la stratégie publiée :\n  "
            + "\n  ".join(f"{k} : écart {v:.3e}" for k, v in ecarts.items())
            + "\nToute mesure bâtie sur cette comptabilité serait fausse."
        )
    return ecarts


def controle_du_temoin(balayage: List[Dict], publie: Dict) -> Dict[str, float]:
    """Le plafond à 1,00 désactive le garde-fou : il DOIT rendre le publié.

    Second contrôle, et il attrape ce que le premier ne peut pas voir. Le
    premier vérifie la comptabilité sur les poids publiés ; celui-ci vérifie
    que le CHEMIN du balayage — `enforce`, sa renormalisation, la
    reconstruction des poids — retombe bien sur la référence quand on lui
    retire toute latitude. Un balayage dont le témoin dérive mesurerait autre
    chose que ce qu'il annonce.

    ⚠️ L'écart attendu n'est pas nul et ce n'est pas une anomalie : les poids
    publiés somment à 1 ± 1e-5, `enforce` les renormalise, et cela déplace le
    net cumulé d'environ 8e-06 — quatre ordres de grandeur sous la deuxième
    décimale du pourcentage publié. On le MESURE et on le déclare, plutôt que
    de choisir une tolérance assez large pour ne rien voir.
    """
    temoin = next(ligne for ligne in balayage if ligne["poids_max_par_actif"] == 1.0)
    ecart = abs(temoin["rendement_net"] - publie["cumulative_return"])
    if temoin["periodes_modifiees"] != 0:
        raise ModeleDivergent(
            f"Le témoin à plafond 1,00 corrige {temoin['periodes_modifiees']} "
            "périodes : ce n'est plus un témoin."
        )
    if ecart > 1e-4:
        raise ModeleDivergent(
            f"Le témoin à plafond 1,00 rend {temoin['rendement_net']!r} pour "
            f"{publie['cumulative_return']!r} publié (écart {ecart:.3e}). "
            "Le chemin du balayage ne retombe pas sur la référence."
        )
    return {"ecart_au_publie": ecart, "source": "renormalisation des poids publiés"}


def balayer_le_plafond(poids_bruts: List[Dict[str, float]], details: List[Dict],
                       tickers: List[str], taux: float) -> List[Dict]:
    """Le net cumulé en fonction de `poids_max_par_actif`, profil modéré.

    Seul le plafond par actif bouge : le reste du profil modéré est inchangé,
    sinon la courbe mélangerait deux effets et ne dirait plus rien du 45 %.
    """
    base = rg.PROFILS["modere"]
    lignes = []
    for plafond in PLAFONDS:
        limits = dataclasses.replace(base, poids_max_par_actif=plafond)
        corriges, sorties = sous_garde_fou(poids_bruts, limits)
        mesure = comptabiliser({"garde": corriges}, details, tickers, taux)["garde"]
        lignes.append({
            "poids_max_par_actif": plafond,
            **mesure,
            "periodes_modifiees": sum(1 for s in sorties if s["modifie"]),
            "verdicts_non_conformes": sum(1 for s in sorties if not s["verdict"]["conforme"]),
        })
    return lignes


def mesurer_les_profils(poids_bruts: List[Dict[str, float]], details: List[Dict],
                        tickers: List[str], taux: float) -> Dict[str, Dict]:
    """Ce que chaque profil ferait de la stratégie publiée."""
    sortie = {}
    for nom, limits in rg.PROFILS.items():
        corriges, sorties = sous_garde_fou(poids_bruts, limits)
        mesure = comptabiliser({nom: corriges}, details, tickers, taux)[nom]
        violations: Dict[str, int] = {}
        for s in sorties:
            for viol in s["verdict"]["violations"]:
                violations[viol["contrainte"]] = violations.get(viol["contrainte"], 0) + 1
        sortie[nom] = {
            **mesure,
            "bornes": {
                "poids_max_par_actif": limits.poids_max_par_actif,
                "part_stablecoin_max": limits.part_stablecoin_max,
                "part_stablecoin_min": limits.part_stablecoin_min,
                "nombre_effectif_actifs_min": limits.nombre_effectif_actifs_min,
            },
            "periodes_modifiees": sum(1 for s in sorties if s["modifie"]),
            "verdicts_non_conformes": sum(1 for s in sorties if not s["verdict"]["conforme"]),
            "violations_residuelles": violations,
            "redistribution": amplification_de_la_redistribution(sorties),
            "jackknife": jackknife_de_leffet(poids_bruts, corriges, details, tickers, taux),
        }
    return sortie


def jackknife_de_leffet(poids_bruts: List[Dict[str, float]], corriges: List[Dict[str, float]],
                        details: List[Dict], tickers: List[str], taux: float) -> Dict:
    """De combien de périodes l'écart au publié dépend-il ?

    Même geste que le jackknife du bootstrap : on rend à UNE période ses poids
    publiés, on rejoue tout, et on regarde ce qui reste de l'écart. Un écart
    porté par deux ou trois périodes n'est pas la même chose qu'un écart réparti
    sur trente et une — et le seul moyen de le savoir est de le mesurer.

    ⚠️ Le turnover s'enchaîne d'une période à l'autre : remettre les poids
    d'une période change aussi les frais de la suivante. C'est l'accounting
    honnête, et c'est pour ça qu'on rejoue toute la série au lieu de
    soustraire une contribution.
    """
    complet = comptabiliser({"g": corriges}, details, tickers, taux)["g"]["rendement_net"]
    reference = comptabiliser({"p": poids_bruts}, details, tickers, taux)["p"]["rendement_net"]
    ecart_total = complet - reference

    contributions = []
    for i in range(len(corriges)):
        melange = list(corriges)
        melange[i] = poids_bruts[i]
        sans_i = comptabiliser({"g": melange}, details, tickers, taux)["g"]["rendement_net"]
        contributions.append({
            "periode": details[i]["rebalance_date"],
            "ecart_restant": sans_i - reference,
            "part_de_lecart": (ecart_total - (sans_i - reference)) / ecart_total
            if abs(ecart_total) > 1e-12 else 0.0,
        })

    classees = sorted(contributions, key=lambda c: -c["part_de_lecart"])

    # Le nombre qui décide de la lecture : que reste-t-il de l'écart quand les
    # trois périodes les plus influentes rendent leurs poids publiés ? Les
    # parts individuelles ne s'additionnent pas (le turnover s'enchaîne), donc
    # on REJOUE le retrait conjoint au lieu de sommer trois pourcentages.
    trois = {c["periode"] for c in classees[:3]}
    melange = [poids_bruts[i] if details[i]["rebalance_date"] in trois else corriges[i]
               for i in range(len(corriges))]
    sans_trois = comptabiliser({"g": melange}, details, tickers, taux)["g"]["rendement_net"]

    return {
        "ecart_total": ecart_total,
        "part_des_3_plus_influentes": sum(c["part_de_lecart"] for c in classees[:3]),
        "ecart_sans_les_3_plus_influentes": sans_trois - reference,
        "le_signe_survit_au_retrait_des_3": (sans_trois - reference > 0) == (ecart_total > 0),
        "periodes_qui_annulent_lecart_a_elles_seules": [
            c["periode"] for c in contributions
            if (c["ecart_restant"] > 0) != (ecart_total > 0)
        ],
        "les_plus_influentes": classees[:5],
    }


def violations_avant_garde_fou(poids_bruts: List[Dict[str, float]]) -> Dict[str, Dict[str, int]]:
    """Combien de périodes publiées violent chaque profil, AVANT correction.

    C'est le chiffre que l'audit cite (« la stratégie publiée viole le profil
    modéré 27 fois sur 31 ») ; le recalculer ici évite de le recopier, donc de
    le laisser diverger.
    """
    sortie = {}
    for nom, limits in rg.PROFILS.items():
        compte: Dict[str, int] = {"periodes_non_conformes": 0}
        for poids in poids_bruts:
            verdict = rg.evaluate(poids, limits)
            if not verdict.conforme:
                compte["periodes_non_conformes"] += 1
            for viol in verdict.violations:
                compte[viol.contrainte] = compte.get(viol.contrainte, 0) + 1
        sortie[nom] = compte
    return sortie


# =============================================================================
# Q2 — l'auto-cohérence, mesurée et non raisonnée
# =============================================================================

def _simplexe(n: int, pas: float):
    """Toutes les allocations de somme 1 sur `n` actifs, au pas donné.

    Balayage EXHAUSTIF et non aléatoire : la question est « existe-t-il une
    allocation qui… », et un tirage aléatoire ne peut jamais y répondre par
    non. Les coins — un actif à 100 %, deux à 50 % — sont précisément les cas
    où un garde-fou casse, et un échantillonnage les manque.
    """
    total = int(round(1.0 / pas))
    for parts in itertools.product(range(total + 1), repeat=n - 1):
        reste = total - sum(parts)
        if reste >= 0:
            yield [p * pas for p in parts] + [reste * pas]


def auto_coherence(tickers: List[str], pas: float = PAS_DU_SIMPLEXE) -> Dict:
    """Les trois profils sont-ils satisfiables par `enforce` seul ?

    ⚠️ Cette fonction répond à la question du PRODUIT, pas à celle du
    backtest. Si elle trouve un contre-exemple, c'est qu'une recommandation
    peut sortir de `/api/recommend` en violant le profil qu'elle affiche —
    et le correctif n'est alors pas de masquer le verdict, mais de le dire.
    """
    resultat: Dict[str, Dict] = {}
    for nom, limits in rg.PROFILS.items():
        testees = 0
        contre_exemples: List[Dict] = []
        pires: Dict[str, float] = {}
        for parts in _simplexe(len(tickers), pas):
            poids = dict(zip(tickers, parts, strict=True))
            if sum(poids.values()) <= 0:
                continue
            testees += 1
            sortie = rg.enforce(poids, limits)
            mesures = sortie["verdict"]["mesures"]
            # On garde la mesure la PLUS DÉFAVORABLE atteinte, même conforme :
            # une marge qui se réduit à rien est une information que le seul
            # booléen « conforme » efface.
            pires["poids_max_actif_risque"] = max(
                pires.get("poids_max_actif_risque", 0.0),
                mesures.get("poids_max_actif_risque", 0.0))
            pires["part_stablecoins"] = max(
                pires.get("part_stablecoins", 0.0), mesures["part_stablecoins"])
            pires["nombre_effectif_actifs_min_atteint"] = min(
                pires.get("nombre_effectif_actifs_min_atteint", 1e9),
                mesures["nombre_effectif_actifs"])
            if not sortie["verdict"]["conforme"] and len(contre_exemples) < 5:
                contre_exemples.append({
                    "entree": {t: w for t, w in poids.items() if w > 0},
                    "sortie": {t: round(w, 6) for t, w in sortie["poids_apres"].items()
                               if w > 1e-9},
                    "violations": sortie["verdict"]["violations"],
                })
        resultat[nom] = {
            "allocations_testees": testees,
            "contre_exemples": contre_exemples,
            "auto_coherent": not contre_exemples,
            "marges_les_plus_serrees": pires,
        }
    return resultat


# =============================================================================
# Assemblage
# =============================================================================

def construire(pas: float = PAS_DU_SIMPLEXE) -> Dict:
    details, tickers, publie, taux = entrees()
    bruts = poids_publies(details, tickers)

    reference = comptabiliser({"publie": bruts}, details, tickers, taux)["publie"]
    ecarts = controle_de_fidelite(reference, publie)
    print(f"[Contrôle] Le rejeu reproduit la stratégie publiée "
          f"(écart max {max(ecarts.values()):.2e}). ✓")

    balayage = balayer_le_plafond(bruts, details, tickers, taux)
    temoin = controle_du_temoin(balayage, publie)
    print(f"[Contrôle] Le témoin à plafond 1,00 retombe sur le publié "
          f"(écart {temoin['ecart_au_publie']:.2e}, renormalisation). ✓")

    return {
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "experience": 19,
        "preenregistrement": "experiments/preenregistrements/19-bornes-du-garde-fou.md",
        "perimetre": (
            "Contraintes STRUCTURELLES seulement : sans fenêtre de prix, ni la "
            "volatilité annualisée ni le pire scénario de stress ne sont "
            "évaluables. Le garde-fou du produit est au moins aussi contraignant."
        ),
        "taux_tout_compris": taux,
        "controle_de_fidelite": {
            "rendement_net": reference["rendement_net"],
            "rendement_brut": reference["rendement_brut"],
            "ecart_max": max(ecarts.values()),
        },
        "controle_du_temoin": temoin,
        "avant_garde_fou": violations_avant_garde_fou(bruts),
        "par_profil": mesurer_les_profils(bruts, details, tickers, taux),
        "balayage_du_plafond": balayage,
        "auto_coherence": auto_coherence(tickers, pas),
        "synthese": None,  # rempli juste après, il lit ce qui précède
    }


def synthetiser(rapport: Dict) -> Dict:
    """Les trois nombres qui répondent aux prédictions préenregistrées."""
    balayage = rapport["balayage_du_plafond"]
    nets = [ligne["rendement_net"] for ligne in balayage]
    plafonds = [ligne["poids_max_par_actif"] for ligne in balayage]

    # P2 — la pente. On compte les inversions plutôt que de regarder les deux
    # bouts : une courbe peut monter globalement et porter un accident.
    inversions = [
        {"de": plafonds[i], "a": plafonds[i + 1],
         "delta": nets[i + 1] - nets[i]}
        for i in range(len(nets) - 1) if nets[i + 1] < nets[i] - 1e-12
    ]

    # P3 — 45 % est-il un extremum LOCAL ? La question de la fiche, mot pour
    # mot : un maximum local rendrait défendable l'accusation « valeur réglée
    # sur ces données ».
    i45 = plafonds.index(0.45)
    voisins = [nets[i45 - 1], nets[i45 + 1]]
    imax = int(np.argmax(nets))
    return {
        "net_publie": rapport["controle_de_fidelite"]["rendement_net"],
        "net_sous_garde_fou_modere": rapport["par_profil"]["modere"]["rendement_net"],
        "ecart_au_publie_pts": {
            nom: (bloc["rendement_net"]
                  - rapport["controle_de_fidelite"]["rendement_net"]) * 100
            for nom, bloc in rapport["par_profil"].items()
        },
        "courbe_monotone_croissante": not inversions,
        "inversions_de_pente": inversions,
        "45_est_un_maximum_local": nets[i45] > max(voisins) + 1e-12,
        "45_est_un_minimum_local": nets[i45] < min(voisins) - 1e-12,
        "plafond_le_plus_rentable": plafonds[imax],
        "net_au_plafond_le_plus_rentable": nets[imax],
        "ce_que_45_coute_face_au_meilleur_pts": (nets[imax] - nets[i45]) * 100,
        "amplitude_du_balayage_pts": (max(nets) - min(nets)) * 100,
        "tous_les_profils_auto_coherents": all(
            bloc["auto_coherent"] for bloc in rapport["auto_coherence"].values()),
        # ⚠️ Le nombre qui interdit de lire l'écart ci-dessus comme une
        # qualité du garde-fou : quand les lignes libres sont quasi nulles, le
        # prorata porte une ligne marginale au plafond. L'écart de rendement
        # est alors décidé par ce transfert, pas par la maîtrise du risque.
        "lignes_marginales_portees_au_plafond": {
            nom: bloc["redistribution"]["lignes_sous_5pct_portees_au_dessus_de_30pct"]
            for nom, bloc in rapport["par_profil"].items()
        },
        # Et le nombre qui tranche : l'écart survit-il au retrait des trois
        # périodes qui le portent ? S'il s'inverse, il décrit trois transferts
        # heureux et rien de plus.
        "ecart_sans_les_3_plus_influentes_pts": {
            nom: bloc["jackknife"]["ecart_sans_les_3_plus_influentes"] * 100
            for nom, bloc in rapport["par_profil"].items()
        },
        "le_signe_de_lecart_survit_au_jackknife": {
            nom: bloc["jackknife"]["le_signe_survit_au_retrait_des_3"]
            for nom, bloc in rapport["par_profil"].items()
        },
    }


def enregistrer(rapport: Dict, chemin: Optional[str] = None) -> str:
    # ⚠️ `chemin=None` puis repli, jamais `chemin=OUTPUT_FILE` : un défaut
    # d'argument est figé à la DÉFINITION du module, donc rediriger
    # `OUTPUT_FILE` depuis un test ne le redirige pas. Ce piège a déjà écrasé
    # un fichier publié dans ce dépôt.
    cible = chemin or OUTPUT_FILE
    with open(cible, "w", encoding="utf-8") as f:
        json.dump(rapport, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    return cible


def afficher(rapport: Dict) -> None:
    s = rapport["synthese"]
    print("\n=== Ce que la stratégie publiée viole, AVANT le garde-fou ===")
    for nom, bloc in rapport["avant_garde_fou"].items():
        detail = ", ".join(f"{k} ×{v}" for k, v in bloc.items()
                           if k != "periodes_non_conformes")
        print(f"  {nom:9s} {bloc['periodes_non_conformes']:2d}/31 périodes  ({detail})")

    print("\n=== Ce que le garde-fou en fait ===")
    print(f"  {'profil':9s} {'net':>9s} {'brut':>9s} {'turnover':>9s} "
          f"{'corrigées':>10s} {'non conf.':>10s}")
    print(f"  {'publié':9s} {rapport['controle_de_fidelite']['rendement_net'] * 100:8.2f}% "
          f"{rapport['controle_de_fidelite']['rendement_brut'] * 100:8.2f}% "
          f"{'—':>9s} {'—':>10s} {'—':>10s}")
    for nom, bloc in rapport["par_profil"].items():
        print(f"  {nom:9s} {bloc['rendement_net'] * 100:8.2f}% "
              f"{bloc['rendement_brut'] * 100:8.2f}% "
              f"{bloc['turnover_moyen'] * 100:8.1f}% "
              f"{bloc['periodes_modifiees']:>10d} {bloc['verdicts_non_conformes']:>10d}")

    print("\n=== Le plafond par actif, balayé (profil modéré) ===")
    for ligne in rapport["balayage_du_plafond"]:
        marque = "  ←  la valeur du projet" if ligne["poids_max_par_actif"] == 0.45 else ""
        print(f"  {ligne['poids_max_par_actif']:.2f}  net {ligne['rendement_net'] * 100:7.2f}%  "
              f"turnover {ligne['turnover_moyen'] * 100:5.1f}%  "
              f"{ligne['periodes_modifiees']:2d}/31 corrigées{marque}")

    print("\n=== Auto-cohérence des profils (Q2) ===")
    for nom, bloc in rapport["auto_coherence"].items():
        etat = "✓ aucun contre-exemple" if bloc["auto_coherent"] else "✗ CONTRE-EXEMPLE"
        print(f"  {nom:9s} {bloc['allocations_testees']:6d} allocations  {etat}")
        m = bloc["marges_les_plus_serrees"]
        print(f"  {'':9s} pire poids risqué {m['poids_max_actif_risque']:.4f} · "
              f"pire refuge {m['part_stablecoins']:.4f} · "
              f"plus faible nombre effectif {m['nombre_effectif_actifs_min_atteint']:.3f}")

    print("\n=== Ce qui interdit de lire l'écart comme une qualité ===")
    for nom, bloc in rapport["par_profil"].items():
        r = bloc["redistribution"]
        print(f"  {nom:9s} {r['lignes_sous_5pct_portees_au_dessus_de_30pct']:2d} périodes où une "
              f"ligne sous 5 % finit au-dessus de 30 % "
              f"(gain max {r['gain_maximal_dune_ligne'] * 100:.1f} pt)")
        for c in r["exemples"][:1]:
            print(f"  {'':9s}   ex. {c['actif']} {c['avant'] * 100:.2f} % → "
                  f"{c['apres'] * 100:.2f} %")
        j = bloc["jackknife"]
        print(f"  {'':9s} jackknife : écart {j['ecart_total'] * 100:+.2f} pt → "
              f"{j['ecart_sans_les_3_plus_influentes'] * 100:+.2f} pt "
              f"sans les 3 périodes les plus influentes "
              f"({'le signe TIENT' if j['le_signe_survit_au_retrait_des_3'] else 'LE SIGNE SINVERSE'})")

    print("\n=== Synthèse ===")
    print("  écart au publié : " + " · ".join(
        f"{nom} {v:+.2f} pt" for nom, v in s["ecart_au_publie_pts"].items()))
    print(f"  courbe monotone croissante : {s['courbe_monotone_croissante']} "
          f"({len(s['inversions_de_pente'])} inversion(s))")
    print(f"  0,45 est un maximum local : {s['45_est_un_maximum_local']} · "
          f"minimum local : {s['45_est_un_minimum_local']}")
    print(f"  plafond le plus rentable sur ce chemin : {s['plafond_le_plus_rentable']:.2f} "
          f"({s['net_au_plafond_le_plus_rentable'] * 100:.2f} %), "
          f"soit {s['ce_que_45_coute_face_au_meilleur_pts']:.2f} pt au-dessus de 0,45")
    print(f"  amplitude du balayage : {s['amplitude_du_balayage_pts']:.2f} pt")
    print(f"  tous les profils auto-cohérents : {s['tous_les_profils_auto_coherents']}")


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--coherence", action="store_true",
                         help="Q2 seule : les profils sont-ils satisfiables ?")
    parseur.add_argument("--pas", type=float, default=PAS_DU_SIMPLEXE,
                         help="pas du balayage du simplexe (défaut : 0.05)")
    parseur.add_argument("--sans-ecrire", action="store_true",
                         help="affiche sans toucher au JSON")
    args = parseur.parse_args()

    if args.coherence:
        _, tickers, _, _ = entrees()
        for nom, bloc in auto_coherence(tickers, args.pas).items():
            etat = "auto-cohérent" if bloc["auto_coherent"] else "CONTRE-EXEMPLE TROUVÉ"
            print(f"{nom:9s} {bloc['allocations_testees']:6d} allocations → {etat}")
            for ce in bloc["contre_exemples"]:
                print(f"    {ce['entree']} → {ce['sortie']}")
                for v in ce["violations"]:
                    print(f"      ⚠ {v['contrainte']} : {v['mesure']:.4f} > {v['limite']}")
        return

    rapport = construire(args.pas)
    rapport["synthese"] = synthetiser(rapport)
    afficher(rapport)
    if not args.sans_ecrire:
        print(f"\nÉcrit : {enregistrer(rapport)}")


if __name__ == "__main__":
    main()
