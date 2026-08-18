---
name: couche-produit
description: "recommendation.py et paper_portfolio.py — profil utilisateur, recommandation traçable portant ses hypothèses, suivi papier à déclencheur calendaire. Aucune exécution d'ordre, par conception"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Créés le 2026-08-03.** Le projet répondait à « quelle allocation le modèle
sort-il ». Un produit doit répondre à autre chose : « avec 5 000 €, un profil
modéré et six mois devant moi, que dois-je faire, pourquoi, et qu'est-ce que
je risque ». Entre les deux il manquait un objet adressé, daté, traçable.

## `backend/recommendation.py`

`UserProfile` → capital, devise, tolérance au risque, horizon, actifs
autorisés, période de rebalancement. Volontairement minimal : un champ dont
la réponse ne change aucun calcul est une question qu'il ne faut pas poser.
Le profil se traduit en contraintes chiffrées via `risk_guard.PROFILS` —
c'est le seul endroit du système où « quel est ton appétit au risque »
devient des nombres.

Trois principes de conception, chacun assorti d'un test :

**1. Une recommandation porte ses hypothèses.** L'histoire du projet est une
suite de chiffres périmés qui ont circulé — les 21 périodes partielles, puis
la campagne v1. Une recommandation lisible sans savoir de quelle campagne, de
quel barème et de quel régime de confiance elle sort répéterait l'erreur,
cette fois devant un utilisateur. Le champ `hypotheses` est rempli par le
code, jamais par l'appelant seul, et contient toujours
`execution_automatique: false`.

**2. Aucune exécution.** La machine à états s'arrête à « suivie ». L'état
`executee` n'existe pas, et un test vérifie qu'aucune transition n'y mène.
Ce n'est pas une étape intermédiaire : c'est le positionnement du produit.

**3. Le garde-fou passe avant l'utilisateur.** Une recommandation est
toujours produite APRÈS `risk_guard`. Si l'utilisateur modifie les poids, sa
version repasse par le même garde-fou et le verdict lui est rendu : on ne
l'empêche pas de faire ce qu'il veut, on refuse de lui cacher ce que ça
implique. Ce que le garde-fou a changé apparaît dans l'explication en clair,
pas seulement dans un champ technique — un utilisateur qui voit BTC à 45 %
alors que le modèle voulait 83 % a le droit de savoir que c'est son propre
profil qui l'a décidé.

**Détail qui compte** : `repartir_capital` utilise la méthode des plus forts
restes. Arrondir chaque ligne indépendamment perd ou crée quelques centimes,
et un total qui ne tombe pas juste discrédite tout l'écran sur lequel il
s'affiche.

## `backend/paper_portfolio.py`

Ouvre un portefeuille fictif à partir d'une recommandation acceptée, le
valorise sur les prix réels, dit quand et comment le rebalancer. Rien n'est
exécuté nulle part.

**Le déclencheur est le CALENDRIER, pas la dérive.** Décision importante et
contre-intuitive. Il serait naturel de rebalancer « quand les poids ont trop
dérivé » — c'est exactement la politique de bande morte que le projet a
testée et **rejetée** : le rendement passait de +68 % à +23 % pour une
variation de 0,10 du seuil, alors que deux valeurs voisines sautaient le même
nombre de rebalancements. Câbler un seuil ici ressusciterait silencieusement
une piste fermée. La dérive est mesurée et affichée, mais elle ne déclenche
rien.

**Les frais d'entrée sont comptés dès l'ouverture.** Un portefeuille papier
gratuit au démarrage flatterait la stratégie de la totalité de son premier
turnover, soit 100 % du notionnel.

## Le piège de convention, qui a failli passer

Le turnover peut se compter de deux façons : la somme des écarts absolus de
poids (L1), ou sa moitié — ce qui change effectivement de ligne. Le backtest
utilise la **première** : `compute_turnover` ne divise pas par deux, et les
58,8 % publiés sont dans cette unité.

La première version du portefeuille papier rapportait la moitié. Un
utilisateur aurait comparé « 8,9 % » à « 58,8 % » et conclu que son
portefeuille était deux fois plus sage que la stratégie, à comportement
strictement identique.

Corrigé, et **verrouillé par un test qui rejoue `bl.compute_turnover` sur les
mêmes poids** : les deux doivent coïncider à 1e-9, coût compris. C'est le
test le plus important de ce module.

## Deux bugs trouvés par la couche produit, dans le garde-fou

Écrire le produit a révélé deux défauts en amont, ce qui est le meilleur
argument pour l'avoir écrit :

1. **« Tout sur BTC » échappait au plafond.** Le remplissage redistribue au
   prorata des lignes encore sous leur plafond ; quand elles sont toutes à
   zéro — exactement ce qu'écrit un utilisateur qui concentre —, la
   proportion est indéfinie, l'excédent n'avait nulle part où aller, et le
   plafond devenait sans effet. Corrigé par une répartition à parts égales
   dans ce cas dégénéré.
2. **Un dictionnaire de poids partiel amputait l'univers.** Un utilisateur
   qui écrit « tout sur BTC » ne supprime pas les autres actifs du monde : il
   leur donne zéro. `modifier` complète désormais l'univers de la
   recommandation d'origine, sans quoi le garde-fou n'a aucune ligne où
   déplacer un excédent.

Les deux sont couverts par des tests de régression, dont l'un validé par
mutation.

## Ce qui reste à faire

Le stockage est un JSON à écriture atomique, cohérent avec le reste du
projet. Une base relationnelle serait justifiée le jour où il y aura
plusieurs utilisateurs concurrents — pas avant : elle ajouterait un service à
déployer sans rien apporter à la rigueur des calculs, qui est ce qui fait la
valeur du projet.

Les interfaces (dashboard, iOS) ne consomment pas encore
`POST /api/recommend`.

[[moteur-de-risque]] [[backtest-31-31-resultat-final]]
