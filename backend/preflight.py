"""Contrôle de l'environnement AVANT les imports lourds — et un diagnostic qui nomme la cause.

## La panne réelle qui a motivé ce module

`python3 -m backend.agents.run_agents --journal` échouait sur une machine de
développement avec :

    ImportError: Unable to import required dependency dateutil

Le message vient de pandas, et il envoie chercher au mauvais endroit : on
croit à une dépendance oubliée du projet, on `pip install` au hasard, et rien
ne change. La cause réelle est presque toujours **l'interpréteur** : la
commande a été lancée avec le Python système alors que les dépendances sont
installées dans `.venv` — ou l'inverse. `python3` n'est pas un nom unique ;
c'est celui que le PATH désigne à cet instant.

Ce module transforme ce symptôme en diagnostic :

  - il dit QUEL interpréteur exécute la commande (`sys.executable`) ;
  - il détecte le cas exact « un `.venv` existe ici, mais tu ne l'utilises
    pas » — la panne observée — et donne la commande d'activation ;
  - il liste les modules manquants et la commande d'installation, en une
    seule fois plutôt qu'un ImportError par tentative.

## Pourquoi `find_spec` et pas `import`

`importlib.util.find_spec` vérifie qu'un module est INSTALLABLE sans
l'exécuter : aucun coût d'import (pandas met plusieurs secondes à charger),
aucun effet de bord, et surtout la vérification peut se faire au tout début
d'un point d'entrée, avant la première ligne qui casserait.

La contrepartie assumée : `find_spec` ne détecte pas un module installé mais
cassé (mauvaise ABI numpy, par exemple). Ce cas-là échouera à l'import réel,
comme avant — ce module réduit la surface du problème, il ne prétend pas la
couvrir entière.

Aucun accès réseau, aucune dépendance : bibliothèque standard uniquement —
c'est la condition pour qu'il puisse tourner dans un environnement cassé,
qui est précisément son cas d'usage.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from typing import Iterable, List, Optional, Tuple

# La racine du DÉPÔT : c'est là que vivent `.venv` et
# `requirements.txt`, pas dans `backend/`. `chemins` n'importe que
# `os`, donc l'importer ici ne trahit pas la raison d'être de ce
# module — diagnostiquer AVANT le premier import lourd.
from .chemins import RACINE_PROJET as RACINE

# Module importable -> nom du paquet pip, quand ils diffèrent. C'est cette
# différence qui rend le message « pip install dateutil » faux et frustrant :
# le paquet s'appelle python-dateutil.
_NOM_PIP = {
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "pypfopt": "PyPortfolioOpt",
    "langchain_groq": "langchain-groq",
    "langchain_google_genai": "langchain-google-genai",
}

# Ce que chaque famille de points d'entrée exige réellement.
#
# `dateutil` figure en tête et EXPLICITEMENT : c'est la dépendance de pandas
# qui a réellement manqué, et la vérifier directement donne un message qui
# nomme le vrai coupable au lieu de l'ImportError interne de pandas.
MODULES_NUMERIQUES: Tuple[str, ...] = (
    "dateutil", "numpy", "pandas", "scipy", "pypfopt", "cvxpy",
)
MODULES_AGENTS: Tuple[str, ...] = MODULES_NUMERIQUES + (
    "pydantic", "dotenv", "requests", "langgraph",
    "langchain_groq", "langchain_google_genai",
)
# L'API sert les JSON déjà produits sans rien de lourd, mais /api/today,
# /api/risk, /api/recompute et /api/recommend calculent : mieux vaut le
# savoir au démarrage qu'au premier clic.
#
# `fastapi` et `uvicorn` sont là depuis la bascule du 2026-08-06, et ils
# doivent y être : sans eux, `python3 -m backend.api` échoue sur un
# `ModuleNotFoundError` à l'import de la façade — donc AVANT que ce
# diagnostic ne tourne, et sans la commande qui le répare. C'est exactement
# le mode de panne que ce module existe pour supprimer.
MODULES_API: Tuple[str, ...] = MODULES_NUMERIQUES + (
    "dotenv", "requests", "pydantic", "fastapi", "uvicorn",
)


class EnvironnementIncomplet(SystemExit):
    """Levée avec un message complet et un code de sortie 1.

    Hérite de SystemExit : un point d'entrée n'a rien à attraper, le message
    part sur stderr et le processus s'arrête proprement — pas de trace Python
    de vingt lignes au-dessus de la seule ligne qui compte.
    """

    def __init__(self, message: str):
        print(message, file=sys.stderr)
        super().__init__(1)


def _manquants(modules: Iterable[str]) -> List[str]:
    absents = []
    for module in modules:
        try:
            present = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            # find_spec peut lever si un paquet PARENT est cassé : pour notre
            # usage, cela veut dire « pas utilisable », donc manquant.
            present = False
        if not present:
            absents.append(module)
    return absents


def _venv_du_projet() -> Optional[str]:
    chemin = os.path.join(RACINE, ".venv")
    return chemin if os.path.isdir(chemin) else None


def _dans_ce_venv(venv: str) -> bool:
    # sys.prefix pointe dans le venv quand il est actif — que ce soit par
    # `source .venv/bin/activate` ou par `.venv/bin/python` directement.
    return os.path.realpath(sys.prefix).startswith(os.path.realpath(venv))


def diagnostic(modules: Iterable[str]) -> Optional[str]:
    """Le message complet si l'environnement est incomplet, `None` sinon.

    Séparé de `exiger` pour être testable : un test lit le texte, l'usage
    réel arrête le processus.
    """
    absents = _manquants(modules)
    if not absents:
        return None

    paquets = " ".join(sorted({_NOM_PIP.get(m, m) for m in absents}))
    venv = _venv_du_projet()

    lignes = [
        "=" * 74,
        "ENVIRONNEMENT PYTHON INCOMPLET — le programme ne peut pas démarrer",
        "=" * 74,
        f"  Interpréteur : {sys.executable}",
        f"  Modules manquants : {', '.join(absents)}",
        "",
    ]

    if venv and not _dans_ce_venv(venv):
        # LE cas observé : les dépendances vivent dans .venv, la commande a
        # été lancée avec un autre Python. Installer quoi que ce soit dans ce
        # Python-là « marcherait » mais dupliquerait l'environnement — la
        # bonne correction est d'utiliser le venv qui existe déjà.
        lignes += [
            "  Un environnement virtuel existe dans ce projet mais n'est PAS actif :",
            f"      {venv}",
            "  C'est presque sûrement la cause. Corriger :",
            "",
            f"      source {os.path.join(venv, 'bin', 'activate')}",
            f"      python3 {os.path.basename(sys.argv[0] or 'api.py')} ...",
            "",
            "  (ou en une commande, sans activation :",
            f"      {os.path.join(venv, 'bin', 'python3')} ... )",
        ]
    else:
        lignes += [
            "  Installer ce qui manque dans CET interpréteur :",
            "",
            f"      {sys.executable} -m pip install {paquets}",
            "",
            "  ou, pour tout remettre d'équerre d'un coup :",
            "",
            f"      {sys.executable} -m pip install -r "
            f"{os.path.join(RACINE, 'requirements.txt')}",
        ]

    lignes += ["=" * 74]
    return "\n".join(lignes)


def exiger(modules: Iterable[str]) -> None:
    """Arrête le processus avec le diagnostic si l'environnement est incomplet.

    À appeler au début d'un point d'entrée, AVANT le premier import lourd :
    après, c'est l'ImportError interne de pandas qui parle, et il désigne le
    mauvais coupable.
    """
    message = diagnostic(modules)
    if message is not None:
        raise EnvironnementIncomplet(message)
