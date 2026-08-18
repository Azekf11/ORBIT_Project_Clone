#!/usr/bin/env python3
"""Deux publics, deux textes — et un seul endroit qui les départage.

## Le défaut que ce module ferme

Le champ `error` de l'API est **transporté jusqu'à l'écran** par
`frontend/src/lib/api.ts` : c'est écrit dans `README.md` depuis la release
candidate. Or les messages d'absence portaient la COMMANDE à lancer —
`python3 -m backend.agents.run_agents`. Sur un poste de développement c'est
exactement l'aide qu'il faut ; sur le site déployé, c'est une instruction de
terminal servie à quelqu'un qui visite une page.

Signalé par l'auteur, vu à l'écran :

    « No run on record yet. Start the chain above, or from the command line:
      python3 -m backend.agents.run_agents --journal »

## La décision, et pourquoi elle est plus simple qu'une bascule

On aurait pu conditionner le message au fait d'être déployé. **Écarté** : il
faudrait un signal fiable de « je suis en production », et chaque nouveau
message devrait penser à l'interroger. Une règle qu'il faut se rappeler
d'appliquer finit par ne pas l'être.

La règle retenue est absolue et vérifiable d'un seul contrôle :

> **Aucune réponse HTTP ne contient de commande.** Le texte du corps parle du
> PRODUIT ; la commande part dans le journal du serveur, que seul un
> développeur lit — et qui est précisément là où il regarde déjà.

`tests/test_aucune_commande_exposee.py` balaie les messages produits ici ET
les chaînes du front. Le contrôle est global : il attrape aussi le message
qu'on écrira dans six mois sans y penser.

⚠️ On ne perd PAS le confort de développement. Le message de journal porte la
commande exacte, et `./demarrer.sh` affiche ce journal en direct.
"""

from __future__ import annotations

# Ce qu'un fichier absent veut dire POUR L'UTILISATEUR, et jamais pour le
# mainteneur. Chaque phrase répond à « qu'est-ce que je peux faire ? » —
# aucune ne nomme un module, un script ou un chemin.
_ABSENCE = {
    "agents_report.json":
        "No AI analysis available yet. Run the agent chain from the live "
        "agents page to produce one.",
    "agents_run_progress.json":
        "No agent run recorded yet. Start an analysis to watch the agents "
        "work.",
    "backtest_results.json":
        "The historical evaluation is not available right now.",
    "confidence_calibration.json":
        "The confidence calibration study is not available right now.",
    "fee_sensitivity.json":
        "The fee sensitivity study is not available right now.",
    "robustness_analysis.json":
        "The robustness study is not available right now.",
    "power_analysis.json":
        "The statistical power study is not available right now.",
}

_ABSENCE_PAR_DEFAUT = "That data is not available right now."


def absence(label: str) -> str:
    """La phrase montrée à l'utilisateur quand une ressource manque.

    Le repli est volontairement vague : mieux vaut une phrase honnête et sans
    détail qu'une phrase précise qui nomme un fichier du dépôt.
    """
    return _ABSENCE.get(label, _ABSENCE_PAR_DEFAUT)


def journaliser_absence(label: str, commande: str | None) -> None:
    """La MÊME absence, dite au développeur — dans le journal, jamais en HTTP.

    Séparée de `absence()` et non pas fusionnée : deux fonctions rendent
    impossible d'envoyer par erreur le texte du mainteneur dans un corps de
    réponse. Une seule fonction qui rendrait un couple laisserait le choix au
    site d'appel, et c'est ce choix qui a produit le défaut.
    """
    if commande:
        print(f"[API] {label} absent — pour le régénérer : python3 {commande}")
    else:
        print(f"[API] {label} absent.")


# Les vues d'agents ne sont pas un fichier manquant : c'est un état NORMAL du
# produit, et il a sa propre langue.
VUES_JAMAIS_PRODUITES = (
    "No AI views have been produced yet. Run the agent chain to generate them."
)

VUES_HORS_HORIZON = (
    "These AI views are older than the horizon they were meant to cover. "
    "Run a fresh analysis before relying on them."
)

VUES_A_RAFRAICHIR = (
    "Run a new analysis from the live agents page for same-day views."
)
