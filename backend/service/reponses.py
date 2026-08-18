"""Sérialiser sans mentir, et traduire une panne en quelque chose d'actionnable.

Deux mécanismes, tous deux nés d'une panne réelle du projet.
"""

from typing import Any

from fastapi.responses import JSONResponse, Response


def chemin_du_nan(objet: Any, chemin: str = "") -> str:
    """Où se cache le NaN dans une réponse — pour que le 500 le NOMME.

    « Une valeur non sérialisable quelque part » relance la chasse au trésor ;
    « à .risque.correlations.matrice.USDT-USD » la termine. Parcours en
    profondeur, premier trouvé : il y a rarement plusieurs causes distinctes,
    et une seule suffit pour corriger le producteur.
    """
    if isinstance(objet, float) and (
        objet != objet or objet in (float("inf"), float("-inf"))
    ):
        return chemin or "(racine)"
    if isinstance(objet, dict):
        for cle, valeur in objet.items():
            trouve = chemin_du_nan(valeur, f"{chemin}.{cle}")
            if trouve:
                return trouve
    if isinstance(objet, list):
        for i, valeur in enumerate(objet):
            trouve = chemin_du_nan(valeur, f"{chemin}[{i}]")
            if trouve:
                return trouve
    return ""


class ReponseJSON(JSONResponse):
    """Le JSON du projet : strict sur les NaN, et bavard quand il en trouve un.

    **Le défaut que cette classe existe pour rendre bruyant.** `json.dumps`
    écrit `NaN` sans broncher — ce n'est pas du JSON — et `JSON.parse` (web),
    `JSONDecoder` (iOS) et kotlinx.serialization (Android) refusent alors la
    réponse EN ENTIER, avec un « réponse illisible » qui ne mène nulle part.
    Constaté sur `/api/recommend` : un actif à variance nulle produit des
    corrélations NaN chez pandas.

    `JSONResponse` de Starlette passe déjà `allow_nan=False`, donc la moitié du
    travail est faite — mais il lève un `ValueError` opaque au milieu du rendu,
    et l'appelant reçoit un 500 sans le moindre indice. On rattrape pour
    nommer le champ AU JOURNAL : silencieux → bruyant, le mécanisme habituel du
    projet — mais bruyant là où quelqu'un peut agir, pas sur l'écran d'un
    visiteur.

    Le 500 n'est pas un contournement : un NaN qui arrive ici est un bug de
    PRODUCTEUR, et la valeur honnête serait `null`. Le remplacer d'office
    masquerait la faute au lieu de la montrer.
    """

    def render(self, content: Any) -> bytes:
        try:
            return super().render(content)
        except ValueError:
            self.status_code = 500
            # ⚠️ **Le diagnostic n'est PAS perdu — il déménage.** Le chemin du
            # champ fautif a coûté une session entière à retrouver la première
            # fois ; il reste écrit, au journal du serveur, là où un
            # développeur regarde déjà. Ce qui part dans le corps est une
            # phrase produit : « producer bug » et un chemin de champ interne
            # ne disent rien à qui ne peut rien y faire.
            print("[API] valeur non sérialisable (NaN ou infini) en "
                  f"{chemin_du_nan(content)} — la valeur honnête serait null")
            return super().render({
                "error": "Something went wrong while preparing this screen. "
                         "Nothing has been computed wrongly and nothing is "
                         "lost; try again in a moment.",
            })


def erreur(message: str, statut: int,
           retry_after: "int | None" = None) -> ReponseJSON:
    """La forme d'erreur que les quatre clients savent lire : `{"error": ...}`.

    Elle est identique pour un 400, un 404 et un 500 — délibérément. Trois
    formes d'erreur imposeraient trois branches de lecture côté client, et
    c'est exactement là que naissent les écrans qui affichent « undefined ».

    `retry_after` pose l'en-tête standard `Retry-After` (secondes) sur les
    429 : un client qui sait lire l'en-tête attend le bon délai au lieu de
    réessayer au hasard. Le corps reste la même enveloppe — l'en-tête est un
    complément, jamais un second format.
    """
    reponse = ReponseJSON({"error": message}, status_code=statut)
    if retry_after is not None:
        reponse.headers["Retry-After"] = str(int(retry_after))
    return reponse


def _pistes_pour_lexploitant(cause: str) -> "list[str]":
    """Ce qu'un MAINTENEUR doit vérifier. Ne part jamais dans une réponse HTTP.

    `strict_mode` fait lever à la première source indisponible et le nom de la
    source est dans le message — mais « HTTPSConnectionPool
    host=api.binance.com » ne dit pas quoi vérifier. On traduit le symptôme en
    piste ; le conseil se périme, la cause jamais.
    """
    indice = cause.lower()
    pistes = []
    if "binance" in indice:
        pistes.append(
            "Binance injoignable : vérifier la connexion, et tout pare-feu, "
            "VPN ou proxy bloquant api.binance.com.")
    if "kraken" in indice:
        pistes.append("Kraken injoignable : vérifier api.kraken.com.")
    # Volontairement PAS de déclenchement sur un simple « 401 »/« 403 » : ces
    # codes apparaissent aussi dans les erreurs de proxy et de pare-feu, et un
    # conseil hors sujet coûte plus cher que pas de conseil — on repart
    # chercher une clé qui n'a rien demandé.
    if "coingecko" in indice or "x-cg" in indice or "api key" in indice:
        pistes.append(
            "CoinGecko refuse, ou la clé manque : vérifier COINGECKO_API_KEY "
            "dans .env (modèle : .env.example). Les clés d'origine ont dû être "
            "régénérées — une clé révoquée donne exactement ce symptôme.")
    if not pistes and ("timeout" in indice or "connection" in indice
                       or "resolution" in indice or "getaddrinfo" in indice):
        pistes.append(
            "Le réseau ne répond pas : cette route calcule depuis les prix du "
            "jour et ne peut pas servir un marché qu'elle n'a pas pu lire.")
    return pistes


def erreur_actionnable(exc: Exception) -> str:
    """La phrase que le VISITEUR lit — et rien d'autre.

    ## Le défaut que cette séparation ferme

    Cette fonction rendait la cause technique ET la piste d'exploitation, et
    son retour est le corps `{"error": …}` de six routes (`/api/today`,
    `/api/history`, `/api/risk`, `/api/recommend`, `/api/recompute`,
    `/api/agents/run`). Le front le transporte **jusqu'à l'écran**. Un visiteur
    d'un site déployé pouvait donc lire qu'il devait vérifier une variable
    d'environnement dans un fichier `.env`, ou son propre pare-feu — pour une
    collecte faite par le SERVEUR, sur une machine qui n'est pas la sienne.

    C'est exactement la classe fermée le 2026-08-13 sur les messages d'absence,
    et c'est la seule fonction d'erreur qui lui avait échappé. La règle du
    dépôt est la même ici : **aucune réponse HTTP ne contient d'instruction de
    maintenance**, le corps parle du PRODUIT, la piste part au journal.

    ⚠️ On ne perd RIEN du diagnostic : `_pistes_pour_lexploitant` le compose
    toujours, `journaliser_panne` l'écrit au journal du serveur — l'endroit où
    un développeur regarde déjà — et il y est même plus complet qu'avant,
    puisqu'il porte aussi la classe de l'exception.

    ⚠️ La SOURCE défaillante reste nommée dans le corps, délibérément. Ce n'est
    pas un détail d'implémentation : c'est ce qui distingue « le produit est
    cassé » de « un fournisseur de prix ne répond pas », et un utilisateur a le
    droit de savoir laquelle des deux il vit.

    Aucun repli en données : servir le dernier instantané connu comme s'il était
    d'aujourd'hui est exactement le mensonge que les trois horloges du projet
    existent pour empêcher. Un marché indisponible s'affiche indisponible.
    """
    indice = f"{type(exc).__name__}: {exc}".lower()
    for motif, source in (("binance", "Binance"), ("kraken", "Kraken"),
                          ("coingecko", "CoinGecko"), ("x-cg", "CoinGecko"),
                          ("fred", "FRED")):
        if motif in indice:
            return (
                f"Live market data could not be read right now — {source} did "
                "not answer. Nothing has been computed wrongly and nothing is "
                "lost; try again in a moment.")
    if any(m in indice for m in ("timeout", "connection", "resolution",
                                 "getaddrinfo")):
        return (
            "Live market data could not be read right now — a price source "
            "did not answer. This screen is computed from today's market, so "
            "it waits rather than showing you a stale one. Try again in a "
            "moment.")
    return ("Something went wrong while computing this screen. Nothing has "
            "been computed wrongly and nothing is lost; try again in a moment.")


def journaliser_panne(exc: Exception) -> None:
    """La MÊME panne, dite au mainteneur — au journal, jamais en HTTP.

    Séparée d'`erreur_actionnable` et non fusionnée : deux fonctions rendent
    impossible d'envoyer par erreur le texte du mainteneur dans un corps de
    réponse. Une seule fonction qui rendrait un couple laisserait le choix au
    site d'appel, et c'est ce choix qui a produit le défaut.
    """
    cause = f"{type(exc).__name__}: {exc}"
    print(f"[API] panne — {cause}")
    for piste in _pistes_pour_lexploitant(cause):
        print(f"[API]   → {piste}")


def servir_fichier_json(chemin: str, label: str, commande: str) -> Response:
    """Sert un JSON du dépôt tel quel, ou dit quelle commande le produit.

    Le corps part **sans être relu ni ré-encodé** : ces fichiers sont gelés et
    cités par le rapport, et un aller-retour `json.loads` / `json.dumps`
    reformaterait les flottants. Ce serait invisible à l'écran et suffisant
    pour qu'une comparaison octet à octet cesse de coïncider — or c'est
    exactement le contrôle par lequel le projet vérifie ses rejeux.

    D'où `Response` brut plutôt que `ReponseJSON` : le contrôle des NaN a déjà
    été fait par le producteur, `test_integrite_donnees.py` l'épingle, et la
    route n'a rien à ajouter qu'un en-tête.
    """
    import os

    from . import messages

    if not os.path.exists(chemin):
        # ⚠️ La COMMANDE part au journal, jamais dans le corps. Le champ
        # `error` est transporté jusqu'à l'écran par `frontend/src/lib/api.ts` :
        # une instruction de terminal y devient une instruction servie à un
        # visiteur. Lire `service/messages.py`.
        messages.journaliser_absence(label, commande)
        return erreur(messages.absence(label), 404)
    with open(chemin, "rb") as f:
        corps = f.read()
    return Response(content=corps, media_type="application/json; charset=utf-8")
