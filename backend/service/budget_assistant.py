"""Le budget de l'assistant — borné par UTILISATEUR, et globalement.

## Pourquoi ce module existe, et le chiffre qui le décide

L'assistant fait **un appel de modèle par message**. Le palier gratuit Gemini
donne **20 requêtes par jour ET PAR MODÈLE**. Sans plafond, une boucle de
quelques lignes vide le quota du jour en une minute — et, tant que
`ASSISTANT_API_KEY` n'est pas posée, elle le vide sur la MÊME clé que la
chaîne d'agents : le chat fermerait la démo publique.

C'est le modèle de menace de `/api/agents/run`, à deux différences près :
le coût unitaire est vingt fois plus faible, et le déclenchement vingt fois
plus facile — envoyer un message ne demande aucun clic explicite, aucune
attente de trois minutes.

## Ce qui borne, et dans quel ordre

1. **L'authentification.** La route est la première du projet à exiger un
   jeton vérifié (`utilisateur_requis`). Ce n'est pas un mur devant le
   produit : ORBIT reste entièrement explorable sans compte — le récit, les
   marchés, le backtest, l'atelier. L'assistant, lui, parle du portefeuille
   et des règles de QUELQU'UN ; le rattacher à une identité est cohérent, et
   un identifiant vérifié est une bien meilleure clé de comptage qu'une
   adresse IP, que la moindre rotation contourne.
2. **Le budget GLOBAL.** C'est la borne qui compte : elle ne dépend d'aucune
   identité, donc ni la création de comptes ni la rotation d'adresses ne la
   contournent. Elle est calée SOUS le plafond du fournisseur, pour que
   l'assistant se refuse proprement — un 429 qui explique — au lieu de partir
   dans un appel qui reviendra en erreur de quota.
3. **Le plafond par utilisateur**, qui ne fait que raffiner, et l'attente
   entre deux messages, qui arrête une boucle sans gêner une conversation.

## ⚠️ Ce qui diffère de `demo_publique`, et pourquoi

- **Absent = ACTIF.** La démo publique part fermée, parce qu'ouvrir une route
  qui existait déjà aurait changé un comportement déployé sans le dire. Ici la
  route est neuve, elle est derrière l'authentification ET derrière ce budget :
  la poser fermée par défaut livrerait un écran qui répond « indisponible » à
  quelqu'un dont tout fonctionne. `ASSISTANT_ACTIF=false` la ferme.
- **La clé de comptage est l'identifiant de l'utilisateur**, jamais son
  adresse — et elle est HACHÉE avant d'atteindre la base
  (`budget_partage.empreinte`). Cette table est un compteur ; elle ne doit pas
  pouvoir se joindre à `profiles` ni raconter qui a parlé à l'assistant.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque

from . import budget_partage

VAR_ACTIF = "ASSISTANT_ACTIF"
VAR_PAR_UTILISATEUR = "ASSISTANT_MESSAGES_PAR_UTILISATEUR"
VAR_GLOBAL = "ASSISTANT_MESSAGES_GLOBAUX"
VAR_FENETRE = "ASSISTANT_FENETRE_SECONDES"
VAR_ATTENTE = "ASSISTANT_ATTENTE_SECONDES"

# ⚠️ Le plafond est calé sous celui du FOURNISSEUR, et il est MESURÉ, pas
# supposé. Le « 20 requêtes/jour et par modèle » documenté ailleurs dans le
# dépôt ne vaut que pour les Flash PLEINS (3-flash-preview, 3.5-flash,
# 3.6-flash) — relevé sur la page de limites d'AI Studio le 2026-08-12, les
# Flash LITE servent **500 requêtes par jour** (3.5-flash-lite : pic observé
# 53/500 ; 3.1-flash-lite : 40/500). L'assistant tourne sur 3.5-flash-lite ;
# la chaîne d'agents n'y prend que ~3 appels par course, soit ~18/jour au
# budget de démo plein. 100 + 18 laisse un facteur ~4 de marge sous 500 —
# assez pour que l'assistant refuse PROPREMENT (un 429 qui explique) bien
# avant qu'un message parte pour revenir en erreur de quota fournisseur.
DEFAUT_GLOBAL = 100
# Cinq questions par personne et par jour : de quoi comprendre son écran, pas
# de quoi tenir une conversation. C'est un raffinement du budget global, qui
# reste la borne réelle.
DEFAUT_PAR_UTILISATEUR = 5
DEFAUT_FENETRE = 86_400
# Cinq secondes : imperceptible pour quelqu'un qui tape une question, fatal
# pour une boucle.
DEFAUT_ATTENTE = 5

_messages: "dict[str, deque[float]]" = {}
_messages_globaux: "deque[float]" = deque()
_verrou = threading.Lock()
_BORNE_IDENTITES = 10_000

# Le nom des fonctions Postgres qui portent CE compteur. La démo a les
# siennes : deux ressources de coûts très différents ne partagent pas un
# plafond (voir `supabase/migrations/0006_budget_assistant.sql`).
FONCTION_RESERVER = "reserver_creneau_assistant"
# La table où le compteur vit — lue seulement pour AFFICHER le restant.
TABLE = "assistant_calls"
FONCTION_ANNULER = "annuler_creneau_assistant"


def actif() -> bool:
    """L'assistant est-il ouvert ? Absente = OUI (voir l'en-tête)."""
    brut = os.environ.get(VAR_ACTIF)
    if brut is None or not brut.strip():
        return True
    return brut.strip().lower() in ("true", "1")


def _entier(variable: str, defaut: int) -> int:
    """Lu à CHAQUE appel : un module qui figerait ces valeurs à l'import
    rendrait l'ordre des tests significatif."""
    brut = os.environ.get(variable)
    if not brut:
        return defaut
    try:
        valeur = int(brut)
    except ValueError:
        return defaut
    return valeur if valeur > 0 else defaut


def _attente() -> int:
    """L'attente entre deux messages — la SEULE valeur où zéro a un sens.

    ⚠️ Asymétrie voulue avec `_entier`, qui retombe sur son défaut dès qu'on
    lui passe 0. Sur un PLAFOND, « 0 message » veut dire « fermé », et c'est ce
    que `ASSISTANT_ACTIF=false` exprime déjà : une valeur nulle y est une
    faute de saisie, et le défaut est la lecture la moins surprenante. Sur une
    ATTENTE, en revanche, zéro veut dire « aucune » — la traiter comme une
    faute et appliquer 5 secondes en silence ferait de la variable un bouton
    menteur, ce que ce dépôt refuse partout ailleurs.
    """
    brut = os.environ.get(VAR_ATTENTE)
    if brut is None or not brut.strip():
        return DEFAUT_ATTENTE
    try:
        valeur = int(brut)
    except ValueError:
        return DEFAUT_ATTENTE
    return valeur if valeur >= 0 else DEFAUT_ATTENTE


def contrat() -> dict:
    """Ce que l'interface a le droit d'annoncer, servi depuis la source.

    « 5 questions par jour » écrit en dur dans un composant React diverge au
    premier réglage de la variable — la règle du projet (une seule
    déclaration par vérité) vaut aussi pour un texte d'interface.
    """
    return {
        "actif": actif(),
        "messages_par_utilisateur": _entier(VAR_PAR_UTILISATEUR,
                                            DEFAUT_PAR_UTILISATEUR),
        "messages_globaux_par_fenetre": _entier(VAR_GLOBAL, DEFAUT_GLOBAL),
        "fenetre_secondes": _entier(VAR_FENETRE, DEFAUT_FENETRE),
        "attente_entre_messages_secondes": _attente(),
    }


def _purger(fenetre: "deque[float]", horizon: float) -> None:
    while fenetre and fenetre[0] < horizon:
        fenetre.popleft()


def refus_ou_reservation(identite: str) -> "tuple[str, int] | None":
    """Vérifie ET réserve en un geste. `None` = accepté, sinon `(message, s)`.

    **Quand appeler.** Juste AVANT l'appel de modèle, jamais avant la
    validation de la question : un corps mal formé n'a rien coûté au
    fournisseur et ne doit pas entamer le budget de l'utilisateur.
    """
    maintenant = time.monotonic()
    plafond = _entier(VAR_PAR_UTILISATEUR, DEFAUT_PAR_UTILISATEUR)
    plafond_global = _entier(VAR_GLOBAL, DEFAUT_GLOBAL)
    fenetre_s = _entier(VAR_FENETRE, DEFAUT_FENETRE)
    attente_s = _attente()

    if budget_partage.disponible():
        try:
            return budget_partage.reserver(
                budget_partage.empreinte(identite),
                plafond_global, plafond, fenetre_s, attente_s,
                fonction=FONCTION_RESERVER)
        except budget_partage.BudgetIndisponible:
            # ⚠️ On REFUSE, on n'autorise pas, et on ne retombe PAS sur les
            # compteurs mémoire — ils rouvriraient exactement la faille que le
            # compteur partagé ferme (deux instances = budget doublé). Le
            # quota du fournisseur ne se récupère pas ; un refus temporaire ne
            # coûte qu'un message.
            return ("The assistant is temporarily unavailable: its shared "
                    "budget cannot be checked right now. Try again shortly.",
                    30)

    with _verrou:
        if len(_messages) > _BORNE_IDENTITES:
            _messages.clear()

        _purger(_messages_globaux, maintenant - fenetre_s)
        if len(_messages_globaux) >= plafond_global:
            restant = int(_messages_globaux[0] + fenetre_s - maintenant) + 1
            heures = max(1, restant // 3600)
            return (
                "The assistant has reached its daily budget "
                f"({plafond_global} answers across all users). It runs on a "
                "free model tier shared with the agent chain, and opens again "
                f"in about {heures} hour(s).", restant)

        fenetre = _messages.setdefault(identite, deque())
        _purger(fenetre, maintenant - fenetre_s)

        if fenetre and (maintenant - fenetre[-1]) < attente_s:
            restant = int(attente_s - (maintenant - fenetre[-1])) + 1
            return ("You just asked a question. Please wait "
                    f"{restant} second(s) before asking another.", restant)

        if len(fenetre) >= plafond:
            restant = int(fenetre[0] + fenetre_s - maintenant) + 1
            heures = max(1, restant // 3600)
            return (
                f"You have used your {plafond} assistant questions for this "
                f"{max(1, fenetre_s // 3600)}-hour window. It opens again in "
                f"about {heures} hour(s).", restant)

        fenetre.append(maintenant)
        _messages_globaux.append(maintenant)
        return None


def restants(identite: str) -> "int | None":
    """Combien de questions il reste à CET utilisateur dans la fenêtre.

    Rendu au client après chaque réponse pour qu'il affiche « 4 questions
    remaining today » sans jamais compter lui-même. ⚠️ Le compte vient
    toujours du SERVEUR : un compteur tenu par le navigateur se remet à zéro
    au rechargement, à la déconnexion, ou d'un simple `localStorage.clear()`.
    Ce que le client affiche est une INFORMATION, jamais l'application de la
    règle — celle-ci reste `refus_ou_reservation`, appelée avant le modèle.

    `None` quand la question n'a pas de sens (budget inactif) ou que le
    compte n'a pas pu être établi : l'interface montre alors le plafond sans
    prétendre connaître le restant. Mieux vaut ne rien dire que dire faux.
    """
    if not actif():
        return None
    plafond = _entier(VAR_PAR_UTILISATEUR, DEFAUT_PAR_UTILISATEUR)
    fenetre_s = _entier(VAR_FENETRE, DEFAUT_FENETRE)

    if budget_partage.disponible():
        try:
            consommes = budget_partage.compter(
                budget_partage.empreinte(identite), fenetre_s, TABLE)
        except budget_partage.BudgetIndisponible:
            return None
        return max(0, plafond - consommes)

    with _verrou:
        fenetre = _messages.get(identite)
        if fenetre is None:
            return plafond
        _purger(fenetre, time.monotonic() - fenetre_s)
        return max(0, plafond - len(fenetre))


def prochaine_liberation(identite: str) -> "int | None":
    """Dans combien de SECONDES le prochain crédit se libère.

    ## Pourquoi ce n'est pas « demain »

    La fenêtre est **glissante sur 24 h**, pas calée sur minuit : chaque
    question se libère 24 h après avoir été posée, individuellement. Un écran
    qui annoncerait une remise à zéro le lendemain serait donc faux pour qui a
    posé sa cinquième question à 23 h — son crédit revient le surlendemain à
    23 h, pas à minuit. C'est la même discipline que « updated 8 minutes ago » :
    on ne publie pas une échéance que le serveur ne calcule pas.

    `None` quand il reste des crédits (la question ne se pose pas), quand le
    budget est inactif, ou quand le compte n'a pas pu être établi. Mieux vaut
    ne rien dire que dire faux.
    """
    if not actif():
        return None
    restant = restants(identite)
    if restant is None or restant > 0:
        return None
    fenetre_s = _entier(VAR_FENETRE, DEFAUT_FENETRE)

    if budget_partage.disponible():
        try:
            plus_ancien = budget_partage.plus_ancien(
                budget_partage.empreinte(identite), fenetre_s, TABLE)
        except budget_partage.BudgetIndisponible:
            return None
        if plus_ancien is None:
            return None
        return max(1, int(fenetre_s - plus_ancien))

    with _verrou:
        fenetre = _messages.get(identite)
        if not fenetre:
            return None
        # `monotonic` : la même horloge que celle qui a horodaté l'appel. Y
        # mêler `time.time()` donnerait un délai faux dès que l'horloge système
        # bouge, et sur un conteneur elle bouge au démarrage.
        ecoule = time.monotonic() - fenetre[0]
        return max(1, int(fenetre_s - ecoule))


def annuler(identite: str) -> None:
    """Rend le jeton quand le MODÈLE tombe.

    Un message dont l'appel échoue n'a rien coûté au fournisseur ; le
    décompter ferait payer à l'utilisateur une panne qui n'est pas la sienne,
    et sur un budget de cinq questions par jour ça se remarque tout de suite.

    ⚠️ Ne lève jamais : elle est appelée depuis un `except`, et une exception
    ici masquerait la panne d'origine.
    """
    if budget_partage.disponible():
        try:
            budget_partage.annuler(budget_partage.empreinte(identite),
                                   fonction=FONCTION_ANNULER)
        except budget_partage.BudgetIndisponible:
            pass
        return
    with _verrou:
        fenetre = _messages.get(identite)
        if fenetre:
            fenetre.pop()
        # Le remboursement vaut pour les DEUX comptabilités : oublier le
        # budget global ferait qu'une panne de fournisseur épuise l'assistant
        # pour tout le monde sans qu'une seule réponse ait été produite.
        if _messages_globaux:
            _messages_globaux.pop()


def _reinitialiser() -> None:
    """Pour les tests uniquement : repartir d'une comptabilité vierge."""
    with _verrou:
        _messages.clear()
        _messages_globaux.clear()
