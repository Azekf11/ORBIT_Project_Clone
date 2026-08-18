"""La seule famille de routes qui consomme du quota.

Et la seule qui déclenche un travail de plusieurs minutes. Tout ce qui suit
existe pour que ce coût soit visible AVANT le clic, et suivable pendant.
"""

import os
import secrets
import sys
import threading

from fastapi import APIRouter, Request

from .. import demo_publique, etat, fichiers
from ..reponses import (
    ReponseJSON,
    erreur,
    erreur_actionnable,
    journaliser_panne,
    servir_fichier_json,
)

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("/demo", summary="Le contrat de la démo publique, pour l'interface")
def contrat_demo():
    """Ce que l'interface a le droit d'afficher sans le recopier en dur.

    « Limité à 2 lancements par jour » écrit dans un composant React diverge
    au premier réglage de `AGENTS_PUBLIC_RUNS_PER_IP` — la règle du projet
    (une seule déclaration par vérité) vaut aussi pour un texte d'interface.
    Aucun secret ici : les bornes de la démo sont le contrat public lui-même,
    et `actif: false` dit à l'interface de ne rien annoncer du tout.
    """
    return ReponseJSON(demo_publique.contrat())


@router.get("/progress", summary="Les agents au travail, pendant l'exécution")
def progression():
    """`agents_run_progress.json` — écrit PENDANT l'exécution, pas à la fin.

    La chaîne met deux à trois minutes et n'écrivait son rapport qu'au bout :
    une interface ne pouvait montrer qu'un sablier, au moment précis où le
    système est le plus intéressant à regarder. Le journal est écrit
    atomiquement, et une panne du journal ne tue jamais l'exécution — produire
    les vues coûte du quota, rapporter la progression est un confort.

    Le fichier n'existe que si la chaîne a été lancée avec `--journal` ou depuis
    l'API : une collecte de backtest qui tourne des heures n'a aucune raison de
    réécrire un fichier d'interface à chaque période.
    """
    return servir_fichier_json(
        fichiers.AGENTS_PROGRESS_FILE,
        "agents_run_progress.json",
        fichiers.COMMANDE_POUR["agents_run_progress.json"],
    )


@router.post("/run", status_code=202,
             summary="Lance la chaîne — ~10 appels de modèle, 2 à 3 minutes")
def lancer(requete: Request):
    """Lance la chaîne d'agents en tâche de fond, et rend la main aussitôt.

    **La protection de déploiement d'abord, et elle mérite son paragraphe.**
    En local, cette API sert un utilisateur : son quota, son clic, sa
    responsabilité. Déployée sur Internet, cette route devient le seul endroit
    du projet où un INCONNU peut dépenser le quota Groq du propriétaire — dix
    appels de modèle par requête, sans authentification. CORS n'y change
    rien : `curl` ne fait pas de contrôle d'origine.

    D'où `JETON_AGENTS_RUN` : si la variable d'environnement est posée (elle
    l'est en déploiement, jamais en local), la route exige
    `Authorization: Bearer <jeton>`. Comparaison en temps constant — comparer
    des chaînes avec `==` laisse mesurer la longueur du préfixe correct par
    chronométrage. Si la variable est absente, rien ne change : le
    comportement local reste exactement celui d'avant.

    Puis trois protections, dans cet ordre :

    1. **une exécution à la fois.** Deux chaînes simultanées se disputeraient le
       même quota, écriraient dans le même journal, et l'interface montrerait un
       mélange des deux ;
    2. **réponse immédiate.** L'exécution dure deux à trois minutes ; répondre à
       la fin ferait expirer la requête bien avant. Le client suit ensuite
       `GET /api/agents/progress` ;
    3. **le mode reste `live`.** Produire des vues de backtest depuis une
       interface web contournerait la règle anti-fuite du projet — c'est
       `ProviderPolicy` qui l'applique, mais il n'y a aucune raison d'offrir le
       chemin.
    """
    # ── Qui appelle ? Trois postures, et l'ordre des contrôles compte ──
    #
    # 1. PROPRIÉTAIRE : porteur du jeton exact — aucune borne de démo, c'est
    #    son quota. La comparaison reste en temps constant.
    # 2. PUBLIC (AGENTS_PUBLIC_DEMO=true) : quota par adresse + délai entre
    #    lancements + une exécution globale à la fois. Un porteur de jeton
    #    FAUX tombe ici plutôt que sur un 401 : aucune réponse ne distingue
    #    plus « jeton absent », « jeton faux » et « simple visiteur » — un
    #    oracle de moins, au prix d'un propriétaire qui se serait trompé de
    #    jeton et consommerait un créneau public (visible, pas dangereux).
    # 3. VERROUILLÉ (jeton posé, démo absente) : 401, comportement historique.
    #    Et sans jeton ni démo — le local — la route reste ouverte, inchangée.
    jeton_requis = os.environ.get("JETON_AGENTS_RUN")
    entete = requete.headers.get("authorization") or ""
    fourni = entete.removeprefix("Bearer ").strip()
    proprietaire = bool(jeton_requis) and secrets.compare_digest(
        fourni, jeton_requis)
    mode_demo = demo_publique.actif() and not proprietaire

    if jeton_requis and not proprietaire and not demo_publique.actif():
        # Le message dit COMMENT s'authentifier, jamais pourquoi ça a
        # échoué : distinguer « jeton absent » de « jeton faux » offrirait
        # un oracle à qui essaie de le deviner.
        return erreur(
            "This route spends the server owner's model quota: it requires "
            "`Authorization: Bearer <token>` when JETON_AGENTS_RUN is "
            "configured.", 401)

    # Même extraction d'adresse que le limiteur de débit : le premier maillon
    # de X-Forwarded-For, posé par le proxy de l'hébergeur. L'adresse ne sert
    # qu'à la comptabilité en mémoire — jamais journalisée, jamais renvoyée.
    adresse = demo_publique.adresse_client(
        requete.headers.get("x-forwarded-for"),
        requete.client.host if requete.client else None)

    try:
        with etat.verrou_execution:
            if (etat.execution_en_cours is not None
                    and etat.execution_en_cours.is_alive()):
                if mode_demo:
                    # 429 et non 409 pour le public : « réessaie plus tard »
                    # est la lecture juste pour un visiteur, quand le 409
                    # historique s'adresse à qui PILOTE la machine. Le refus
                    # n'entame pas le budget du visiteur — il n'a rien obtenu.
                    return erreur(
                        "The public demo is currently running for another "
                        "visitor. Please try again later.", 429,
                        retry_after=120)
                return erreur(
                    "A run is already in progress. Follow it on "
                    "/api/agents/progress.", 409)

            if mode_demo:
                # Vérification ET réservation en un geste atomique, SOUS le
                # verrou d'exécution : deux requêtes simultanées de la même
                # adresse ne peuvent pas passer toutes deux le contrôle « il
                # reste un lancement ».
                refus = demo_publique.refus_ou_reservation(adresse)
                if refus is not None:
                    message, attente = refus
                    return erreur(message, 429, retry_after=attente)

            try:
                sys.path.insert(0, fichiers.PROJECT_DIR)
                # Le journal est armé ICI, dans le fil de la requête, et non
                # dans la tâche de fond : sinon le client peut interroger la
                # progression avant que le fichier existe et croire que rien
                # n'a démarré.
                import backend.black_litterman as bl

                from ...agents import progress as journal
                from ...agents.run_agents import _distribution
                from ...agents.run_agents import run as lancer_la_chaine

                journal.activer(mode="live", agents=_distribution(bl.TICKERS))

                def travail():
                    try:
                        lancer_la_chaine(mode="live", journal=False)
                    except Exception as exc:  # noqa: BLE001
                        # `erreur_de_course` et non `echec("chaine", ...)` :
                        # une panne du fil d'exécution n'appartient à aucun
                        # agent, et la consigner comme telle créait un agent
                        # FANTÔME — le journal annonçait 13 agents pour un
                        # graphe qui en déclare 12, avec « 2 en échec » pour
                        # une seule vraie panne.
                        journal.erreur_de_course(str(exc))
                        journal.clore(reussi=False)

                etat.execution_en_cours = threading.Thread(
                    target=travail, name="chaine-agents", daemon=True)
                etat.execution_en_cours.start()
            except Exception:
                # Entre la réservation et le départ du fil, l'armement du
                # journal peut lever (disque plein, dossier en lecture seule).
                # Le visiteur n'a rien obtenu : son créneau lui est rendu.
                if mode_demo:
                    demo_publique.annuler(adresse)
                raise

        # Aucun verrou à libérer côté serveur après le départ : la fin du fil
        # — succès, exception, n'importe quoi — rend `is_alive()` faux, et
        # c'est ce booléen qui EST le verrou global. Un fil ne peut pas
        # oublier de mourir.
        return ReponseJSON({
            "demarre": True,
            "suivre": "/api/agents/progress",
            "avertissement":
                "A full run makes about ten model calls and takes 2 to 3 "
                "minutes.",
        }, status_code=202)
    except Exception as exc:  # noqa: BLE001
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)
