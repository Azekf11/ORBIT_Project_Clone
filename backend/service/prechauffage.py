#!/usr/bin/env python3
"""Le marché est collecté AU DÉMARRAGE, pas à la première visite.

## Le défaut que ça corrige, mesuré le 2026-08-13

Sur le palier gratuit de l'hébergeur, l'instance s'endort après ~15 minutes
sans trafic. Le premier appel réel paie alors **deux** attentes qui
s'additionnent :

1. le réveil de l'instance — plusieurs dizaines de secondes, hors de notre
   contrôle ;
2. la collecte de marché — **4,1 s mesurées** (Binance, Kraken, CoinGecko).

Mesuré en production : le premier `GET /api/today` n'avait pas répondu au bout
de 40 s ; l'appel SUIVANT rendait 200 en **0,55 s**. Le serveur avait donc bien
fini, mais après que le client eut renoncé — et l'écran affichait une panne
alors que rien n'était cassé.

Ce module ne peut rien contre (1). Il supprime (2) du chemin critique : dès que
l'application est en vie, un fil de fond fait la collecte pendant que
l'hébergeur termine son réveil. Quand la première requête réelle arrive, le
cache est chaud.

## Trois règles, et la deuxième prime sur tout

1. **en tâche de fond, jamais dans le démarrage.** Bloquer le démarrage sur un
   appel réseau ferait échouer la sonde de santé de l'hébergeur pendant la
   collecte — et un incident chez Binance redémarrerait une instance saine.
   C'est exactement ce que `/health` sans réseau existe pour empêcher ;
2. **aucune panne du préchauffage ne tue le serveur.** C'est un CONFORT : sans
   lui, la première requête refait simplement le trajet. Une source
   indisponible, une clé absente, un disque plein — on abandonne en silence.
   Même règle que le journal de progression des agents, et pour la même
   raison ;
3. **lancé par `api.main()`, jamais par `creer_application()`.** C'est cette
   frontière-là qui protège la suite de tests, et non une variable
   d'environnement : les tests construisent l'application des dizaines de
   fois et sont hors ligne par principe, alors que `main()` est le seul
   chemin qui SERT réellement l'API. Gater sur une variable aurait d'ailleurs
   été inerte ici — le service Render a été recréé hors Blueprint, donc la
   section `envVars` de `render.yaml` ne s'y applique plus.

   `PRECHAUFFAGE_MARCHE=0` reste une **sortie de secours** : un poste sans
   accès réseau, ou une démonstration où l'on veut voir le chemin froid.

⚠️ Il ne consomme **aucun quota de modèle**. Il ne touche qu'aux prix et aux
capitalisations — les données que `/api/today` recalcule gratuitement. Les
vues, elles, coûtent une exécution de la chaîne et restent figées jusqu'au
prochain lancement explicite.
"""

from __future__ import annotations

import os
import threading
import time

# L'horizon du préchauffage. C'est celui que le front demande par défaut ;
# préchauffer un autre horizon remplirait le cache d'une entrée que personne
# ne lit, et laisserait la vraie première requête payer la collecte.
HORIZON_PAR_DEFAUT = 30

_fil: threading.Thread | None = None
# ⚠️ Un drapeau, et pas `_fil.is_alive()`. La première version gardait sur le
# fil VIVANT : une collecte déjà terminée laissait donc passer un second
# lancement, et la docstring qui promettait l'idempotence était fausse.
# Trouvé par le test, pas par la relecture. Un préchauffage est une action de
# DÉMARRAGE : elle a lieu une fois par processus, terminée ou non.
_lance = False


def actif() -> bool:
    """Actif par défaut ; `PRECHAUFFAGE_MARCHE=0` le coupe.

    L'inverse — désactivé sauf demande — a été écrit puis retiré : la variable
    aurait dû être posée à la main sur un service que le Blueprint ne pilote
    plus, donc le correctif serait resté inerte en production, précisément là
    où il sert. La garde qui compte est le point d'appel (`api.main()`), pas
    une variable.
    """
    return os.environ.get("PRECHAUFFAGE_MARCHE", "1").strip().lower() not in {
        "0", "false", "non", "no",
    }


def _collecter() -> None:
    from . import etat  # import différé : `etat` tire pandas et numpy

    debut = time.monotonic()
    try:
        etat.etat_du_jour(HORIZON_PAR_DEFAUT)
        print(f"[Préchauffage] Marché en cache en {time.monotonic() - debut:.1f} s.")
    except Exception as erreur:  # noqa: BLE001 — voir la règle 2 de l'en-tête
        # On NOMME la cause sans la faire remonter : un serveur qui refuserait
        # de démarrer parce qu'une source tierce tousse serait moins
        # disponible que le même serveur sans préchauffage du tout.
        print(f"[Préchauffage] Abandonné après {time.monotonic() - debut:.1f} s "
              f"({type(erreur).__name__}: {erreur}). "
              "La première requête refera le trajet.")


def demarrer() -> bool:
    """Lance la collecte de fond. Rend `True` si un fil a bien démarré.

    Idempotent : deux appels ne lancent qu'un fil. `creer_application()` est
    appelée une fois par processus en production, mais les tests en montent
    plusieurs — sans cette garde, chacune ajouterait un fil.
    """
    global _fil, _lance
    if not actif() or _lance:
        return False
    _lance = True
    # `daemon=True` : le fil ne doit jamais retenir l'arrêt du processus.
    # Un redéploiement qui attendrait la fin d'une collecte réseau prendrait
    # trente secondes de plus pour rien.
    _fil = threading.Thread(target=_collecter, name="prechauffage-marche",
                            daemon=True)
    _fil.start()
    return True
