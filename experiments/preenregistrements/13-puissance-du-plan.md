# Préenregistrement — Quelle est la puissance de ce plan expérimental ?

**Posé le 2026-08-04, avant d'avoir écrit une ligne de `backend/power_analysis.py`.**

Aucun chiffre de puissance n'a encore été calculé sur les données réelles du
projet. Les prédictions ci-dessous sont donc formulées à l'aveugle.

---

## La question

Avant de dépenser deux à trois jours de quota Groq pour collecter le bras C :

> **Quel est le plus petit effet que ce plan expérimental peut détecter ?**

Et sa conséquence immédiate :

> **Si l'ablation revient « indistinguable », est-ce que ça apprend quelque
> chose sur l'architecture — ou est-ce que c'était garanti d'avance par la
> taille de l'échantillon ?**

C'est la question qui décide si la collecte vaut la peine. La poser après
avoir vu le résultat n'a aucune valeur : on trouve toujours une raison de
justifier ce qu'on a déjà payé.

## Pourquoi elle se pose maintenant, et pas plus tôt

`backend/ablation_agents.py` **affirme** dans sa docstring que l'effet minimal
détectable vaut « environ 1,1 % par période ». Ce nombre n'a jamais été
calculé sur les données du projet : la fonction qui le calcule
(`effet_minimal_detectable`) a besoin de deux bras, et le bras B′ n'existera
qu'avec la campagne C.

**Un chiffre affirmé dans un commentaire et jamais mesuré est exactement le
mode de défaillance que ce dépôt combat ailleurs.** Il circule, il rassure, et
personne ne sait d'où il vient.

## Le protocole, figé

Tout se calcule hors ligne depuis `backtest_results.json` — 31 périodes,
9 stratégies, rendements **nets de frais** par période.

1. **Pour chacun des 36 duels** entre les 9 stratégies publiées : écart de
   log-rendement par période, écart-type, erreur standard, et effet minimal
   détectable à α = 5 % bilatéral et puissance 80 %, soit
   `MDE = 2,80 × écart-type / √n`.

2. **Correction d'autocorrélation.** Le test apparié suppose les périodes
   indépendantes. En crypto la volatilité s'agglutine, donc l'erreur standard
   est sous-estimée et le MDE est **optimiste**. On estime l'autocorrélation
   de rang 1 de la série d'écarts et on en déduit une taille d'échantillon
   efficace `n_eff = n × (1 − ρ₁) / (1 + ρ₁)`, puis un MDE corrigé.
   Les deux versions sont publiées côte à côte.

3. **Nombre de périodes requis** pour détecter des effets de référence
   (0,5 %, 1 %, 2 %, 5 % par période), par duel.

4. **Le duel qui porte le résultat publié** — IA contre BTC
   achat-conservation — traité à part : on veut savoir si l'écart observé
   (+0,005 % par période en brut) était seulement *détectable*.

5. **Le duel le plus proche de ce que sera l'ablation.** Les bras B/B′/C/D
   partagent le même chemin de marché et ne diffèrent que par les vues : leur
   série d'écarts sera bien moins dispersée qu'un duel entre actifs
   différents. Le meilleur analogue disponible aujourd'hui est
   **`ia` contre `ia_partial`** — mêmes vues, rebalancement différent. C'est
   un **proxy**, il sera étiqueté comme tel, et il donne l'ordre de grandeur
   attendu pour l'ablation.

**Ce que le script ne fera pas.** Il ne simulera aucun bras absent, et il
n'extrapolera pas la variance du bras C depuis autre chose. Fabriquer la
dispersion d'un bras qu'on n'a pas collecté serait inventer la donnée qui
décide du résultat.

## La prédiction

> **(a)** Pour le duel publié IA contre BTC, le MDE sera **grand devant
> l'écart observé** — je m'attends à un ordre de grandeur de 2 à 4 % par
> période contre +0,005 % observé, soit un rapport de plusieurs centaines.
> Autrement dit : le verdict « indistinguable du hasard » n'était pas une
> découverte, il était **garanti par le plan**. C'est une reformulation plus
> exigeante du résultat le plus important du projet, pas une contradiction.
>
> **(b)** Pour deux bras partageant leurs vues (proxy `ia` / `ia_partial`), le
> MDE sera **nettement plus petit** — je m'attends à 0,3 à 0,8 % par période.
> C'est ce qui rend l'ablation défendable là où le duel contre BTC ne l'était
> pas.
>
> **(c)** La correction d'autocorrélation **augmentera** le MDE, de 10 à 30 %.
> Elle ne changera aucune conclusion qualitative.
>
> **(d)** Le nombre de périodes nécessaire pour détecter 1 % par période sur
> un duel à vues partagées sera **du même ordre que 31** — donc l'ablation
> sera à la limite de sa puissance, ni clairement suffisante ni absurde.
>
> **(e)** Le « 1,1 % » affirmé par la docstring de `backend/ablation_agents.py` sera
> **du bon ordre de grandeur mais pas exact**. Je m'attends à devoir le
> corriger.

## Ce qui confirmerait, ce qui réfuterait

| Issue | Lecture |
|---|---|
| MDE du duel publié ≫ écart observé | **(a) confirmée.** Le rapport doit alors écrire : « le plan ne pouvait pas détecter un effet de cette taille », et non « aucun effet n'a été trouvé ». La nuance est décisive : la première phrase est une propriété du design, la seconde une affirmation sur le monde. |
| MDE du duel publié ≈ écart observé | **(a) réfutée.** Le résultat publié serait alors une vraie absence d'effet mesurée, ce qui le renforcerait — et ce serait une bonne surprise. |
| MDE à vues partagées > 2 % par période | **(b) réfutée**, et c'est le cas le plus utile de tous : **l'ablation ne vaudrait pas la collecte**. Deux à trois jours de quota Groq pour un test incapable de trancher, c'est la décision qu'on veut prendre avant, pas après. Le préenregistrement le dira, et je ne pourrai pas m'en dédire. |
| Correction d'autocorrélation > 50 % | **(c) réfutée.** L'agglutination de la volatilité serait alors un problème de premier ordre, et tous les intervalles de confiance du projet — bootstrap compris — devraient être requalifiés. |
| n requis ≫ 100 périodes pour 1 %/période | **(d) réfutée.** L'ablation deviendrait un exercice illustratif, à présenter comme tel : « voici la mécanique, l'échantillon ne permet pas de conclure ». |
| Le « 1,1 % » se retrouve exactement | **(e) réfutée** — et il faudra alors comprendre d'où venait ce nombre, parce que rien dans le dépôt ne dit qu'il a été calculé. |

## Ce que cette expérience **ne pourra pas** dire

À poser maintenant, sinon le résultat se fera lire pour plus qu'il ne vaut.

- Elle **ne pourra pas** dire quoi que ce soit sur le bras C, qui n'existe
  pas. Le chiffre à vues partagées viendra d'un proxy, et un proxy n'est pas
  une mesure de la chose.
- Elle **ne pourra pas** dire que les stratégies se valent. Un seuil de
  détection non atteint est une absence de preuve, jamais une preuve
  d'absence — c'est précisément la confusion que cette expérience existe pour
  empêcher, et il serait absurde de la commettre dans sa propre conclusion.
- Elle **ne pourra pas** remplacer le bootstrap. Le bootstrap mesure
  l'incertitude de ce qu'on a observé ; la puissance mesure ce qu'on aurait pu
  observer. Publier l'un pour l'autre serait une faute.
- Elle **ne pourra pas** justifier d'élargir la fenêtre historique pour gagner
  des périodes : la limite est le modèle disponible (Llama, coupure fin 2023),
  pas le calcul de puissance.

## Ce que ce préenregistrement engage

Si **(b)** est réfutée — MDE à vues partagées supérieur à 2 % par période —
la conclusion est écrite d'avance : **ne pas lancer la collecte du bras C dans
l'espoir d'un verdict**. La collecte garderait sa valeur descriptive (montrer
ce que produit l'architecture, mesurer ce que fait l'agent mère), mais elle ne
pourrait pas trancher B contre C, et le rapport devra le dire avant de
présenter le moindre tableau.

C'est tout l'intérêt de poser la question maintenant : elle a une réponse qui
coûte du quota, et une qui en économise.
