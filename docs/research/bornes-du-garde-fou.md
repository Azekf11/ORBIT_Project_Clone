# Pourquoi 45 % — et ce que le garde-fou fait vraiment

**Priorité n°5 de la revue externe**, la dernière restée ouverte, traitée le
2026-08-13. Expérience **19**, préenregistrée avant le premier calcul :
[`19-bornes-du-garde-fou`](../../experiments/preenregistrements/19-bornes-du-garde-fou.md).

    python3 -m backend.garde_fou_sensitivity              # la mesure complète
    python3 -m backend.garde_fou_sensitivity --coherence  # Q2 seule

Hors ligne, zéro appel de modèle. Sortie : `garde_fou_sensitivity.json`.

---

## Ce que la revue reprochait

> *« Contradiction du garde-fou : pourquoi 45 % ? et le produit ne doit jamais
> afficher une reco "modérée" qui viole ses propres bornes. »*

Et l'audit des hypothèses, entrée **C-5, en rouge** : le commentaire du code
justifiait **l'existence** du plafond, **jamais la valeur**. La contradiction
était réelle : les chiffres publiés décrivent la sortie **brute** de
l'optimiseur, le produit applique le garde-fou, et personne n'avait mesuré
l'écart entre les deux.

## Le résultat, et il faut lire les deux lignes ensemble

| Profil | Net cumulé | Écart au publié | Périodes corrigées | Verdicts non conformes |
|---|---|---|---|---|
| **publié (brut d'optimiseur)** | **+32,37 %** | — | — | — |
| prudent | +52,01 % | **+19,64 pt** | 30/31 | 0 |
| **modéré** | **+60,91 %** | **+28,54 pt** | **27/31** | **0** |
| offensif | +49,13 % | +16,76 pt | 26/31 | 0 |

Le 27/31 du profil modéré **recalcule** le chiffre que l'audit citait, au lieu
de le recopier.

⚠️ **Et voici pourquoi cet écart ne doit PAS être lu comme une qualité du
garde-fou** — c'est la mesure la plus importante de la fiche :

| Profil | Écart | Écart après retrait des 3 périodes les plus influentes |
|---|---|---|
| prudent | +19,64 pt | **−9,34 pt** |
| modéré | +28,54 pt | **−6,36 pt** |
| offensif | +16,76 pt | **−8,99 pt** |

**Le signe s'inverse pour les trois.** L'écart est le résidu de trois périodes
sur trente et une — même leçon que le bootstrap du projet, sur un autre objet.
La formulation défendable est : *« sur ce chemin de prix, appliquer le
garde-fou déplace le net cumulé de +28,54 points, et retirer trois périodes sur
trente et une inverse ce signe »*. Jamais *« le garde-fou améliore le
rendement »*.

## Le mécanisme, nommé

Le plafonnement redistribue l'excédent **au prorata des lignes encore sous leur
plafond**. Quand ces lignes sont presque toutes à zéro — ce qui est le cas
courant, l'optimiseur long-only rendant une médiane de 2 actifs sur 5 — le
prorata a un dénominateur minuscule.

Période **2024-12-26**, profil modéré :

| | BTC | ETH | SOL | XRP | USDT |
|---|---|---|---|---|---|
| publié | **96,93 %** | 0 | 0 | 3,07 % | 0 |
| après garde-fou | 45,00 % | 3,33 % | 3,33 % | **45,00 %** | 3,33 % |
| réalisé sur la période | +9,35 % | −0,49 % | +36,06 % | **+44,16 %** | +0,11 % |

Une ligne à **3,07 % ressort à 45 %**, juste avant la meilleure période de XRP
de tout l'échantillon. Le rendement brut de la période passe de +10,4 % à
+25,3 %. Ce n'est ni un défaut ni une vertu — c'est le comportement écrit, et
il est gelé — mais il décide d'une part majeure du portefeuille corrigé, donc
aucun écart mesuré sous garde-fou ne se lit sans lui.

## Pourquoi 45 %, réponse défendable

Le balayage 0,20 → 1,00 (profil modéré, seul le plafond bouge) :

| Plafond | 0,20 | 0,25 | **0,30** | 0,35 | 0,40 | **0,45** | 0,50 | 0,70 | 1,00 |
|---|---|---|---|---|---|---|---|---|---|
| Net | +44,52 % | +62,00 % | **+64,81 %** | +64,24 % | +61,12 % | **+60,91 %** | +62,46 % | +49,16 % | **+32,37 %** |

**0,45 est un minimum LOCAL de cette courbe** — entre +61,12 % à 0,40 et
+62,46 % à 0,50 — alors que le sommet est à 0,30. Une valeur ajustée après
coup se serait posée sur le sommet, pas dans un creux : **l'accusation
« paramètre réglé sur ces données » tombe**, et elle tombe par la mesure.

Ce que la valeur coûte sur ce chemin : **3,90 pt** face au meilleur point du
balayage. C'est un arbitrage de prudence, et c'est maintenant écrit ainsi dans
`RiskLimits`, avec son chiffre.

⚠️ **Ce que cela ne dit pas** : que 45 % soit la bonne valeur. Choisir un
plafond parce qu'il maximise le rendement passé serait le surapprentissage que
le dépôt refuse partout ailleurs — et au sens du seul rendement, le meilleur
plafond serait « pas de plafond », ce qui n'est pas un argument de gestion du
risque. Le témoin le montre : à 1,00 on retombe exactement sur le publié.

## Q2 — le produit peut-il afficher une reco qui viole son propre profil ?

**Non, et ce n'est pas un raisonnement : c'est un balayage exhaustif.** Toutes
les allocations du simplexe à 5 actifs au pas de 0,05 — **10 626 par profil** —
passées par `enforce`, verdict d'après correction relevé :

| Profil | Allocations | Contre-exemples | Pire poids risqué | Pire refuge | Plus faible nombre effectif |
|---|---|---|---|---|---|
| prudent | 10 626 | **0** | 0,3500 (cap 0,35) | 0,5000 (cap 0,50) | **2,532** (min **2,5**) |
| modéré | 10 626 | **0** | 0,4500 (cap 0,45) | 0,3000 (cap 0,30) | 2,410 (min 2,0) |
| offensif | 10 626 | **0** | 0,6000 (cap 0,60) | 0,2000 (cap 0,20) | 1,923 (min 1,5) |

Balayage **exhaustif et non aléatoire** : la question est « existe-t-il une
allocation qui… », et un tirage ne peut jamais y répondre par non. Les coins du
simplexe — un actif à 100 %, deux à 50 % — sont précisément là où un garde-fou
casse.

⚠️ **La marge du profil prudent est de 0,032 actif effectif.** Baisser un
plafond ou monter un minimum le rendrait insatisfiable, et `enforce` sortirait
alors une allocation violant le profil qu'elle annonce.
`test_garde_fou_sensibilite.py` mesure ces trois marges et échoue avant que le
produit ne le montre.

## Le défaut de produit corrigé au passage

`enforce` corrige **puis réévalue**. Jusqu'ici, seule la désensibilisation
savait déclarer son échec, via `contrainte_non_resoluble`. Toute contrainte
qu'elle ne **vise pas** pouvait donc rester violée sans qu'une phrase le dise —
et `cvar_95_horizon_max` est exactement dans ce cas : `_desensibiliser` ne la
cible jamais, l'audit la classait déjà **C-12** (« une contrainte de risque
déclarée mais jamais active », `None` sur deux profils).

Aujourd'hui la branche ne se déclenche pas : les trois profils sont
satisfiables, c'est mesuré ci-dessus. Elle existe pour le jour où une borne
bouge, et ce jour-là **la panne doit être bruyante**. `_explication_garde_fou`
lit désormais le verdict d'après correction et ajoute une phrase, sans répéter
ce que `contrainte_non_resoluble` a déjà dit.

## Les prédictions, et les deux qui tombent

| № | Prédiction préenregistrée | Verdict |
|---|---|---|
| P1 | le garde-fou **coûte** du rendement, pour les trois profils | ❌ **réfutée** — il en ajoute (+16,8 à +28,5 pt), mais le signe ne survit pas au jackknife |
| P2 | le net est **croissant** en `poids_max_par_actif` | ❌ **réfutée** — 13 inversions ; la courbe est une bosse culminant à 0,30 |
| P3 | 0,45 n'est **pas** un point remarquable | ✅ confirmée, et plus fort que prévu : c'est un **minimum** local |
| P4 | le garde-fou **réduit** le turnover | ✅ confirmée — 58,8 % → 50,2 % (modéré) |
| P5 | verdict conforme sur les 93 couples | ✅ confirmée, et étendue à 31 878 allocations |

**2 réfutations sur 5**, consignées telles quelles. P1 est la plus instructive :
elle supposait qu'une contrainte coûte toujours du rendement. Sur ce chemin,
elle en donne — par un transfert que personne n'aurait choisi.

## ⚠️ Les limites, déclarées d'avance

1. **Le garde-fou mesuré est PARTIEL.** Sans fenêtre de prix, ni la volatilité
   annualisée ni le pire scénario de stress ne sont évaluables ; seules les
   contraintes structurelles jouent. Le garde-fou du produit est au moins aussi
   contraignant.
2. **Aucun écart mesuré ici n'est décidable** au sens de l'expérience 13. Le
   seuil de détection sur 31 périodes vaut ~1,95 % par période pour le duel
   publié ; tout ce qui est plus petit décrit ce chemin de prix.
3. **Aucune borne n'a été modifiée.** Changer `poids_max_par_actif` après avoir
   vu la courbe serait l'« observation → adaptation → observation » que la revue
   interdit. Le module lit, mesure, et écrit son propre JSON.
4. **Les chiffres publiés n'ont pas bougé.** Deux contrôles le prouvent : le
   rejeu de la comptabilité retombe sur `backtest_results.json` à **0,00e+00**,
   et le témoin à plafond 1,00 — garde-fou désactivé — corrige **0 période sur
   31** et rend le net publié à 7,6e-06 près (l'écart de renormalisation des
   poids, qui somment à 1 ± 1e-5).

## Le piège de méthode payé ici

⚠️ **Compter les corrections en comparant à la donnée publiée annonçait 7
corrections là où il n'y en avait aucune.** `clean_weights` arrondit les poids
à cinq décimales, ils somment donc à 1 ± 1e-5, et `enforce` les renormalise
d'entrée ; cet écart dépasse `EPSILON` et passait pour un geste du garde-fou.
La comparaison juste est celle qu'`enforce` fait lui-même
(`sortie["modifie"]`), contre les poids **déjà normalisés**. Le témoin à
plafond ouvert est passé de « 7 périodes corrigées » — absurde pour un garde-fou
désactivé — à **0**, et c'est cette absurdité qui a mis sur la piste.
