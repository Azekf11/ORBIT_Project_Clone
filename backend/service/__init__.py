"""La couche HTTP du projet — FastAPI, découpée par domaine.

**Lire ceci avant de toucher à une route.**

## D'où ça vient

`backend/api.py` faisait 1 228 lignes et mélangeait trois choses : la plomberie
HTTP (`BaseHTTPRequestHandler`, en-têtes, lecture du corps), les calculs
partagés (instantané de marché, poids d'équilibre, part du chemin) et les
routes elles-mêmes. Le fichier était honnête et testé, mais chaque nouvelle
route demandait de relire les trois.

Le découpage suit exactement celui de `backend/noyau/`, et pour la même raison :
`api.py` reste le point d'entrée et ré-exporte tout, donc aucun appelant ne
change. C'était la condition du déplacement, pas un bonus.

| Module | Ce qu'il porte |
|---|---|
| `fichiers.py` | **Où vivent les JSON servis** — un seul endroit, comme `chemins.py` |
| `reponses.py` | Sérialisation stricte (le NaN qui casse les trois clients) et traduction des pannes |
| `etat.py` | Les calculs partagés par plusieurs routes : marché du jour, caches, poids d'équilibre |
| `modeles.py` | Les corps de requête, en Pydantic — ce que FastAPI valide avant d'entrer dans le code |
| `routes/` | Une famille de routes par fichier : analyses, marché, produit, agents |
| `app.py` | L'assemblage : middleware, montage du dashboard, ordre des routes |

## Pourquoi FastAPI, alors que la stdlib suffisait

L'ancien fichier le disait : *« aucun des deux n'est installé, l'API est en
lecture seule, zéro dépendance = zéro maintenance. Si l'API devait un jour
accepter des écritures ou de l'authentification, ce choix serait à revoir. »*

Ce jour est arrivé, et pas par ambition : **quatre routes acceptent un corps
POST** (`/api/recompute`, `/api/recommend`, `/api/agents/run`), dont deux
produisent un chiffre en euros. Leur validation était écrite à la main, route
par route — `int(corps.get("horizon_jours", 180))` dans un `try/except`, répété.
Chaque nouveau champ était une occasion de plus d'oublier une borne.

Ce que la bascule apporte concrètement, et rien d'autre :

1. **La validation est déclarée, pas écrite.** `modeles.py` porte les bornes
   dans le type ; un corps invalide n'atteint jamais le code métier.
2. **`/docs` existe.** L'API se documente depuis les signatures. Un contrat
   maintenu à la main diverge le jour où on est pressé — ici il ne peut pas.
3. **Le déploiement devient standard.** ASGI + uvicorn, donc un Dockerfile de
   dix lignes au lieu d'un serveur maison à superviser.

## Les trois pièges de la bascule, et comment ils sont tenus

Ce ne sont pas des précautions théoriques : chacun casse un test existant.

- **`allow_nan=False` doit NOMMER le champ fautif.** `JSONResponse` de Starlette
  refuse déjà les NaN — mais en levant un `ValueError` opaque à mi-rendu, donc
  un 500 sans indice. `reponses.ReponseJSON` rattrape et rejoue
  `chemin_du_nan()`. Sans ça on perd le diagnostic qui a coûté une session.
- **Les en-têtes CORS sont posés INCONDITIONNELLEMENT.** `CORSMiddleware` de
  Starlette ne les ajoute que si la requête porte un `Origin` — comportement
  correct au sens de la norme, mais différent de l'ancien serveur, et un test
  interroge la route sans `Origin`. D'où un middleware maison de quinze lignes
  qui fait exactement ce que faisait `end_headers()`.
- **Les routes renvoient des dictionnaires, jamais un `response_model`.** Le
  contrat de sortie est épinglé clé par clé par `test_api.py` et
  `test_contrat_web.py` ; un modèle de réponse Pydantic filtrerait
  silencieusement tout champ non déclaré. Les corps d'ENTRÉE sont validés, les
  corps de SORTIE sont servis tels quels. C'est asymétrique et c'est voulu.

## Ce qui n'a pas changé

Les imports lourds restent **différés** dans les fonctions : `pandas`, `pypfopt`
et `langchain` ne sont pas chargés au démarrage. La très grande majorité des
requêtes ne fait que servir un fichier JSON, et payer trois secondes d'import
pour ça rendrait le serveur pénible à relancer.
"""
