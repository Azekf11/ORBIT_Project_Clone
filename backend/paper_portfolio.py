#!/usr/bin/env python3
"""Portefeuille papier — suivre une recommandation acceptée, sans un euro réel.

Une recommandation qu'on ne suit pas ne vaut rien : sa qualité ne se juge pas
au moment où elle est faite mais trente jours plus tard. Ce module ouvre un
portefeuille fictif à partir d'une recommandation acceptée, le valorise sur
les prix réels, et dit quand et comment le rebalancer.

Rien n'est exécuté nulle part. C'est le positionnement du projet, pas une
étape intermédiaire : un outil d'aide à la décision qui propose, explique et
mesure — l'humain décide, et aucun ordre ne part vers une place de marché.

## Le déclencheur de rebalancement est le CALENDRIER, pas la dérive

Décision importante, et contre-intuitive au premier abord. Il serait naturel
de dire « rebalance quand les poids ont trop dérivé ». Le projet a testé cette
politique de bande morte et l'a **rejetée** : son rendement passait de +68 % à
+23 % pour une variation de 0,10 du seuil, alors que deux valeurs voisines
sautaient le même nombre de rebalancements. C'était du surapprentissage sur un
chemin de prix particulier, pas un signal
(`docs/research/backtest-31-31-resultat-final.md`).

Le déclencheur est donc la date : tous les `rebalancement_jours`, comme dans
le backtest. La dérive est **mesurée et affichée** — c'est une information
utile — mais elle ne déclenche rien. Câbler ici un seuil ressusciterait
silencieusement une piste fermée.

## Ce que le rebalancement coûte

Les ordres sont chiffrés avec le barème du projet, parce qu'un résultat
central du backtest est que le coût de transaction absorbe l'écart de
rendement brut observé :
afficher des ordres sans leur coût donnerait de cette stratégie une image
qu'on sait fausse.

Aucun appel de modèle, aucun accès réseau : les prix sont fournis.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

import pandas as pd

# Même barème que le backtest et que fee_sensitivity.py. Seule la somme
# entre dans le calcul — voir docs/research/sensibilite-frais.md.
TAUX_FRAIS = 0.0010
TAUX_GLISSEMENT = 0.0005
COUT_TOTAL = TAUX_FRAIS + TAUX_GLISSEMENT


class PrixIndisponible(RuntimeError):
    """Aucun prix utilisable à la date demandée."""


@dataclass
class PaperPortfolio:
    """Portefeuille fictif : des quantités figées à l'ouverture, rien d'autre."""

    recommandation_id: str
    ouvert_le: str
    devise: str
    capital_initial: float
    poids_cibles: Dict[str, float]
    quantites: Dict[str, float]
    prix_ouverture: Dict[str, float]
    rebalancement_jours: int
    frais_cumules: float = 0.0
    journal: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


def _prix_a(prices: pd.DataFrame, date: str, tickers: List[str]) -> Dict[str, float]:
    """Dernier prix connu à cette date, sans jamais regarder après.

    `.loc[:date]` borne strictement la fenêtre : utiliser le prix le plus
    proche, y compris postérieur, introduirait exactement la fuite du futur
    que tout le projet s'interdit.
    """
    fenetre = prices.loc[:date]
    if fenetre.empty:
        raise PrixIndisponible(
            f"Aucun prix au {date} ou avant (série démarre le {prices.index[0].date()})."
        )
    ligne = fenetre.iloc[-1]
    manquants = [t for t in tickers if t not in prices.columns]
    if manquants:
        raise PrixIndisponible(f"Prix absents pour {manquants}.")
    return {t: float(ligne[t]) for t in tickers}


def ouvrir(*, recommandation, prices: pd.DataFrame, date: str) -> PaperPortfolio:
    """Convertit une recommandation acceptée en quantités détenues.

    Les quantités sont figées ici et ne bougent plus jusqu'au prochain
    rebalancement : c'est exactement ce que « portefeuille papier » veut
    dire, et c'est ce qui fait que la dérive est réelle plutôt que simulée.

    Les frais d'entrée sont comptés dès l'ouverture. Un portefeuille papier
    qui démarre gratuitement flatterait la stratégie de la totalité de son
    premier turnover, soit 100 % du notionnel.
    """
    if recommandation.etat not in ("acceptee", "suivie"):
        raise ValueError(
            f"Recommandation en état {recommandation.etat!r} : seule une "
            "recommandation acceptée peut ouvrir un portefeuille."
        )

    tickers = list(recommandation.poids)
    prix = _prix_a(prices, date, tickers)

    capital = float(recommandation.profil["capital"])
    frais_entree = capital * COUT_TOTAL          # tout le portefeuille est acheté
    investi = capital - frais_entree

    quantites = {
        t: investi * recommandation.poids[t] / prix[t] if prix[t] > 0 else 0.0
        for t in tickers
    }

    return PaperPortfolio(
        recommandation_id=recommandation.identifiant,
        ouvert_le=date,
        devise=recommandation.profil["devise"],
        capital_initial=capital,
        poids_cibles=dict(recommandation.poids),
        quantites=quantites,
        prix_ouverture=prix,
        rebalancement_jours=int(recommandation.profil["rebalancement_jours"]),
        frais_cumules=frais_entree,
        journal=[{
            "le": date, "action": "ouverture",
            "note": f"{capital:.2f} {recommandation.profil['devise']} investis, "
                    f"frais d'entrée {frais_entree:.2f} "
                    f"({COUT_TOTAL:.2%} du notionnel).",
        }],
    )


def evaluer(portefeuille: PaperPortfolio, prices: pd.DataFrame, date: str) -> Dict:
    """Valorise le portefeuille à une date, et mesure sa dérive.

    La dérive est l'écart entre les poids ACTUELS — que les cours ont
    déplacés tout seuls — et les poids cibles. Elle est rapportée pour être
    lue, pas pour déclencher quoi que ce soit : voir l'en-tête du module.
    """
    tickers = list(portefeuille.quantites)
    prix = _prix_a(prices, date, tickers)

    valeurs = {t: portefeuille.quantites[t] * prix[t] for t in tickers}
    valeur_totale = sum(valeurs.values())
    if valeur_totale <= 0:
        raise PrixIndisponible("Le portefeuille vaut zéro ou moins : prix incohérents.")

    poids_actuels = {t: v / valeur_totale for t, v in valeurs.items()}
    derive = {t: poids_actuels[t] - portefeuille.poids_cibles.get(t, 0.0) for t in tickers}

    jours = (pd.Timestamp(date) - pd.Timestamp(portefeuille.ouvert_le)).days

    return {
        "date": date,
        "jours_depuis_ouverture": jours,
        "valeur": valeur_totale,
        "capital_initial": portefeuille.capital_initial,
        # Performance NETTE : les frais d'entrée sont déjà retirés du capital
        # investi, donc la valeur les reflète. Annoncer un rendement brut ici
        # contredirait la conclusion centrale du backtest.
        "performance": valeur_totale / portefeuille.capital_initial - 1.0,
        "frais_cumules": portefeuille.frais_cumules,
        "valeurs": valeurs,
        "poids_actuels": poids_actuels,
        "poids_cibles": dict(portefeuille.poids_cibles),
        "derive": derive,
        # Même convention que le turnover du backtest (somme des écarts
        # absolus, sans division par deux) : c'est exactement le turnover que
        # coûterait un retour à la cible, donc les deux chiffres se comparent
        # sans conversion.
        "derive_totale": sum(abs(d) for d in derive.values()),
        "fraction_du_portefeuille_deplacee": sum(abs(d) for d in derive.values()) / 2.0,
        "rebalancement_du": jours >= portefeuille.rebalancement_jours,
        "jours_avant_rebalancement": max(0, portefeuille.rebalancement_jours - jours),
    }


def ordres_de_rebalancement(portefeuille: PaperPortfolio, prices: pd.DataFrame,
                            date: str,
                            nouveaux_poids: Optional[Dict[str, float]] = None) -> Dict:
    """Ce qu'il faudrait acheter et vendre pour revenir à la cible, et ce que ça coûte.

    `nouveaux_poids` permet de rebalancer vers une NOUVELLE recommandation
    plutôt que vers l'ancienne cible — c'est le cas normal au bout de trente
    jours, puisque les agents ont produit de nouvelles vues entre-temps.
    """
    etat = evaluer(portefeuille, prices, date)
    cibles = nouveaux_poids or portefeuille.poids_cibles
    valeur = etat["valeur"]

    total_cibles = sum(cibles.values())
    if total_cibles <= 0:
        raise ValueError("Les poids cibles somment à zéro ou moins.")

    ordres = {}
    for t in set(list(etat["valeurs"]) + list(cibles)):
        vise = valeur * cibles.get(t, 0.0) / total_cibles
        detenu = etat["valeurs"].get(t, 0.0)
        ordres[t] = vise - detenu

    # ATTENTION À LA CONVENTION, elle a failli créer un écart d'un facteur 2.
    # `compute_turnover` du backtest renvoie la somme des variations absolues
    # de poids SANS la diviser par deux : un transfert de 30 % d'un actif vers
    # un autre y compte 60 %. Les 58,8 % de turnover publiés sont dans cette
    # unité. On la reprend telle quelle, sinon un utilisateur comparerait le
    # turnover de son portefeuille papier à celui du backtest et le croirait
    # deux fois plus sage qu'il n'est.
    notionnel_echange = sum(abs(o) for o in ordres.values())   # vendu + acheté
    turnover = notionnel_echange / valeur if valeur > 0 else 0.0
    cout = notionnel_echange * COUT_TOTAL

    return {
        "date": date,
        "valeur_avant": valeur,
        "ordres": ordres,
        "turnover": turnover,
        # La moitié du turnover : ce qui change effectivement de ligne. Plus
        # parlant pour un utilisateur, mais ce n'est PAS l'unité du backtest.
        "fraction_du_portefeuille_deplacee": turnover / 2.0,
        "cout_estime": cout,
        "cout_en_pourcentage": cout / valeur if valeur > 0 else 0.0,
        "declencheur": "calendaire" if etat["rebalancement_du"] else "anticipe",
        "note": (
            "Déclencheur calendaire : tous les "
            f"{portefeuille.rebalancement_jours} jours, comme dans le backtest. "
            "La dérive est mesurée mais ne déclenche rien — une politique de "
            "bande morte a été testée et réfutée (surapprentissage)."
        ),
    }


def appliquer_rebalancement(portefeuille: PaperPortfolio, prices: pd.DataFrame,
                            date: str, nouveaux_poids: Dict[str, float]) -> PaperPortfolio:
    """Rejoue le portefeuille vers de nouveaux poids, frais déduits.

    Le coût est retiré de la valeur AVANT de recalculer les quantités : payer
    les frais avec de l'argent qu'on n'a pas est l'erreur classique du
    backtest naïf, et c'est précisément ce que le projet a corrigé côté
    moteur quantitatif.
    """
    ordres = ordres_de_rebalancement(portefeuille, prices, date, nouveaux_poids)
    tickers = list(nouveaux_poids)
    prix = _prix_a(prices, date, tickers)

    valeur_apres_frais = ordres["valeur_avant"] - ordres["cout_estime"]
    total = sum(nouveaux_poids.values())
    quantites = {
        t: valeur_apres_frais * nouveaux_poids[t] / total / prix[t] if prix[t] > 0 else 0.0
        for t in tickers
    }

    portefeuille.quantites = quantites
    portefeuille.poids_cibles = dict(nouveaux_poids)
    portefeuille.ouvert_le = date          # le compteur calendaire repart
    portefeuille.prix_ouverture = prix
    portefeuille.frais_cumules += ordres["cout_estime"]
    portefeuille.journal.append({
        "le": date, "action": "rebalancement",
        "note": f"turnover {ordres['turnover']:.1%} (convention du backtest), "
                f"coût {ordres['cout_estime']:.2f} {portefeuille.devise} "
                f"({ordres['cout_en_pourcentage']:.2%} de la valeur).",
    })
    return portefeuille
