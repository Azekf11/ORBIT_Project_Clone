#!/usr/bin/env python3
"""Risk Guard — les bornes que rien, dans le système, ne peut franchir.

Le projet repose sur un principe : l'IA ne calcule pas l'allocation, elle
produit des vues et Black-Litterman alloue. Ce principe protège du LLM en
amont de l'optimiseur. Il ne protège de rien en aval : si les vues sont
extrêmes, BL peut parfaitement sortir un portefeuille à 90 % sur un actif,
et rien aujourd'hui ne s'y oppose.

Ce module est la dernière barrière. Il se place **après** l'optimiseur,
il est entièrement déterministe, et il ne demande son avis à personne.

Deux usages distincts, à ne pas confondre :

- `evaluate()` constate. Il dit ce qui dépasse, de combien, et ne touche à
  rien. C'est ce qu'on affiche.
- `enforce()` corrige. Il projette l'allocation sur l'ensemble admissible et
  **journalise chaque geste avec sa raison**. Une correction non tracée
  serait pire que pas de correction du tout : on ne saurait plus si un poids
  vient du modèle ou du garde-fou.

Une tension est assumée plutôt que masquée : le projet plafonne le
stablecoin à 30 % pour qu'un portefeuille « prudent » ne devienne pas un
fonds monétaire déguisé, mais réduire la volatilité passe justement par le
stablecoin. Quand les deux contraintes deviennent incompatibles, le module
applique ce qu'il peut et **déclare le reste non résolu**. Il ne choisit pas
silencieusement laquelle sacrifier.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from . import contraintes as _contraintes
from . import risk

# Tolérance de comparaison : les poids sont arrondis à 5 décimales en amont,
# une contrainte à 0,30 ne doit pas se déclencher sur 0,3000001.
EPSILON = 1e-6


@dataclass(frozen=True)
class RiskLimits:
    """Bornes d'un profil d'investisseur.

    Les valeurs par défaut correspondent au profil « modéré ». Elles ne sont
    pas des standards de l'industrie — ce sont des choix, et ils doivent être
    présentés comme tels dans le rapport.
    """

    nom: str = "modere"

    # Concentration. Le plafond par actif est la contrainte la plus utile en
    # crypto : sans lui, l'optimiseur se rabat régulièrement sur un actif
    # unique dès que ses vues sont tranchées.
    #
    # Il ne s'applique QU'AUX ACTIFS RISQUÉS. Le limiter aussi au refuge
    # serait contradictoire : un profil prudent est justement celui qui
    # accepte d'en détenir beaucoup, et le plafonner à 35 % l'empêcherait
    # d'être prudent. Le refuge a ses propres bornes, ci-dessous.
    #
    # ── Pourquoi 45 % ? (expérience 19, 2026-08-13) ──────────────────────
    #
    # La valeur était NON SOURCÉE — entrée C-5 de l'audit des hypothèses, en
    # rouge. Elle reste inchangée, mais elle n'est plus muette : le balayage
    # 0,20 → 1,00 sur les 31 périodes publiées
    # (`backend/garde_fou_sensitivity.py`) dit ce qu'elle fait.
    #
    # C'est un ARBITRAGE DE PRUDENCE, et la mesure établit qu'il n'a pas été
    # réglé sur ces données : le net cumulé forme une bosse qui culmine à
    # 0,30 (+64,81 %) et 0,45 est un MINIMUM LOCAL de cette courbe
    # (+60,91 %, entre +61,12 % à 0,40 et +62,46 % à 0,50). Une valeur
    # ajustée après coup se serait posée sur le sommet, pas dans un creux.
    # Ce qu'elle coûte sur ce chemin de prix : 3,90 pt face au meilleur point
    # du balayage — un nombre qui décrit ce chemin, et rien d'autre.
    #
    # ⚠️ Ce plafond ne vit pas seul. Avec cinq actifs, il fixe le nombre
    # effectif d'actifs atteignable dans le pire cas : 0,45 par actif risqué
    # et 0,30 de refuge donnent un plancher mesuré de 2,410, contre les 2,0
    # exigés juste en dessous. La marge du profil « prudent » est bien plus
    # serrée — 2,532 pour 2,5 exigés. **Baisser un plafond ou monter un
    # minimum rendrait le profil insatisfiable**, et `enforce` sortirait
    # alors une allocation qui viole le profil qu'elle annonce.
    # `test_garde_fou_sensibilite.py` mesure ces marges et échoue avant.
    poids_max_par_actif: float = 0.45
    nombre_effectif_actifs_min: float = 2.0

    # Refuge. Le maximum reprend le plafond déjà appliqué dans tout le
    # projet ; le minimum force une réserve, ce qui n'existait pas.
    part_stablecoin_max: float = 0.30
    part_stablecoin_min: float = 0.0

    # Risque de marché.
    volatilite_annualisee_max: float = 0.65
    cvar_95_horizon_max: Optional[float] = None      # None = non contraint
    perte_max_scenario: Optional[float] = None       # ex. 0.45 = -45 % toléré

    def __post_init__(self):
        if not 0 < self.poids_max_par_actif <= 1:
            raise ValueError("poids_max_par_actif doit être dans ]0, 1].")
        if self.part_stablecoin_min > self.part_stablecoin_max:
            raise ValueError("part_stablecoin_min dépasse part_stablecoin_max.")


# Trois profils. Ils serviront directement au futur profil utilisateur : la
# question « quel est ton appétit au risque » se traduit ici, et nulle part
# ailleurs, en contraintes chiffrées.
PROFILS: Dict[str, RiskLimits] = {
    "prudent": RiskLimits(
        nom="prudent",
        poids_max_par_actif=0.35,
        # 2,5 et non 3 : une grosse poche de refuge concentre MÉCANIQUEMENT
        # le portefeuille sur une ligne. Exiger à la fois 50 % de refuge et
        # trois actifs indépendants revient à demander deux choses
        # contradictoires, et le garde-fou signalerait en permanence une
        # violation qu'aucune allocation ne peut lever.
        nombre_effectif_actifs_min=2.5,
        part_stablecoin_max=0.50,
        part_stablecoin_min=0.20,
        volatilite_annualisee_max=0.40,
        # 35 % et non 30 : avec la moitié du portefeuille encore exposée à des
        # actifs de bêta supérieur à 1, un krach où BTC perd la moitié de sa
        # valeur coûte mécaniquement une trentaine de points. Fixer la borne
        # en dessous rendrait le profil infaisable — mieux vaut une limite
        # honnête qu'une limite flatteuse jamais tenue.
        perte_max_scenario=0.35,
    ),
    "modere": RiskLimits(),
    "offensif": RiskLimits(
        nom="offensif",
        poids_max_par_actif=0.60,
        nombre_effectif_actifs_min=1.5,
        part_stablecoin_max=0.20,
        part_stablecoin_min=0.0,
        volatilite_annualisee_max=0.90,
        perte_max_scenario=0.65,
    ),
}


@dataclass
class Violation:
    contrainte: str
    mesure: float
    limite: float
    message: str

    def to_dict(self) -> Dict:
        return {
            "contrainte": self.contrainte,
            "mesure": self.mesure,
            "limite": self.limite,
            "message": self.message,
        }


@dataclass
class Verdict:
    conforme: bool
    violations: List[Violation] = field(default_factory=list)
    mesures: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "conforme": self.conforme,
            "violations": [v.to_dict() for v in self.violations],
            "mesures": self.mesures,
        }


# =============================================================================
# Constat
# =============================================================================

def evaluate(weights: Dict[str, float], limits: RiskLimits,
             rapport_risque: Optional[Dict] = None) -> Verdict:
    """Constate les dépassements sans rien corriger.

    `rapport_risque` est facultatif : sans lui, seules les contraintes
    structurelles (poids, concentration, stablecoin) sont vérifiables. Les
    contraintes de marché exigent un historique de prix, donc le rapport de
    `risk.risk_report`. On vérifie ce qu'on peut plutôt que de tout refuser —
    mais on ne prétend jamais avoir vérifié ce qui ne l'a pas été.
    """
    poids = _normaliser(weights)
    violations: List[Violation] = []

    concentration = risk.concentration(poids)
    mesures = {
        "poids_max": concentration["poids_max"],
        "actif_principal": concentration["actif_principal"],
        "nombre_effectif_actifs": concentration["nombre_effectif_actifs"],
        "part_stablecoins": concentration["part_stablecoins"],
        "contraintes_de_marche_verifiees": rapport_risque is not None,
    }

    # Le plafond par actif ne concerne que le risqué : voir RiskLimits.
    risques = {t: w for t, w in poids.items() if t not in risk.STABLECOINS}
    if risques:
        principal_risque = max(risques, key=lambda t: risques[t])
        poids_risque_max = risques[principal_risque]
        mesures["poids_max_actif_risque"] = poids_risque_max
        if poids_risque_max > limits.poids_max_par_actif + EPSILON:
            violations.append(Violation(
                "poids_max_par_actif", poids_risque_max, limits.poids_max_par_actif,
                f"{principal_risque} weighs {poids_risque_max:.1%}, above the "
                f"{limits.poids_max_par_actif:.0%} cap of the “{limits.nom}” profile.",
            ))

    if concentration["nombre_effectif_actifs"] < limits.nombre_effectif_actifs_min - EPSILON:
        violations.append(Violation(
            "nombre_effectif_actifs_min", concentration["nombre_effectif_actifs"],
            limits.nombre_effectif_actifs_min,
            f"The portfolio is equivalent to "
            f"{concentration['nombre_effectif_actifs']:.2f} independent assets, "
            f"minimum {limits.nombre_effectif_actifs_min:.1f}.",
        ))

    part = concentration["part_stablecoins"]
    if part > limits.part_stablecoin_max + EPSILON:
        violations.append(Violation(
            "part_stablecoin_max", part, limits.part_stablecoin_max,
            f"Safe haven at {part:.1%}, above the {limits.part_stablecoin_max:.0%} cap — "
            "beyond that, this is no longer a crypto portfolio.",
        ))
    if part < limits.part_stablecoin_min - EPSILON:
        violations.append(Violation(
            "part_stablecoin_min", part, limits.part_stablecoin_min,
            f"Safe haven at {part:.1%}, below the "
            f"{limits.part_stablecoin_min:.0%} minimum of the “{limits.nom}” profile.",
        ))

    if rapport_risque:
        volatilite = rapport_risque["volatilite_annualisee"]
        mesures["volatilite_annualisee"] = volatilite
        if volatilite > limits.volatilite_annualisee_max + EPSILON:
            violations.append(Violation(
                "volatilite_annualisee_max", volatilite, limits.volatilite_annualisee_max,
                f"Annualised volatility {volatilite:.1%}, cap "
                f"{limits.volatilite_annualisee_max:.0%}.",
            ))

        if limits.cvar_95_horizon_max is not None:
            bloc = rapport_risque["pertes_de_queue"]["95"]
            # On prend la mesure empirique quand elle existe : la mise à
            # l'échelle en racine du temps sous-estime, et une contrainte de
            # risque ne doit jamais s'appuyer sur l'estimation la plus douce.
            cvar = bloc.get("var_horizon_empirique") or bloc["cvar_horizon_racine_t"]
            mesures["cvar_95_horizon"] = cvar
            if cvar > limits.cvar_95_horizon_max + EPSILON:
                violations.append(Violation(
                    "cvar_95_horizon_max", cvar, limits.cvar_95_horizon_max,
                    f"Expected loss in the worst 5% of cases: {cvar:.1%}, "
                    f"cap {limits.cvar_95_horizon_max:.0%}.",
                ))

        if limits.perte_max_scenario is not None and rapport_risque.get("stress_tests"):
            pire = min(rapport_risque["stress_tests"], key=lambda s: s["impact_portefeuille"])
            perte = -pire["impact_portefeuille"]
            mesures["pire_scenario"] = {"nom": pire["nom"], "perte": perte}
            if perte > limits.perte_max_scenario + EPSILON:
                violations.append(Violation(
                    "perte_max_scenario", perte, limits.perte_max_scenario,
                    f"Scenario “{pire['nom']}”: {perte:.1%} loss, "
                    f"cap {limits.perte_max_scenario:.0%}.",
                ))

    return Verdict(conforme=not violations, violations=violations, mesures=mesures)


# =============================================================================
# Correction
# =============================================================================

def enforce(weights: Dict[str, float], limits: RiskLimits,
            prices: Optional[pd.DataFrame] = None,
            horizon_days: int = 30,
            contraintes=None) -> Dict:
    """Projette l'allocation sur l'ensemble admissible, en traçant chaque geste.

    L'ordre des opérations est fixe et documenté, parce qu'il change le
    résultat : plafonner d'abord, puis désensibiliser. L'inverse
    désensibiliserait un portefeuille encore concentré, donc trop, et
    coûterait du rendement pour rien.

    `contraintes` (`contraintes.ContraintesUtilisateur`, optionnel) ajoute les
    bornes de l'UTILISATEUR à celles du profil. Le paramètre est ADDITIF : à
    `None` — et à contraintes vides — cette fonction fait exactement ce
    qu'elle faisait avant, au flottant près (épinglé par test). C'était la
    condition pour y toucher : les chiffres publiés passent par ici.
    """
    journal: List[Dict] = []
    poids = _normaliser(weights)
    avant = dict(poids)

    # 0. Les bornes de l'utilisateur, AVANT tout le reste : elles restreignent
    #    l'ensemble admissible, elles ne corrigent pas un résultat. Les étapes
    #    suivantes travaillent donc déjà dans l'espace autorisé, et la
    #    désensibilisation ne peut pas rouvrir une ligne exclue.
    #
    #    ⚠️ `bornes_effectives` LÈVE sur une contradiction (`min 70 %` et
    #    `max 20 %`) : on ne choisit jamais silencieusement l'une des deux.
    #    L'exception remonte à l'appelant, qui la rend en 400 avec la liste
    #    des conflits.
    if contraintes is not None and not contraintes.est_vide():
        planchers, plafonds_utilisateur = contraintes.bornes_effectives(
            poids.keys(), _plafonds_par_actif(poids, limits))
        poids = _contraintes.projeter(poids, planchers, plafonds_utilisateur)
        bouges = sorted(
            t for t in poids if abs(poids[t] - avant.get(t, 0.0)) > EPSILON)
        if bouges:
            journal.append({
                "action": "contrainte_utilisateur",
                "actifs": bouges,
                "raison": "Your own limits, applied to the model's allocation "
                          "before the risk guard — the weights are recomputed "
                          "under those bounds, never edited after the fact.",
            })

    # 1. Plafond par actif, par remplissage : on rabote ce qui dépasse et on
    #    redistribue au prorata des lignes encore sous LEUR plafond. Répété
    #    jusqu'à stabilité, car la redistribution peut faire dépasser une
    #    autre ligne à son tour.
    #
    #    Piège corrigé ici : le stablecoin a DEUX plafonds — celui de tout
    #    actif, et le sien propre. Redistribuer un excédent sans en tenir
    #    compte gonflait le refuge au-delà de sa limite, si bien que le
    #    garde-fou fabriquait lui-même la violation qu'il devait empêcher.
    poids, cappes = _plafonner_par_actif(poids, _plafonds_par_actif(poids, limits))
    if cappes:
        journal.append({
            "action": "plafond_par_actif",
            "actifs": cappes,
            "raison": f"{limits.poids_max_par_actif:.0%} cap per asset "
                      f"(“{limits.nom}” profile), and {limits.part_stablecoin_max:.0%} "
                      "for the safe haven. Surplus redistributed pro rata across the "
                      "lines still under their own cap.",
        })

    # 2. Réserve minimale de stablecoin, prélevée au prorata sur le risqué.
    poids, ajout = _imposer_stablecoin_minimum(poids, limits.part_stablecoin_min)
    if ajout > EPSILON:
        journal.append({
            "action": "reserve_minimale",
            "montant": ajout,
            "raison": f"The “{limits.nom}” profile requires at least "
                      f"{limits.part_stablecoin_min:.0%} in the safe haven.",
        })

    # 3. Désensibilisation : on transfère du risqué vers le refuge jusqu'à
    #    passer sous le plafond de volatilité — sans jamais franchir le
    #    plafond de refuge. Si les deux se contredisent, on s'arrête à la
    #    borne et on le dit.
    residuel = None
    if prices is not None:
        poids, info = _desensibiliser(poids, limits, prices, horizon_days)
        if info:
            journal.append(info["journal"])
            residuel = info.get("residuel")

    verdict = evaluate(
        poids, limits,
        rapport_risque=_rapport_sur(prices, poids, horizon_days) if prices is not None else None,
    )

    return {
        "poids_avant": avant,
        "poids_apres": poids,
        "modifie": any(abs(poids[t] - avant.get(t, 0.0)) > EPSILON for t in poids),
        "journal": journal,
        "verdict": verdict.to_dict(),
        "contrainte_non_resoluble": residuel,
        "profil": limits.nom,
    }


def _rapport_sur(prices, poids, horizon_days):
    try:
        return risk.risk_report(prices, poids, horizon_days=horizon_days)
    except risk.DonneesInsuffisantes:
        return None


def _normaliser(weights: Dict[str, float]) -> Dict[str, float]:
    positifs = {t: max(0.0, float(w)) for t, w in weights.items()}
    total = sum(positifs.values())
    if total <= 0:
        raise ValueError("Les poids somment à zéro ou moins.")
    return {t: w / total for t, w in positifs.items()}


def _plafonds_par_actif(poids: Dict[str, float], limits: RiskLimits) -> Dict[str, float]:
    """Plafond effectif de chaque ligne.

    Les actifs risqués sont bornés par `poids_max_par_actif`, le refuge par
    `part_stablecoin_max` — deux contraintes de nature différente qu'il
    serait faux de confondre : l'une limite une conviction, l'autre borne un
    retrait du marché.
    """
    return {
        t: limits.part_stablecoin_max if t in risk.STABLECOINS
        else limits.poids_max_par_actif
        for t in poids
    }


def _plafonner_par_actif(poids: Dict[str, float], plafonds: Dict[str, float]):
    """Remplissage : rabote les lignes au-dessus de leur plafond, redistribue au prorata.

    Le prorata préserve l'ORDRE relatif décidé par l'optimiseur entre les
    lignes non contraintes — le garde-fou limite l'ampleur d'une conviction,
    il ne réécrit pas le classement.
    """
    poids = dict(poids)
    cappes: List[str] = []
    # Au pire une ligne se fige par tour ; la borne évite toute boucle
    # infinie si les arrondis empêchent la convergence exacte.
    for _ in range(len(poids) + 1):
        excedent = sum(max(0.0, w - plafonds[t]) for t, w in poids.items())
        if excedent <= EPSILON:
            break
        libres = {t: w for t, w in poids.items() if w < plafonds[t] - EPSILON}
        total_libre = sum(libres.values())
        for t, w in list(poids.items()):
            if w > plafonds[t]:
                if t not in cappes:
                    cappes.append(t)
                poids[t] = plafonds[t]
        if total_libre <= EPSILON:
            if not libres:
                # Aucune ligne sous son plafond : les plafonds sont trop bas
                # pour le nombre d'actifs, la somme ne peut pas atteindre 1.
                # On renormalise ; evaluate() signalera ce qui dépasse.
                return _normaliser(poids), cappes
            # Cas dégénéré mais bien réel : des lignes sont disponibles, mais
            # toutes à zéro — c'est ce qui arrive quand un utilisateur écrit
            # « tout sur BTC ». Il n'y a alors aucune proportion à respecter,
            # donc on répartit à parts égales. Sans cette branche, l'excédent
            # n'avait nulle part où aller et le plafond était silencieusement
            # sans effet : le garde-fou laissait passer un portefeuille à
            # 100 % sur un actif.
            part = excedent / len(libres)
            for t in libres:
                poids[t] += part
            continue
        # On ne borne PAS la redistribution ici : une ligne peut dépasser son
        # plafond en recevant, et c'est le tour suivant qui la rabotera. La
        # borner sur place ferait disparaître de la masse et la somme des
        # poids tomberait sous 1.
        for t in libres:
            poids[t] += excedent * libres[t] / total_libre
    return poids, cappes


def _imposer_stablecoin_minimum(poids: Dict[str, float], minimum: float):
    stables = [t for t in poids if t in risk.STABLECOINS]
    if not stables or minimum <= 0:
        return poids, 0.0
    actuel = sum(poids[t] for t in stables)
    if actuel >= minimum - EPSILON:
        return poids, 0.0

    manque = minimum - actuel
    risques = {t: w for t, w in poids.items() if t not in risk.STABLECOINS}
    total_risque = sum(risques.values())
    if total_risque <= EPSILON:
        return poids, 0.0

    poids = dict(poids)
    for t in risques:
        poids[t] -= manque * risques[t] / total_risque
    poids[stables[0]] += manque
    return poids, manque


def _desensibiliser(poids: Dict[str, float], limits: RiskLimits,
                    prices: pd.DataFrame, horizon_days: int):
    """Transfère du risqué vers le refuge jusqu'à respecter les bornes de marché.

    Deux contraintes sont visées ensemble : la volatilité annualisée et la
    perte du pire scénario de stress. Toutes deux décroissent quand le refuge
    grossit, donc une seule dichotomie suffit — elle converge naturellement
    vers celle qui mord le plus.

    On mesure à chaque essai la volatilité RÉELLE du mélange plutôt que de
    supposer le refuge sans risque : USDT peut décrocher, c'est même l'un des
    scénarios de stress du module de risque. Le supposer immobile ici
    contredirait ce qu'on affiche là-bas.

    Les scénarios, eux, ne dépendent pas des poids — leurs chocs sont
    par actif. On les calcule une fois, hors de la boucle.
    """
    stables = [t for t in poids if t in risk.STABLECOINS]
    if not stables:
        return poids, None

    try:
        scenarios = risk.stress_scenarios(prices, list(poids), horizon_days)
    except (risk.DonneesInsuffisantes, KeyError):
        scenarios = []

    def depassements(candidat: Dict[str, float]) -> List[str]:
        """Contraintes de marché encore violées par ce candidat."""
        echecs = []
        vol = risk.annualized_volatility(risk.portfolio_returns(prices, candidat, "constant"))
        if vol > limits.volatilite_annualisee_max + EPSILON:
            echecs.append("volatilite_annualisee_max")
        if limits.perte_max_scenario is not None and scenarios:
            pire = max(-risk.apply_scenario(candidat, s["chocs"]) for s in scenarios)
            if pire > limits.perte_max_scenario + EPSILON:
                echecs.append("perte_max_scenario")
        return echecs

    def mesures(candidat: Dict[str, float]) -> Dict[str, float]:
        sortie = {
            "volatilite": risk.annualized_volatility(
                risk.portfolio_returns(prices, candidat, "constant")
            )
        }
        if scenarios:
            sortie["pire_scenario"] = max(
                -risk.apply_scenario(candidat, s["chocs"]) for s in scenarios
            )
        return sortie

    try:
        initiales = mesures(poids)
    except risk.DonneesInsuffisantes:
        return poids, None

    violees = depassements(poids)
    if not violees:
        return poids, None

    marge = limits.part_stablecoin_max - sum(poids[t] for t in stables)

    def libelle(contraintes: List[str], m: Dict[str, float]) -> str:
        """Résume l'état des contraintes visées, chiffres à l'appui."""
        morceaux = []
        if "volatilite_annualisee_max" in contraintes:
            morceaux.append(f"volatility {m['volatilite']:.1%} "
                            f"(cap {limits.volatilite_annualisee_max:.0%})")
        if "perte_max_scenario" in contraintes:
            morceaux.append(f"worst scenario −{m['pire_scenario']:.1%} "
                            f"(cap −{limits.perte_max_scenario:.0%})")
        return " and ".join(morceaux)

    if marge <= EPSILON:
        return poids, {
            "journal": {
                "action": "desensibilisation_impossible",
                "contraintes_violees": violees,
                "raison": f"{libelle(violees, initiales).capitalize()}, but the safe "
                          f"haven is already at its maximum "
                          f"({limits.part_stablecoin_max:.0%}). No transfer is possible "
                          "without breaking the other constraint.",
            },
            "residuel": {
                "contraintes": violees,
                "mesures": initiales,
                "explication": "The constraints of this profile are incompatible on "
                               "this market. The risk guard does not decide for you: "
                               "either raise the risk cap, or the safe-haven cap.",
            },
        }

    def melange(fraction: float) -> Dict[str, float]:
        """`fraction` du sleeve risqué déplacée vers le refuge."""
        sortie = {}
        for t, w in poids.items():
            sortie[t] = w * (1 - fraction) if t not in risk.STABLECOINS else w
        sortie[stables[0]] += sum(
            w * fraction for t, w in poids.items() if t not in risk.STABLECOINS
        )
        return sortie

    total_risque = sum(w for t, w in poids.items() if t not in risk.STABLECOINS)
    fraction_max = min(1.0, marge / max(EPSILON, total_risque))

    restantes = depassements(melange(fraction_max))
    if restantes:
        # Même au maximum autorisé de refuge, on ne descend pas assez bas.
        resultat = melange(fraction_max)
        finales = mesures(resultat)
        return resultat, {
            "journal": {
                "action": "desensibilisation_partielle",
                "fraction_transferee": fraction_max,
                "contraintes_violees": restantes,
                "raison": f"Maximum transfer applied — {libelle(violees, initiales)} "
                          f"brought down to {libelle(violees, finales)} — without being "
                          f"enough: the safe haven hit its "
                          f"{limits.part_stablecoin_max:.0%} cap.",
            },
            "residuel": {
                "contraintes": restantes,
                "mesures": finales,
                "explication": "Profile constraints incompatible on this market. The "
                               "risk guard applies what it can and leaves the rest "
                               "visible rather than choosing silently.",
            },
        }

    # Dichotomie sur la fraction transférée : les deux contraintes visées
    # décroissent quand le refuge grossit, donc l'ensemble admissible est un
    # intervalle et la recherche converge vers celle qui mord le plus.
    bas, haut = 0.0, fraction_max
    for _ in range(50):
        milieu = (bas + haut) / 2
        if depassements(melange(milieu)):
            bas = milieu
        else:
            haut = milieu

    resultat = melange(haut)
    finales = mesures(resultat)
    return resultat, {
        "journal": {
            "action": "desensibilisation",
            "fraction_transferee": haut,
            "contraintes_visees": violees,
            "raison": f"{libelle(violees, initiales).capitalize()} brought down to "
                      f"{libelle(violees, finales)} by transferring "
                      f"{haut:.1%} of the risky sleeve to the safe haven, "
                      f"“{limits.nom}” profile.",
        },
    }
