#!/usr/bin/env python3
"""Sensibilité du classement au barème de frais.

Le résultat publié tient dans une tension : la stratégie IA produit le
meilleur rendement BRUT des neuf (+36,06 %) et finit TROISIÈME en net
(+32,37 %), parce qu'elle échange 58,8 % du portefeuille à chaque
rebalancement. Tout cet écart tient dans un barème de 0,15 %.

Un barème est une hypothèse, pas une donnée. Selon la place et le volume, un
aller-retour crypto coûte de 0,02 % (institutionnel) à 0,60 % (particulier
sur Coinbase). Le classement publié dépend donc d'un chiffre choisi — ce
script dit exactement à partir de quel niveau il bascule.

Méthode : les poids et les rendements réalisés sont déjà figés dans
`backtest_results.json`, et ne dépendent pas du barème (aucune stratégie du
projet n'optimise en tenant compte des frais). Rejouer un barème est donc de
l'arithmétique sur des données existantes — aucun appel de modèle, aucun
accès réseau, aucune recollecte.

Garde-fou : au barème publié, ce script doit reproduire `backtest_results.json`
au bit près. Sinon il s'arrête. Un chiffre de sensibilité issu d'un modèle de
coût qui diverge de celui du projet ne vaudrait rien.

Usage : python3 -m backend.fee_sensitivity
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Tuple

import pandas as pd

from . import black_litterman as bl

RESULTS_FILE = "backtest_results.json"
OUTPUT_FILE = "fee_sensitivity.json"

# Le modèle de coût du projet est `turnover × (frais + glissement)` : seule
# la SOMME entre dans le calcul. « 0,10 % de frais + 0,05 % de glissement »
# et « 0,15 % tout compris » sont donc rigoureusement indiscernables. On
# balaie la somme, et on l'appelle « coût tout compris » pour éviter de
# laisser croire à deux leviers indépendants.
TAUX_PUBLIE = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE

# Paliers commentés dans le rapport. Ancrages réels : institutionnel/maker
# agressif ~0,02–0,05 % ; Binance taker 0,10 % ; Kraken taker 0,26 % ;
# Coinbase particulier faible volume jusqu'à 0,60 %.
PALIERS = [0.0, 0.0005, 0.0010, 0.0015, 0.0020, 0.0026, 0.0030, 0.0050, 0.0100]

# Grille de balayage pour localiser les basculements de classement. Pas de
# 1 point de base jusqu'à 2 % : au-delà, plus aucune stratégie active n'est
# défendable et la question ne se pose plus.
GRILLE = [i / 10000.0 for i in range(0, 201)]

# Tolérance du contrôle de reproduction. 1e-12 serait exigé si le calcul
# était identique instruction par instruction ; il l'est ici (mêmes
# fonctions, mêmes données), donc 1e-9 laisse seulement la place au
# aller-retour JSON des flottants.
TOLERANCE = 1e-9


class ModeleDivergent(RuntimeError):
    """Le rejeu ne reproduit pas les chiffres publiés — refus de continuer."""


def charger_periodes() -> Tuple[List[Dict], Dict, List[str]]:
    if not os.path.exists(RESULTS_FILE):
        raise FileNotFoundError(
            f"{RESULTS_FILE} est absent — lancer refresh_backtest_results.py d'abord."
        )
    with open(RESULTS_FILE) as f:
        resultats = json.load(f)
    details = sorted(resultats["period_details"], key=lambda d: d["rebalance_date"])
    tickers = resultats.get("tickers", bl.TICKERS)
    return details, resultats, tickers


def rejouer(details: List[Dict], tickers: List[str], taux: float) -> Dict[str, Dict]:
    """Rejoue les 31 périodes avec un coût tout compris de `taux` par unité de
    notionnel échangé.

    Les poids ne sont PAS recalculés : aucune stratégie du projet n'optimise
    en fonction des frais, donc son allocation cible est la même quel que
    soit le barème. Y compris `ia_partial`, dont la règle de rebalancement
    partiel ne regarde que les poids, jamais les coûts. Ce qui change est
    uniquement ce que chaque échange coûte.
    """
    strategies = list(details[0]["weights"].keys())
    rendements_nets: Dict[str, List[float]] = {n: [] for n in strategies}
    rendements_bruts: Dict[str, List[float]] = {n: [] for n in strategies}
    turnovers: Dict[str, List[float]] = {n: [] for n in strategies}
    couts: Dict[str, List[float]] = {n: [] for n in strategies}

    poids_precedents: Dict[str, Dict[str, float]] = {}
    realise_precedent: Dict[str, float] = {}
    durees: List[int] = []

    for detail in details:
        realise = detail["actual_returns"]
        for nom in strategies:
            poids = detail["weights"][nom]
            brut = sum(poids.get(t, 0.0) * realise[t] for t in tickers)

            # Fonction du projet, pas une réimplémentation : la dérive des
            # poids entre deux dates est la subtilité qui distingue un
            # turnover juste d'un turnover surestimé.
            turnover = bl.compute_turnover(
                poids_precedents.get(nom), poids, realise_precedent, tickers
            )
            cout = turnover * taux

            rendements_bruts[nom].append(brut)
            rendements_nets[nom].append(brut - cout)
            turnovers[nom].append(turnover)
            couts[nom].append(cout)
            poids_precedents[nom] = poids

        realise_precedent = realise
        durees.append(
            (pd.Timestamp(detail["next_date"]) - pd.Timestamp(detail["rebalance_date"])).days
        )

    periodes_par_an = 365.25 / (sum(durees) / len(durees))

    metriques = {}
    for nom in strategies:
        m = bl.compute_performance_metrics(rendements_nets[nom], periodes_par_an)
        richesse_brute = 1.0
        for r in rendements_bruts[nom]:
            richesse_brute *= 1 + r
        m["gross_cumulative_return"] = richesse_brute - 1.0
        m["avg_turnover"] = sum(turnovers[nom]) / len(turnovers[nom])
        m["total_cost"] = sum(couts[nom])
        metriques[nom] = m
    return metriques


def controler_reproduction(details: List[Dict], resultats: Dict, tickers: List[str]) -> None:
    """Refuse de produire une analyse si le rejeu ne retrouve pas les chiffres
    publiés au barème publié.

    C'est le seul garde-fou qui compte ici : tout le reste du script est un
    balayage du même calcul. S'il diverge à 0,15 %, il diverge partout, et
    les seuils de bascule seraient faux sans que rien ne le signale.
    """
    rejeu = rejouer(details, tickers, TAUX_PUBLIE)
    publie = resultats["metrics_by_strategy"]

    ecarts = []
    for nom, attendu in publie.items():
        obtenu = rejeu[nom]
        for cle in ("cumulative_return", "gross_cumulative_return",
                    "sharpe_ratio", "max_drawdown", "avg_turnover", "total_cost"):
            delta = abs(obtenu[cle] - attendu[cle])
            if delta > TOLERANCE:
                ecarts.append(f"{nom}.{cle} : {obtenu[cle]!r} vs {attendu[cle]!r} (Δ={delta:.2e})")

    if ecarts:
        raise ModeleDivergent(
            "Le rejeu ne reproduit pas backtest_results.json au barème publié "
            f"({TAUX_PUBLIE:.4%}) :\n  " + "\n  ".join(ecarts)
        )
    print(f"[Contrôle] Rejeu conforme à {RESULTS_FILE} au barème publié "
          f"({TAUX_PUBLIE * 100:.2f} %), sur {len(publie)} stratégies. ✓")


def classement(metriques: Dict[str, Dict]) -> List[str]:
    return sorted(metriques, key=lambda n: -metriques[n]["cumulative_return"])


def bascule(details: List[Dict], tickers: List[str], a: str, b: str,
            cache: Dict[float, Dict]) -> float | None:
    """Taux auquel `a` dépasse `b` en rendement net cumulé.

    On repère d'abord un changement de signe sur la grille plutôt que de
    supposer la monotonie : la richesse est un PRODUIT de facteurs
    (1 + brut − turnover·taux), et rien ne garantit a priori que l'écart
    entre deux stratégies soit monotone. Une fois l'intervalle encadré, une
    bissection donne le seuil au point de base près.
    """
    def ecart(taux: float) -> float:
        if taux not in cache:
            cache[taux] = rejouer(details, tickers, taux)
        m = cache[taux]
        return m[a]["cumulative_return"] - m[b]["cumulative_return"]

    borne_gauche = None
    for i in range(len(GRILLE) - 1):
        g, d = GRILLE[i], GRILLE[i + 1]
        if ecart(g) * ecart(d) <= 0 and ecart(g) != ecart(d):
            borne_gauche = (g, d)
            break
    if borne_gauche is None:
        return None

    g, d = borne_gauche
    for _ in range(60):
        m = (g + d) / 2
        if ecart(g) * ecart(m) <= 0:
            d = m
        else:
            g = m
    return (g + d) / 2


def pct(x: float, n: int = 2) -> str:
    return f"{100 * x:+.{n}f} %"


def rapport(sortie: Dict, labels: Dict[str, str]) -> None:
    print()
    print("=" * 92)
    print("SENSIBILITÉ DU CLASSEMENT AU BARÈME DE FRAIS — campagne v2, 31 périodes")
    print("=" * 92)
    print()
    print("  Le modèle de coût n'utilise que la SOMME frais + glissement :")
    print("  « 0,10 % + 0,05 % » et « 0,15 % tout compris » sont indiscernables.")
    print()

    print("-- Classement net selon le coût tout compris " + "-" * 45)
    print()
    entete = f"   {'coût':>8}  " + "  ".join(f"{labels[n][:11]:>11}" for n in sortie["ordre_colonnes"])
    print(entete)
    for palier in sortie["paliers"]:
        taux = palier["taux"]
        marque = " ←" if abs(taux - TAUX_PUBLIE) < 1e-12 else "  "
        ligne = f"   {taux * 100:6.2f} %{marque}"
        for nom in sortie["ordre_colonnes"]:
            ligne += f"  {palier['net'][nom] * 100:+10.2f}%"
        print(ligne)
    print()
    print("   (← barème publié)")
    print()

    print("-- Rang de la stratégie IA " + "-" * 63)
    print()
    for palier in sortie["paliers"]:
        rang = palier["rang_ia"]
        devant = palier["devant_ia"]
        devant_txt = ", ".join(labels[n] for n in devant) if devant else "personne"
        print(f"   {palier['taux'] * 100:5.2f} %  →  rang {rang}/9   devant elle : {devant_txt}")
    print()

    print("-- Seuils de bascule " + "-" * 69)
    print()
    for b in sortie["bascules"]:
        if b["taux"] is None:
            print(f"   {b['libelle']:<52} jamais sur 0–2 %")
        else:
            print(f"   {b['libelle']:<52} {b['taux'] * 100:6.3f} %")
    print()

    print("-- Ancrages réels (coût aller simple, place au comptant) " + "-" * 33)
    print()
    for nom, taux in sortie["ancrages"]:
        print(f"   {nom:<44} {taux * 100:6.2f} %")
    print()
    print("=" * 92)


def main() -> None:
    details, resultats, tickers = charger_periodes()
    labels = resultats["strategy_labels"]

    controler_reproduction(details, resultats, tickers)

    cache: Dict[float, Dict] = {}

    def metriques(taux: float) -> Dict:
        if taux not in cache:
            cache[taux] = rejouer(details, tickers, taux)
        return cache[taux]

    # Colonnes retenues pour la lecture : les stratégies qui bougent de rang
    # dans la plage, plus les deux témoins passifs qui n'y bougent jamais.
    ordre_colonnes = ["ia", "btc_hold", "risk_parity", "ia_partial", "equal_weight"]

    paliers = []
    for taux in PALIERS:
        m = metriques(taux)
        ordre = classement(m)
        rang_ia = ordre.index("ia") + 1
        paliers.append({
            "taux": taux,
            "net": {n: m[n]["cumulative_return"] for n in m},
            "sharpe": {n: m[n]["sharpe_ratio"] for n in m},
            "cout_total": {n: m[n]["total_cost"] for n in m},
            "classement": ordre,
            "rang_ia": rang_ia,
            "devant_ia": ordre[:rang_ia - 1],
        })

    bascules = [
        {"libelle": "IA passe devant BTC achat-conservation (rang 1)",
         "taux": bascule(details, tickers, "ia", "btc_hold", cache)},
        {"libelle": "IA passe devant Risk Parity (rang 2)",
         "taux": bascule(details, tickers, "ia", "risk_parity", cache)},
        {"libelle": "IA repasse sous l'équipondéré (rang 4)",
         "taux": bascule(details, tickers, "equal_weight", "ia", cache)},
        {"libelle": "IA repasse sous son propre rebalancement partiel",
         "taux": bascule(details, tickers, "ia_partial", "ia", cache)},
    ]

    sortie = {
        "campagne": "v2 (horizon corrigé)",
        "n_periodes": len(details),
        "taux_publie": TAUX_PUBLIE,
        "note_modele": ("Le coût vaut turnover × (frais + glissement) ; seule la somme "
                        "entre dans le calcul, le partage entre les deux est arbitraire."),
        "ordre_colonnes": ordre_colonnes,
        "paliers": paliers,
        "bascules": bascules,
        "ancrages": [
            ("Institutionnel / maker agressif", 0.0002),
            ("Binance spot, taker", 0.0010),
            ("Barème publié du projet", 0.0015),
            ("Kraken spot, taker", 0.0026),
            ("Coinbase particulier, faible volume", 0.0060),
        ],
        "grille": [
            {"taux": t,
             "net": {n: metriques(t)[n]["cumulative_return"] for n in metriques(t)},
             "rang_ia": classement(metriques(t)).index("ia") + 1}
            for t in GRILLE
        ],
    }

    rapport(sortie, labels)

    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sortie, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OUTPUT_FILE)
    print(f"\nÉcrit : {OUTPUT_FILE}\n")


if __name__ == "__main__":
    main()
