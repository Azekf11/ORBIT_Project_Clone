"""
================================================================================
LA RACINE DU PROJET — backend/chemins.py
================================================================================

**Le point UNIQUE où le projet décide où vivent ses données.**

Avant le regroupement du code dans `backend/`, neuf fichiers écrivaient chacun
`PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))`. Tant que tout le
code était à la racine, les neuf tombaient juste par accident. Déplacer ces
fichiers d'un cran a rendu les neuf faux d'un coup : ils auraient cherché
`backtest_results.json`, `agents_campaign_progress.json` et `data/` **dans
`backend/`**, où rien de tout cela ne se trouve.

La conséquence n'était pas théorique et elle chiffrait à trois jours : une
reprise de campagne qui ne trouve pas son fichier de progression ne s'arrête
pas — elle **recommence à la période 1** et rebrûle le quota Groq déjà dépensé.
`tests/test_chemins.py` épingle ce chemin précis.

## La règle

Le CODE vit dans `backend/`. Les DONNÉES vivent à la racine du dépôt. Les deux
ne bougent pas ensemble, et c'est délibéré :

- les résultats publiés (`backtest_results.json`, `backtest_progress.json`)
  sont gelés et référencés par le rapport, la CI et `test_resultats_publies.py` ;
- `data/` porte l'archive USDT, prérequis silencieux de toute collecte ;
- `.env` est cherché à la racine par `python-dotenv` depuis toujours.

Déplacer tout ça pour suivre le code aurait produit un diff énorme sans aucun
gain, et cassé la seule chose que ce projet ne peut pas se permettre de casser :
la reproductibilité de ses chiffres.

## L'usage

    from .chemins import RACINE_PROJET, chemin

    RESULTS_FILE = chemin("backtest_results.json")

Ne JAMAIS réécrire `dirname(abspath(__file__))` dans un module de `backend/` :
c'est exactement la duplication que ce fichier existe pour supprimer.
"""

from __future__ import annotations

import os

#: La racine du dépôt — le parent de `backend/`.
#:
#: Ancré au FICHIER et jamais au terminal : un script lancé par chemin absolu
#: depuis un autre dossier a déjà, dans ce projet, cherché ses données à côté
#: du terminal et annoncé qu'elles n'existaient pas.
RACINE_PROJET: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Conservé pour les modules qui lisaient déjà ce nom. Même valeur, un seul
#: point de vérité — deux noms pour deux calculs finiraient par diverger.
PROJECT_DIR: str = RACINE_PROJET


def chemin(*parties: str) -> str:
    """Un chemin de donnée, résolu depuis la racine du dépôt.

    `chemin("data", "usdt.csv")` plutôt que `os.path.join(RACINE_PROJET, ...)`
    répété : la forme courte est celle qu'on relit sans réfléchir, et c'est
    précisément ce qu'on veut d'un accès à un fichier.
    """
    return os.path.join(RACINE_PROJET, *parties)


def charger_env() -> None:
    """Charge le `.env` du dépôt — celui-là, et aucun autre.

    **La précédence, dans l'ordre où elle s'applique** (`load_dotenv` n'écrase
    jamais une variable déjà posée) :

    1. l'environnement du processus — `docker compose`, l'hébergeur. C'est un
       déploiement qui parle, il a toujours le dernier mot ;
    2. le `.env` à la racine du dépôt, qui comble le reste.

    ⚠️ On ne remonte PAS l'arborescence, contrairement au défaut de
    `load_dotenv()` appelé sans argument : celui-ci cherche à partir du
    répertoire COURANT et remonte jusqu'à trouver quelque chose. Un `.env`
    trouvé trois dossiers plus haut appartiendrait à un projet voisin, et
    charger la configuration d'un inconnu est pire que n'en charger aucune.
    """
    from dotenv import load_dotenv

    load_dotenv(os.path.join(RACINE_PROJET, ".env"))
