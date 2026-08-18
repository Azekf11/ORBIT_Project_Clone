# La puissance du plan — ce que 31 périodes permettent de voir

Expérience 13, menée le 2026-08-04, **préenregistrée le même jour avant
d'écrire le script**. Script : `backend/power_analysis.py`. Sortie :
`power_analysis.json`.

---

## Le résultat, en une phrase

**Sur les 36 duels entre les 9 stratégies publiées, aucun n'est décidable.**

Pas un seul écart observé n'atteint le seuil que 31 périodes permettent de
distinguer du hasard — y compris celui dont l'écart cumulé saute aux yeux :

| Duel | Écart observé / période | Seuil de détection | Décidable |
|---|---|---|:--:|
| BTC achat-conservation vs Momentum 30 j | 2,44 % | 7,34 % | non |
| IA vs BTC achat-conservation *(le duel publié)* | 0,079 % | 1,95 % | non |
| IA vs IA rebalancement partiel | 0,052 % | 1,19 % | non |

Ce n'est pas un défaut du calcul. C'est la conséquence arithmétique de 31
périodes et de la volatilité de ce marché.

## La conséquence pour la rédaction, et elle est stricte

Deux phrases se ressemblent et disent des choses opposées :

| Formulation | Statut |
|---|---|
| « Le dispositif ne pouvait pas détecter un effet de cette taille. » | **Défendable.** Décrit le plan expérimental. |
| « Aucun effet n'a été trouvé. » | **Non défendable.** Prétend décrire le monde. |

Le bootstrap disait déjà que l'écart IA / BTC n'est pas distinguable du hasard
(P = 50,6 %). La puissance ajoute la moitié qui manquait : **cette conclusion
était garantie d'avance.** Il aurait fallu un effet vingt-cinq fois plus grand
pour que le dispositif puisse le voir.

C'est plus exigeant que le résultat précédent, et plus solide : un lecteur
critique ne peut pas répondre « vous n'avez peut-être pas assez cherché ».

## Ce que ça décide pour la collecte du bras C

Le préenregistrement engageait la décision d'avance : au-delà de **2 % par
période**, la collecte ne devait pas être lancée dans l'espoir d'un verdict.

Mesuré : **1,19 % par période** sur le proxy à vues partagées — sous le seuil.

**La collecte peut donc trancher**, mais seulement un effet d'architecture
supérieur à 1,19 % par période, soit **+15,4 % par an composé**. C'est un
effet énorme. Autrement dit : si le multi-agents améliore réellement les vues
de 3 ou 4 % par an, l'ablation ne le verra pas, et son « indistinguable » ne
vaudra pas réfutation.

À écrire **avant** de présenter le moindre tableau d'ablation.

### Combien de périodes faudrait-il ?

Sur un duel à vues partagées :

| Effet à détecter / période | ≈ par an | Périodes requises |
|---|---|---|
| 0,5 % | +6,3 % | **175** |
| 1,0 % | +12,9 % | **44** |
| 2,0 % | +27,1 % | **11** |
| 5,0 % | +81,8 % | **2** |

On en a 31. L'ablation est donc **à la limite de sa puissance** : ni
clairement suffisante, ni absurde.

## La méthode

- Échelle : **log-rendements nets de frais**, par période de 30 jours.
  `period_details` ne stocke pas les rendements bruts période par période :
  aucun chiffre de cette analyse n'est un résultat brut.
- `MDE = 2,80 × écart-type(différence appariée) / √n`, avec 2,80 = z₀,₉₇₅ +
  z₀,₈₀ (α = 5 % bilatéral, puissance 80 %).
- **Correction d'autocorrélation.** Le test apparié suppose les périodes
  indépendantes ; en crypto la volatilité s'agglutine. On estime ρ₁ et on en
  déduit `n_eff = n (1−ρ₁)/(1+ρ₁)`, plafonné à `n`. Le plafond est
  volontaire : sur 31 points un ρ₁ négatif est au moins autant du bruit
  d'estimation qu'un effet réel, et s'en servir pour s'accorder plus de
  puissance serait l'erreur inverse de celle qu'on corrige.
- **Aucune puissance a posteriori.** « Quelle puissance le test avait-il pour
  l'effet observé ? » se contente de retranscrire la p-valeur. Ce qui se
  publie est le MDE, fixé par le design et indépendant du résultat.
- **Aucun bras absent n'est simulé.** Le bras C n'existe pas ; sa dispersion
  n'est ni extrapolée ni devinée. Le chiffre de 1,19 % vient d'un **proxy**
  explicitement étiqueté — `ia` contre `ia_partial`, mêmes vues, rebalancement
  différent.

## Les prédictions, et ce qu'elles ont donné

Le préenregistrement posait cinq prédictions. **Trois sont réfutées.**

| № | Prédiction | Mesuré | Verdict |
|---|---|---|---|
| a | MDE du duel publié ≫ écart observé, rapport « de plusieurs centaines » | rapport **×25**, MDE 1,95 % | **direction confirmée, ampleur fausse** |
| b | MDE à vues partagées entre 0,3 % et 0,8 % | **1,19 %** | **réfutée** |
| c | Correction d'autocorrélation : +10 à +30 % | médiane **+0,2 %**, max +27 %, proxy +11 % | **réfutée** |
| d | n requis pour 1 %/période « du même ordre que 31 » | **44** | confirmée |
| e | Le « ~1,1 % » du harnais sera du bon ordre mais pas exact | mesuré **1,19 %** (1,07 % sans correction) | **réfutée — il était juste** |

### La faute que j'ai commise dans ma propre prédiction

La prédiction (a) annonçait un rapport « de plusieurs centaines » parce
qu'elle comparait l'écart **brut** publié (+0,005 % par période) au seuil
d'une série qui est **nette**. L'écart net vaut +0,079 %, quinze fois plus, et
le rapport tombe à ×25.

C'est exactement la confusion brut / net contre laquelle ce dépôt met en garde
partout ailleurs — commise ici dans le document censé se prémunir contre le
biais rétrospectif. Elle est consignée plutôt que corrigée en silence : un
préenregistrement qu'on retouche après coup ne vaut rien.

### Ce que (c) change

L'autocorrélation des différences est **négligeable** sur la plupart des duels
(médiane ρ₁ ≈ 0). Elle ne l'est pas partout — jusqu'à +27 % sur ETH contre
Markowitz — mais l'agglutination de la volatilité ne fausse pas les
comparaisons appariées autant qu'attendu. Elle se compense entre deux
stratégies exposées au même marché : c'est le marché qui s'agglutine, pas leur
écart.

C'est une bonne nouvelle pour les intervalles du bootstrap, dont
`robustesse-statistique.md` disait qu'ils étaient « plutôt optimistes ». Ils le
sont moins qu'on ne le craignait.

## Ce que cette expérience ne dit pas

- Elle ne dit **rien sur le bras C**, qui n'existe pas. Le 1,19 % est un ordre
  de grandeur obtenu sur un proxy.
- Elle ne dit pas que les stratégies se valent. Elle dit que **cet
  échantillon** ne permet pas de les départager.
- Elle ne remplace pas le bootstrap : le bootstrap mesure l'incertitude de ce
  qu'on a observé, la puissance mesure ce qu'on aurait pu observer. Les deux
  ensemble, jamais l'un pour l'autre.

---

[[robustesse-statistique]] [[ce-que-le-backtest-teste-vraiment]]
[[audit-des-parametres]]
