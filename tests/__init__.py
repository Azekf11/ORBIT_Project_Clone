"""Suite de tests du projet — le filet qui protège les chiffres publiés.

Pourquoi elle existe : `black_litterman.py` fait près de 3 000 lignes et
produit les chiffres du rapport. Sans test, une modification qui change
silencieusement un résultat ne se voit qu'à la relecture humaine — or c'est
précisément ce que le projet reproche aux démonstrations : un résultat
scientifique doit pouvoir se re-vérifier tout seul.

Aucune dépendance ajoutée : `unittest` est dans la bibliothèque standard.

    python3 -m unittest discover -s tests -v

Aucun test ne touche au réseau ni n'appelle un modèle. Tout part des
fichiers déjà présents dans le dépôt.
"""

import os
import sys

# Les chemins du projet (BACKTEST_PROGRESS_FILE, etc.) sont relatifs à la
# racine. On s'y place une fois pour toutes, quel que soit le dossier depuis
# lequel les tests sont lancés.
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)
os.chdir(RACINE)

# ==============================================================================
# ⚠️ « Hors ligne par principe » doit être TENU, pas seulement écrit
# ==============================================================================
#
# **Le défaut mesuré.** Depuis que les budgets (démo publique, assistant)
# savent se partager entre instances, ils basculent sur Postgres dès que
# `SUPABASE_URL` et `SUPABASE_SERVICE_KEY` sont posées. Or `backend/` charge
# `.env` à l'import — c'est voulu en production. Conséquence : sur la machine
# d'un développeur qui a configuré Supabase, ONZE tests de `test_demo_publique`
# partaient sur le VRAI réseau et échouaient, sur du code parfaitement sain.
# La suite se mettait à dépendre du poste, ce qui est la fin d'un filet.
#
# On neutralise donc ici, EN UN SEUL ENDROIT, les variables qui envoient un
# test vers le réseau. Un test qui veut exercer le chemin partagé les repose
# lui-même (`mock.patch.dict`), ce qui rend son intention visible — c'est
# exactement l'inverse de la situation d'avant, où le chemin dépendait d'un
# fichier absent du dépôt.
#
# ⚠️ Ne PAS confondre avec `supabase/tests/*.py` : ces fichiers-là visent le
# vrai projet, se lancent à la main, et ne passent pas par ce paquet.
#
# ⚠️⚠️ **CE FICHIER N'EST PAS TOUJOURS EXÉCUTÉ, et ça a coûté une heure.**
# `python3 -m unittest discover -s tests` — la commande du dépôt — prend
# `tests/` pour dossier de PLUS HAUT NIVEAU : les modules y sont importés
# sous le nom `test_api`, pas `tests.test_api`, et le paquet `tests` n'est
# donc jamais importé. Ça se lit dans les noms de tests en échec, qui ne
# portent aucun préfixe. La neutralisation ci-dessous ne protège donc QUE
# l'invocation `python3 -m unittest tests.test_xxx`.
#
# Conséquence pratique : **un test qui exerce le chemin MÉMOIRE d'un budget
# doit poser lui-même `SUPABASE_URL=""`**, et ne jamais compter sur ce
# fichier. `test_demo_publique.DEMO_ON` et `test_assistant_route.ENV_MEMOIRE`
# le font, avec la raison écrite sur place.
#
# ⚠️ **L'ORDRE est tout le sujet, et une première version l'a raté.** Vider
# ces variables ici ne suffit pas : `backend/noyau/config.py` et
# `backend/agents/config.py` appellent `charger_env()` à l'IMPORT, donc le
# premier module de test qui touche à `backend` les repose. On force donc ces
# imports MAINTENANT, puis on vide — le paquet `tests` étant importé avant
# tout module de test, quel que soit celui qu'on lance. Ces deux modules sont
# de toute façon importés par la suite ; on ne paie rien de plus.
import backend.agents.config  # noqa: E402,F401
import backend.noyau.config  # noqa: E402,F401

for _variable in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_ANON_KEY",
                  "GOOGLE_API_KEY", "ASSISTANT_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(_variable, None)
