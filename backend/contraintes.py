"""Les contraintes de l'UTILISATEUR — des bornes, jamais une retouche du résultat.

**La décision d'architecture, et c'est la plus importante de la couche SaaS.**
« Je ne veux pas d'USDT », « au plus 10 % de SOL », « au moins 20 % de BTC »
sont des BORNES DÉTERMINISTES, fusionnées avec celles du profil de risque et
appliquées par le garde-fou existant. Le chemin reste :

    vues IA → Black-Litterman → bornes (profil ∩ utilisateur) → garde-fou → poids

Ce qu'on s'interdit, et pourquoi :

- **Le front ne retouche JAMAIS les pourcentages.** Retirer USDT à l'écran et
  renormaliser produirait un portefeuille que le modèle n'a jamais calculé,
  sous une étiquette qui prétend le contraire. C'est la fabrication de donnée
  que ce projet refuse partout ailleurs.
- **L'IA ne voit JAMAIS les préférences.** Elle produit des vues de MARCHÉ ;
  lui demander de « tenir compte » d'une exclusion produirait des vues
  inexplicables et rouvrirait le principe n°4 (l'IA n'alloue pas). Une
  préférence est une contrainte d'optimisation, pas une information de marché.
- **Une contrainte impossible est DÉCLARÉE, jamais arrangée.** « BTC au moins
  70 % et au plus 20 % » n'a pas de solution ; choisir silencieusement l'une
  des deux serait mentir sur ce que l'utilisateur a demandé.

L'intersection avec le profil suit une règle unique : **la borne la plus
stricte gagne**. Un utilisateur peut donc se restreindre plus que son profil,
jamais moins — le garde-fou reste un plancher de sécurité, pas une suggestion
que l'utilisateur pourrait desserrer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

# La tolérance des comparaisons de poids. Même valeur que `risk_guard.EPSILON` :
# deux tolérances différentes sur la même grandeur finiraient par diverger.
EPSILON = 1e-9


def minimum_dactifs(plafonds_du_profil: Dict[str, float]) -> int:
    """Combien d'actifs il faut AU MINIMUM pour être pleinement investi.

    Le plus petit k tel que la somme des k plus grands plafonds atteigne 1.

    ⚠️ **Et surtout PAS `ceil(1 / plafond_max)`.** Les plafonds ne sont pas
    homogènes — le refuge a le sien, plus haut que celui des actifs risqués
    sur le profil prudent (50 % contre 35 %). Prendre le maximum annonçait
    « 2 actifs suffisent » là où il en faut 3 : faux, et parfaitement
    plausible. Trouvé par le test, pas par la relecture.

    ⚠️ **Pourquoi cette fonction est EXTRAITE, alors que le calcul marchait.**
    L'écran des préférences avertit l'utilisateur AVANT qu'il ne soumette, et
    il recalculait ce minimum lui-même — avec la formule abandonnée, faute
    d'avoir les plafonds du refuge, que la route ne servait pas. Mesuré sur
    les trois profils du jour : les deux formules COÏNCIDENT (3, 3, 2). Le
    front ne ment donc pas aujourd'hui — il mentira le jour où un plafond
    bougera, sans que rien ne le signale, et c'est exactement la forme de
    dérive que ce dépôt refuse : deux calculs d'une même quantité, dont l'un
    est écrit ici comme faux.

    Une seule implémentation, servie par `/api/profiles`, lue par l'écran.
    """
    cumul, minimum = 0.0, 0
    for borne in sorted(plafonds_du_profil.values(), reverse=True):
        if cumul >= 1.0 - EPSILON:
            break
        cumul += borne
        minimum += 1
    return minimum


class ContraintesImpossibles(ValueError):
    """Aucune allocation ne satisfait ces bornes.

    Porte la LISTE des conflits, pas un message unique : l'utilisateur qui a
    posé trois contraintes veut savoir laquelle retirer.
    """

    def __init__(self, conflits: List[str]):
        self.conflits = conflits
        super().__init__(" ; ".join(conflits))


@dataclass(frozen=True)
class ContraintesUtilisateur:
    """Ce que l'utilisateur impose, sous forme générique.

    Volontairement SANS champ nommé par actif (`usdt_max`, `exclure_sol`…) :
    l'univers évoluera, et un champ par actif ferait de chaque ajout une
    migration de schéma, de code et d'interface.
    """

    exclus: frozenset = field(default_factory=frozenset)
    poids_min: Dict[str, float] = field(default_factory=dict)
    poids_max: Dict[str, float] = field(default_factory=dict)

    @classmethod
    def depuis_dict(cls, brut: Optional[dict]) -> "ContraintesUtilisateur":
        """Construit depuis le JSON d'une requête — en validant TOUT.

        Le corps vient du réseau : chaque valeur est suspecte jusqu'à preuve
        du contraire. `math.isfinite` en particulier, parce que NaN passe
        `0 <= x <= 1` sans broncher (il n'est ni inférieur ni supérieur) —
        c'est exactement le défaut qui a produit un 500 sur `capital` en
        production le 2026-08-07.
        """
        if not brut:
            return cls()
        if not isinstance(brut, dict):
            raise ValueError("Les contraintes doivent être un objet.")

        # ⚠️ `is None` et non `or` : `or []` confond « absent » et « faux ».
        # Un `poids_max: []` — un mauvais TYPE — devenait `{}`, donc « pas de
        # contrainte », accepté en silence. Un client qui se trompe de forme
        # doit l'apprendre, pas voir ses contraintes disparaître. Trouvé par
        # le test, pas à l'écriture.
        exclus = brut.get("exclus")
        exclus = [] if exclus is None else exclus
        if not isinstance(exclus, (list, tuple, set, frozenset)):
            raise ValueError("`exclus` doit être une liste de tickers.")
        for t in exclus:
            if not isinstance(t, str):
                raise ValueError("`exclus` ne contient que des tickers.")

        def _bornes(cle: str) -> Dict[str, float]:
            valeurs = brut.get(cle)
            valeurs = {} if valeurs is None else valeurs
            if not isinstance(valeurs, dict):
                raise ValueError(f"`{cle}` doit être un objet ticker → poids.")
            sortie: Dict[str, float] = {}
            for ticker, poids in valeurs.items():
                if not isinstance(ticker, str):
                    raise ValueError(f"`{cle}` : ticker invalide.")
                if isinstance(poids, bool) or not isinstance(poids, (int, float)):
                    raise ValueError(f"`{cle}[{ticker}]` doit être un nombre.")
                poids = float(poids)
                if not math.isfinite(poids):
                    raise ValueError(f"`{cle}[{ticker}]` doit être fini.")
                if not (0.0 <= poids <= 1.0):
                    raise ValueError(
                        f"`{cle}[{ticker}]` est une part, donc entre 0 et 1.")
                sortie[ticker] = poids
            return sortie

        return cls(
            exclus=frozenset(exclus),
            poids_min=_bornes("poids_min"),
            poids_max=_bornes("poids_max"),
        )

    def est_vide(self) -> bool:
        return not (self.exclus or self.poids_min or self.poids_max)

    def pour_journal(self) -> dict:
        """La forme CANONIQUE, celle qu'on stocke — jamais la saisie brute.

        Trier rend deux saisies équivalentes identiques en base : sans ça, la
        même contrainte produirait deux JSON différents et l'on ne saurait
        pas comparer deux versions.
        """
        return {
            "exclus": sorted(self.exclus),
            "poids_min": dict(sorted(self.poids_min.items())),
            "poids_max": dict(sorted(self.poids_max.items())),
        }

    def bornes_effectives(
        self,
        tickers: Iterable[str],
        plafonds_du_profil: Dict[str, float],
    ) -> tuple:
        """Fusionne profil ∩ utilisateur. Rend `(planchers, plafonds)`.

        ⚠️ **La borne la plus stricte gagne, toujours.** Un `poids_max`
        utilisateur plus GÉNÉREUX que le profil est ignoré — sinon une
        préférence desserrerait le garde-fou, qui n'est pas négociable
        (principe n°6). Un `poids_min` utilisateur, lui, ne peut pas violer un
        plafond : le conflit est déclaré.
        """
        tickers = list(tickers)
        planchers: Dict[str, float] = {}
        plafonds: Dict[str, float] = {}
        conflits: List[str] = []

        inconnus = (
            set(self.exclus) | set(self.poids_min) | set(self.poids_max)
        ) - set(tickers)
        if inconnus:
            # Refusé plutôt qu'ignoré : une contrainte silencieusement sans
            # effet est pire qu'une erreur — l'utilisateur croit avoir exclu
            # un actif qui reste dans son portefeuille.
            conflits.append(
                "unknown asset(s): " + ", ".join(sorted(inconnus))
            )

        for t in tickers:
            plafond = plafonds_du_profil.get(t, 1.0)
            plancher = 0.0

            if t in self.exclus:
                # Une exclusion est un plafond à zéro, pas une suppression de
                # ligne : l'actif reste dans le tableau, à 0 %, et le lecteur
                # voit que le système l'a bien pris en compte.
                plafond = 0.0
            else:
                if t in self.poids_max:
                    plafond = min(plafond, self.poids_max[t])
                if t in self.poids_min:
                    plancher = self.poids_min[t]

            if t in self.exclus and self.poids_min.get(t, 0.0) > EPSILON:
                conflits.append(
                    f"{t}: excluded and required at "
                    f"{self.poids_min[t]:.0%} at the same time")
            elif plancher > plafond + EPSILON:
                # Le message NOMME la borne du profil quand c'est elle qui
                # mord : « votre minimum dépasse le maximum » sans dire d'où
                # vient le maximum est une impasse pour l'utilisateur.
                origine = ("your maximum"
                           if t in self.poids_max
                           and self.poids_max[t] <= plafonds_du_profil.get(t, 1.0)
                           else "the risk profile's cap")
                conflits.append(
                    f"{t}: minimum {plancher:.0%} exceeds {origine} "
                    f"({plafond:.0%})")

            planchers[t] = plancher
            plafonds[t] = plafond

        total_min = sum(planchers.values())
        if total_min > 1.0 + EPSILON:
            conflits.append(
                f"the minimums add up to {total_min:.0%}, which is more than "
                "the whole portfolio")
        total_max = sum(plafonds.values())
        if total_max < 1.0 - EPSILON:
            # ⚠️ Le message doit dire QUOI FAIRE, pas seulement constater.
            #
            # Signalé par l'auteur : en excluant tout sauf deux actifs sous un
            # profil qui plafonne chaque ligne à 45 %, il lisait « ces
            # préférences ne peuvent pas être satisfaites » — vrai, et
            # inexploitable. Il en a conclu que ses préférences étaient
            # ignorées, alors que le moteur les respectait au point de refuser.
            #
            # La cause est arithmétique et se dit en une phrase : un plafond
            # par actif de p impose au moins ceil(1/p) actifs autorisés.
            autorises = [t for t, m in plafonds.items() if m > EPSILON]
            minimum = minimum_dactifs(plafonds_du_profil)
            manque = max(0, minimum - len(autorises))
            conflits.append(
                "Your risk profile's per-asset limits mean a portfolio needs "
                f"at least {minimum} assets to be fully invested — you have "
                f"allowed {len(autorises)}. Allow {manque} more "
                f"asset{'' if manque == 1 else 's'}, or pick a profile with "
                "higher per-asset limits.")

        if conflits:
            raise ContraintesImpossibles(conflits)
        return planchers, plafonds


def projeter(poids: Dict[str, float],
             planchers: Dict[str, float],
             plafonds: Dict[str, float]) -> Dict[str, float]:
    """Projette une allocation sur les bornes, en gardant la somme à 1.

    L'algorithme est le remplissage déjà employé par le garde-fou : on borne,
    puis on redistribue l'écart au prorata sur les lignes qui ont encore de la
    marge — répété jusqu'à stabilité, parce qu'une redistribution peut faire
    dépasser une autre ligne à son tour.

    ⚠️ La redistribution est **proportionnelle aux poids du modèle**, jamais
    uniforme : répartir également effacerait la conviction relative que
    Black-Litterman vient d'exprimer, et le résultat ne serait plus une
    allocation du modèle sous contrainte, mais une moyenne.

    La faisabilité est supposée VÉRIFIÉE (`bornes_effectives` lève avant) :
    cette fonction ne décide de rien, elle exécute.
    """
    actifs = list(poids)
    courant = {t: max(0.0, float(poids.get(t, 0.0))) for t in actifs}
    total = sum(courant.values())
    if total <= 0:
        # Aucune information du modèle : on part des planchers, le reste au
        # prorata de la marge disponible.
        courant = {t: planchers.get(t, 0.0) for t in actifs}
        total = sum(courant.values())
        if total <= 0:
            marge = {t: plafonds.get(t, 1.0) for t in actifs}
            somme = sum(marge.values()) or 1.0
            return {t: m / somme for t, m in marge.items()}
    courant = {t: w / total for t, w in courant.items()}

    for _ in range(64):
        borne = {
            t: min(max(courant[t], planchers.get(t, 0.0)), plafonds.get(t, 1.0))
            for t in actifs
        }
        ecart = 1.0 - sum(borne.values())
        if abs(ecart) <= EPSILON:
            return borne

        if ecart > 0:
            # Il manque du poids : on donne à ce qui peut encore monter.
            marge = {t: plafonds.get(t, 1.0) - borne[t] for t in actifs}
        else:
            # Il y en a trop : on retire à ce qui peut encore descendre.
            marge = {t: borne[t] - planchers.get(t, 0.0) for t in actifs}
        disponible = sum(v for v in marge.values() if v > EPSILON)
        if disponible <= EPSILON:
            return borne  # bornes saturées : `bornes_effectives` l'aurait dit

        base = {t: borne[t] for t in actifs if marge[t] > EPSILON}
        poids_base = sum(base.values())
        for t in actifs:
            if marge[t] <= EPSILON:
                continue
            # Au prorata du poids du modèle quand il y en a un, sinon au
            # prorata de la marge (cas d'une ligne à zéro qui doit monter).
            part = (base[t] / poids_base) if poids_base > EPSILON else (
                marge[t] / disponible)
            borne[t] = borne[t] + ecart * part
        courant = borne

    return courant
