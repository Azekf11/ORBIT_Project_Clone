# Préenregistrement — que coûtent les bornes du garde-fou, et pourquoi 45 % ?

**Posé le 2026-08-13, avant d'avoir lancé un seul calcul.** Aucun des nombres
annoncés en prédiction n'a été mesuré au moment où ces lignes sont écrites.

---

## D'où vient la question

Elle est la **priorité n°5** de la revue externe du 2026-08-06, et la dernière
qui reste ouverte :

> *« Contradiction du garde-fou : pourquoi 45 % ? et le produit ne doit jamais
> afficher une reco "modérée" qui viole ses propres bornes. »*

L'audit des hypothèses la classe **C-5, en rouge** :

> *« `poids_max_par_actif = 45 %` — non sourcé, et la stratégie publiée le
> viole 27 fois sur 31. »*

Le commentaire du code justifie **l'existence** du plafond (« sans lui,
l'optimiseur se rabat régulièrement sur un actif unique »), **jamais la valeur
45**. C'est exactement ce que la revue refuse d'accepter comme justification.

Et la contradiction est réelle : les chiffres publiés décrivent la sortie
**brute** de l'optimiseur, alors que le produit applique le garde-fou. Personne
ne sait aujourd'hui ce que la stratégie publiée aurait rendu **sous ses propres
bornes** — donc personne ne sait ce que ce 45 % coûte ou rapporte.

## Ce qui rend l'expérience possible HORS LIGNE

Trois faits, vérifiés avant d'écrire cette fiche :

1. `backtest_results.json` → `period_details` porte, pour chacune des 31
   périodes, les **rendements réalisés par actif** (`actual_returns`) et les
   **poids de chaque stratégie** ;
2. la comptabilité du dépôt se rejoue depuis ces deux blocs seuls — c'est ce
   que fait déjà le harnais d'ablation, en appelant `bl.compute_turnover` et
   rien d'autre ;
3. `risk_guard.enforce` accepte `prices=None` : les contraintes **structurelles**
   (plafond par actif, plafond et plancher de refuge, nombre effectif d'actifs)
   s'appliquent sans une seule cotation.

⚠️ **Conséquence, et c'est une limite de l'expérience, pas un détail** : les
contraintes de **marché** (volatilité annualisée, pire scénario de stress)
exigent une fenêtre de prix, donc le réseau. Elles ne sont **pas** rejouées.
Ce qui est mesuré ici est le coût des bornes structurelles seules ; le vrai
garde-fou du produit est au moins aussi contraignant.

## Ce qui est balayé, et pourquoi

| Paramètre | Valeur du projet | Plage | Pourquoi cette plage |
|---|---|---|---|
| `poids_max_par_actif` (modéré) | **0,45** | 0,20 → 1,00 par pas de 0,05 | la valeur non sourcée ; 1,00 est le témoin « garde-fou désactivé », 0,20 le plancher en dessous duquel quatre actifs risqués ne peuvent plus remplir le portefeuille |
| profil complet | les trois | `prudent`, `modere`, `offensif` | le plafond ne vit pas seul : il se combine au plafond de refuge et au nombre effectif minimal |

Le plafond de refuge n'est **pas** rebalayé : l'expérience 16 l'a fait
(amplitude 26,74 pts, le paramètre le plus conséquent du système), et son
verdict tient.

## Les deux questions

> **Q1 — Que coûte le garde-fou sur le chemin historique publié, et la valeur
> 45 % y occupe-t-elle une position particulière ?**
>
> **Q2 — Existe-t-il une allocation que le garde-fou laisse sortir en violant
> encore les bornes du profil qu'il applique ?**

Q2 est la moitié « produit » de la priorité n°5, et elle se tranche par
mesure : le verdict rendu **après** correction est déjà calculé par `enforce`.

## Prédictions, posées à l'aveugle

| № | Prédiction | Ce qui la réfuterait |
|---|---|---|
| **P1** | Le garde-fou **coûte** du rendement net sur ce chemin, pour les trois profils | un profil au moins finit au-dessus du net publié (+32,37 %) |
| **P2** | Le net cumulé est **croissant** en `poids_max_par_actif` — desserrer la borne rapproche de l'optimum non contraint | une inversion de pente ailleurs qu'aux extrémités |
| **P3** | **0,45 n'est pas un point remarquable** de cette courbe : ni maximum local, ni rupture de pente | un extremum local sur ou immédiatement autour de 0,45 |
| **P4** | Le garde-fou **réduit** le turnover moyen — plafonner rapproche chaque période d'un vecteur fixe | le turnover monte sous garde-fou |
| **P5** | Le verdict d'après correction est **conforme sur les 93 couples** (31 périodes × 3 profils) : les bornes des trois profils sont mutuellement satisfiables | un seul couple non conforme — et c'est alors un défaut de produit à corriger |

**P3 est la prédiction qui porte l'argument.** Si 0,45 était un maximum local,
la valeur aurait l'air choisie *sur ces données*, et l'accusation « paramètre
ajusté après coup » deviendrait défendable. Si la courbe est monotone, alors
0,45 n'a pas été réglé pour flatter le résultat — c'est un arbitrage de
prudence, et le rapport pourra l'écrire ainsi **en chiffrant ce qu'il coûte**.

⚠️ **P2 et P3 ne sont pas redondantes** : une courbe peut être globalement
croissante et porter un accident local. C'est l'accident qu'on cherche.

## Ce que cette expérience ne pourra PAS dire

1. **Elle ne dira pas que 45 % est la bonne valeur.** Elle dira ce qu'il coûte
   sur *un* chemin de prix. Choisir un plafond parce qu'il maximise le
   rendement passé serait précisément le surapprentissage que le dépôt refuse
   ailleurs — et le meilleur plafond au sens du rendement sera vraisemblablement
   « pas de plafond », ce qui n'est pas un argument de gestion du risque.
2. **Elle ne mesure pas le garde-fou complet** (voir la limite ci-dessus) :
   volatilité et stress sont hors de portée hors ligne.
3. **Elle ne change aucun chiffre publié.** `backtest_progress.json` et
   `backtest_results.json` sont gelés ; l'expérience lit, elle n'écrit que son
   propre JSON.
4. **Aucun écart mesuré ici n'est décidable au sens de l'expérience 13.** Le
   seuil de détection sur 31 périodes vaut ~1,95 % par période pour le duel
   publié ; tout ce qui est plus petit décrit ce chemin de prix et rien
   d'autre.

## Ce qui sera fait du résultat

- Q1 → la valeur 45 % reçoit une **justification écrite avec son coût chiffré**,
  dans le code et dans la note ; l'entrée C-5 de l'audit se ferme ou reste
  ouverte selon ce que la mesure montre.
- Q2 → si un seul couple sort non conforme, c'est un **défaut de produit** :
  l'écran affiche alors une allocation qui viole le profil qu'il annonce. Le
  correctif ne sera pas de masquer le verdict mais de le **dire**.

⚠️ **Quel que soit le résultat, aucune borne n'est modifiée dans le même
mouvement.** Changer `poids_max_par_actif` après avoir vu la courbe serait
l'« observation → adaptation → observation » que la revue interdit.
