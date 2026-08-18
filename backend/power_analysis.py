"""
================================================================================
PUISSANCE DU PLAN EXPÉRIMENTAL — quel effet 31 périodes permettent-elles de voir ?
================================================================================

Expérience 13 du registre. **Préenregistrée avant d'écrire ce fichier**, dans
`experiments/preenregistrements/13-puissance-du-plan.md`.

La question, posée avant de dépenser deux à trois jours de quota Groq sur la
collecte du bras C :

    Quel est le plus petit effet que ce dispositif peut distinguer du hasard ?

Et sa conséquence : si l'ablation revient « indistinguable », est-ce que ça
apprend quelque chose sur l'architecture, ou est-ce que c'était **garanti par
la taille de l'échantillon** ?

--------------------------------------------------------------------------------
POURQUOI CE FICHIER EXISTE
--------------------------------------------------------------------------------
`ablation_agents.py` **affirme** dans sa docstring que l'effet minimal
détectable vaut « environ 1,1 % par période ». Ce nombre n'avait jamais été
calculé sur les données du projet : la fonction qui le calcule a besoin de deux
bras, et le bras B′ n'existera qu'avec la campagne C.

Un chiffre affirmé dans un commentaire et jamais mesuré est exactement le mode
de défaillance que ce dépôt combat partout ailleurs. Il circule, il rassure, et
personne ne sait d'où il vient. Ce script le mesure.

--------------------------------------------------------------------------------
CE QU'IL NE FAIT PAS
--------------------------------------------------------------------------------
1. **Il ne simule aucun bras absent.** Fabriquer la dispersion d'un bras qu'on
   n'a pas collecté reviendrait à inventer la donnée qui décide du résultat.
2. **Il ne calcule aucune puissance a posteriori.** « Quelle puissance le test
   avait-il pour l'effet observé ? » est une question dont la réponse est une
   simple retranscription de la p-valeur : elle a l'air d'ajouter quelque
   chose et n'ajoute rien. Ce qui se publie, c'est le MDE — un seuil fixé par
   le DESIGN, indépendant du résultat obtenu.
3. **Il ne réécrit rien de publié.** Il lit `backtest_results.json` et produit
   `power_analysis.json`.

Aucun réseau, aucun appel de modèle. Quelques secondes.

Usage :
    python3 -m backend.power_analysis
"""

from __future__ import annotations

import json
import os
from itertools import combinations
from typing import Dict, List

import numpy as np

# La formule du MDE vit dans `ablation_agents` et n'a aucune raison d'exister
# deux fois : deux implémentations de la même statistique finissent par donner
# deux chiffres, et c'est le mode de défaillance documenté de ce projet.
from .ablation_agents import FACTEUR_PUISSANCE_80, effet_minimal_detectable

# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")
OUTPUT_FILE = os.path.join(PROJECT_DIR, "power_analysis.json")

# Le duel qui porte le résultat publié du projet.
DUEL_PUBLIE = ("ia", "btc_hold")

# Le duel le plus proche de ce que sera l'ablation : mêmes vues, seul le
# rebalancement change. Les bras B/B′/C/D partageront le même chemin de marché
# et ne différeront que par les vues, donc leur série d'écarts sera bien moins
# dispersée qu'un duel entre expositions différentes. **C'est un proxy**, et
# il est étiqueté comme tel partout où il apparaît.
DUEL_PROXY_ABLATION = ("ia", "ia_partial")

# Effets de référence, en log-rendement par période de 30 jours. Choisis avant
# de voir les résultats : 0,5 % par période fait ~6 % par an composé, 5 % en
# fait ~80 %. Aucun n'a été retenu après coup pour arranger une conclusion.
EFFETS_DE_REFERENCE = (0.005, 0.01, 0.02, 0.05)

# Au-delà de ce MDE, le préenregistrement engage la conclusion : l'ablation ne
# pourrait pas trancher, et la collecte ne doit pas être lancée dans l'espoir
# d'un verdict.
SEUIL_ABLATION_INUTILE = 0.02


class DonneesIndisponibles(RuntimeError):
    """Le fichier de résultats manque, ou ne contient pas les périodes."""


def charger_series() -> tuple[Dict[str, np.ndarray], List[str], Dict[str, str]]:
    """Les rendements NETS par période, stratégie par stratégie.

    Nets, et c'est la seule échelle disponible : `period_details` ne stocke pas
    les rendements bruts période par période. L'écart brut publié (+0,20 point
    cumulé) ne se décompose donc pas ici, et aucun chiffre de ce script ne doit
    être présenté comme un résultat brut.
    """
    if not os.path.exists(RESULTS_FILE):
        raise DonneesIndisponibles(
            f"{RESULTS_FILE} absent : lance d'abord `python3 -m backend.refresh_backtest_results`."
        )
    with open(RESULTS_FILE) as f:
        resultats = json.load(f)

    periodes = resultats.get("period_details") or []
    if len(periodes) < 3:
        raise DonneesIndisponibles(
            f"{len(periodes)} période(s) : une dispersion n'a aucun sens en dessous de 3."
        )

    strategies = sorted(resultats["metrics_by_strategy"])
    series = {
        cle: np.array([p["returns"].get(cle, 0.0) for p in periodes], dtype=float)
        for cle in strategies
    }
    return series, strategies, resultats.get("strategy_labels", {})


def autocorrelation_rang_1(x: np.ndarray) -> float:
    """Corrélation de la série avec elle-même décalée d'une période."""
    if len(x) < 3:
        return 0.0
    a, b = x[:-1], x[1:]
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def taille_efficace(n: int, rho: float) -> float:
    """Taille d'échantillon efficace sous un modèle AR(1).

    Le test apparié suppose des périodes indépendantes. En crypto la volatilité
    s'agglutine : deux périodes voisines se ressemblent, l'information apportée
    par la seconde est partiellement redondante, et l'erreur standard calculée
    comme `écart-type / √n` est **sous-estimée**. Le MDE non corrigé est donc
    optimiste — il promet une finesse de détection que le dispositif n'a pas.

    `n_eff = n × (1 − ρ₁) / (1 + ρ₁)` est la correction usuelle sous AR(1).

    **Elle est plafonnée à `n`.** Une autocorrélation négative donnerait
    formellement `n_eff > n`, donc un MDE plus petit que la version naïve : sur
    31 points, un ρ₁ négatif est au moins autant du bruit d'estimation qu'un
    effet réel, et s'en servir pour s'accorder plus de puissance qu'on n'en a
    serait exactement l'erreur inverse de celle qu'on corrige.
    """
    if not np.isfinite(rho):
        return float(n)
    facteur = (1.0 - rho) / (1.0 + rho) if rho > -0.999 else 1.0
    return float(min(max(n * facteur, 2.0), n))


def analyser_duel(serie_a: np.ndarray, serie_b: np.ndarray) -> Dict:
    """Le MDE d'un duel, dans ses deux versions, plus ce qu'il faudrait de périodes."""
    base = effet_minimal_detectable(serie_a, serie_b)

    difference = np.log1p(serie_a) - np.log1p(serie_b)
    rho = autocorrelation_rang_1(difference)
    n = len(difference)
    n_eff = taille_efficace(n, rho)
    ecart_type = base["ecart_type_difference_log"]
    mde_corrige = FACTEUR_PUISSANCE_80 * ecart_type / np.sqrt(n_eff)

    observe = abs(base["ecart_observe_log_par_periode"])
    mde = base["effet_minimal_detectable_par_periode"]

    return {
        **base,
        "autocorrelation_rang_1": rho,
        "n_periodes_efficace": n_eff,
        "effet_minimal_detectable_corrige": float(mde_corrige),
        "inflation_due_a_lautocorrelation": float(mde_corrige / mde) if mde > 0 else 1.0,
        # Le rapport qui se lit sans statistique : « il aurait fallu un effet
        # N fois plus grand pour qu'on puisse le voir ».
        "rapport_mde_sur_observe": float(mde_corrige / observe) if observe > 0 else float("inf"),
        "periodes_requises": {
            f"{effet:.3f}": _periodes_requises(ecart_type, effet, rho)
            for effet in EFFETS_DE_REFERENCE
        },
    }


def _periodes_requises(ecart_type: float, effet: float, rho: float) -> Dict:
    """Combien de périodes pour détecter `effet` à 80 % de puissance."""
    if effet <= 0 or ecart_type <= 0:
        return {"naif": None, "corrige": None}
    naif = (FACTEUR_PUISSANCE_80 * ecart_type / effet) ** 2
    facteur = (1.0 + rho) / (1.0 - rho) if -0.999 < rho < 0.999 else 1.0
    return {
        "naif": int(np.ceil(naif)),
        "corrige": int(np.ceil(naif * max(facteur, 1.0))),
    }


def analyser() -> Dict:
    series, strategies, libelles = charger_series()
    n = len(next(iter(series.values())))

    duels = {}
    for a, b in combinations(strategies, 2):
        duels[f"{a} vs {b}"] = analyser_duel(series[a], series[b])

    def cle(paire):
        return f"{paire[0]} vs {paire[1]}" if f"{paire[0]} vs {paire[1]}" in duels \
            else f"{paire[1]} vs {paire[0]}"

    publie = duels.get(cle(DUEL_PUBLIE))
    proxy = duels.get(cle(DUEL_PROXY_ABLATION))

    # Le verdict engagé par le préenregistrement : au-delà du seuil, la
    # collecte du bras C ne peut pas trancher, et il faut le dire AVANT de
    # dépenser le quota.
    def fr(x: float, decimales: int = 2) -> str:
        """Séparateur décimal français. Ces chaînes partent telles quelles
        vers le site et le dashboard : un point décimal y détonnerait au
        milieu de nombres qui portent tous une virgule."""
        return f"{x:.{decimales}f}".replace(".", ",")

    verdict_ablation = None
    if proxy:
        mde = proxy["effet_minimal_detectable_corrige"]
        verdict_ablation = {
            "mde_attendu_par_periode": mde,
            "seuil_engage": SEUIL_ABLATION_INUTILE,
            "peut_trancher": bool(mde < SEUIL_ABLATION_INUTILE),
            "lecture": (
                "L'ablation peut trancher un effet d'architecture au-delà de "
                f"{fr(mde * 100)} % par période. En dessous, elle renverra "
                "« indistinguable » quelle que soit la réalité."
                if mde < SEUIL_ABLATION_INUTILE else
                "L'ablation ne peut PAS trancher : le seuil de détection "
                f"({fr(mde * 100)} % par période) dépasse tout effet "
                "d'architecture plausible. La collecte garde une valeur "
                "descriptive, pas décisionnelle."
            ),
        }

    # **Le résultat le plus fort de cette analyse**, et il tombe tout seul :
    # combien de duels, parmi les 36, ont un écart observé qui dépasse leur
    # propre seuil de détection ? Si la réponse est zéro, alors AUCUNE des
    # comparaisons du projet n'est décidable sur 31 périodes — y compris
    # celles dont l'écart cumulé est spectaculaire.
    decidables = sorted(
        cle_duel for cle_duel, v in duels.items()
        if abs(v["ecart_observe_log_par_periode"]) >= v["effet_minimal_detectable_corrige"]
    )
    # Le duel dont l'écart CUMULÉ est le plus large : c'est celui qu'un lecteur
    # citerait spontanément comme « évidemment significatif ».
    plus_large = max(
        duels.items(), key=lambda kv: abs(kv[1]["ecart_observe_log_par_periode"])
    )

    return {
        "campagne": "v2 (horizon corrigé)",
        "n_periodes": n,
        "duels_decidables": {
            "n_duels_examines": len(duels),
            "n_decidables": len(decidables),
            "liste": decidables,
            "ecart_le_plus_large": {
                "cle": plus_large[0],
                "ecart_observe_par_periode": plus_large[1]["ecart_observe_log_par_periode"],
                "effet_minimal_detectable_corrige":
                    plus_large[1]["effet_minimal_detectable_corrige"],
                "decidable": bool(
                    abs(plus_large[1]["ecart_observe_log_par_periode"])
                    >= plus_large[1]["effet_minimal_detectable_corrige"]
                ),
            },
        },
        "echelle": "log-rendements NETS de frais, par période de 30 jours",
        "alpha": 0.05,
        "puissance_visee": 0.80,
        "facteur_puissance": FACTEUR_PUISSANCE_80,
        "effets_de_reference": list(EFFETS_DE_REFERENCE),
        "strategy_labels": libelles,
        "duel_publie": {"cle": cle(DUEL_PUBLIE), **(publie or {})},
        "duel_proxy_ablation": {
            "cle": cle(DUEL_PROXY_ABLATION),
            "avertissement": (
                "PROXY. `ia` et `ia_partial` partagent leurs vues et ne diffèrent "
                "que par le rebalancement — c'est l'analogue le plus proche de "
                "deux bras d'ablation, pas une mesure du bras C."
            ),
            **(proxy or {}),
        },
        "verdict_ablation": verdict_ablation,
        "duels": duels,
        "lecture": _lecture(publie, proxy, n, decidables, plus_large),
    }


def _lecture(publie: Dict | None, proxy: Dict | None, n: int,
             decidables: List[str], plus_large) -> List[str]:
    """Ce qu'il faut retenir, en phrases utilisables telles quelles."""
    lignes = []
    if publie:
        mde = publie["effet_minimal_detectable_corrige"]
        obs = abs(publie["ecart_observe_log_par_periode"])
        lignes += [
            f"Duel publié (IA vs BTC achat-conservation), net de frais, sur {n} périodes :",
            f"  écart observé              {obs * 100:+.3f} % par période",
            f"  effet minimal détectable   {mde * 100:.3f} % par période",
            f"  rapport                    ×{mde / obs:.0f}" if obs > 0 else "",
            "",
            "Formulation défendable : « le dispositif ne pouvait pas détecter un",
            "effet de cette taille ». Formulation NON défendable : « aucun effet",
            "n'a été trouvé » — la première décrit le plan, la seconde prétend",
            "décrire le monde.",
            "",
        ]
    if proxy:
        mde = proxy["effet_minimal_detectable_corrige"]
        lignes += [
            "Duel à vues partagées (proxy de l'ablation) :",
            f"  effet minimal détectable   {mde * 100:.3f} % par période",
            f"                             {(1 + mde) ** (365.25 / 30) - 1:.1%} par an composé",
            "",
        ]

    # La phrase qui remet tout le reste à sa place.
    if not decidables and plus_large:
        cle_max, duel_max = plus_large
        lignes += [
            "Sur les 36 duels entre les 9 stratégies publiées, AUCUN n'est décidable :",
            "l'écart observé reste sous le seuil de détection dans tous les cas.",
            f"Y compris le plus large — {cle_max} —, dont l'écart vaut",
            f"{abs(duel_max['ecart_observe_log_par_periode']) * 100:.2f} % par période pour un seuil de "
            f"{duel_max['effet_minimal_detectable_corrige'] * 100:.2f} %.",
            "",
            "Ce n'est pas un défaut du calcul : c'est la conséquence directe de",
            "31 périodes et de la volatilité de ce marché. Toute phrase de la forme",
            "« la stratégie X bat la stratégie Y » est donc hors de portée de cet",
            "échantillon, quelle que soit la taille de l'écart cumulé affiché.",
            "",
        ]
    return [x for x in lignes if x != ""] or ["Aucun duel calculable."]


def enregistrer(rapport: Dict, chemin: str = OUTPUT_FILE) -> None:
    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rapport, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


def afficher(rapport: Dict) -> None:
    print("=" * 78)
    print(f"PUISSANCE DU PLAN — {rapport['n_periodes']} périodes, "
          f"α = {rapport['alpha']}, puissance visée {rapport['puissance_visee']:.0%}")
    print("=" * 78)
    for ligne in rapport["lecture"]:
        print(ligne)

    verdict = rapport.get("verdict_ablation")
    if verdict:
        print("-" * 78)
        print("DÉCISION SUR LA COLLECTE DU BRAS C")
        print(f"  {verdict['lecture']}")
        print("-" * 78)

    print()
    print("Périodes requises pour détecter un effet donné (duel à vues partagées)")
    proxy = rapport["duel_proxy_ablation"]
    if proxy.get("periodes_requises"):
        print(f"{'effet / période':>18}{'n naïf':>12}{'n corrigé':>12}")
        for effet, besoin in sorted(proxy["periodes_requises"].items()):
            print(f"{float(effet) * 100:>17.1f}%{besoin['naif']:>12}{besoin['corrige']:>12}")
    print("=" * 78)


def main() -> None:
    rapport = analyser()
    afficher(rapport)
    enregistrer(rapport)
    print(f"\nÉcrit dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
