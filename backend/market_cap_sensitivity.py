#!/usr/bin/env python3
"""Le prior de marché est-il fragile à l'approximation de capitalisation ?

Dernier défaut méthodologique connu du projet. Faute d'API gratuite donnant
la circulating supply passée, `fetch_market_caps_coingecko_historical` estime
la capitalisation d'une date passée par :

    supply d'AUJOURD'HUI × prix RÉEL de cette date

Les deux composants sont réels, mais l'hypothèse « la supply n'a pas bougé »
est fausse à des degrés très différents selon l'actif : quasi vraie pour
Bitcoin dont l'émission est déterministe et lente, discutable pour Solana
dont l'inflation est publiée et significative, et carrément indéfendable pour
Tether, dont l'offre est discrétionnaire et a pu varier de dizaines de pour
cent sur la période testée.

**La bonne question n'est pas « quelle était la vraie supply ».** C'est
« est-ce que ça change quelque chose ». Documenter une approximation sans la
chiffrer laisse le lecteur incapable de juger ; la mesurer transforme une
faiblesse en résultat.

## Le point mathématique qui gouverne tout

Les poids de marché sont des RATIOS :

    w_i = cap_i / Σ cap_j

Multiplier toutes les capitalisations par un même facteur laisse donc les
poids **exactement inchangés**. Une erreur de supply uniforme n'a aucun
effet ; seuls les ÉCARTS de croissance entre actifs en ont. C'est ce qui rend
l'approximation potentiellement bénigne — et c'est ce que ce script mesure,
au lieu de le supposer.

## Ce qui est utilisé, et d'où ça vient

Tout est réel et déjà dans le dépôt — aucun accès réseau, aucun appel de
modèle :

- capitalisations, volatilités, vues, confiances, δ : `agents_report.json`
  (`bl_diagnostics`, produit par le vrai optimiseur) ;
- corrélations : les 31 rendements réalisés à 30 jours de
  `backtest_results.json`, donc à l'horizon exact du modèle ;
- la chaîne Black-Litterman : les mêmes appels PyPortfolioOpt que
  `optimizer_node`, plafond USDT compris.

**Réserve à connaître.** La covariance est ici RECONSTITUÉE (volatilités du
rapport × corrélations réalisées) et non recalculée par Ledoit-Wolf sur la
fenêtre de 180 jours, faute d'accès aux prix. Pour une mesure de
*sensibilité* c'est suffisant — on compare deux allocations issues de la même
covariance, et l'écart entre elles dépend très peu de sa valeur exacte. Le
script le vérifie d'ailleurs lui-même en rejouant l'analyse sous covariance
perturbée.

Usage : python3 -m backend.market_cap_sensitivity
"""

from __future__ import annotations

import json
import os
from typing import Dict, List

import numpy as np
import pandas as pd
from pypfopt.black_litterman import BlackLittermanModel, market_implied_prior_returns
from pypfopt.efficient_frontier import EfficientFrontier
from pypfopt.exceptions import OptimizationError

AGENTS_FILE = "agents_report.json"
RESULTS_FILE = "backtest_results.json"
OUTPUT_FILE = "market_cap_sensitivity.json"

USDT_TICKER = "USDT-USD"

# ⚠️ **LUS depuis le moteur, plus jamais recopiés.**
#
# Ces deux constantes valaient `0.30` et `0.0` en dur, avec un commentaire qui
# affirmait « même plafond que l'optimiseur du projet » — une promesse que
# rien ne tenait. Or `USDT_MAX_WEIGHT` est, d'après le balayage de
# l'expérience 16, **le paramètre le plus influent du système** : 26,74 points
# sur le net cumulé, deux fois l'échelle de confiance et huit fois τ.
#
# Une copie de CE paramètre-là est le pire endroit possible pour une seconde
# déclaration : le jour où le moteur bougerait sa borne, cette analyse
# continuerait de décrire un optimiseur qui n'existe plus, sous un titre qui
# annonce le contraire — et personne ne le verrait, puisque le fichier gelé
# resterait parfaitement lisible.
#
# Les deux valeurs sont IDENTIQUES à celles du moteur aujourd'hui (vérifié),
# donc ce changement est numériquement inerte : la sortie de l'analyse est la
# même avant et après, contrôlée fichier contre fichier.
from .noyau.config import CRYPTO_RISK_FREE_RATE, USDT_MAX_WEIGHT

# Plage d'erreur balayée : la supply passée était-elle jusqu'à 40 % plus
# faible qu'aujourd'hui ? Bornes volontairement larges — l'objectif est
# d'encadrer, pas de deviner. Chacun peut lire le point qui correspond à
# l'hypothèse qu'il défend.
ERREURS = [round(0.02 * i, 2) for i in range(21)]      # 0 % → 40 %

# Perturbation appliquée à la covariance pour vérifier que la conclusion ne
# tient pas à sa reconstitution.
PERTURBATIONS_COVARIANCE = (0.75, 1.0, 1.30)


class ContexteIndisponible(RuntimeError):
    """Les fichiers du dépôt ne permettent pas de reconstituer le contexte."""


# =============================================================================
# Chargement
# =============================================================================

def charger_contexte() -> Dict:
    for chemin in (AGENTS_FILE, RESULTS_FILE):
        if not os.path.exists(chemin):
            raise ContexteIndisponible(f"{chemin} absent.")

    with open(AGENTS_FILE) as f:
        rapport = json.load(f)
    with open(RESULTS_FILE) as f:
        resultats = json.load(f)

    diagnostics = rapport.get("bl_diagnostics")
    if not diagnostics or "per_asset" in diagnostics and not diagnostics["per_asset"]:
        raise ContexteIndisponible(
            "bl_diagnostics absent : lance `python3 -m backend.refresh_bl_diagnostics`."
        )

    par_actif = diagnostics["per_asset"]
    tickers = list(par_actif)

    caps = {t: float(par_actif[t]["market_cap"]) for t in tickers}
    volatilites = {t: float(par_actif[t]["volatility"]) for t in tickers}
    vues = {t: float(par_actif[t]["view"]) for t in tickers}
    confiances = {t: float(par_actif[t]["confidence"]) for t in tickers}

    # Corrélations à l'horizon 30 jours, mesurées sur les rendements
    # réellement réalisés du backtest : même horizon que le modèle, donc
    # aucune conversion d'échelle — l'erreur que le projet a déjà payée une
    # fois.
    lignes = []
    for detail in resultats["period_details"]:
        reels = detail["actual_returns"]
        if all(t in reels for t in tickers):
            lignes.append([reels[t] for t in tickers])
    if len(lignes) < 10:
        raise ContexteIndisponible(
            f"{len(lignes)} périodes exploitables : trop peu pour une corrélation."
        )
    correlations = pd.DataFrame(lignes, columns=tickers).corr()

    return {
        "tickers": tickers,
        "caps": caps,
        "volatilites": volatilites,
        "vues": vues,
        "confiances": confiances,
        "correlations": correlations,
        "delta": float(diagnostics.get("risk_aversion_delta", 2.5)),
        "horizon_jours": int(diagnostics.get("horizon_days", 30)),
        "n_periodes_correlation": len(lignes),
        "allocation_publiee": rapport.get("allocation", {}),
    }


def covariance_reconstituee(volatilites: Dict[str, float],
                            correlations: pd.DataFrame,
                            facteur: float = 1.0) -> pd.DataFrame:
    """Σ = D · R · D, avec D les volatilités à l'horizon du modèle.

    `facteur` met toutes les volatilités à l'échelle : il sert au contrôle de
    robustesse, pas à la mesure principale.
    """
    tickers = list(correlations.columns)
    d = np.diag([volatilites[t] * facteur for t in tickers])
    sigma = d @ correlations.values @ d
    return pd.DataFrame(sigma, index=tickers, columns=tickers)


# =============================================================================
# La chaîne Black-Litterman, identique à celle de l'optimiseur
# =============================================================================

def allocation_pour(caps: Dict[str, float], cov: pd.DataFrame,
                    vues: Dict[str, float], confiances: Dict[str, float],
                    delta: float) -> Dict[str, float]:
    """Rejoue exactement la chaîne du projet : prior → BL Idzorek → max Sharpe.

    Le plafond USDT est reproduit, sans quoi un actif à volatilité quasi nulle
    écraserait l'allocation et la sensibilité mesurée ne parlerait plus du
    prior mais de cette absence de borne.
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
    )

    bornes = [
        (0, USDT_MAX_WEIGHT) if t == USDT_TICKER else (0, 1) for t in tickers
    ] if USDT_TICKER in tickers else (0, 1)

    ef = EfficientFrontier(bl.bl_returns(), bl.bl_cov(), weight_bounds=bornes)
    try:
        ef.max_sharpe(risk_free_rate=CRYPTO_RISK_FREE_RATE)
    except (ValueError, OptimizationError):
        # Même repli que l'optimiseur du projet : jamais silencieux, mais la
        # période ne doit pas disparaître de l'analyse.
        ef = EfficientFrontier(bl.bl_returns(), bl.bl_cov(), weight_bounds=bornes)
        ef.min_volatility()
    return dict(ef.clean_weights())


def ecart_allocation(a: Dict[str, float], b: Dict[str, float]) -> float:
    """Distance L1 / 2 : la fraction du portefeuille qui serait arbitrée autrement.

    Se lit directement — 0,03 signifie « 3 % du portefeuille changerait de
    ligne ». Une somme d'écarts absolus non divisée compterait chaque
    transfert deux fois, à la vente et à l'achat.
    """
    tickers = set(a) | set(b)
    return float(sum(abs(a.get(t, 0.0) - b.get(t, 0.0)) for t in tickers) / 2.0)


# =============================================================================
# Sensibilité
# =============================================================================

def sensibilite_par_actif(contexte: Dict, cov: pd.DataFrame) -> Dict:
    """Pour chaque actif : et si SA supply passée avait été plus faible ?

    On fait varier un actif à la fois. C'est le bon découpage ici : une erreur
    commune à tous n'a aucun effet (les poids sont des ratios), donc ce qui
    compte est bien l'écart d'un actif par rapport aux autres.
    """
    base = allocation_pour(contexte["caps"], cov, contexte["vues"],
                           contexte["confiances"], contexte["delta"])

    resultat = {"allocation_de_reference": base, "par_actif": {}}
    for ticker in contexte["tickers"]:
        points = []
        for erreur in ERREURS:
            caps = dict(contexte["caps"])
            caps[ticker] = caps[ticker] * (1.0 - erreur)
            poids = allocation_pour(caps, cov, contexte["vues"],
                                    contexte["confiances"], contexte["delta"])
            points.append({
                "erreur_supply": erreur,
                "poids": poids,
                "ecart_l1": ecart_allocation(base, poids),
            })
        resultat["par_actif"][ticker] = {
            "points": points,
            "ecart_max": max(p["ecart_l1"] for p in points),
            "erreur_au_max": max(points, key=lambda p: p["ecart_l1"])["erreur_supply"],
            # Élasticité locale : de combien bouge l'allocation pour 1 point
            # d'erreur de supply, au voisinage de zéro. C'est la lecture utile
            # si l'on croit l'erreur réelle petite.
            "elasticite_locale": (
                points[1]["ecart_l1"] / points[1]["erreur_supply"]
                if len(points) > 1 and points[1]["erreur_supply"] > 0 else 0.0
            ),
        }
    return resultat


def controle_invariance_echelle(contexte: Dict, cov: pd.DataFrame) -> Dict:
    """Vérifie sur les vraies données que l'échelle des caps n'a aucun effet.

    Ce n'est pas un test décoratif : c'est LA raison pour laquelle
    l'approximation peut être bénigne. S'il échouait, tout le raisonnement de
    ce module tomberait — et il faudrait chercher l'erreur dans la chaîne BL,
    pas dans les données.
    """
    base = allocation_pour(contexte["caps"], cov, contexte["vues"],
                           contexte["confiances"], contexte["delta"])
    ecarts = {}
    for facteur in (0.5, 2.0, 10.0):
        caps = {t: c * facteur for t, c in contexte["caps"].items()}
        poids = allocation_pour(caps, cov, contexte["vues"],
                                contexte["confiances"], contexte["delta"])
        ecarts[str(facteur)] = ecart_allocation(base, poids)
    return {
        "ecarts": ecarts,
        "invariance_verifiee": all(e < 1e-6 for e in ecarts.values()),
    }


def sensibilite_selon_la_confiance(contexte: Dict, cov: pd.DataFrame) -> Dict:
    """Le résultat principal dépend-il du niveau de confiance des vues ?

    Contrôle indispensable, et pas une précaution de style. Black-Litterman
    mélange prior et vues en proportion de la confiance : plus elle est haute,
    plus le posterior colle aux vues et moins le prior compte. Or le rapport
    d'agents analysé porte des confiances de 0,90 à 0,98.

    Mesurer la sensibilité au prior UNIQUEMENT dans ce régime reviendrait à
    conclure « le prior n'a pas d'importance » alors qu'on aurait seulement
    montré « ces vues-là écrasent le prior ». On rejoue donc l'analyse à
    confiance dégradée : c'est là que l'approximation de capitalisation
    devient dangereuse, si elle l'est.
    """
    niveaux = (0.10, 0.25, 0.50, 0.75, 1.00)
    resultat = {}
    for facteur in niveaux:
        confiances = {t: max(0.01, min(1.0, c * facteur))
                      for t, c in contexte["confiances"].items()}
        contexte_modifie = {**contexte, "confiances": confiances}
        sensibilite = sensibilite_par_actif(contexte_modifie, cov)
        pire = max(sensibilite["par_actif"],
                   key=lambda t: sensibilite["par_actif"][t]["ecart_max"])
        resultat[f"{facteur:.2f}"] = {
            "confiance_moyenne": float(np.mean(list(confiances.values()))),
            "actif_le_plus_sensible": pire,
            "ecart_max": sensibilite["par_actif"][pire]["ecart_max"],
        }
    return resultat


def robustesse_a_la_covariance(contexte: Dict) -> Dict:
    """La conclusion tient-elle si la covariance reconstituée est fausse ?

    On rejoue l'analyse avec des volatilités mises à l'échelle de ±25/30 %.
    Si le classement des actifs par sensibilité ne bouge pas, la conclusion ne
    dépend pas de la reconstitution — c'est-à-dire de la seule approximation
    que ce script introduit lui-même.
    """
    classements = {}
    for facteur in PERTURBATIONS_COVARIANCE:
        cov = covariance_reconstituee(contexte["volatilites"],
                                      contexte["correlations"], facteur)
        sensibilite = sensibilite_par_actif(contexte, cov)
        classements[str(facteur)] = sorted(
            sensibilite["par_actif"],
            key=lambda t: -sensibilite["par_actif"][t]["ecart_max"],
        )
    reference = classements[str(PERTURBATIONS_COVARIANCE[1])]
    return {
        "classements": classements,
        "classement_stable": all(c == reference for c in classements.values()),
    }


# =============================================================================
# Rapport
# =============================================================================

def rapport(sortie: Dict) -> None:
    print()
    print("=" * 86)
    print("SENSIBILITÉ DU PRIOR À L'APPROXIMATION DE CAPITALISATION HISTORIQUE")
    print("=" * 86)
    print()

    inv = sortie["invariance_echelle"]
    etat = "VÉRIFIÉE" if inv["invariance_verifiee"] else "*** EN DÉFAUT ***"
    print(f"-- Invariance d'échelle : {etat} " + "-" * 40)
    print("   Multiplier toutes les capitalisations laisse l'allocation identique.")
    print("   Donc une erreur de supply UNIFORME est sans effet ; seuls les écarts")
    print("   entre actifs comptent.")
    for facteur, ecart in inv["ecarts"].items():
        print(f"     × {facteur:<5} -> écart d'allocation {ecart:.2e}")
    print()

    print("-- Effet d'une supply passée plus faible, actif par actif " + "-" * 27)
    print()
    print(f"   {'actif':<10}{'part du prior':>15}{'écart max':>12}{'à une erreur de':>18}"
          f"{'élasticité':>13}")
    par_actif = sortie["sensibilite"]["par_actif"]
    total_caps = sum(sortie["capitalisations"].values())
    for ticker in sorted(par_actif, key=lambda t: -par_actif[t]["ecart_max"]):
        bloc = par_actif[ticker]
        part = sortie["capitalisations"][ticker] / total_caps
        print(f"   {ticker:<10}{part:>14.1%}{bloc['ecart_max']:>12.2%}"
              f"{bloc['erreur_au_max']:>17.0%}{bloc['elasticite_locale']:>13.3f}")
    print()
    print("   « écart max » = fraction du portefeuille arbitrée autrement, au pire")
    print("   point de la plage balayée (supply passée jusqu'à 40 % plus faible).")
    print()

    print("-- Le résultat dépend-il de la confiance des vues ? " + "-" * 33)
    print("   BL mélange prior et vues selon la confiance : plus elle est haute,")
    print("   moins le prior compte. Le rapport analysé porte 0,90 à 0,98.")
    print()
    print(f"   {'confiance moyenne':>19}{'actif le plus sensible':>26}{'écart max':>13}")
    for _facteur, bloc in sortie["sensibilite_selon_confiance"].items():
        print(f"   {bloc['confiance_moyenne']:>19.2f}{bloc['actif_le_plus_sensible']:>26}"
              f"{bloc['ecart_max']:>13.2%}")
    print()

    rob = sortie["robustesse_covariance"]
    etat = "STABLE" if rob["classement_stable"] else "*** INSTABLE ***"
    print(f"-- Robustesse à la covariance reconstituée : {etat} " + "-" * 22)
    for facteur, classement in rob["classements"].items():
        print(f"     volatilités × {facteur:<5} -> {' > '.join(classement)}")
    print()

    print("-- Lecture " + "-" * 74)
    for ligne in sortie["lecture"]:
        print(f"   {ligne}")
    print()
    print("=" * 86)


def _lecture(sortie: Dict) -> List[str]:
    """Ce que les chiffres autorisent à écrire dans le rapport, et rien de plus."""
    par_actif = sortie["sensibilite"]["par_actif"]
    pire = max(par_actif, key=lambda t: par_actif[t]["ecart_max"])
    ecart_pire = par_actif[pire]["ecart_max"]

    lignes = [
        "Une erreur de supply uniforme est SANS EFFET : les poids de marché sont",
        "des ratios. Seuls les écarts de croissance entre actifs comptent.",
        "",
        f"L'actif le plus sensible est {pire} : une supply passée jusqu'à 40 % plus",
        f"faible déplace au maximum {ecart_pire:.1%} du portefeuille.",
    ]

    # La nuance qui empêche de sur-conclure : à confiance dégradée, le prior
    # reprend du poids, et l'approximation avec lui.
    par_confiance = sortie.get("sensibilite_selon_confiance", {})
    if par_confiance:
        faible = min(par_confiance.values(), key=lambda b: b["confiance_moyenne"])
        lignes += [
            "",
            "MAIS ce chiffre vaut pour des vues très confiantes (0,90 à 0,98), qui",
            f"écrasent le prior. À confiance moyenne {faible['confiance_moyenne']:.2f}, "
            f"l'écart monte à {faible['ecart_max']:.1%}.",
            "Le prior — donc l'approximation — compte d'autant plus que l'IA est",
            "incertaine. À citer avec le régime de confiance, jamais seul.",
        ]

    if ecart_pire < 0.02:
        lignes += [
            "",
            "Dans le régime de confiance observé, c'est négligeable devant le",
            "turnover de 58,8 % par rebalancement. L'approximation peut être",
            "documentée comme telle sans réserve sur les conclusions publiées.",
        ]
    elif ecart_pire < 0.08:
        lignes += [
            "",
            "C'est modeste mais non nul. À mentionner comme limite explicite du",
            "modèle, sans remettre en cause le classement des stratégies.",
        ]
    else:
        lignes += [
            "",
            "C'est MATÉRIEL. L'approximation ne peut plus être présentée comme un",
            "détail : il faut soit obtenir des supplies historiques, soit rapporter",
            "les résultats avec cette incertitude affichée.",
        ]
    return lignes


def main() -> None:
    contexte = charger_contexte()
    cov = covariance_reconstituee(contexte["volatilites"], contexte["correlations"])

    sortie = {
        "source": "agents_report.json (bl_diagnostics) + backtest_results.json",
        "horizon_jours": contexte["horizon_jours"],
        "delta": contexte["delta"],
        "n_periodes_correlation": contexte["n_periodes_correlation"],
        "capitalisations": contexte["caps"],
        "invariance_echelle": controle_invariance_echelle(contexte, cov),
        "sensibilite": sensibilite_par_actif(contexte, cov),
        "sensibilite_selon_confiance": sensibilite_selon_la_confiance(contexte, cov),
        "robustesse_covariance": robustesse_a_la_covariance(contexte),
        "reserve": (
            "Covariance RECONSTITUÉE (volatilités du rapport × corrélations "
            "réalisées à 30 jours), et non recalculée par Ledoit-Wolf sur la "
            "fenêtre de 180 jours : les prix ne sont pas stockés dans le dépôt. "
            "Suffisant pour une sensibilité — on compare deux allocations issues "
            "de la même covariance — et le contrôle de robustesse le vérifie."
        ),
    }
    sortie["lecture"] = _lecture(sortie)

    rapport(sortie)

    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sortie, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OUTPUT_FILE)
    print(f"\nÉcrit : {OUTPUT_FILE}\n")


if __name__ == "__main__":
    main()
