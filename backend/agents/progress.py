"""Journal de progression de la chaîne d'agents, lisible pendant l'exécution.

Pourquoi ce module existe
-------------------------
La chaîne met deux à trois minutes et n'écrivait son rapport qu'à la fin.
Pendant ce temps, une interface ne pouvait rien montrer d'autre qu'un sablier
— or c'est justement le moment le plus intéressant du système : dix agents
qui travaillent, certains en parallèle, certains qui échouent et réessaient.

Une animation qui tournerait sans lire cet état serait une décoration. Ce
fichier est ce qui la rend **vraie** : chaque pastille affichée correspond à
un agent réellement démarré, et son état vient d'ici.

Trois règles de conception, et la deuxième est la plus importante
-----------------------------------------------------------------
1. **Écriture atomique.** Un lecteur peut arriver à tout instant ; il ne doit
   jamais tomber sur un JSON tronqué. On écrit à côté puis on remplace.

2. **Aucune panne de ce module ne doit tuer une exécution.** Rapporter la
   progression est un confort ; produire les vues coûte du quota et deux à
   trois minutes. Un disque plein, un dossier en lecture seule, un chemin
   inaccessible : on abandonne le journal en silence et la chaîne continue.
   L'inverse — perdre une campagne parce qu'un fichier d'affichage n'a pas pu
   s'écrire — serait absurde.

3. **Désactivé par défaut.** `activer()` doit être appelé explicitement. Une
   collecte de backtest qui tourne depuis des heures n'a aucune raison de
   réécrire un fichier d'interface à chaque période, et une campagne en cours
   ne doit pas changer de comportement parce qu'on a ajouté une fonction
   d'affichage ailleurs.

Aucun accès réseau, aucun appel de modèle.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from typing import Dict, List, Optional

# La racine du DÉPÔT. `dirname(dirname(...))` donnait la racine tant que
# agents/ était à la racine ; depuis backend/agents/, il donne backend/.
from ..chemins import RACINE_PROJET as PROJECT_DIR

FICHIER = os.path.join(PROJECT_DIR, "agents_run_progress.json")

# États d'un agent. Le vocabulaire est celui de l'interface : c'est lui qui
# décide de la posture du personnage affiché.
EN_ATTENTE = "en_attente"
EN_COURS = "en_cours"
TERMINE = "termine"
ECHEC = "echec"

# Un agent que l'exécution n'a JAMAIS atteint, parce qu'elle s'est arrêtée
# avant lui. Distinct de EN_ATTENTE, et la distinction n'est pas cosmétique :
# à la fin d'une course, « en attente » se lit « il va démarrer » — donc onze
# personnages figés dans cette posture donnent l'impression d'une vue en
# direct bloquée, alors que la course est finie depuis une heure. C'est
# exactement le retour « la carte des agents ne fonctionne pas ».
NON_ATTEINT = "non_atteint"

# États de l'exécution complète.
COURSE_EN_COURS = "en_cours"
COURSE_TERMINEE = "terminee"
COURSE_ECHOUEE = "echouee"

_verrou = threading.Lock()
_etat: Optional[Dict] = None
_chemin: str = FICHIER


def activer(*, mode: str, agents: List[Dict], chemin: Optional[str] = None,
            horodatage: Optional[float] = None) -> None:
    """Démarre un journal. `agents` décrit la distribution AVANT exécution.

    Chaque entrée : `{"nom": ..., "role": ..., "libelle": ...}`. Déclarer la
    liste d'avance permet à l'interface de dessiner tout le monde dès la
    première image, en attente — plutôt que de faire apparaître les
    personnages au compte-gouttes, ce qui empêcherait de voir qui manque.
    """
    global _etat, _chemin
    with _verrou:
        _chemin = chemin or FICHIER
        _etat = {
            "demarre_le": _horodatage(horodatage),
            "termine_le": None,
            "mode": mode,
            "etat": COURSE_EN_COURS,
            "agents": [
                {
                    "nom": a["nom"],
                    "role": a.get("role", "agent"),
                    "libelle": a.get("libelle", a["nom"]),
                    "etat": EN_ATTENTE,
                    "debut": None,
                    "fin": None,
                    "detail": None,
                    "echantillons": None,
                    "vue_pct": None,
                    "dispersion_pct": None,
                    "message": None,
                }
                for a in agents
            ],
            "erreurs": [],
        }
    _ecrire()


def desactiver() -> None:
    """Arrête le journal sans toucher au fichier déjà écrit."""
    global _etat
    with _verrou:
        _etat = None


def actif() -> bool:
    return _etat is not None


def debut(nom: str, detail: Optional[str] = None,
          horodatage: Optional[float] = None) -> None:
    """Marque un agent comme au travail."""
    _muter(nom, etat=EN_COURS, debut=_horodatage(horodatage), detail=detail)


def fin(nom: str, *, echantillons: Optional[int] = None,
        vue_pct: Optional[float] = None, dispersion_pct: Optional[float] = None,
        detail: Optional[str] = None, horodatage: Optional[float] = None) -> None:
    """Marque un agent comme ayant rendu sa copie, avec ce qu'il a produit."""
    _muter(
        nom, etat=TERMINE, fin=_horodatage(horodatage), detail=detail,
        echantillons=echantillons, vue_pct=vue_pct, dispersion_pct=dispersion_pct,
    )


def echec(nom: str, message: str, horodatage: Optional[float] = None) -> None:
    """Marque un agent en échec, et retient POURQUOI.

    Le message est tronqué : une trace de 4 ko dans un fichier relu chaque
    seconde par le navigateur n'apporte rien de plus que sa première ligne.
    """
    _muter(nom, etat=ECHEC, fin=_horodatage(horodatage), message=str(message)[:240])
    with _verrou:
        if _etat is not None:
            _etat["erreurs"].append(f"{nom}: {str(message)[:240]}")
    _ecrire()


def erreur_de_course(message: str) -> None:
    """Consigne une erreur qui n'appartient à AUCUN agent.

    Une panne du fil d'exécution lui-même — le graphe qui lève avant d'entrer
    dans un nœud, par exemple — n'est l'échec de personne en particulier. La
    consigner via `echec("chaine", ...)` créait un **agent fantôme** : `_muter`
    ajoute tout nom inconnu, donc le journal annonçait « 13 agents » là où le
    graphe en déclare 12, comptait « 2 en échec » pour une seule vraie panne,
    et le personnage supplémentaire n'était dessiné nulle part puisqu'il n'a
    pas de place dans le graphe.
    """
    with _verrou:
        if _etat is None:
            return
        _etat["erreurs"].append(str(message)[:240])
    _ecrire()


def clore(reussi: bool, horodatage: Optional[float] = None) -> None:
    """Ferme le journal, et donne son état FINAL à chaque agent.

    Deux reprises, et la seconde a été ajoutée après un retour d'usage.

    1. Un agent resté « en cours » est déclaré en échec. Sans ça, une chaîne
       interrompue laisserait des personnages éternellement au travail —
       l'interface mentirait sur un état qui n'existe plus.

    2. Un agent resté « en attente » n'a jamais été atteint : la course s'est
       arrêtée avant lui. Le laisser « en attente » est le même mensonge, en
       plus discret — onze personnages qui semblent attendre leur tour sur une
       course finie depuis une heure, et l'écran passe pour une vue en direct
       gelée. `NON_ATTEINT` dit la vérité : il n'aura pas lieu.
    """
    with _verrou:
        if _etat is None:
            return
        for agent in _etat["agents"]:
            if agent["etat"] == EN_COURS:
                agent["etat"] = ECHEC
                agent["fin"] = _horodatage(horodatage)
                agent["message"] = "interrompu avant d'avoir rendu"
            elif agent["etat"] == EN_ATTENTE:
                agent["etat"] = NON_ATTEINT
        _etat["etat"] = COURSE_TERMINEE if reussi else COURSE_ECHOUEE
        _etat["termine_le"] = _horodatage(horodatage)
    _ecrire()


def instantane() -> Optional[Dict]:
    """Copie de l'état courant, pour les tests et les appels en cours de route."""
    with _verrou:
        return json.loads(json.dumps(_etat)) if _etat is not None else None


# =============================================================================
# Interne
# =============================================================================

def _horodatage(valeur: Optional[float]) -> float:
    """Secondes depuis l'époque. Injectable pour rendre les tests déterministes."""
    return time.time() if valeur is None else float(valeur)


def _muter(nom: str, **champs) -> None:
    with _verrou:
        if _etat is None:
            return
        for agent in _etat["agents"]:
            if agent["nom"] == nom:
                for cle, valeur in champs.items():
                    if valeur is not None or cle == "etat":
                        agent[cle] = valeur
                break
        else:
            # Agent non déclaré : on l'ajoute plutôt que de perdre l'information.
            # Le cas se présente si la distribution change sans que `activer`
            # soit mis à jour, et un personnage manquant à l'écran serait plus
            # trompeur qu'un personnage inattendu.
            nouveau = {
                "nom": nom, "role": "agent", "libelle": nom,
                "etat": EN_ATTENTE, "debut": None, "fin": None, "detail": None,
                "echantillons": None, "vue_pct": None, "dispersion_pct": None,
                "message": None,
            }
            nouveau.update({k: v for k, v in champs.items() if v is not None or k == "etat"})
            _etat["agents"].append(nouveau)
    _ecrire()


def _ecrire() -> None:
    """Écrit le journal, atomiquement, et n'échoue jamais bruyamment."""
    with _verrou:
        if _etat is None:
            return
        contenu = json.dumps(_etat, ensure_ascii=False, indent=1)
        cible = _chemin
    try:
        dossier = os.path.dirname(cible) or "."
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dossier, delete=False, suffix=".tmp"
        ) as f:
            f.write(contenu)
            temporaire = f.name
        os.replace(temporaire, cible)
    except OSError:
        # Règle n°2 : produire les vues coûte du quota et plusieurs minutes,
        # rapporter la progression ne coûte rien. Le second ne fait jamais
        # tomber le premier.
        pass
