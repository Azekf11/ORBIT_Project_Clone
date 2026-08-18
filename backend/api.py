"""
================================================================================
API LOCALE DU PROJET — le point d'entrée
================================================================================

Expose en JSON l'état du marché, le moteur quantitatif et les résultats gelés
de la recherche. Le seul client est le site Next.js de `frontend/`, qui l'atteint
par la réécriture `/backend/*` — donc en même origine.

**Ce fichier est une façade de ~200 lignes.** Le service vit dans
`backend/service/` — lire `backend/service/__init__.py` avant d'y toucher.
Le découpage est le même que celui de `black_litterman.py` → `noyau/`, et pour
la même raison : aucun appelant n'a changé, c'était la condition.

Routes (documentation interactive sur ``/docs``) :

    GET  /api/results         backtest_results.json — les 31 périodes évaluées
    GET  /api/agents          agents_report.json — le dernier passage de la chaîne
    GET  /api/progress        où en est la collecte : X/31
    GET  /api/calibration     la confiance est-elle informative ? (réfuté)
    GET  /api/fees            le classement selon le barème
    GET  /api/robustness      bootstrap, jackknife, régimes
    GET  /api/power           ce que 31 périodes permettent de détecter
    GET  /api/profiles        ce que « modéré » borne réellement
    GET  /api/risk            risque de l'allocation courante, et garde-fou
    GET  /api/today           l'état du marché du jour, ZÉRO appel de modèle
    GET  /api/agents/progress les agents au travail, pendant l'exécution
    POST /api/agents/run      lance la chaîne — CONSOMME DU QUOTA
    POST /api/recompute       rejoue Black-Litterman avec des vues à la main
    POST /api/recommend       une allocation traduite en montants
    GET  /health              la sonde des hébergeurs
    GET  /                    l'index du service : version et lien vers /docs

Usage :  python3 -m backend.api [port]      (défaut : 8787)

⚠ `python3 backend/api.py` échoue sur « No module named 'backend' » : Python
met alors `backend/` sur le chemin d'import au lieu de la racine du dépôt.
"""

import os
import sys

# ==============================================================================
# La surface publique — ré-exportée, jamais réimplémentée
# ==============================================================================
#
# Tout ce que les tests et les autres modules lisaient sur `backend.api` reste
# lisible ici. Les noms privés (préfixe `_`) sont conservés à l'identique : ils
# étaient déjà utilisés par la suite de tests, et les renommer aurait transformé
# un déplacement de fichiers en réécriture de tests — donc en occasion de perdre
# une garantie sans s'en apercevoir.
#
# ⚠ Ce sont des ALIAS DE LECTURE. Un test qui veut simuler l'absence d'un
# fichier doit détourner `backend.service.fichiers.X`, jamais `backend.api.X` :
# rebinder un nom ré-exporté ne change rien pour le code qui lit l'original.
try:
    from .service.app import app, creer_application  # noqa: F401
except ModuleNotFoundError:
    # ⚠ Le piège que la bascule vers FastAPI a créé, et qu'il faut refermer
    # ici et nulle part ailleurs.
    #
    # `main()` appelle `preflight.exiger()` — mais `main()` ne tourne qu'APRÈS
    # que Python ait exécuté ce fichier. Avec `fastapi` absent, la ligne
    # ci-dessus lève d'abord, et l'utilisateur reçoit un
    # « ModuleNotFoundError: No module named 'fastapi' » nu : pas de commande,
    # pas de mention du `.venv` qui n'est peut-être pas activé. C'est
    # exactement la panne que `preflight` existe pour supprimer, réintroduite
    # par la porte du transport.
    #
    # `exiger` s'arrête avec le message complet si une dépendance de l'API
    # manque ; si le module absent est autre chose, il passe et on relance
    # l'erreur d'origine sans la déguiser.
    from . import preflight

    preflight.exiger(preflight.MODULES_API)
    raise
from .service import etat as _etat
from .service import reponses as _reponses
from .service.fichiers import (  # noqa: F401
    AGENTS_FILE,
    AGENTS_PROGRESS_FILE,
    CALIBRATION_FILE,
    DEFAULT_PORT,
    FEES_FILE,
    N_PERIODS_PLANNED,
    POWER_FILE,
    PROGRESS_FILE,
    PROJECT_DIR,
    RESULTS_FILE,
    ROBUSTNESS_FILE,
)

# Des AFFECTATIONS, et non des `from … import … as …`. Trois raisons, la
# dernière étant celle qui a tranché :
#
#   - le tri automatique des imports éclate une liste d'alias en autant
#     d'instructions séparées — treize `from .service.etat import (…)` là où il
#     y avait un bloc lisible ;
#   - ces noms sont l'ancienne surface PRIVÉE de `api.py`, pas une API ; les
#     écrire comme des affectations le dit mieux qu'un import ;
#   - et surtout, c'est exactement ce que l'avertissement ci-dessus décrit.
#     Détourner `api._date_du_jour` rebinde CETTE variable et rien d'autre. Un
#     import donnait la même sémantique en la déguisant en dépendance.
LOOKBACK_JOURS = _etat.LOOKBACK_JOURS
_arrondir_a_somme_un = _etat.arrondir_a_somme_un
_bareme_tout_compris = _etat.bareme_tout_compris
_date_du_jour = _etat.date_du_jour
_etat_du_jour = _etat.etat_du_jour
_fenetre_de_calcul = _etat.fenetre_de_calcul
_fraicheur_des_vues = _etat.fraicheur_des_vues
_market_snapshot = _etat.market_snapshot
_part_du_chemin = _etat.part_du_chemin
_poids_dequilibre = _etat.poids_dequilibre
_snapshot_cache = _etat.snapshot_cache
_today_cache = _etat.today_cache
_prix_cache = _etat.prix_cache
_caps_cache = _etat.caps_cache
_vider_les_caches = _etat.vider_les_caches
_turnover_moyen_publie = _etat.turnover_moyen_publie
_chemin_du_nan = _reponses.chemin_du_nan
_erreur_actionnable = _reponses.erreur_actionnable


def _qui_tient_le_port(port: int) -> str:
    """Interroge l'occupant du port pour dire À QUOI on a affaire.

    Un « Address already in use » brut a un mode de défaillance sournois : le
    processus qui tient le port est souvent une API d'une SESSION PRÉCÉDENTE,
    restée en vie avec le code d'avant. Elle répond, le site a l'air de marcher,
    mais chaque route ajoutée depuis renvoie 404 — et on cherche le bug dans le
    code à jour, où il n'est pas. C'est exactement le symptôme « certaines
    routes en 404 » constaté en développement.

    Le télégramme de reconnaissance : `GET /api/power`. Une route récente servie
    depuis un FICHIER, donc qui répond en quelques millisecondes — une version à
    jour renvoie du JSON (le rapport, ou un 404 à corps JSON si l'analyse n'a
    pas été produite) ; une version antérieure ne connaît pas la route, tombe
    sur le serveur de fichiers et répond du HTML ; un autre programme répond
    n'importe quoi d'autre.

    Ne PAS sonder `/api/today` ici : elle interroge Binance et Kraken, donc elle
    met plusieurs secondes — le délai de deux secondes expirerait et un serveur
    à jour mais lent serait classé « ne répond pas ». Constaté, pas supposé.
    """
    import http.client

    try:
        # Connexion directe, sans passer par un éventuel proxy d'environnement :
        # on parle à 127.0.0.1, un proxy ne ferait que fausser le diagnostic.
        connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        connexion.request("GET", "/api/power")
        reponse = connexion.getresponse()
        type_contenu = reponse.getheader("Content-Type") or ""
        reponse.read()
        connexion.close()
    except OSError:
        return ("Le processus qui tient le port ne répond pas en HTTP — ce "
                "n'est probablement pas ce serveur.")

    if "json" in type_contenu:
        return ("Une API de ce projet tourne DÉJÀ sur ce port, et elle connaît "
                "/api/power : le site devrait fonctionner sans rien relancer. "
                "Pour redémarrer avec du code modifié, arrête d'abord "
                "l'ancienne instance.")
    return ("Le processus qui tient le port ne connaît PAS /api/power : c'est "
            "une API d'une VERSION ANTÉRIEURE restée en vie (ou un autre "
            "programme). C'est la cause exacte des 404 du site sur les routes "
            "récentes. Arrête-le puis relance.")


def _etat_des_lieux() -> None:
    """Ce que chaque route trouvera — imprimé AU DÉMARRAGE, pas découvert au clic.

    Une route qui répond 404 parce que son analyse n'a pas encore été produite
    est un état NORMAL du projet ; ce qui ne l'est pas, c'est de le découvrir
    dans l'interface avec un onglet vide. Le tableau dit d'avance quels onglets
    seront pleins, et quelle commande remplit les autres.
    """
    fichiers = [
        ("/api/results", RESULTS_FILE, "python3 -m backend.refresh_backtest_results"),
        ("/api/agents", AGENTS_FILE, "python3 -m backend.agents.run_agents"),
        ("/api/calibration", CALIBRATION_FILE, "python3 -m backend.confidence_calibration"),
        ("/api/fees", FEES_FILE, "python3 -m backend.fee_sensitivity"),
        ("/api/robustness", ROBUSTNESS_FILE, "python3 -m backend.robustness_analysis"),
        ("/api/power", POWER_FILE, "python3 -m backend.power_analysis"),
    ]
    absents = [(route, cmd) for route, chemin, cmd in fichiers
               if not os.path.exists(chemin)]
    print(f"[API] Données servies : {len(fichiers) - len(absents)}/{len(fichiers)} "
          "analyses présentes.")
    for route, cmd in absents:
        print(f"[API]   {route} répondra 404 — produire avec : {cmd}")
    # ⚠ On teste la CLÉ, pas le FICHIER. Un `.env` est le moyen le plus courant
    # de poser cette variable en local, mais ce n'est qu'un moyen parmi
    # d'autres : `docker compose` l'injecte via `env_file` sans jamais créer de
    # fichier dans le conteneur, et Render la pose depuis son tableau de bord.
    # L'ancien test `os.path.exists(".env")` annonçait donc « clé CoinGecko
    # manquante » sur CHAQUE démarrage en conteneur et en déploiement, alors
    # que la clé était bien là et que /api/today répondait — constaté ici même,
    # `docker compose up` puis `/api/today` en 200. Un avertissement qui crie
    # au loup envoie chercher une panne de configuration qui n'existe pas, et
    # c'est exactement la classe de défaut que ce projet pourchasse ailleurs.
    if not os.environ.get("COINGECKO_API_KEY"):
        print("[API] ⚠ COINGECKO_API_KEY absente : /api/today, /api/risk, "
              "/api/recompute et /api/recommend en ont besoin. En local, la "
              "poser dans .env (modèle : .env.example) ; en conteneur, elle "
              "vient de l'environnement.")


def _hote_decoute() -> str:
    """L'interface sur laquelle l'API écoute. `127.0.0.1` par défaut.

    **Le défaut n'est pas un oubli, c'est la position de sécurité.** Cette API
    n'a aucune authentification — c'est assumé, elle sert des résultats de
    recherche sur une machine de développement. Écouter sur `0.0.0.0` par
    défaut l'exposerait au réseau local à la première commande, sans que rien
    ne le dise, et n'importe qui sur le même Wi-Fi pourrait appeler
    `POST /api/agents/run` et brûler le quota Groq.

    Un conteneur, lui, DOIT écouter sur `0.0.0.0` : `127.0.0.1` y désigne la
    boucle locale du conteneur, injoignable depuis l'hôte, et le symptôme est
    un « connection reset » qui ne dit pas pourquoi. `docker-compose.yml` pose
    donc `API_HOST=0.0.0.0` explicitement — un choix écrit dans le fichier qui
    en a besoin, jamais un défaut qui s'appliquerait partout.
    """
    return os.environ.get("API_HOST", "127.0.0.1")


def _port_decoute() -> int:
    """Le port d'écoute : argument de ligne de commande > `API_PORT` > `PORT` > 8787.

    `PORT` est la convention des hébergeurs — Render, entre autres, choisit le
    port et le fournit par cette variable, en exigeant que le service écoute
    dessus. `API_PORT` reste prioritaire : c'est la variable du projet, posée
    par `docker-compose.yml`, et un environnement qui définit les deux (un
    conteneur local sur une machine où un autre outil exporte déjà `PORT`)
    doit obéir à la plus spécifique.
    """
    for variable in ("API_PORT", "PORT"):
        valeur = os.environ.get(variable)
        if valeur:
            return int(valeur)
    return DEFAULT_PORT


def _port_est_pris(port: int) -> bool:
    """Le port répond-il déjà ?

    uvicorn attrape lui-même `OSError` et sort avec une trace qui n'explique
    rien. On teste donc AVANT de le lancer, pour garder le diagnostic — c'est
    tout l'intérêt de `_qui_tient_le_port`, et le perdre reviendrait à rouvrir
    la session de débogage qui l'a fait écrire.
    """
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sonde:
        sonde.settimeout(1)
        return sonde.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    # Le contrôle d'environnement d'abord : servir les JSON ne demande presque
    # rien, mais /api/today, /api/risk et /api/recommend calculent — mieux vaut
    # un diagnostic complet au démarrage qu'un 500 au premier clic.
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    import backend.preflight as preflight

    preflight.exiger(preflight.MODULES_API)

    # Charger `.env` ICI, et pas au premier appel de route. Jusqu'ici seul
    # `agents/config.py` appelait `load_dotenv`, et il n'est importé que
    # PARESSEUSEMENT, quand une route touche enfin au moteur : l'environnement
    # du processus dépendait donc de la route servie en premier, et le bilan de
    # démarrage lisait des variables pas encore chargées.
    #
    # `override=False` (le défaut) est le point qui compte : une variable déjà
    # posée par l'environnement — `docker compose`, Render — l'emporte sur le
    # fichier. C'est la précédence voulue, et elle interdit qu'un `.env` traîné
    # d'une machine à l'autre écrase la configuration d'un déploiement.
    # ⚠️ `chemins.charger_env` et non `load_dotenv()` nu : le second cherche à
    # partir du répertoire COURANT en remontant, donc il trouve aussi bien le
    # `.env` d'un projet voisin que le nôtre.
    from .chemins import charger_env

    charger_env()

    port = int(sys.argv[1]) if len(sys.argv) > 1 else _port_decoute()
    hote = _hote_decoute()

    if _port_est_pris(port):
        print("=" * 74, file=sys.stderr)
        print(f"LE PORT {port} EST DÉJÀ PRIS — l'API ne peut pas démarrer", file=sys.stderr)
        print("=" * 74, file=sys.stderr)
        print(f"  {_qui_tient_le_port(port)}", file=sys.stderr)
        print("", file=sys.stderr)
        print("  Voir qui tient le port, puis l'arrêter :", file=sys.stderr)
        print(f"      lsof -ti :{port} | xargs kill", file=sys.stderr)
        print("", file=sys.stderr)
        print(f"  Ou démarrer ailleurs : python3 -m backend.api {port + 1}", file=sys.stderr)
        print("  (le site Next.js suit via BACKEND_URL, voir frontend/next.config.ts)",
              file=sys.stderr)
        print("=" * 74, file=sys.stderr)
        raise SystemExit(1)

    import uvicorn

    print(f"[API] En écoute sur http://127.0.0.1:{port} (Ctrl-C pour arrêter)")
    print(f"[API] Documentation interactive : http://127.0.0.1:{port}/docs")
    if hote != "127.0.0.1":
        print(f"[API] ⚠ Écoute sur {hote} — l'API est joignable depuis le "
              "réseau, et elle n'a AUCUNE authentification. Normal dans un "
              "conteneur, à ne pas faire sur une machine partagée.")
    _etat_des_lieux()
    # `log_level="warning"` : uvicorn journalise une ligne par requête au niveau
    # info, et le site sonde `/api/agents/progress` toutes les 1,2 s. Le
    # journal utile du projet — instantané de marché, état du jour — passe par
    # `print` et reste visible.
    #
    # `timeout_keep_alive=75` : le défaut (5 s) est plus court que l'inactivité
    # du pool de connexions de Next (undici), et la course se PERD côté client —
    # uvicorn ferme une connexion inactive au moment exact où le proxy écrit
    # dessus, le client reçoit un RST, et la réécriture répond 500 sur une
    # route qui lit un fichier. Constaté deux fois sur les parcours contre le
    # conteneur (`read ECONNRESET` dans les journaux du web, AUCUNE erreur côté
    # API, la même route en 200 à la requête suivante). Tenir le keep-alive
    # serveur plus long que l'inactivité de tout client élimine la course par
    # construction : c'est toujours le client qui ferme.
    # ── Le marché collecté pendant que l'hébergeur finit de se réveiller ──
    #
    # ⚠️ ICI et pas dans `creer_application()`. Les tests construisent
    # l'application des dizaines de fois et sont hors ligne par principe ;
    # `main()` est le seul chemin qui SERT réellement l'API — en local, dans
    # le conteneur et chez l'hébergeur. Gater sur une variable d'environnement
    # aurait été inerte : le service Render a été recréé hors Blueprint, donc
    # la section `envVars` de `render.yaml` ne s'y applique plus.
    #
    # Le fil est lancé AVANT `uvicorn.run` (qui ne rend jamais la main) et ne
    # bloque rien : la collecte avance pendant que le serveur commence à
    # répondre. Lire `service/prechauffage.py`.
    from .service import archive_marche, prechauffage

    # ⚠️ L'archive de marché est ARMÉE ici, et ici seulement. Sans cette
    # ligne elle est inerte — y compris avec toutes les clés posées dans
    # l'environnement. C'est ce qui a manqué à la première version : la suite
    # de tests, qui charge `.env` à l'import sur la machine de l'auteur,
    # écrivait des fixtures (`2099-01-01`, 110,00) dans la table de PRODUCTION.
    archive_marche.armer()
    prechauffage.demarrer()

    uvicorn.run(app, host=hote, port=port, log_level="warning",
                access_log=False, timeout_keep_alive=75)


if __name__ == "__main__":
    main()
