"""L'assemblage : middleware, ordre des routes, forme unique des erreurs.

Trois décisions ici, et chacune correspond à un comportement que l'ancien
serveur `http.server` avait et qu'une bascule naïve vers FastAPI aurait perdu
SANS erreur — le pire mode de défaillance : le serveur démarre, les routes
répondent, et un client casse.
"""

import os
import time
from collections import deque

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from . import demo_publique
from .reponses import ReponseJSON, erreur
from .routes import agents, analyses, assistant, compte, marche, produit

DESCRIPTION = """
Agent IA de gestion de portefeuille crypto — **Black-Litterman + agents LLM**.

Le principe central : *l'IA ne calcule jamais l'allocation*. Elle produit des
opinions chiffrées assorties d'une consistance mesurée ; c'est Black-Litterman —
des mathématiques, aucune IA — qui transforme ces opinions en poids.

### Les trois horloges

Les confondre est la seule façon de mentir sans écrire un chiffre faux.

| Horloge | Rythme | Coût | Routes |
|---|---|---|---|
| **Marché** | recalculé à chaque appel, date du système | 0 appel de modèle | `/api/today`, `/api/risk`, `/api/recompute` |
| **Vues** | datées, figées jusqu'au prochain `run_agents` | 1 exécution de la chaîne | `/api/agents`, `/api/agents/run` |
| **Recherche** | les 31 périodes publiées, **gelées** | — | `/api/results`, `/api/robustness`, … |

### Ce que cette API ne fait pas

Aucune exécution d'ordre. Il n'existe aucun chemin de code vers un courtier
dans ce dépôt — c'est une propriété vérifiable, pas une politique d'affichage.
"""


# ==============================================================================
# La limite de débit — optionnelle, et seulement sur les routes qui CALCULENT
# ==============================================================================
#
# Le trou qu'elle ferme (revue P2-3) : `/api/recompute` et `/api/recommend`
# déclenchent un calcul d'optimiseur, et leur premier appel du jour un
# aller-retour vers Binance et Kraken. En local, aucun problème — c'est
# l'utilisateur qui clique. Déployées sur Internet, un script peut marteler
# ces routes et faire porter la charge à des API tierces VIA notre serveur.
#
# `LIMITE_REQUETES_PAR_MINUTE` absente (le défaut, donc le local) : aucune
# limite, rien ne change — l'atelier enchaîne librement recalculs et
# comparaison des trois profils. Posée (déploiement, voir render.yaml) :
# fenêtre glissante de 60 s par adresse, réponse 429 dans l'enveloppe
# `{"error": ...}` que les clients savent lire.
#
# Les routes de LECTURE ne sont jamais limitées : servir un fichier coûte
# moins cher que tenir la comptabilité de la limite.
#
# `/api/today`, `/api/history` et `/api/risk` ont rejoint la liste à l'audit
# du 2026-08-10 : les trois CALCULENT (instantané de marché, optimiseur pour
# le posterior, moteur de risque), et leur premier appel du jour paie un
# aller-retour vers Binance, Kraken et CoinGecko. Le cache par jour les rend
# bon marché ENSUITE — mais un marteleur sur un cache froid, ou au changement
# de date, ferait porter sa charge aux API tierces via ce serveur. L'usage
# légitime reste très en dessous : un chargement de page en consomme un ou
# deux, la limite déployée en autorise 60 par minute et par adresse.
#
# `/api/assistant` a rejoint la liste avec l'assistant : elle dépense un appel
# de modèle par requête. Son budget propre (par utilisateur et global, partagé
# entre instances) est la borne qui COMPTE ; ce limiteur-ci n'est qu'une
# première barrière, en amont de l'authentification et de la base — il coupe
# un martèlement avant qu'il ne coûte une vérification de jeton et un
# aller-retour Postgres par requête.
ROUTES_LIMITEES = {
    "/api/recompute", "/api/recommend", "/api/agents/run",
    "/api/today", "/api/history", "/api/risk", "/api/assistant",
}
_fenetres_de_debit: "dict[str, deque[float]]" = {}


# ==============================================================================
# Borne de taille du corps — un plafond, pas une politique
# ==============================================================================
#
# Aucune route de ce projet n'a besoin d'un corps volumineux : le plus gros
# est `/api/recommend`, quelques centaines d'octets. Sans plafond, un corps de
# plusieurs mégaoctets est analysé et itéré avant même d'atteindre la
# validation — constaté en test de sécurité, 2 Mo acceptés. On refuse tôt, sur
# l'en-tête `Content-Length`, avec un 413 : la charge ne franchit jamais le
# parseur JSON. 64 Ko couvre très largement tout usage légitime.
MAX_CORPS_OCTETS = 64 * 1024


def _refus_de_taille(requete: Request):
    """Un 413 si le corps annoncé dépasse le plafond, sinon `None`.

    Le contrôle porte sur `Content-Length` — l'en-tête que le client annonce.
    Un client malveillant peut mentir, mais Starlette impose ensuite sa propre
    lecture bornée du flux ; ce garde ferme le cas courant (un gros corps
    honnêtement annoncé) sans lire un octet du corps.
    """
    if requete.method not in ("POST", "PUT", "PATCH"):
        return None
    brut = requete.headers.get("content-length")
    if brut is None:
        return None
    try:
        taille = int(brut)
    except ValueError:
        return None
    if taille > MAX_CORPS_OCTETS:
        return erreur(
            f"Request body too large ({taille} bytes). The limit is "
            f"{MAX_CORPS_OCTETS} bytes — no route in this API needs more.", 413)
    return None


def _refus_de_debit(requete: Request):
    """La réponse 429 si l'adresse a épuisé son budget, sinon `None`.

    L'adresse vient de `X-Forwarded-For` quand il existe : derrière le proxy
    d'un hébergeur, `requete.client.host` est l'adresse DU PROXY — sans cette
    lecture, tous les visiteurs partageraient une seule fenêtre et le premier
    script agressif fermerait la route au monde entier.
    """
    brut = os.environ.get("LIMITE_REQUETES_PAR_MINUTE")
    if not brut or requete.url.path not in ROUTES_LIMITEES:
        return None
    limite = int(brut)

    # Extraction partagée avec la démo publique : la même confiance envers le
    # même proxy, écrite UNE fois (`demo_publique.adresse_client`). Deux copies
    # de cette règle finiraient par diverger sur le maillon retenu.
    adresse = demo_publique.adresse_client(
        requete.headers.get("x-forwarded-for"),
        requete.client.host if requete.client else None)

    # Borne de mémoire, brutale et documentée : un balayage d'adresses ne doit
    # pas transformer la comptabilité elle-même en fuite. Vider remet les
    # compteurs à zéro — acceptable, l'alternative étant une croissance sans
    # fin d'un dictionnaire indexé par des adresses que l'attaquant choisit.
    if len(_fenetres_de_debit) > 10_000:
        _fenetres_de_debit.clear()

    maintenant = time.monotonic()
    fenetre = _fenetres_de_debit.setdefault(adresse, deque())
    while fenetre and maintenant - fenetre[0] > 60.0:
        fenetre.popleft()
    if len(fenetre) >= limite:
        return erreur(
            f"Rate limit reached: {limite} compute requests per minute. These "
            "routes run the optimiser — wait a few seconds before trying "
            "again.", 429)
    fenetre.append(maintenant)
    return None


def creer_application() -> FastAPI:
    """L'application ASGI. Une fonction plutôt qu'un module-level `app = ...`
    pour que les tests puissent en monter une neuve sans effet de bord."""
    application = FastAPI(
        title="Portefeuille crypto — Black-Litterman & agents",
        description=DESCRIPTION,
        version="2.0",
        docs_url="/docs",
        redoc_url=None,
    )

    # ─────────────────────── 1. Les en-têtes, inconditionnels ───────────────
    #
    # PAS `CORSMiddleware`, et c'est un choix mesuré. Starlette n'ajoute
    # `Access-Control-Allow-Origin` QUE si la requête porte un en-tête `Origin`
    # — comportement correct au sens de la norme, mais différent de l'ancien
    # serveur, dont `end_headers()` les posait sur toute réponse. Un client qui
    # interroge l'API sans `Origin` (curl, l'app iOS en simulateur, un test) ne
    # les recevrait plus, et rien ne le signalerait avant l'exécution.
    #
    # `no-store` compte tout autant : les JSON sont réécrits pendant qu'une
    # collecte tourne, et un cache ferait afficher au dashboard un état périmé
    # sans le dire.
    @application.middleware("http")
    async def entetes_ouverts(requete: Request, suite):
        # Ordre des refus : la TAILLE d'abord (elle évite de lire le corps),
        # puis le DÉBIT. Les deux passent par ce middleware pour porter les
        # mêmes en-têtes que toute autre réponse — un 413 ou un 429 sans CORS
        # serait illisible par le navigateur, qui afficherait une erreur
        # réseau à la place.
        if requete.method == "OPTIONS":
            reponse = Response(status_code=204)
        else:
            refus = _refus_de_taille(requete) or _refus_de_debit(requete)
            reponse = refus if refus is not None else await suite(requete)
        # `CORS_ORIGINE` restreint l'origine autorisée en déploiement public
        # (l'adresse Vercel du site). Le défaut reste `*` : en local, les
        # clients légitimes arrivent de n'importe où — dashboard HTML servi
        # ici même, site Next sur :3000, simulateur iOS.
        #
        # Deux nuances à connaître avant de durcir :
        #   - le site en production passe par la RÉÉCRITURE Next (`/backend/*`),
        #     donc même origine — le navigateur ne fait aucun contrôle CORS sur
        #     ce chemin. La restriction ne sert que les appels DIRECTS ;
        #   - CORS ne protège pas du tout contre `curl` : ce n'est pas une
        #     authentification. La route qui coûte du quota a la sienne
        #     (voir `routes/agents.py`).
        reponse.headers["Access-Control-Allow-Origin"] = os.environ.get(
            "CORS_ORIGINE", "*")
        reponse.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        reponse.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        reponse.headers["Cache-Control"] = "no-store"
        # Durcissement, posé sur TOUTE réponse — y compris sur `/docs`, la
        # seule surface de ce service qui rende du HTML :
        #   - `nosniff` : le navigateur ne devine plus le type d'une réponse,
        #     donc ne prend pas un corps JSON pour du HTML exécutable ;
        #   - `DENY` : aucune réponse de ce service ne peut être placée dans une
        #     iframe — rien ici n'a de raison d'être encadré, et l'interdire
        #     ferme le détournement de clic ;
        #   - `no-referrer` : aucune URL de ce service ne part dans l'en-tête
        #     `Referer` d'une requête sortante.
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        reponse.headers["X-Frame-Options"] = "DENY"
        reponse.headers["Referrer-Policy"] = "no-referrer"
        # Complétés à l'audit du 2026-08-10 :
        #   - HSTS : sans effet en HTTP local (le navigateur l'ignore hors
        #     contexte sécurisé), il verrouille le HTTPS en déploiement ;
        #   - Permissions-Policy : cette API ne demande ni caméra, ni micro,
        #     ni position — le dire ferme la surface pour tout contenu rendu ;
        #   - CSP : ce service ne rend aucune page applicative — il répond du
        #     JSON — donc la politique peut être stricte sans rien casser
        #     (`script-src 'self'`). `/docs` est EXEMPTÉE : Swagger UI charge
        #     ses assets depuis un CDN et s'initialise par un script en ligne —
        #     une CSP stricte la rendrait blanche sans un mot.
        reponse.headers["Strict-Transport-Security"] = "max-age=15552000"
        reponse.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()")
        if not requete.url.path.startswith("/docs"):
            reponse.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'; font-src 'self'; object-src 'none'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return reponse

    # ─────────────────────── 2. Une seule forme d'erreur ────────────────────
    #
    # FastAPI répond 422 à une validation de corps ou de paramètre. Les quatre
    # clients du projet lisent `{"error": ...}` et traitent 400 comme « ta
    # requête est fautive » ; leur envoyer un 422 au format `{"detail": [...]}`
    # produirait un écran vide sans message, ce qui est exactement le mode de
    # panne que ce projet combat partout ailleurs.
    #
    # Le champ fautif est mis EN TÊTE du message : « Input should be less than
    # or equal to 365 » ne dit pas de quoi on parle quand la route accepte deux
    # paramètres numériques.
    @application.exception_handler(RequestValidationError)
    async def validation_en_400(_requete: Request, exc: RequestValidationError):
        details = []
        for faute in exc.errors():
            champ = ".".join(str(p) for p in faute.get("loc", ()) if p not in ("body", "query"))
            message = faute.get("msg", "valeur invalide")
            details.append(f"{champ} : {message}" if champ else message)
        return erreur(" · ".join(details), 400)

    # ── Et la MÊME forme pour les `HTTPException` ──
    #
    # ⚠️ Trouvé en exerçant la première route authentifiée : `utilisateur_requis`
    # lève `HTTPException(401)`, et le gestionnaire par défaut de Starlette rend
    # `{"detail": "Authentication required."}`. Les quatre clients du projet
    # lisent `{"error": ...}` — ils auraient donc affiché « undefined » sur la
    # seule réponse qui doit dire « reconnecte-toi ». C'est exactement le mode
    # de panne que la conversion 422 → 400 juste au-dessus existe pour fermer,
    # sur une famille de codes qu'elle ne couvrait pas.
    #
    # Ça vaut pour TOUTE `HTTPException` levée n'importe où : une réponse
    # d'erreur de ce service porte l'enveloppe `{"error": ...}` et rien
    # d'autre, ce que `test_api.py` exige déjà des routes d'API.
    #
    # Les en-têtes portés par l'exception sont conservés — `Retry-After` et
    # `WWW-Authenticate` en font partie, et les perdre transformerait une
    # information exploitable par le client en simple code d'erreur.
    @application.exception_handler(StarletteHTTPException)
    async def http_en_enveloppe(_requete: Request, exc: StarletteHTTPException):
        reponse = erreur(str(exc.detail), exc.status_code)
        for cle, valeur in (exc.headers or {}).items():
            reponse.headers[cle] = valeur
        return reponse

    # ─────────────────────── 3. L'ordre de montage ──────────────────────────
    #
    # Starlette teste ses routes dans l'ORDRE D'ENREGISTREMENT, et le filet
    # `/api/{reste:path}` posé plus bas attrape tout ce qui commence par
    # `/api/`. Les routers doivent donc passer d'abord — sinon `/api/results`
    # tomberait dans le filet et répondrait 404 sans que rien ne casse au
    # démarrage. C'est précisément la panne que `test_api.py` attrape.
    application.include_router(analyses.router)
    application.include_router(marche.router)
    application.include_router(produit.router)
    application.include_router(agents.router)
    application.include_router(assistant.router)
    application.include_router(compte.router)

    # ⚠️ Le préchauffage du marché ne se déclenche PAS ici, et c'est délibéré :
    # `creer_application()` est appelée par les tests, qui sont hors ligne par
    # principe. Il est lancé par `api.main()` — le point d'entrée qui SERT
    # réellement l'application. Lire `service/prechauffage.py`.

    # ── La sonde de déploiement ──
    #
    # Les plateformes d'hébergement (Render, entre autres) sondent un chemin
    # pour décider si l'instance est vivante, et la convention est `/health`.
    # Elle ne remplace PAS `/api/power` : celle-ci reste le télégramme de
    # reconnaissance de `_qui_tient_le_port` — elle identifie une VERSION,
    # quand `/health` ne dit que « le processus répond ». Deux questions, deux
    # routes.
    #
    # Aucun réseau, aucune lecture de fichier : une sonde qui dépendrait de
    # Binance ferait redémarrer une instance saine au premier incident chez un
    # tiers — le piège déjà documenté sur la sonde Docker, au niveau au-dessus.
    # ⚠️ `async def` et non `def`, et ce n'est PAS un détail de style. FastAPI
    # exécute une route synchrone dans un threadpool PARTAGÉ (40 jetons,
    # uvicorn mono-worker, Render free = 1 instance) — le même que les routes
    # qui font du réseau. Depuis que les fetchers CoinGecko réessaient, leur
    # pire cas passe de 10 à 37 s : quelques requêtes lentes suffisent alors à
    # tenir tous les jetons, `/health` attend son tour, la sonde de
    # l'hébergeur expire, et une instance PARFAITEMENT SAINE redémarre
    # pendant un incident chez un tiers — exactement ce que cette sonde
    # sans-réseau existait pour empêcher. Sans I/O dedans, `async def` la fait
    # tourner sur la boucle d'événements, hors du pool.
    @application.get("/health", tags=["diagnostic"],
                     summary="La sonde des hébergeurs : le processus répond")
    async def sante():
        return ReponseJSON({"statut": "ok", "service": "orbit-api"})

    # ── Le filet des routes /api/* qui n'existent pas ──
    #
    # Enregistré APRÈS les vraies routes, donc il ne les masque pas. Sans lui,
    # `/api/nawak` recevrait le 404 par défaut de Starlette, au format
    # `{"detail": ...}` — un corps que les clients ne savent pas lire.
    #
    # Il attrape aussi le mauvais VERBE sur une route existante. Starlette
    # répondrait 405 « Method Not Allowed », ce qui est correct et parfaitement
    # inutile : le message ne dit pas quels verbes la route accepte. On le lui
    # dit, et on garde le 404 de l'ancienne API pour ne pas faire diverger le
    # contrat sur un détail que personne n'avait demandé.
    @application.api_route(
        "/api/{reste:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
        include_in_schema=False)
    async def route_inconnue(requete: Request, reste: str):
        chemin = f"/api/{reste}"
        # Les verbes viennent du SCHÉMA OpenAPI, pas de `application.routes`.
        # Deux raisons, la seconde étant celle qui compte : `app.routes` n'est
        # pas une liste plate — cette version de FastAPI y range des
        # `_IncludedRouter` sans attribut `path`, donc une lecture naïve ne
        # trouve jamais rien et le message se dégrade en silence (constaté :
        # « Route inconnue » sur `POST /api/today`, qui existe pourtant en
        # GET). Et surtout, le schéma est la source de `/docs` : le message ne
        # peut pas annoncer autre chose que la documentation.
        verbes = sorted(
            v.upper() for v in application.openapi()["paths"].get(chemin, {})
            if v.lower() in ("get", "post", "put", "delete", "patch")
        )
        if verbes:
            return erreur(
                f"{requete.method} {chemin}: this route exists, but as "
                f"{', '.join(verbes)}. See /docs.", 404)
        return erreur(f"Unknown route: {requete.method} {chemin}. See /docs "
                      "for the full list.", 404)

    # ── L'index du service, à la racine ──
    #
    # Ce service ne rend AUCUNE page : l'interface est le site Next.js de
    # `frontend/`, qui l'atteint par sa réécriture `/backend/*`. La racine
    # existe quand même, parce qu'une personne qui ouvre l'URL de l'API dans un
    # navigateur mérite mieux qu'un 404 — elle a besoin de savoir ce qu'elle a
    # trouvé et où est la documentation.
    @application.get("/", tags=["diagnostic"],
                     summary="Ce qu'est ce service, et où est sa documentation")
    async def index():
        return ReponseJSON({
            "service": "orbit-api",
            "version": application.version,
            "documentation": "/docs",
            "schema": "/openapi.json",
            "sante": "/health",
        })

    # ⚠ Enregistré APRÈS le filet `/api/{reste}` : Starlette teste ses routes
    # dans l'ordre d'enregistrement, et une racine posée avant lui n'aurait rien
    # masqué — mais l'ordre inverse du montage statique d'avant reste le
    # raisonnement à tenir si une route « attrape-tout » revient un jour ici.
    return application


app = creer_application()
