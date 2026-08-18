"""Le classement des bras survit-il aux hyperparamètres ? — expérience 16.

Préenregistrée dans
[`experiments/preenregistrements/16-sensibilite-hyperparametres.md`](../experiments/preenregistrements/16-sensibilite-hyperparametres.md),
posée AVANT le premier balayage.

**La question** vient de la revue externe : le bras C obtient le rendement net
cumulé le plus élevé des neuf, mais cet écart est-il une propriété de
l'architecture, ou l'artefact d'un réglage arbitraire ? Cinq paramètres sont
balayés ; celui que l'audit désigne comme risque n°1 — `LLM_CONFIDENCE_SCALE`
— en fait partie.

**Pourquoi c'est possible hors ligne.** La campagne du bras C stocke la
matrice de covariance EXACTE de l'optimiseur, et `vues_par_specialiste` garde
les TROIS échantillons bruts : la confiance se recalcule donc sous une autre
échelle sans réseau et sans un appel de modèle.

⚠️ **Le contrôle de fidélité n'est pas une politesse.** À paramètres par
défaut, ce module doit reproduire les poids stockés au flottant près. S'il en
diverge, tout le reste parlerait d'un AUTRE modèle que celui qui a produit les
chiffres publiés — et le balayage serait pire qu'inutile, il serait
convaincant. Le module refuse de produire le moindre tableau tant que ce
contrôle n'est pas passé.

    python3 -m backend.hyperparam_sensitivity            # le balayage complet
    python3 -m backend.hyperparam_sensitivity --controle # la fidélité seule
"""

from __future__ import annotations

import json
import os
import statistics
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from pypfopt.black_litterman import BlackLittermanModel, market_implied_prior_returns
from pypfopt.efficient_frontier import EfficientFrontier
from pypfopt.exceptions import OptimizationError

from . import ablation_agents as ablation
from .chemins import chemin
from .noyau.config import (
    CRYPTO_RISK_FREE_RATE,
    LLM_CONFIDENCE_SCALE,
    TAU_BLACK_LITTERMAN,
    USDT_MAX_WEIGHT,
    USDT_TICKER,
)

OUTPUT_FILE = chemin("hyperparam_sensitivity.json")

# Les valeurs du projet, rassemblées ici pour que le point de référence du
# balayage soit lisible d'un coup d'œil — et pour qu'un test puisse vérifier
# qu'elles sont bien celles du moteur, jamais des copies qui dériveraient.
DEFAUTS = {
    "echelle_confiance": float(LLM_CONFIDENCE_SCALE),
    "ddof": 1,
    "tau": float(TAU_BLACK_LITTERMAN),
    "delta": None,  # celui de la période, stocké dans bl_diagnostics
    "plafond_usdt": float(USDT_MAX_WEIGHT),
}

# Les plages annoncées par le préenregistrement. Écrites ici une seule fois :
# un balayage dont les bornes divergeraient de sa fiche serait une expérience
# qui s'ajuste à son résultat.
PLAGES: Dict[str, List[float]] = {
    "echelle_confiance": [1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0],
    "ddof": [0, 1],
    "tau": [0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
    "delta": [1.0, 1.5, 2.5, 3.5, 5.0, 6.0],
    "plafond_usdt": [0.10, 0.20, 0.30, 0.40, 0.50],
}


# =============================================================================
# L'optimiseur, PARAMÉTRÉ
# =============================================================================

def allocation(
    caps: Dict[str, float],
    cov: pd.DataFrame,
    vues: Dict[str, float],
    confiances: Dict[str, float],
    delta: float,
    *,
    tau: float = DEFAUTS["tau"],
    plafond_usdt: float = DEFAUTS["plafond_usdt"],
) -> Dict[str, float]:
    """La chaîne du projet — prior → BL Idzorek → max Sharpe — rendue réglable.

    Une COPIE paramétrée plutôt qu'une modification de `allocation_pour` :
    celle-ci sert une analyse gelée (`market_cap_sensitivity`), et lui ajouter
    des paramètres ferait dépendre un chiffre publié d'un code écrit pour une
    autre question. Le contrôle de fidélité vérifie que les deux coïncident.
    """
    tickers = list(cov.columns)
    prior = market_implied_prior_returns(
        market_caps=pd.Series({t: caps[t] for t in tickers}),
        risk_aversion=delta,
        cov_matrix=cov,
        risk_free_rate=CRYPTO_RISK_FREE_RATE,
    )
    bl = BlackLittermanModel(
        cov,
        pi=prior,
        absolute_views={t: vues[t] for t in tickers},
        omega="idzorek",
        view_confidences=[confiances[t] for t in tickers],
        tau=tau,
    )
    bornes = (
        [(0, plafond_usdt) if t == USDT_TICKER else (0, 1) for t in tickers]
        if USDT_TICKER in tickers
        else (0, 1)
    )
    ef = EfficientFrontier(bl.bl_returns(), bl.bl_cov(), weight_bounds=bornes)
    try:
        ef.max_sharpe(risk_free_rate=CRYPTO_RISK_FREE_RATE)
    except (ValueError, OptimizationError):
        # Même repli que l'optimiseur du projet, et pour la même raison : sans
        # lui la période disparaîtrait, et l'échantillon serait biaisé vers
        # les fenêtres où le modèle est optimiste.
        ef = EfficientFrontier(bl.bl_returns(), bl.bl_cov(), weight_bounds=bornes)
        ef.min_volatility()
    return dict(ef.clean_weights())


def confiance_depuis_echantillons(
    echantillons: List[float], echelle: float, ddof: int
) -> Optional[float]:
    """`1 / (1 + echelle · σ)` — la formule du projet, ses deux constantes ouvertes.

    ⚠️ C'est le COUPLE que l'audit désigne comme risque n°1 : ni l'échelle 5
    ni le `ddof = 1` (défaut jamais écrit de `statistics.stdev`) ne sont
    justifiés nulle part. Sur N = 3, passer de n−1 à n change σ d'un facteur
    √(3/2) ≈ 1,22, et les deux effets se multiplient.

    Rend `None` quand la dispersion n'est pas calculable — moins de deux
    échantillons — plutôt qu'une valeur de repli : inventer une confiance
    serait exactement ce que le principe n°1 interdit.
    """
    if not echantillons or len(echantillons) < 2:
        return None
    if ddof >= len(echantillons):
        return None
    # ⚠️ **L'UNITÉ, et elle a invalidé un premier balayage entier.** Les
    # échantillons sont stockés en POINTS de pourcentage (`echantillons_pct`),
    # mais la formule de collecte applique σ en DÉCIMAL. Écrite en points, la
    # dispersion est 100 fois trop grande : la confiance de BTC tombait de
    # 0,9719 à 0,2573, et le balayage mesurait cette erreur au lieu du
    # paramètre. Vérifié contre les valeurs stockées par `controle_des_confiances`.
    valeurs = [float(x) / 100.0 for x in echantillons]
    sigma = (
        statistics.stdev(valeurs)
        if ddof == 1
        else float(np.std(np.asarray(valeurs, dtype=float), ddof=0))
    )
    return 1.0 / (1.0 + echelle * sigma)


# =============================================================================
# Les bras, recalculés sous un jeu de paramètres
# =============================================================================

def _vues_et_confiances_c(
    periode: Dict, tickers: List[str], echelle: float, ddof: int
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Le bras C sous une autre échelle de confiance.

    Les VUES ne bougent pas — elles sont ce que les agents ont dit, et aucun
    paramètre du modèle ne les réécrit. Seule la CONFIANCE se recalcule, parce
    qu'elle est une statistique des échantillons, pas une donnée.
    """
    vues = {t: float(periode["ai_views"][t]) for t in tickers}
    stockees = {t: float(periode["ai_confidences"][t]) for t in tickers}
    # ⚠️ **Aucun court-circuit sur les valeurs par défaut.** La première
    # version renvoyait les confiances STOCKÉES quand (échelle, ddof) valait
    # (5, 1), et recalculait ailleurs : le défaut était donc le seul point
    # exact du balayage, ce qui a produit un pic parfait sur la valeur du
    # projet — et masqué une erreur d'unité d'un facteur 100. On recalcule
    # TOUJOURS, et `controle_des_confiances` vérifie que le recalcul reproduit
    # le stocké au défaut.
    par_specialiste = periode.get("vues_par_specialiste") or {}
    confiances = {}
    for t in tickers:
        brut = par_specialiste.get(t) or {}
        recalculee = confiance_depuis_echantillons(
            brut.get("echantillons_pct") or [], echelle, ddof
        )
        # ⚠️ Repli sur la confiance STOCKÉE, jamais sur une constante : un actif
        # sans échantillons exploitables doit garder ce que la chaîne a
        # réellement produit, sinon le balayage mesurerait son propre repli.
        if recalculee is None:
            confiances[t] = stockees[t]
            continue

        # ⚠️⚠️ **L'AGENT MÈRE EST ENTRE LES DEUX, et l'oublier invalide tout.**
        # La chaîne pose `confiance = min(déclarée par le chef, mesurée chez le
        # spécialiste)` : seul le PLAFOND vient d'une dispersion, la valeur en
        # dessous est déclarée par l'agent mère (principe n°3, nuance écrite
        # dans README.md). L'échelle ne déplace donc que la moitié mesurée.
        #
        # Le plafond du chef ne figure pas tel quel dans la campagne, mais il
        # se RECONSTRUIT : si la confiance finale est strictement sous celle du
        # spécialiste, c'est que le chef a gagné le `min` et sa valeur EST la
        # finale ; si les deux coïncident, le chef n'a rien contraint et on ne
        # sait rien de plus que « ≥ spécialiste ».
        mesuree_stockee = brut.get("confiance")
        plafond_chef = None
        if mesuree_stockee is not None and stockees[t] < float(mesuree_stockee) - 1e-4:
            plafond_chef = stockees[t]
        confiances[t] = (
            min(plafond_chef, recalculee) if plafond_chef is not None else recalculee
        )
    return vues, confiances


def _contexte() -> Tuple[List[Dict], List[str], List[Dict], Dict[str, Dict], float]:
    """Tout ce que le balayage lit, chargé UNE fois depuis le harnais d'ablation.

    ⚠️ Les noms viennent d'une lecture de `ablation_agents`, pas d'une
    supposition : j'avais d'abord appelé cinq helpers qui n'existent pas
    (`vues_du_bras_b`, `TICKERS`, `TAUX`, `details_publies`, `horodatage`).
    Le piège du dépôt — supposer une API au lieu de la lire — payé une fois de
    plus, et attrapé avant d'avoir produit un seul chiffre.
    """
    from . import black_litterman as bl

    periodes = ablation.charger_bras_c()
    progression = sorted(
        ablation._charger(ablation.PROGRESS_A_B, "Le bras A/B"),
        key=lambda p: p["rebalance_date"],
    )
    resultats = ablation._charger(ablation.RESULTS_FILE, "Les résultats publiés")
    tickers = list(resultats["tickers"])
    details = resultats["period_details"]
    vues_b = {p["rebalance_date"]: p for p in progression}
    taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE
    return periodes, tickers, details, vues_b, taux


def bras_sous_parametres(
    periodes: List[Dict],
    tickers: List[str],
    vues_b: Dict[str, Dict],
    *,
    echelle: float,
    ddof: int,
    tau: float,
    delta: Optional[float],
    plafond_usdt: float,
) -> Dict[str, List[Dict[str, float]]]:
    """Recalcule C, B′ et D sous un jeu de paramètres.

    `delta = None` conserve celui de chaque période (celui de la collecte) ;
    une valeur le remplace sur toutes.
    """
    bras: Dict[str, List[Dict[str, float]]] = {"C": [], "B_prime": [], "D": []}

    for periode in periodes:
        caps, cov, delta_stocke = ablation.entrees_du_modele(periode, tickers)
        d = delta_stocke if delta is None else delta

        v_c, c_c = _vues_et_confiances_c(periode, tickers, echelle, ddof)
        bras["C"].append(
            allocation(caps, cov, v_c, c_c, d, tau=tau, plafond_usdt=plafond_usdt)
        )

        # Le bras D : les spécialistes SANS l'arbitrage de l'agent mère.
        v_d, c_d = ablation.vues_des_specialistes(periode, tickers)
        if v_d:
            bras["D"].append(
                allocation(caps, cov, v_d, c_d, d, tau=tau, plafond_usdt=plafond_usdt)
            )
        else:
            bras["D"].append(dict(bras["C"][-1]))

        # Le bras B′ : les vues de la campagne PUBLIÉE, le chemin des autres.
        # ⚠️ Sa confiance ne se recalcule PAS sous l'échelle balayée : le bras B
        # ne stocke aucun échantillon, seulement des confiances finales. Le
        # balayage de l'échelle ne dit donc rien de B′ — écrit ici pour que
        # personne ne lise l'inverse dans le tableau.
        b = vues_b[periode["rebalance_date"]]
        bras["B_prime"].append(
            allocation(
                caps, cov,
                {t: float(b["ai_views"][t]) for t in tickers},
                {t: float(b["ai_confidences"][t]) for t in tickers},
                d, tau=tau, plafond_usdt=plafond_usdt,
            )
        )
    return bras


# =============================================================================
# Le contrôle de fidélité — la condition de validité de tout le reste
# =============================================================================

def controle_des_confiances(periodes: List[Dict], tickers: List[str]) -> Dict:
    """Au défaut, le RECALCUL reproduit-il les confiances stockées ?

    ⚠️ Ce contrôle existe parce que son absence a coûté un balayage entier.
    Sans lui, une erreur d'unité dans `confiance_depuis_echantillons` produit
    un balayage d'allure parfaitement crédible — et faux —, avec un pic pile
    sur la valeur du projet qu'on serait tenté de lire comme un résultat.
    """
    ecart = 0.0
    compares = 0
    for periode in periodes:
        par_specialiste = periode.get("vues_par_specialiste") or {}
        for t in tickers:
            brut = par_specialiste.get(t) or {}
            recalculee = confiance_depuis_echantillons(
                brut.get("echantillons_pct") or [],
                DEFAUTS["echelle_confiance"],
                DEFAUTS["ddof"],
            )
            stockee = brut.get("confiance")
            if recalculee is None or stockee is None:
                continue
            ecart = max(ecart, abs(recalculee - float(stockee)))
            compares += 1
    # 1e-4 et non 1e-9 : les confiances sont stockées ARRONDIES à quatre
    # décimales dans la campagne.
    return {"ecart_max": ecart, "compares": compares, "fidele": ecart < 1e-4}


def controle_de_fidelite(periodes: List[Dict], tickers: List[str]) -> Dict:
    """À paramètres par défaut, reproduit-on les poids STOCKÉS ?

    Si non, le balayage parlerait d'un autre modèle que celui qui a produit
    les chiffres publiés. On ne produit alors aucun tableau.
    """
    ecart_stockees = 0.0
    ecart_recalculees = 0.0
    for periode in periodes:
        caps, cov, delta = ablation.entrees_du_modele(periode, tickers)
        stocke = periode["weights"]

        # (a) avec les confiances STOCKÉES telles quelles — le chemin des
        #     chiffres publiés. Doit tomber à zéro EXACT.
        v = {t: float(periode["ai_views"][t]) for t in tickers}
        c_stockees = {t: float(periode["ai_confidences"][t]) for t in tickers}
        a = allocation(caps, cov, v, c_stockees, delta)
        ecart_stockees = max(
            ecart_stockees,
            max(abs(a.get(t, 0.0) - stocke.get(t, 0.0)) for t in tickers),
        )

        # (b) avec les confiances RECALCULÉES depuis les échantillons bruts —
        #     le chemin du balayage. Ne peut PAS tomber à zéro exact : la
        #     campagne stocke les confiances arrondies à quatre décimales, et
        #     cet arrondi se propage aux poids. Mesurer les deux montre que
        #     l'écart résiduel est bien cet arrondi, et rien d'autre.
        _, c_recalc = _vues_et_confiances_c(
            periode, tickers, DEFAUTS["echelle_confiance"], DEFAUTS["ddof"]
        )
        b = allocation(caps, cov, v, c_recalc, delta)
        ecart_recalculees = max(
            ecart_recalculees,
            max(abs(b.get(t, 0.0) - stocke.get(t, 0.0)) for t in tickers),
        )

    return {
        "ecart_avec_confiances_stockees": ecart_stockees,
        "ecart_avec_confiances_recalculees": ecart_recalculees,
        "fidele": ecart_stockees < 1e-9 and ecart_recalculees < 1e-3,
    }


# =============================================================================
# Le balayage
# =============================================================================

def _net_cumule(
    poids: List[Dict[str, float]], details: List[Dict], tickers: List[str], taux: float
) -> Tuple[float, float]:
    """Rendements bruts et nets cumulés, par la comptabilité du projet.

    `ablation.series` est la MÊME fonction que celle des chiffres publiés :
    en réécrire une seconde ici ferait diverger deux comptabilités, et l'écart
    mesuré parlerait de cette divergence plutôt que des paramètres.
    """
    bruts, nets = ablation.series({"x": poids}, details, tickers, taux)
    return float(np.prod(1 + bruts["x"]) - 1), float(np.prod(1 + nets["x"]) - 1)


def balayer(periodes: List[Dict], tickers: List[str], details: List[Dict],
            vues_b: Dict[str, Dict], taux: float) -> Dict:
    """Un paramètre à la fois, les autres au défaut — un balayage univarié.

    ⚠️ Univarié et ASSUMÉ tel : un plan factoriel complet sur cinq paramètres
    ferait 2 940 points, soit des heures de solveur, et surtout il répondrait
    à une autre question. Celle du préenregistrement est « le classement
    tient-il quand ON déplace un réglage », pas « existe-t-il un coin de
    l'espace des paramètres où il tombe ». La limite est écrite dans la fiche.
    """
    resultats: Dict[str, List[Dict]] = {}
    for nom, valeurs in PLAGES.items():
        points = []
        for v in valeurs:
            params = {
                "echelle": DEFAUTS["echelle_confiance"],
                "ddof": DEFAUTS["ddof"],
                "tau": DEFAUTS["tau"],
                "delta": DEFAUTS["delta"],
                "plafond_usdt": DEFAUTS["plafond_usdt"],
            }
            params["echelle" if nom == "echelle_confiance" else nom] = (
                int(v) if nom == "ddof" else float(v)
            )
            bras = bras_sous_parametres(periodes, tickers, vues_b, **params)
            mesures = {}
            for cle, poids in bras.items():
                brut, net = _net_cumule(poids, details, tickers, taux)
                mesures[cle] = {"brut": brut, "net": net}
            points.append({
                "valeur": v,
                "par_bras": mesures,
                "C_devant_B_prime": mesures["C"]["net"] > mesures["B_prime"]["net"],
                "C_devant_D": mesures["C"]["net"] > mesures["D"]["net"],
            })
            print(
                f"  {nom:20} = {v!s:>6} → C {mesures['C']['net']:+7.2%} · "
                f"B′ {mesures['B_prime']['net']:+7.2%} · D {mesures['D']['net']:+7.2%}"
            )
        resultats[nom] = points
    return resultats


def synthetiser(balayage: Dict) -> Dict:
    """Amplitude par paramètre, et stabilité du classement."""
    amplitudes = {}
    for nom, points in balayage.items():
        nets = [p["par_bras"]["C"]["net"] for p in points]
        amplitudes[nom] = {
            "min": min(nets), "max": max(nets), "amplitude": max(nets) - min(nets),
        }
    tous = [p for points in balayage.values() for p in points]
    return {
        "amplitudes": amplitudes,
        "parametre_le_plus_influent": max(
            amplitudes, key=lambda k: amplitudes[k]["amplitude"]
        ),
        "parametre_le_moins_influent": min(
            amplitudes, key=lambda k: amplitudes[k]["amplitude"]
        ),
        "points_total": len(tous),
        "part_C_devant_B_prime": sum(p["C_devant_B_prime"] for p in tous) / len(tous),
        "part_C_devant_D": sum(p["C_devant_D"] for p in tous) / len(tous),
    }


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not ablation.charger_bras_c():
        print("La campagne du bras C est absente : rien à balayer.")
        return 1
    periodes, tickers, details, vues_b, taux = _contexte()

    print("CONTRÔLE 1 — le recalcul des confiances reproduit-il le stocké ?")
    ctrl_conf = controle_des_confiances(periodes, tickers)
    print(f"  écart maximal sur {ctrl_conf['compares']} couples : "
          f"{ctrl_conf['ecart_max']:.2e}")
    if not ctrl_conf["fidele"]:
        print("  ✗ INFIDÈLE — le balayage mesurerait cette erreur, pas le paramètre.")
        return 1
    print("  ✓ fidèle\n")

    print("CONTRÔLE 2 — le rejeu reproduit-il les poids stockés ?")
    ctrl = controle_de_fidelite(periodes, tickers)
    print(f"  avec les confiances STOCKÉES    : "
          f"{ctrl['ecart_avec_confiances_stockees']:.2e}  (doit être nul)")
    print(f"  avec les confiances RECALCULÉES : "
          f"{ctrl['ecart_avec_confiances_recalculees']:.2e}  "
          f"(arrondi à 4 décimales des confiances stockées)")
    if not ctrl["fidele"]:
        print("  ✗ INFIDÈLE — aucun tableau ne sera produit : le balayage "
              "parlerait d'un autre modèle que celui des chiffres publiés.")
        return 1
    print("  ✓ fidèle — le balayage parle bien du vrai modèle.\n")
    if "--controle" in argv:
        return 0

    print("BALAYAGE (univarié, les autres paramètres au défaut)")
    balayage = balayer(periodes, tickers, details, vues_b, taux)
    synthese = synthetiser(balayage)

    rapport = {
        "genere_le": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "preenregistrement": "experiments/preenregistrements/16-sensibilite-hyperparametres.md",
        "controle_des_confiances": ctrl_conf,
        "controle_de_fidelite": ctrl,
        "defauts": {k: v for k, v in DEFAUTS.items()},
        "plages": PLAGES,
        "balayage": balayage,
        "synthese": synthese,
    }
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(rapport, f, indent=2, ensure_ascii=False, allow_nan=False)

    print("\nSYNTHÈSE")
    for nom, a in sorted(
        synthese["amplitudes"].items(), key=lambda kv: -kv[1]["amplitude"]
    ):
        print(f"  {nom:20} amplitude du net cumulé de C : {a['amplitude']:6.2%} "
              f"[{a['min']:+.2%} ; {a['max']:+.2%}]")
    print(f"\n  C devant B′ sur {synthese['part_C_devant_B_prime']:.0%} "
          f"des {synthese['points_total']} points")
    print(f"  C devant D  sur {synthese['part_C_devant_D']:.0%} des points")
    print(f"\nÉcrit dans {os.path.basename(OUTPUT_FILE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
