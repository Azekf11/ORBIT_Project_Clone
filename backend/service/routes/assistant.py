"""L'assistant — la PREMIÈRE route authentifiée du projet.

## Ce qu'elle fait, et ce qu'elle ne peut pas faire

Elle prend une question, y joint le contexte que l'écran affiche, et rend du
TEXTE. Le modèle n'a **aucun outil, aucune écriture, aucun calcul** : la
garantie est structurelle et mesurée sur la source de `service/assistant.py`,
pas promise par une consigne. Il ne peut donc ni modifier une préférence, ni
sauvegarder un portefeuille, ni lancer la chaîne, ni déplacer un poids.

## ⚠️ Pourquoi elle EXIGE un compte

`utilisateur_requis`, alors que tout le reste d'ORBIT s'explore sans identité.
Trois raisons, et la première suffit :

1. **elle dépense le quota de modèle du propriétaire.** C'est la deuxième
   route du projet dans ce cas, après `/api/agents/run` — et celle qui se
   déclenche le plus facilement : envoyer un message ne demande ni clic
   explicite ni attente de trois minutes ;
2. **un identifiant vérifié est une bien meilleure clé de comptage qu'une
   adresse.** La démo publique compte par IP et l'assume : une rotation la
   contourne, seul le budget global la ferme. Ici le `sub` d'un jeton signé
   n'est pas rotatable à volonté ;
3. **l'assistant parle du portefeuille et des règles de QUELQU'UN.** Sans
   compte, il n'aurait rien de personnel à expliquer.

Ce n'est pas un mur devant le produit : le récit, les marchés, le backtest et
l'atelier restent entièrement ouverts.

## L'ordre des contrôles, et il n'est pas indifférent

Identité → assistant ouvert → clé présente → question valide → **budget**.

Le budget vient EN DERNIER parce qu'il se consomme : un corps mal formé n'a
rien coûté au fournisseur et ne doit pas entamer les cinq questions de la
journée. Et si l'appel de modèle échoue APRÈS réservation, le jeton est rendu
(`budget_assistant.annuler`) — faire payer à l'utilisateur une panne qui n'est
pas la sienne se remarque tout de suite sur un budget de cinq.
"""

from fastapi import APIRouter, Depends

from .. import assistant as noyau_assistant
from .. import budget_assistant
from ..auth import Utilisateur, utilisateur_requis
from ..modeles import CorpsAssistant
from ..reponses import ReponseJSON, erreur

router = APIRouter(prefix="/api", tags=["assistant"])

# ⚠️ La phrase vient du SERVEUR et non du composant React. C'est une
# affirmation de PRODUIT — « les chiffres ne viennent pas du modèle » — et le
# jour où elle cesserait d'être vraie, elle doit changer au même endroit que
# le code qui la rend vraie.
AVERTISSEMENT = (
    "This answer is generated text. Every figure ORBIT shows you is computed "
    "by the engine, never by the model."
)


@router.get("/assistant", summary="Le contrat de l'assistant, pour l'interface")
def contrat():
    """Ce que l'interface peut annoncer sans le recopier en dur.

    `configure` et `actif` sont deux faits distincts, et les confondre
    produirait un message faux : l'un dit que le propriétaire a fermé
    l'assistant, l'autre qu'aucune clé de modèle n'est posée sur ce
    déploiement. Le remède n'est pas le même.
    """
    return ReponseJSON({
        **budget_assistant.contrat(),
        "configure": noyau_assistant.configure(),
        "longueur_max_question": noyau_assistant.LONGUEUR_MAX_QUESTION,
        "avertissement": AVERTISSEMENT,
    })


@router.post("/assistant", summary="Une question sur ce que l'écran montre")
def demander(corps: CorpsAssistant,
             utilisateur: Utilisateur = Depends(utilisateur_requis)):
    """Répond à une question sur le produit et sur le portefeuille affiché."""
    if not budget_assistant.actif():
        return erreur(
            "The assistant is switched off on this deployment. Everything "
            "else in ORBIT works.", 503)
    if not noyau_assistant.configure():
        # 503 et non 500 : ce n'est pas une panne, c'est une configuration
        # absente — et le message doit dire lequel des deux, sans jamais
        # nommer une valeur de variable.
        return erreur(
            "The assistant is not configured on this server (no model key).",
            503)

    try:
        question = noyau_assistant.question_valide(corps.question)
    except ValueError as exc:
        return erreur(str(exc), 400)

    refus = budget_assistant.refus_ou_reservation(utilisateur.id)
    if refus is not None:
        message, retry_after = refus
        return erreur(message, 429, retry_after=retry_after)

    contexte = noyau_assistant.contexte_utilisateur(
        corps.portefeuille.model_dump() if corps.portefeuille else None,
        corps.preferences.model_dump() if corps.preferences else None,
    )
    try:
        reponse = noyau_assistant.repondre(question, contexte)
    except noyau_assistant.AssistantIndisponible:
        # ⚠️ Le jeton est RENDU : l'appel n'a rien coûté au fournisseur.
        budget_assistant.annuler(utilisateur.id)
        # ⚠️ Et le détail de l'exception n'est PAS propagé. Il porte le nom du
        # modèle, parfois un fragment de requête, et il n'apprend rien à qui
        # ne peut rien y faire. Le message dit l'état et ce qu'on peut tenter.
        return erreur(
            "The assistant could not answer right now — the model did not "
            "respond. Your question was not counted against your quota; try "
            "again in a moment.", 503)

    # ⚠️ Le restant vient du SERVEUR, jamais d'un décompte tenu par le
    # navigateur : un compteur client se remet à zéro au rechargement, à la
    # déconnexion, ou d'un `localStorage.clear()`. Ce que l'écran affiche est
    # une information ; la RÈGLE, elle, reste `refus_ou_reservation`, appelée
    # avant l'appel de modèle et impossible à contourner depuis le client.
    return ReponseJSON({
        "reponse": reponse,
        "avertissement": AVERTISSEMENT,
        "questions_restantes": budget_assistant.restants(utilisateur.id),
    })


@router.get("/assistant/quota")
def quota(utilisateur: Utilisateur = Depends(utilisateur_requis)):
    """Ce qu'il reste à CET utilisateur — sans rien dépenser.

    ## Le défaut que cette route ferme

    Le restant n'était rendu qu'AVEC une réponse. Au rechargement de la page,
    l'écran retombait donc sur « 5 questions / day » — le plafond — alors que
    trois étaient déjà consommées. La RÈGLE n'était pas contournée pour
    autant : `refus_ou_reservation` reste appliquée avant tout appel de
    modèle, et un sixième message était refusé. Mais l'écran mentait, et il
    mentait précisément à qui essayait de savoir où il en était.

    ⚠️ Elle ne réserve RIEN et n'appelle aucun modèle : c'est une lecture.
    La confondre avec `POST /api/assistant` reviendrait à facturer une
    consultation du compteur.

    ⚠️ Elle exige un compte, comme la route qui dépense : le quota est indexé
    par le `sub` du jeton, et il n'y a pas de restant à rendre à un anonyme.
    """
    contrat = budget_assistant.contrat()
    return ReponseJSON({
        "questions_restantes": budget_assistant.restants(utilisateur.id),
        "questions_par_jour": contrat["messages_par_utilisateur"],
        # En SECONDES, et seulement quand il n'en reste plus. La fenêtre est
        # glissante : « demain » serait faux pour qui a posé sa dernière
        # question à 23 h.
        "prochaine_liberation_s": budget_assistant.prochaine_liberation(
            utilisateur.id),
    })
