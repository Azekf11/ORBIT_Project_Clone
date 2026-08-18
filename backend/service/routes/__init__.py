"""Une famille de routes par fichier.

Le découpage suit ce que les routes FONT, pas leur verbe HTTP :

- `analyses` — servir un JSON déjà calculé. Aucun réseau, aucun calcul.
- `marche`  — recalculer sur les prix du jour. Réseau, pas d'appel de modèle.
- `produit` — traduire une allocation pour quelqu'un : profils, risque, euros.
- `agents`  — la seule famille qui consomme du quota.

C'est le seul découpage qui rende le coût lisible. Un fichier « GET » et un
fichier « POST » mettraient `/api/results` (gratuit, instantané) et
`/api/today` (deux secondes de réseau) côte à côte, et sépareraient
`/api/agents/progress` de `/api/agents/run` alors qu'on ne peut pas lire l'un
sans comprendre l'autre.
"""
