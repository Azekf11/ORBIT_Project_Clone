# L'API Python — FastAPI derrière uvicorn.
#
# ============================================================================
# Les quatre décisions de ce fichier
# ============================================================================
#
# 1. **`uv` plutôt que `pip`.** L'installation tire numpy, scipy, pandas,
#    cvxpy et toute la chaîne LangChain : plusieurs minutes avec pip, une
#    poignée de secondes avec uv. Sur une image qu'on reconstruit à chaque
#    changement de dépendance, ça décide de si on la reconstruit ou pas.
#
# 2. **Les dépendances AVANT le code.** Docker met en cache par calque : tant
#    que `requirements.txt` ne bouge pas, éditer `backend/` ne réinstalle
#    rien. L'ordre inverse rendrait chaque build aussi lent que le premier.
#
# 3. **Les données publiées SONT dans l'image.** `backtest_results.json` et
#    les cinq analyses sont gelées, versionnées et citées par le rapport :
#    elles font partie de ce que l'API sert, au même titre que le code. En
#    revanche `data/` (l'archive USDT, non versionnée) et `.env` se MONTENT —
#    voir docker-compose.yml.
#
# 4. **Un utilisateur non-root.** L'API écrit `agents_run_progress.json` à la
#    racine du projet ; tourner en root pour ça n'a aucune justification.
#
# Construire et lancer :
#     docker compose up --build
# Ou seul :
#     docker build -t portefeuille-api .
#     docker run --rm -p 8787:8787 -e API_HOST=0.0.0.0 portefeuille-api

FROM python:3.13-slim AS base

# `PYTHONUNBUFFERED` : sans lui, les `print` du projet — instantané de marché,
# état des lieux au démarrage — restent bloqués dans un tampon et
# `docker logs` semble muet pendant que le serveur travaille.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# ── Dépendances ──────────────────────────────────────────────────────────────
# `--system` : pas d'environnement virtuel dans un conteneur. L'isolement est
# déjà celui du conteneur ; en ajouter un second ne protège de rien et
# complique chaque commande qu'on tapera dedans.
RUN pip install --no-cache-dir uv
COPY requirements.txt ./
RUN uv pip install --system --no-cache -r requirements.txt

# ── Le code et les données publiées ──────────────────────────────────────────
COPY backend/ ./backend/
COPY *.json ./
# La suite de tests entre aussi, et ce n'est pas un oubli : elle ne dépend de
# rien (bibliothèque standard, hors ligne), pèse quelques centaines de kilos,
# et permet de PROUVER l'image plutôt que de l'affirmer :
#
#     docker compose run --rm api python -m unittest tests.test_resultats_publies
#
# Vert, cette commande dit que les chiffres servis par CETTE image sont ceux du
# mémoire, sur les versions de numpy, pandas, scipy et pypfopt réellement
# installées dedans — pas sur celles de la machine qui l'a construite.
#
# ⚠ `unittest discover` complet, lui, sera ROUGE ici, et c'est normal : une
# partie des tests confrontent le Python à `frontend/`, `docs/`,
# `experiments/` ou à l'historique git, aucun de ces dossiers n'ayant sa place
# dans une image d'exécution. Les échecs sont alors tous « fichier absent »,
# AUCUN numérique. La suite complète est le travail de la CI, qui a le dépôt.
COPY tests/ ./tests/
COPY pyproject.toml ./

RUN useradd --create-home --uid 1000 portefeuille \
    && chown -R portefeuille:portefeuille /app
USER portefeuille

EXPOSE 8787

# `0.0.0.0` est posé ICI et pas dans le code : le défaut de `backend/api.py`
# reste `127.0.0.1`, parce que cette API n'a aucune authentification et qu'un
# défaut ouvert l'exposerait au réseau local à la première commande. Dans un
# conteneur, en revanche, `127.0.0.1` désigne sa propre boucle locale et le
# port publié ne répondrait jamais — avec un « connection reset » qui ne dit
# pas pourquoi.
ENV API_HOST=0.0.0.0

# ⚠ `API_PORT` n'est PAS posé ici, et c'est une correction, pas un oubli.
#
# `_port_decoute()` lit `API_PORT` AVANT `PORT` — voulu : `API_PORT` est la
# variable du projet, la plus spécifique, et elle doit gagner quand les deux
# existent. Mais la cuire dans l'IMAGE lui donnait cette priorité PARTOUT, y
# compris là où elle n'a aucun sens : un hébergeur choisit le port lui-même et
# l'annonce par `PORT`, en exigeant qu'on écoute dessus.
#
# Mesuré en simulant un hébergeur (`docker run -e PORT=10000`) : le conteneur
# démarrait proprement, annonçait ses analyses… et écoutait sur 8787. Les trois
# sondes sur 10000 revenaient en connexion refusée. Chez l'hébergeur ça donne
# « no open ports detected » et le déploiement échoue, après un build vert.
#
# `test_deploiement.py` ne pouvait pas le voir : il exerce `_port_decoute()`
# dans un environnement propre, donc la fonction seule, jamais sa COMPOSITION
# avec l'image. C'est le mode de panne que `test_release_candidate.py` épingle
# désormais, en lisant le Dockerfile.
#
# `docker-compose.yml` pose `API_PORT: "8787"` explicitement : le
# développement local ne change pas d'un pouce.

# Sonde `/api/power` : servie depuis un fichier, donc elle répond en
# millisecondes. Surtout PAS `/api/today`, qui interroge Binance et Kraken —
# une image parfaitement saine serait déclarée malade au premier incident
# réseau chez un tiers.
#
# Forme SHELL et port résolu depuis l'environnement : en écrivant 8787 en dur,
# la sonde interrogerait un port que le serveur n'écoute plus dès que
# l'hébergeur en impose un autre, et déclarerait malade un conteneur sain.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request; p=os.environ.get('API_PORT') or os.environ.get('PORT') or '8787'; urllib.request.urlopen(f'http://127.0.0.1:{p}/api/power', timeout=4)"

CMD ["python", "-m", "backend.api"]
