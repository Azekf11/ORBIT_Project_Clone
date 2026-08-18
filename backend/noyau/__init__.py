"""Le noyau quantitatif, découpé.

`black_litterman.py` faisait 3 050 lignes. Il fait maintenant une trentaine :
c'est une **façade** qui ré-exporte tout ce que ce paquet contient, et rien
d'autre.

## Pourquoi une façade plutôt qu'un renommage

Onze fichiers du dépôt font `import black_litterman as bl` puis lisent des
dizaines d'attributs — `api.py`, `agents/`, les scripts d'analyse, la moitié
des tests. Renommer le module aurait obligé à les modifier tous en même temps,
sur un dépôt dont les chiffres publiés sont gelés et dont une collecte peut
tourner. La façade rend le découpage **invisible aux appelants** : aucun import
existant ne change, et un test compare la surface publique avant/après.

## Ce qui vit où

| Module | Rôle |
|---|---|
| `config` | les constantes, et la racine du projet |
| `schemas` | les formes que le modèle est obligé de renvoyer |
| `sources` | les données de marché, sous `strict_mode` |
| `vues` | le nœud qui produit les vues — **un analyste, pas dix agents** |
| `optimiseur` | Black-Litterman et la frontière efficiente, **aucune IA** |
| `evaluation` | prédiction contre réalité, et la baseline naïve |
| `graphe` | l'assemblage LangGraph : trois nœuds |
| `benchmarks` | les stratégies de comparaison et le modèle de coût |
| `metriques` | les mesures de performance et leurs conventions |
| `backtest` | la boucle des 31 périodes et son évaluation |

Les dépendances vont dans un seul sens — `config` ne connaît personne,
`backtest` connaît tout le monde. Aucun cycle, et c'est vérifié par un test :
un cycle transformerait le premier import du projet en erreur incompréhensible.

## Ce que ce paquet ne fait pas

Il n'importe **jamais** `agents/`. Le backtest et la chaîne multi-agents sont
deux systèmes distincts, et seul le premier a produit les 31 périodes
publiées. Un test épingle cette frontière sur tout le paquet, pas seulement
sur la façade.
"""
