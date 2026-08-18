# L'agent mère, formalisé — ce que le code décide, ce que le LLM décide

Écrit le 2026-08-06 en réponse à une revue externe qui posait la bonne
question : *« l'atténuation médiane de 0,75 — est-ce appris ? calibré ? imposé
par le prompt ? une constante ? un comportement émergent ? »*

**La réponse courte : ce n'est aucun de ces paramètres. C'est une statistique
de comportement, mesurée, bornée par le code, et sans garantie de stabilité.**

Cette note existe pour qu'on ne puisse plus écrire « le facteur d'atténuation
du système vaut 0,75 » — phrase qui laisse croire à un réglage, alors qu'il
n'y a rien à régler.

---

## La transformation, exactement

Pour chaque actif *t*, à chaque période (`backend/agents/chief_agent.py`) :

```
si |vue_spécialiste(t)| < SEUIL_VUE_NULLE_PTS          (= 0,5 point)
    vue_retenue(t) = vue_spécialiste(t)                 ← l'arbitrage est IGNORÉ
    λ(t)           = 1

sinon
    λ_demandé(t)   = vue_proposée_LLM(t) / vue_spécialiste(t)
    λ(t)           = min(max(λ_demandé(t), 0), 1)       ← LE CODE PROJETTE
    vue_retenue(t) = λ(t) · vue_spécialiste(t)

dans tous les cas
    confiance_retenue(t) = min(confiance_déclarée_LLM(t),
                               confiance_mesurée_du_spécialiste(t))
```

**λ n'est jamais demandé au modèle.** Le modèle propose une *vue*, en points
de pourcentage ; λ en est le **rapport déduit**. C'est un détail
d'implémentation qui change tout à la lecture : il n'existe nulle part un
champ « atténuation » que le LLM remplirait.

## Ce que le CODE garantit — déterministe, non contournable

| Garantie | Mécanisme | Ce qu'elle interdit |
|---|---|---|
| λ ≥ 0 | projection sur [0,1] | **inverser le signe** d'une vue de spécialiste |
| λ ≤ 1 | projection sur [0,1] | **amplifier** au-delà du spécialiste |
| vue < 0,5 pt intouchable | `SEUIL_VUE_NULLE_PTS` | déplacer un actif dont le spécialiste ne dit rien |
| confiance ↓ seulement | `min(déclarée, mesurée)` | **inventer de la certitude** |

Ces quatre garanties ne dépendent d'aucune consigne de prompt. Un modèle qui
répondrait n'importe quoi les subirait quand même. **Mesuré sur la campagne du
bras C : 17 tentatives de dépassement sur 155 couples (11 %), refusées 17 fois
sur 17** — 16 amplifications et 1 inversion de signe.

## Ce que le CODE ne décide PAS

**La valeur de λ à l'intérieur de [0,1].** Elle vient du modèle, librement,
sous un prompt qui lui demande d'atténuer les vues dont il doute.

C'est la frontière exacte, et elle doit être écrite telle quelle dans le
rapport :

> *L'agent mère est borné par le code et libre à l'intérieur de ces bornes. Le
> code garantit ce qu'il ne peut PAS faire ; il ne prescrit pas ce qu'il fait.*

## La distribution mesurée de λ — bras C, 31 périodes

C'est ce qui remplace le « 0,75 » cité seul.

| Statistique | Valeur |
|---|---|
| n | **155 couples actif-période** |
| minimum | 0,000 |
| 1er quartile | 0,643 |
| **médiane** | **0,783** |
| 3e quartile | 1,000 |
| maximum | 1,000 |
| moyenne | 0,763 |
| **écart-type** | **0,259** |

| Valeur | Couples | Part |
|---|---|---|
| exactement 1,00 — *aucune atténuation* | 49 | **31,6 %** |
| exactement 0,00 — *vue annulée* | 8 | 5,2 % |
| strictement entre 0 et 1 | 98 | **63,2 %** |

**Un écart-type de 0,259 sur [0,1] interdit de parler d'un facteur.** Dans
près d'un tiers des cas, l'agent mère ne touche à rien du tout.

> ⚠️ **Deux médianes circulent, et elles ne portent pas sur le même
> ensemble.** `ablation_agents.json` rapporte **0,75 sur 134 couples** : il
> écarte les 21 couples où la vue du spécialiste est quasi nulle, pour
> lesquels λ vaut 1 par construction du code et ne mesure aucun arbitrage. La
> présente note rapporte **0,783 sur les 155**. Les deux sont justes ; citer
> l'une pour l'autre ne l'est pas.

## Ce que l'agent mère fait, en une phrase défendable

> *Sur la campagne du bras C, l'agent mère se comporte comme un opérateur de
> rétrécissement (shrinkage) non uniforme : il laisse 31,6 % des vues
> intactes, en annule 5,2 %, et réduit les autres d'un facteur médian de
> 0,78 — tout en arrondissant 82 % de ses sorties au demi-point, contre 31 %
> chez ses spécialistes.*

Et immédiatement après, la limite :

> *Ce comportement est conditionnel au modèle (Llama 3.1 8B), au prompt, et au
> contexte de marché des 31 périodes testées. Il n'est ni appris, ni calibré,
> ni garanti stable : changer le prompt le changerait.*

## Ce que ça implique pour l'ablation C − D

Le bras D court-circuite l'agent mère et perd 21 points cumulés. Il est donc
tentant d'écrire que l'agent mère « apporte » ces 21 points. **Trois raisons
de ne pas le faire**, et la troisième est la plus forte :

1. l'écart vaut +0,534 % par période pour un seuil de détection de 1,86 % —
   il n'est pas décidable ;
2. le shrinkage est **demandé par le prompt** ; C − D mesure l'effet de cette
   consigne, pas une propriété émergente de l'architecture ;
3. **un shrinkage déterministe équivalent n'a pas été testé.** Rien ne dit
   qu'un facteur fixe λ = 0,78 appliqué sans aucun LLM ne ferait pas aussi
   bien — voire mieux, en supprimant la variance de la décision.

Le point 3 est la prochaine expérience naturelle, et elle est **bon marché** :
elle se rejoue hors ligne depuis les vues stockées des spécialistes, sans un
appel de modèle. Elle doit être **préenregistrée avant d'être menée**, comme
tout le reste — et surtout pas ajoutée après coup pour « améliorer » le bras C,
ce qui transformerait l'ablation en ajustement rétrospectif.

---

## Ce qui reste une boîte noire, et il faut le dire

Cette note ferme la question « d'où vient λ ». Elle n'ouvre pas celle de
*pourquoi le modèle a proposé cette vue-là*. La traçabilité s'arrête
aujourd'hui à :

```
vue du spécialiste  ←  réponses du modèle  ←  prompt + contexte de marché
```

Les **échantillons bruts** et le **raisonnement** de chaque spécialiste sont
conservés (`vues_par_specialiste`), donc la vue est reproductible et
auditable. Ce qui n'est pas structuré, c'est le **lien entre une donnée
d'entrée précise et le chiffre sorti** : le modèle rend une prose et un
nombre, pas une liste d'éléments de preuve horodatés.

C'est la limite honnête à écrire dans le rapport, et le chantier suivant si le
temps le permet — voir la priorité « provenance » de la revue du 2026-08-06.

---

[[ablation-multi-agents]] [[systeme-multi-agents]] [[ce-que-le-backtest-teste-vraiment]]
