# Préenregistrement — Ablation multi-agents (bras A/B/C/D)

**Posé le 2026-08-03, pendant la collecte du bras C, donc AVANT tout résultat.**

Écrire la prédiction maintenant est le seul moyen de ne pas raconter après
coup une histoire qui s'ajuste au résultat. Une fois les chiffres connus,
n'importe quelle issue paraît avoir été attendue — y compris à celui qui
l'écrit.

---

## La question

Une architecture multi-agents apporte-t-elle un gain **mesurable** sur un
analyste unique bien échantillonné, une fois les coûts de transaction pris en
compte ? Et à l'intérieur de cette architecture, l'agent mère apporte-t-il
quelque chose qu'une simple lecture des spécialistes ne donnerait pas ?

## Le protocole, figé

Quatre bras, **les mêmes 31 dates**, la même comptabilité, le même optimiseur.

| Bras | Production des vues |
|---|---|
| A | vues naïves (extrapolation des 30 derniers jours) |
| B | 1 analyste LLM, 10 échantillons — **la campagne publiée** |
| C | macro + 5 spécialistes + agent mère |
| D | spécialistes **sans** agent mère |

Le bras D ne coûte aucun appel de modèle : il se reconstruit depuis les
données du bras C, qui stocke les vues de chaque spécialiste avant arbitrage.

**Précision qui change la formulation.** Il y a **un seul spécialiste par
actif**. Le bras D n'est donc pas « la moyenne arithmétique des agents » mais
**court-circuiter l'agent mère** : pour chaque actif, la vue de son propre
spécialiste au lieu de la vue arbitrée.

**Point méthodologique assumé.** La confiance du bras A n'est fixée nulle part
dans le projet — les vues naïves sont déterministes, donc sans dispersion d'où
la déduire, et réutiliser celles du bras B contaminerait la baseline. Le
harnais balaie donc 0,10 → 0,90 et publie la fourchette.

## Ce qui est décidé d'avance

- Le harnais **refuse de produire un tableau** s'il ne reproduit pas d'abord
  les chiffres publiés du bras B au flottant près.
- Une campagne partielle est **rejetée** : comparer 4 périodes à 31 parlerait
  du calendrier, pas de l'architecture.
- Le classement est lu **net de frais**, au barème du projet (0,15 % tout
  compris), et accompagné du bootstrap.
- **Aucun paramètre ne sera ajusté après avoir vu les résultats.** Si le
  tableau déçoit, il sera publié tel quel.

## ⚠️ Ce que ce dispositif ne peut PAS trancher — chiffré avant les résultats

**Ajouté le 2026-08-03 après une relecture adverse, et c'est le point le plus
important de cette fiche.**

Sur 31 périodes, l'effet minimal détectable à 80 % de puissance
(α = 5 % bilatéral, différence appariée en log-rendements) vaut :

| Paire de référence | Écart-type de la différence | Seuil détectable | ≈ par an |
|---|---|---|---|
| `ia` vs `btc_hold` (expositions dissemblables) | 3,87 %/période | **1,95 %/période** | +26,5 % |
| `ia` vs `ia_partial` (**mêmes vues**, seul λ diffère) | 2,13 %/période | **1,07 %/période** | +13,8 % |

La seconde ligne est la bonne référence : les bras B, C et D partagent leur
prior, leur covariance et une grande partie de leurs vues. **Le seuil réaliste
est donc d'environ 1,1 % par période, soit près de +14 % par an composé.**

Or l'écart réellement observé entre l'IA et BTC vaut **0,079 % par période** —
treize fois moins.

> **Conséquence, écrite ici avant de disposer du moindre résultat : les duels
> A/B/C/D renverront « indistinguables ». Ce sera une propriété de la taille
> d'échantillon, pas une information sur l'architecture.**

Un non-rejet ne sera donc **pas** une preuve d'absence d'effet. Le rapport
publiera estimation, intervalle de confiance et seuil détectable **ensemble**,
jamais un verdict binaire.

Un lecteur critique ne peut pas reprocher un résultat nul préenregistré. Il
peut détruire un résultat nul découvert après coup.

## Deux comparaisons confirmatoires, et deux seulement

Quatre bras font six paires ; en brut et en net, douze duels ; avec les cinq
variantes du bras A, jusqu'à vingt-huit. À 5 %, la probabilité d'au moins un
faux positif dépasse **75 %**. Publier tous les duels au même rang
fabriquerait mécaniquement un « résultat ».

Sont donc déclarées **confirmatoires**, en rendement **net**, avant toute
collecte :

1. **C contre B'** — l'architecture multi-agents apporte-t-elle quelque chose
   à un analyste unique bien échantillonné ?
2. **C contre D** — l'agent mère apporte-t-il quelque chose au simple
   court-circuitage des spécialistes ?

Tout le reste est **exploratoire**, et sera étiqueté comme tel dans le rapport
comme dans le JSON. Correction de Holm sur les deux confirmatoires uniquement.

## Le bras B', et le plancher de bruit

Faille trouvée en relecture, dans mon propre harnais : **les quatre bras ne
passaient pas par le même chemin**. A, C et D sont rejoués par l'optimiseur
avec les entrées stockées du bras C ; B entrait par ses poids déjà calculés,
produits en son temps avec SA covariance et SES capitalisations — dont
`backtest_progress.json` ne garde aucune trace. Un écart C − B mélangeait donc
l'effet de l'architecture et celui du millésime des entrées de marché.

Le bras **B'** rejoue les vues et confiances stockées du bras B par le chemin
exact des autres. Il donne le **plancher de bruit du dispositif** : à vues
identiques, l'écart entre B et B' est celui que l'instrument fabrique tout
seul.

**Règle de lecture fixée d'avance : aucun écart inter-bras inférieur à ce
plancher ne sera interprété comme un effet d'architecture.**

## Un confondant qui pousse vers la prédiction

`backend/agents/graph.py` retombe sur les vues des spécialistes telles quelles si
l'agent mère échoue — quota, format, 429 — en marquant
`source = "specialiste (agent mère indisponible)"`. La collecte accepte la
période sans regarder ce champ.

**Sur ces couples actif-période, le bras C EST le bras D.** Les compter comme
de l'arbitrage contracte l'écart mesuré vers zéro, c'est-à-dire exactement
vers ce que cette fiche prédit. Un confondant qui va dans le sens attendu est
le plus dangereux de tous : on ne le cherche pas, parce que le résultat paraît
normal.

Décision prise **maintenant**, avant les résultats : ces couples sont
**comptés et publiés**, et **exclus du profil de l'agent mère**. S'ils
dépassent 10 % des couples, les deux comparaisons confirmatoires seront
menées avec et sans eux, et les deux versions publiées.

## La prédiction

> Compte tenu de la direction correcte à 47,1 % du bras B et de la
> non-informativité démontrée de la confiance, **il est peu probable que le
> bras multi-agents produise un écart statistiquement distinguable** du bras
> B. Le bootstrap dira très probablement « indistinguables » — comme il l'a
> déjà dit des quatre duels testés.
>
> Sur le bras D contre le bras C : l'agent mère ne peut qu'**atténuer** (le
> code le lui impose). Je m'attends donc à ce que le bras D soit **plus
> concentré et plus actif** que le bras C, avec un turnover supérieur, et à ce
> que l'écart de rendement net entre les deux reste faible.
>
> Le gain attendu de l'architecture est ailleurs : traçabilité, auditabilité,
> explication — pas performance.

## Ce qui confirmerait, ce qui réfuterait

| Issue | Lecture |
|---|---|
| C ≈ B, bootstrap indistinguable | **Prédiction confirmée.** Conclusion : « le multi-agent apporte de la lisibilité, pas du rendement » — défendable *parce qu'annoncée d'avance*. |
| C nettement > B, IC 95 % excluant zéro | **Prédiction réfutée**, et c'est le résultat le plus intéressant possible. Il faudra alors chercher *par quel mécanisme* : meilleure direction ? meilleure amplitude ? meilleure diversification des erreurs ? |
| C nettement < B | La décomposition en spécialistes **dégrade**. Piste : la perte du contexte inter-actifs qu'un appel unique conserve. |
| D ≈ C | L'agent mère n'apporte rien de mesurable. Son intérêt devient purement explicatif. |
| D ≠ C de façon marquée | L'atténuation a un effet réel sur la performance, dans un sens ou dans l'autre — à documenter précisément. |

## Un confondant repéré en cours de collecte — à écrire avant les résultats

**Constaté sur les 8 premières périodes du bras C, le 2026-08-03.** Ce n'est
pas une lecture des résultats : la campagne n'est pas évaluée, et aucun
rendement n'a été calculé. C'est une observation sur les *entrées*.

L'agent mère **abaisse systématiquement les confiances**. Les spécialistes
rendent 0,80 à 0,97 ; après arbitrage, les confiances appliquées tombent à
0,50-0,90. Variation médiane observée : **−0,14**.

Conséquence directe, et elle limite ce que la comparaison C contre B peut
établir : les deux bras ne diffèrent pas seulement par leur architecture, ils
**opèrent dans des régimes de confiance différents**. Or la confiance décide
de l'arbitrage prior/vue dans Black-Litterman. Un écart de performance entre
C et B pourrait donc venir du niveau de confiance plutôt que de la
décomposition en agents.

Ce n'est pas un défaut du protocole : l'abaissement de confiance **fait partie
du traitement**, il est produit par l'architecture testée. Mais il faut le
dire, et il faut le mesurer :

- **C contre B** mesure l'effet total de l'architecture, régime de confiance
  compris. C'est légitime, à condition de ne pas l'appeler « effet de la
  décomposition en agents ».
- **D contre C** isole exactement l'agent mère, puisque le bras D restaure les
  vues *et* les confiances des spécialistes. C'est la comparaison propre.
- Le **profil de l'agent mère** (`profil_agent_mere` dans le harnais) chiffre
  l'atténuation et l'abaissement de confiance, pour que la lecture repose sur
  des nombres et non sur cette observation à l'œil.

## Une seconde observation, plus dérangeante

Les vues arbitrées par l'agent mère tombent presque toujours sur un
**demi-point** : +2,00 ; −1,00 ; +5,00 ; +2,50. Celles des spécialistes sont
quelconques : +2,67 ; −1,67 ; +5,17 ; +3,83. Sur les 8 premières périodes,
**13 vues sur 14 étaient rondes côté agent mère contre 2 sur 14 côté
spécialistes**.

Si le motif tient sur 31 périodes, l'agent mère ressemble moins à un
arbitrage qu'à un **opérateur de shrinkage** : arrondir vers un nombre rond,
rétrécir vers zéro, baisser la confiance. Ce serait une conclusion forte — et
une réponse directe à la question « si l'agent mère ne peut qu'atténuer,
apporte-t-il réellement une information ? ».

**Prédiction supplémentaire, posée maintenant** : la part des vues arbitrées
tombant sur un demi-point restera au-dessus de 70 % sur les 31 périodes, très
au-dessus de celle des spécialistes. Si c'est faux, cette observation n'était
qu'un artefact des premières périodes, et il faudra l'écrire aussi.

## Ce que cette expérience ne pourra PAS dire

- Rien sur une autre fenêtre historique : 31 périodes, un seul chemin de prix.
- Rien sur un autre modèle : Llama 3.1 8B est imposé par la règle anti-fuite.
- Rien sur une architecture multi-agents *en général* — seulement sur **celle
  du projet**, avec ses 5 spécialistes, son agent mère borné et ses
  3 échantillons par actif.

## Coût d'ingénierie, à consigner comme résultat

La chaîne multi-agents a exigé trois correctifs que le bras A n'a jamais
demandés, chacun découvert en production :

1. **sérialisation par fournisseur** — 5 agents en parallèle font sauter la
   limite en tokens/minute de Groq ;
2. **repli en mode JSON** — le modèle échoue à produire un appel de fonction
   valide quand le schéma contient de la prose française ;
3. **exemple d'instance dans le prompt** — donner le JSON Schema brut fait
   recopier la spécification au lieu de la remplir.

Ce coût est invisible tant qu'on ne l'a pas payé, et il alimente directement
la conclusion attendue : l'architecture coûte de la robustesse d'ingénierie.

---

[[ce-que-le-backtest-teste-vraiment]] [[robustesse-statistique]]
