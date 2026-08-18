"""Le budget de la démo quand plusieurs instances tournent.

**Le défaut, et il est chiffré** : les compteurs de `demo_publique` vivent dans
la mémoire du processus. Deux instances Render = budget DOUBLÉ en silence, sur
un plafond fournisseur qui, lui, ne double pas. Les exécutions en trop ne
seraient pas refusées proprement : elles partiraient puis mourraient à
mi-chaîne sur un quota, et l'écran montrerait des agents tombés inexplicables.

Ce module déporte la décision dans Postgres, où elle est prise en UNE
instruction (`reserver_creneau_demo`) — donc atomique entre instances.

⚠️ **Le repli mémoire n'est PAS un pis-aller, c'est le mode local.** Sans
Supabase configuré — développement, suite de tests hors ligne, Docker sans
`.env` — le comportement historique s'applique tel quel. Une démo qui
exigerait une base pour tourner sur un poste serait une régression ; et la
suite de tests du projet est hors ligne par principe.

⚠️ **Une panne de Supabase ne doit pas OUVRIR la vanne.** Si l'appel échoue,
on REFUSE le lancement au lieu de l'autoriser : le budget protège un quota
fournisseur qu'on ne peut pas récupérer, alors qu'un refus temporaire ne coûte
qu'un message. Le défaut sûr penche du côté du refus.
"""

from __future__ import annotations

import hashlib
import hmac
import os

import requests

# Court : ce module est sur le chemin d'un clic utilisateur, et le lancement
# lui-même dure trois minutes. Attendre dix secondes une décision de budget
# serait absurde.
TEMPS_MAX_S = 6


class BudgetIndisponible(RuntimeError):
    """La base n'a pas pu trancher. L'appelant REFUSE — il n'autorise pas."""


def disponible() -> bool:
    """Le budget partagé est-il configuré ?

    Les deux variables sont nécessaires : l'URL seule ne permet pas d'appeler
    une fonction `SECURITY DEFINER` dont l'exécution est révoquée à `anon`.
    """
    return bool(os.environ.get("SUPABASE_URL")
                and os.environ.get("SUPABASE_SERVICE_KEY"))


def _appeler(fonction: str, corps: dict) -> object:
    base = os.environ["SUPABASE_URL"].rstrip("/")
    cle = os.environ["SUPABASE_SERVICE_KEY"]
    try:
        reponse = requests.post(
            f"{base}/rest/v1/rpc/{fonction}",
            headers={"apikey": cle, "Authorization": f"Bearer {cle}",
                     "Content-Type": "application/json"},
            json=corps, timeout=TEMPS_MAX_S)
    except requests.RequestException as exc:
        raise BudgetIndisponible(str(exc)) from exc
    if reponse.status_code >= 400:
        # ⚠️ Le corps de la réponse n'est PAS propagé : il peut contenir le
        # nom de la fonction, des colonnes, voire un fragment de requête.
        raise BudgetIndisponible(f"HTTP {reponse.status_code}")
    try:
        return reponse.json()
    except ValueError as exc:
        raise BudgetIndisponible("réponse illisible") from exc


def empreinte(identite: str) -> str:
    """L'identité, rendue non réversible AVANT d'entrer dans la base.

    ⚠️ **Le défaut que cette fonction corrige, et il était en production.** La
    colonne s'appelle `client_hash` depuis la migration 0001 et son
    commentaire promet « une empreinte de l'adresse, JAMAIS l'adresse » — mais
    l'appelant y écrivait l'adresse EN CLAIR. Trois affirmations du dépôt s'en
    trouvaient fausses d'un coup : « les adresses ne servent qu'à une
    comptabilité en mémoire », « 0 IP client journalisée », et la page
    `/legal`. Un compteur de budget était devenu, sans que personne l'écrive,
    un journal de visites persistant.

    **Pourquoi un HMAC et pas un `sha256` nu.** Il n'y a que 2³² adresses
    IPv4 : un condensat simple se retourne par force brute en quelques
    minutes, donc il ne protégerait rien. La clé de SERVICE fait office de
    secret — elle ne quitte jamais le serveur, elle est déjà nécessaire pour
    joindre la base, et l'employer ici n'ajoute aucune variable à gérer.

    Conséquence assumée : **faire tourner la clé de service remet les
    compteurs à zéro**, exactement comme un redémarrage le faisait au temps
    des compteurs en mémoire. Une rotation de clé n'arrive pas deux fois par
    jour, et l'alternative — un second secret à poser sur chaque
    déploiement — coûterait plus qu'elle ne rapporte.
    """
    cle = (os.environ.get("SUPABASE_SERVICE_KEY") or "").encode()
    if not cle:
        # ⚠️ Sans clé, un HMAC à clé vide reste calculable — mais il ne
        # protège plus rien, et surtout l'erreur silencieuse serait pire :
        # appelée par mégarde sur le chemin MÉMOIRE, cette fonction y est
        # inutile, alors que sur le chemin partagé elle est indispensable.
        # On lève plutôt que de rendre une valeur qui aurait l'air correcte.
        raise BudgetIndisponible(
            "empreinte demandée sans SUPABASE_SERVICE_KEY")
    return hmac.new(cle, identite.encode(), hashlib.sha256).hexdigest()[:40]


def reserver(empreinte: str, plafond_global: int, plafond_client: int,
             fenetre_s: int, attente_s: int,
             fonction: str = "reserver_creneau_demo") -> "tuple[str, int] | None":
    """Vérifie et réserve en un geste. `None` = accepté, sinon `(message, s)`.

    Même contrat que `demo_publique.refus_ou_reservation` : les appelants ne
    voient aucune différence entre le mode partagé et le mode mémoire.

    `fonction` nomme le compteur — la démo et l'assistant en ont chacun un,
    parce qu'ils comptent des choses de coûts très différents (20 appels de
    modèle contre 1). Voir l'en-tête de `0006_budget_assistant.sql`.
    """
    resultat = _appeler(fonction, {
        "empreinte_client": empreinte,
        "plafond_global": plafond_global,
        "plafond_par_client": plafond_client,
        "fenetre_s": fenetre_s,
        "attente_s": attente_s,
    })
    if not isinstance(resultat, dict):
        raise BudgetIndisponible("forme inattendue")
    refus = resultat.get("refus")
    if not refus:
        return None
    # `retry_after` peut manquer si la fonction évolue : une valeur par défaut
    # vaut mieux qu'un `KeyError` sur le chemin d'un refus.
    return (str(refus), int(resultat.get("retry_after") or 60))


def annuler(empreinte: str,
            fonction: str = "annuler_creneau_demo") -> None:
    """Rend le jeton réservé. Silencieuse en cas de panne.

    ⚠️ Contrairement à `reserver`, une panne ici est AVALÉE : ne pas rendre un
    jeton coûte un créneau, lever ferait échouer une requête qui a déjà
    échoué pour une autre raison — et masquerait la cause d'origine derrière
    une erreur de budget.
    """
    try:
        _appeler(fonction, {"empreinte_client": empreinte})
    except BudgetIndisponible:
        pass


def plus_ancien(empreinte: str, fenetre_s: int, table: str) -> "float | None":
    """Depuis combien de SECONDES la plus vieille ligne de la fenêtre existe.

    Sert à dire quand le prochain crédit se libère, sur une fenêtre GLISSANTE.
    `None` quand il n'y a aucune ligne — l'appelant n'a alors rien à annoncer.

    ⚠️ On demande **une** ligne triée par date croissante, jamais toutes :
    rapatrier la fenêtre entière pour n'en lire que la première ferait
    transiter des empreintes sans aucune raison.

    ⚠️ L'écart est calculé contre l'horloge de CE processus, pas contre celle
    de la base. Les deux peuvent différer de quelques secondes ; sur un délai
    exprimé en heures, c'est sans conséquence — et prétendre à la seconde près
    serait une précision que la mesure n'a pas.
    """
    import datetime

    base = os.environ["SUPABASE_URL"].rstrip("/")
    cle = os.environ["SUPABASE_SERVICE_KEY"]
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    depuis = (maintenant - datetime.timedelta(seconds=fenetre_s)).isoformat()
    try:
        reponse = requests.get(
            f"{base}/rest/v1/{table}",
            headers={"apikey": cle, "Authorization": f"Bearer {cle}"},
            params={"select": "called_at", "client_hash": f"eq.{empreinte}",
                    "called_at": f"gte.{depuis}",
                    "order": "called_at.asc", "limit": "1"},
            timeout=TEMPS_MAX_S)
    except requests.RequestException as exc:
        raise BudgetIndisponible(str(exc)) from exc
    if reponse.status_code >= 400:
        raise BudgetIndisponible(f"HTTP {reponse.status_code}")
    try:
        lignes = reponse.json()
    except ValueError as exc:
        raise BudgetIndisponible("corps illisible") from exc
    if not lignes:
        return None
    brut = str(lignes[0].get("called_at") or "")
    try:
        # PostgREST rend un ISO 8601 ; `fromisoformat` accepte le `Z` depuis
        # Python 3.11, et ce projet exige 3.11 au minimum.
        quand = datetime.datetime.fromisoformat(brut.replace("Z", "+00:00"))
    except ValueError:
        return None
    if quand.tzinfo is None:
        quand = quand.replace(tzinfo=datetime.timezone.utc)
    return max(0.0, (maintenant - quand).total_seconds())


def compter(empreinte: str, fenetre_s: int, table: str) -> int:
    """Combien de lignes cette empreinte a-t-elle dans la fenêtre courante.

    Sert UNIQUEMENT à afficher un restant : la règle, elle, reste appliquée
    par la fonction atomique côté base. Un compteur lu puis affiché ne peut
    pas être détourné — au pire il montre un chiffre périmé d'une seconde.

    ⚠️ `count=exact` dans `Prefer` et `select=` vide : on demande le NOMBRE,
    pas les lignes. Rapatrier les enregistrements pour les compter coûterait
    de la bande passante et ferait transiter des empreintes sans raison.
    """
    import datetime

    base = os.environ["SUPABASE_URL"].rstrip("/")
    cle = os.environ["SUPABASE_SERVICE_KEY"]
    depuis = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(seconds=fenetre_s)).isoformat()
    try:
        reponse = requests.get(
            f"{base}/rest/v1/{table}",
            headers={"apikey": cle, "Authorization": f"Bearer {cle}",
                     "Prefer": "count=exact", "Range": "0-0"},
            params={"select": "id", "client_hash": f"eq.{empreinte}",
                    "called_at": f"gte.{depuis}"},
            timeout=TEMPS_MAX_S)
    except requests.RequestException as exc:
        raise BudgetIndisponible(str(exc)) from exc
    if reponse.status_code >= 400:
        raise BudgetIndisponible(f"HTTP {reponse.status_code}")
    # `Content-Range: 0-0/12` — le total est après la barre.
    portee = reponse.headers.get("Content-Range", "")
    total = portee.split("/")[-1] if "/" in portee else ""
    if not total.isdigit():
        raise BudgetIndisponible("comptage illisible")
    return int(total)
