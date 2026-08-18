#!/usr/bin/env python3
"""La recommandation — ce que le système propose à un utilisateur donné.

Jusqu'ici le projet répondait à « quelle allocation le modèle sort-il ». Un
produit doit répondre à autre chose : « avec 5 000 €, un profil modéré et six
mois devant moi, que dois-je faire, pourquoi, et qu'est-ce que je risque ».
Entre les deux il manquait un objet : la **recommandation**, datée,
traçable, adressée à quelqu'un.

## Trois principes de conception

**Une recommandation porte ses hypothèses.** L'histoire du projet est une
suite de chiffres périmés qui ont circulé — les 21 périodes partielles, puis
la campagne v1. Une recommandation qu'on peut lire sans savoir de quelle
campagne, de quel barème de frais et de quel régime de confiance elle sort
répéterait cette erreur, cette fois devant un utilisateur. Le champ
`hypotheses` n'est donc pas décoratif : il est obligatoire, et il est rempli
par le code.

**Aucune exécution.** La machine à états s'arrête à « suivie ». Le système
est un outil d'aide à la décision : il propose, l'humain tranche, et rien ne
part vers une place de marché. Ce n'est pas une limitation temporaire, c'est
le positionnement du produit.

**Le garde-fou passe avant l'utilisateur.** Une recommandation est toujours
produite APRÈS `risk_guard`, jamais avant. Ce que l'utilisateur voit a déjà
été borné ; s'il modifie les poids, sa version est réévaluée par le même
garde-fou, et le verdict lui est rendu — on ne l'empêche pas de faire ce
qu'il veut, on refuse de lui cacher ce que ça implique.

Aucun appel de modèle dans ce module : il assemble, il ne prédit pas.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from . import risk_guard

# Devises acceptées. Le montant n'est jamais converti : il sert d'unité
# d'affichage pour traduire des poids en somme, et convertir introduirait un
# taux de change dont on n'a pas la source — donc une donnée inventée.
DEVISES = ("EUR", "USD")

# Plafond de l'horizon de détention, en jours. 10 ans — pas une préférence,
# une limite de VALIDITÉ : l'estimation de friction extrapole linéairement le
# turnover moyen des 31 périodes publiées, et cette hypothèse ne se défend pas
# sur un siècle. Sans ce plafond, `horizon_jours = 99999` produisait un coût
# cumulé de 293,87 % — supérieur au capital — sur la seule route qui sorte des
# euros.
HORIZON_MAX_JOURS = 3650

# États possibles. L'ordre est celui du cycle de vie ; « executee » n'existe
# pas et n'est pas un oubli.
ETATS = (
    "en_attente",     # produite, pas encore vue par l'utilisateur
    "acceptee",       # l'utilisateur la valide -> le suivi papier démarre
    "modifiee",       # l'utilisateur a changé les poids ; réévaluée
    "refusee",        # l'utilisateur la rejette
    "suivie",         # portefeuille papier en cours
    "rebalancement_du",  # l'horizon est atteint, une nouvelle est attendue
    "close",          # remplacée par une suivante
)

STORE_FILE = "recommendations.json"


class EtatInvalide(ValueError):
    """Transition d'état non autorisée par le cycle de vie."""


# Transitions autorisées. Écrites en dur plutôt que laissées à la
# discipline : un état qui se réécrit n'importe comment rend l'historique
# ininterprétable, et l'historique est ce qui donne sa valeur au suivi.
TRANSITIONS: Dict[str, tuple] = {
    "en_attente": ("acceptee", "modifiee", "refusee"),
    "modifiee": ("acceptee", "refusee"),
    "acceptee": ("suivie", "close"),
    "suivie": ("rebalancement_du", "close"),
    "rebalancement_du": ("close",),
    "refusee": ("close",),
    "close": (),
}


@dataclass(frozen=True)
class UserProfile:
    """Ce que le système a besoin de savoir de l'utilisateur — et rien de plus.

    Volontairement minimal : chaque champ supplémentaire est une question
    posée à quelqu'un, et une question dont la réponse ne change aucun calcul
    est une question qu'il ne faut pas poser.
    """

    capital: float
    devise: str = "EUR"
    profil_risque: str = "modere"
    horizon_jours: int = 180
    actifs_autorises: Optional[List[str]] = None
    rebalancement_jours: int = 30

    def __post_init__(self):
        # `isfinite` AVANT le test de signe : NaN n'est ni positif ni négatif,
        # donc `NaN <= 0` est faux et un capital NaN passait le contrôle avant
        # d'exploser en `int()` au fond du calcul (500). Ce garde vit ICI parce
        # que `UserProfile` est la déclaration unique de la règle : le modèle
        # Pydantic rejette déjà `NaN`/`inf` à la frontière HTTP, mais le
        # dashboard, l'app iOS et tout appelant direct passent par ce chemin.
        if not math.isfinite(self.capital):
            raise ValueError("Capital must be a finite number.")
        if self.capital <= 0:
            raise ValueError("Capital must be strictly positive.")
        if self.devise not in DEVISES:
            raise ValueError(
                f"Unknown currency {self.devise!r} (expected: "
                f"{', '.join(DEVISES)})."
            )
        if self.profil_risque not in risk_guard.PROFILS:
            raise ValueError(
                f"Unknown profile {self.profil_risque!r} "
                f"(expected: {', '.join(risk_guard.PROFILS)})."
            )
        if self.horizon_jours < self.rebalancement_jours:
            raise ValueError(
                f"Horizon ({self.horizon_jours} d) is shorter than the "
                f"rebalancing period ({self.rebalancement_jours} d): the "
                "recommendation would be stale before it had served."
            )
        # ⚠ Borne HAUTE, et elle manquait. `projeter_lhorizon` multiplie le
        # turnover moyen par le nombre de rebalancements : sans plafond,
        # `horizon_jours = 99999` sortait « coût cumulé 293,87 % » — un coût de
        # friction supérieur au capital, affiché sans broncher sur la seule
        # route du projet qui produise des euros. Le modèle de friction est
        # LINÉAIRE ; l'extrapoler sur des siècles ne le rend pas faux, ça le
        # rend absurde, et un chiffre absurde décrédibilise l'écran entier.
        #
        # 10 ans : au-delà, l'hypothèse « le turnover moyen des 31 périodes
        # publiées tient encore » n'a plus de sens à défendre.
        if self.horizon_jours > HORIZON_MAX_JOURS:
            raise ValueError(
                f"Horizon ({self.horizon_jours} d) exceeds the "
                f"{HORIZON_MAX_JOURS}-day ceiling (10 years). The friction "
                "estimate extrapolates the average turnover of the 31 "
                "published periods; beyond that span the assumption is no "
                "longer defensible."
            )

    @property
    def limites(self) -> risk_guard.RiskLimits:
        """Le pont entre une préférence déclarée et des contraintes chiffrées."""
        return risk_guard.PROFILS[self.profil_risque]

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Recommendation:
    """Une proposition d'allocation, adressée, datée, et traçable."""

    identifiant: str
    creee_le: str
    profil: Dict
    poids: Dict[str, float]
    montants: Dict[str, float]
    hypotheses: Dict
    risque: Optional[Dict] = None
    garde_fou: Optional[Dict] = None
    explication: List[str] = field(default_factory=list)
    etat: str = "en_attente"
    historique: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)

    def transition(self, nouvel_etat: str, *, horodatage: str, note: str = "") -> None:
        """Change d'état si le cycle de vie l'autorise, et garde la trace.

        Le refus est une exception, pas un retour silencieux : une transition
        interdite est un bug d'appelant, et l'avaler produirait un historique
        qui ment.
        """
        if nouvel_etat not in ETATS:
            raise EtatInvalide(f"État inconnu : {nouvel_etat!r}.")
        autorises = TRANSITIONS.get(self.etat, ())
        if nouvel_etat not in autorises:
            raise EtatInvalide(
                f"Transition {self.etat!r} -> {nouvel_etat!r} interdite "
                f"(autorisées : {autorises or 'aucune'})."
            )
        self.historique.append({
            "de": self.etat, "vers": nouvel_etat, "le": horodatage, "note": note,
        })
        self.etat = nouvel_etat


# =============================================================================
# Traduction poids -> montants
# =============================================================================

def repartir_capital(poids: Dict[str, float], capital: float,
                     centimes: int = 2) -> Dict[str, float]:
    """Traduit des poids en montants dont la somme fait EXACTEMENT le capital.

    Arrondir chaque ligne indépendamment perd ou crée quelques centimes, et un
    total qui ne tombe pas juste discrédite tout l'écran sur lequel il
    s'affiche. On utilise donc la méthode des plus forts restes : on arrondit
    vers le bas, puis on distribue les centimes manquants aux lignes dont la
    partie fractionnaire était la plus grande. Le résultat est déterministe
    et sa somme est exacte.
    """
    if capital <= 0:
        raise ValueError("Capital must be strictly positive.")
    total_poids = sum(poids.values())
    if total_poids <= 0:
        raise ValueError("Weights sum to zero or less.")

    unite = 10 ** centimes
    cibles = {t: capital * w / total_poids * unite for t, w in poids.items()}
    bas = {t: int(v) for t, v in cibles.items()}
    manquant = int(round(capital * unite)) - sum(bas.values())

    # Ordre déterministe : reste décroissant, puis ticker, pour que deux
    # exécutions donnent le même centime au même actif.
    ordre = sorted(cibles, key=lambda t: (-(cibles[t] - bas[t]), t))
    for i in range(manquant):
        bas[ordre[i % len(ordre)]] += 1

    return {t: v / unite for t, v in bas.items()}


# =============================================================================
# Construction
# =============================================================================

def _identifiant(creee_le: str, profil: UserProfile, poids: Dict[str, float]) -> str:
    """Identifiant reproductible : même entrée, même identifiant.

    Un compteur auto-incrémenté obligerait à un état partagé, et un
    identifiant aléatoire rendrait les tests non reproductibles. Un hachage
    du contenu règle les deux, et permet en prime de repérer qu'une
    recommandation est le doublon d'une autre.
    """
    empreinte = json.dumps(
        {"le": creee_le, "profil": profil.to_dict(),
         "poids": {t: round(w, 6) for t, w in sorted(poids.items())}},
        sort_keys=True, ensure_ascii=False,
    )
    return "rec_" + hashlib.sha256(empreinte.encode()).hexdigest()[:12]


def projeter_lhorizon(
    profil: UserProfile,
    turnover_par_rebalancement: Optional[float] = None,
    bareme_tout_compris: Optional[float] = None,
) -> Dict:
    """Ce que l'horizon de détention DÉCIDE — et rien d'autre.

    **Le défaut que ce bloc corrige** : l'horizon était demandé à
    l'utilisateur, validé, stocké, haché dans l'identifiant… et n'entrait
    dans aucun calcul. Changer « 90 jours » en « 1 an » ne modifiait pas un
    seul chiffre à l'écran — en contradiction directe avec la règle écrite
    dans `UserProfile` : une question dont la réponse ne change aucun calcul
    est une question qu'il ne faut pas poser.

    Ce que l'horizon change honnêtement, et ce qu'il ne change PAS :

    - il ne change pas l'allocation. Elle est produite pour la prochaine
      période de rebalancement, puis REFAITE ; un horizon plus long ne rend
      pas les vues plus longues, il enchaîne plus de périodes ;
    - il change le nombre de rebalancements à venir, donc le COÛT DE
      FRICTION cumulé. C'est une estimation et elle porte ses hypothèses :
      le turnover moyen observé sur la campagne v2 et le barème du projet —
      deux nombres FOURNIS par l'appelant depuis leurs sources publiées,
      jamais redéclarés ici, sans quoi deux copies finiraient par diverger.

    Sans turnover fourni (pas de backtest sur la machine), l'estimation est
    absente et le dit — jamais un zéro inventé, `strict_mode` partout.
    """
    nb = profil.horizon_jours // profil.rebalancement_jours
    projection: Dict = {
        "jours": profil.horizon_jours,
        "rebalancements_prevus": nb,
        # Ce que l'horizon ne décide PAS, écrit dans la donnée elle-même :
        # une interface qui l'oublierait le retrouverait ici.
        "ne_change_pas_lallocation": True,
    }
    if turnover_par_rebalancement is not None and bareme_tout_compris is not None:
        cout = nb * float(turnover_par_rebalancement) * float(bareme_tout_compris)
        projection["friction_estimee"] = {
            # Le coût est une PERTE, exprimée positive — comme la VaR. C'est
            # à l'affichage de poser le signe.
            "cout_cumule_pct": round(cout * 100, 3),
            "turnover_par_rebalancement_suppose": round(
                float(turnover_par_rebalancement), 4),
            "bareme_tout_compris_pct": round(float(bareme_tout_compris) * 100, 3),
            # AFFICHÉE sous le chiffre de friction dans les quatre clients :
            # une estimation sans son hypothèse se lit comme une mesure.
            "hypothese": (
                "At the average turnover observed over the v2 campaign and at "
                "this project's fee schedule. An order-of-magnitude estimate, "
                "not a promise: real turnover will depend on each period's views."
            ),
        }
    else:
        projection["friction_estimee"] = None
    return projection


def construire(
    *,
    profil: UserProfile,
    poids_optimiseur: Dict[str, float],
    hypotheses: Dict,
    creee_le: str,
    prices=None,
    explication: Optional[List[str]] = None,
    turnover_par_rebalancement: Optional[float] = None,
    bareme_tout_compris: Optional[float] = None,
    contraintes=None,
) -> Recommendation:
    """Assemble une recommandation à partir d'une allocation d'optimiseur.

    L'ordre est imposé et il compte :
      1. filtrer les actifs que l'utilisateur autorise ;
      2. passer le garde-fou de son profil — l'utilisateur ne voit jamais une
         allocation non bornée ;
      3. traduire en montants ;
      4. attacher les hypothèses et le rapport de risque.

    `prices` est facultatif : sans lui, les contraintes structurelles sont
    quand même appliquées, mais le rapport de risque et les bornes de marché
    ne le sont pas — et la recommandation le dit au lieu de le taire.
    """
    poids = dict(poids_optimiseur)

    if profil.actifs_autorises is not None:
        exclus = [t for t in poids if t not in profil.actifs_autorises]
        poids = {t: w for t, w in poids.items() if t in profil.actifs_autorises}
        if not poids or sum(poids.values()) <= 0:
            raise ValueError(
                "No allowed asset is left after filtering: "
                f"excluded {exclus}, allowed {profil.actifs_autorises}."
            )

    # Les BORNES de l'utilisateur, passées au garde-fou qui les intersecte avec
    # celles du profil. `None` — le cas de tous les appelants historiques —
    # laisse `enforce` rigoureusement inchangé : c'est ce qui autorise à
    # toucher un chemin que les chiffres publiés traversent.
    garde = risk_guard.enforce(
        poids, profil.limites, prices=prices,
        horizon_days=profil.rebalancement_jours,
        contraintes=contraintes,
    )
    poids_finaux = garde["poids_apres"]

    risque = None
    if prices is not None:
        import backend.risk as risk
        try:
            risque = risk.risk_report(
                prices, poids_finaux, horizon_days=profil.rebalancement_jours
            )
        except risk.DonneesInsuffisantes as exc:
            risque = {"indisponible": str(exc)}

    hypotheses_completes = {
        **hypotheses,
        "horizon": projeter_lhorizon(
            profil, turnover_par_rebalancement, bareme_tout_compris),
        "profil_risque": profil.profil_risque,
        "limites_appliquees": {
            "poids_max_par_actif_risque": profil.limites.poids_max_par_actif,
            "part_stablecoin_min": profil.limites.part_stablecoin_min,
            "part_stablecoin_max": profil.limites.part_stablecoin_max,
            "volatilite_annualisee_max": profil.limites.volatilite_annualisee_max,
            "perte_max_scenario": profil.limites.perte_max_scenario,
        },
        "contraintes_de_marche_verifiees": prices is not None,
        "execution_automatique": False,
    }

    return Recommendation(
        identifiant=_identifiant(creee_le, profil, poids_finaux),
        creee_le=creee_le,
        profil=profil.to_dict(),
        poids=poids_finaux,
        montants=repartir_capital(poids_finaux, profil.capital),
        hypotheses=hypotheses_completes,
        risque=risque,
        garde_fou=garde,
        explication=list(explication or []) + _explication_garde_fou(garde),
    )


def _explication_garde_fou(garde: Dict) -> List[str]:
    """Traduit le journal du garde-fou en phrases lisibles par l'utilisateur.

    Ce que le garde-fou a changé doit apparaître dans l'explication, pas
    seulement dans un champ technique : un utilisateur qui voit BTC à 45 %
    alors que le modèle voulait 83 % a le droit de savoir que c'est son
    propre profil qui l'a décidé.
    """
    lignes = []
    for entree in garde.get("journal", []):
        lignes.append(f"Risk constraint applied — {entree['raison']}")

    residuel = garde.get("contrainte_non_resoluble")
    if residuel:
        lignes.append(
            "Warning: not all constraints of this profile can be satisfied on "
            f"this market ({', '.join(residuel['contraintes'])}). "
            + residuel["explication"]
        )

    # ⚠️ Le verdict d'APRÈS correction, et il ne se lisait nulle part.
    #
    # `enforce` corrige puis réévalue ; jusqu'ici seule la désensibilisation
    # savait déclarer son échec, via `contrainte_non_resoluble`. Toute
    # contrainte qu'elle ne VISE pas — `cvar_95_horizon_max` est exactement
    # dans ce cas — pouvait donc rester violée sans qu'une seule phrase le
    # dise : l'écran aurait affiché une allocation « modérée » qui enfreint
    # le profil qu'elle annonce.
    #
    # Le balayage exhaustif de l'expérience 17 (10 626 allocations × 3
    # profils, zéro contre-exemple) montre que les bornes STRUCTURELLES des
    # trois profils sont mutuellement satisfiables : aujourd'hui, cette
    # branche ne se déclenche pas. Elle existe pour le jour où une borne
    # bouge — et ce jour-là, la panne doit être bruyante, pas muette.
    deja_dites = set(residuel["contraintes"]) if residuel else set()
    restantes = [v for v in (garde.get("verdict") or {}).get("violations", [])
                 if v["contrainte"] not in deja_dites]
    if restantes:
        lignes.append(
            "Warning: after the risk guard, this allocation still breaches the "
            f"“{garde.get('profil')}” profile — "
            + " ".join(v["message"] for v in restantes)
            + " The guard reports what it could not correct rather than "
              "hiding it."
        )
    return lignes


def modifier(recommandation: Recommendation, poids_utilisateur: Dict[str, float],
             *, horodatage: str, prices=None) -> Recommendation:
    """Réévalue une recommandation dont l'utilisateur a changé les poids.

    On ne l'empêche pas de faire ce qu'il veut — c'est son argent et le
    système n'exécute rien. On refuse en revanche de lui cacher ce que sa
    version implique : elle repasse par le même garde-fou et le même rapport
    de risque, et le verdict lui est rendu tel quel.
    """
    profil = UserProfile(**dict(recommandation.profil))

    # L'univers d'investissement est celui de la recommandation d'origine.
    # Un utilisateur qui écrit « tout sur BTC » ne supprime pas les autres
    # actifs du monde : il leur donne zéro. Sans ce complément, le garde-fou
    # n'aurait aucune ligne où déplacer un excédent, et son plafond par actif
    # serait silencieusement sans effet.
    univers = {t: 0.0 for t in recommandation.poids}
    univers.update(poids_utilisateur)

    nouvelle = construire(
        profil=profil,
        poids_optimiseur=univers,
        hypotheses={**recommandation.hypotheses, "origine": "modifiee_par_utilisateur",
                    "recommandation_initiale": recommandation.identifiant},
        creee_le=horodatage,
        prices=prices,
        explication=["Weights edited by the user, re-checked by the risk guard."],
    )
    nouvelle.etat = "modifiee"
    nouvelle.historique = list(recommandation.historique) + [{
        "de": recommandation.etat, "vers": "modifiee", "le": horodatage,
        "note": f"dérivée de {recommandation.identifiant}",
    }]
    return nouvelle


# =============================================================================
# Persistance
# =============================================================================

def charger(chemin: str = STORE_FILE) -> List[Recommendation]:
    if not os.path.exists(chemin):
        return []
    with open(chemin) as f:
        donnees = json.load(f)
    return [Recommendation(**d) for d in donnees]


def enregistrer(recommandations: List[Recommendation], chemin: str = STORE_FILE) -> None:
    """Écriture atomique, comme partout ailleurs dans le projet."""
    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump([r.to_dict() for r in recommandations], f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)
