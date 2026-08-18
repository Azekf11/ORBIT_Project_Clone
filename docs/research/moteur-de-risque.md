---
name: moteur-de-risque
description: "risk.py et risk_guard.py — VaR/CVaR, stress dérivé des bêtas, et bornes déterministes appliquées après l'optimiseur que rien ne peut contourner"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Créés le 2026-08-03.** Le projet mesurait la performance — rendement,
Sharpe, drawdown *réalisé* — mais jamais le risque *a priori* d'une
allocation proposée. Pour un outil qui recommande un portefeuille, c'était
une lacune de fond : on disait ce qu'une stratégie avait rapporté, jamais ce
qu'elle pouvait coûter.

Deux modules, aucun appel de modèle, aucun accès réseau (ils reçoivent une
matrice de prix, ils ne vont jamais la chercher — c'est ce qui les rend
testables hors ligne et identiques en backtest et en direct).

## `backend/risk.py` — mesurer

**Pertes de queue.** VaR et CVaR historiques, aux niveaux 95 % et 99 %. La
CVaR est la mesure mise en avant : elle regarde toute la queue au lieu de son
seul bord, et elle est sous-additive — diversifier ne peut pas l'augmenter,
ce que la VaR ne garantit pas. La propriété est vérifiée par un test.

Trois précautions qui font la différence entre une mesure et un chiffre :

1. **La VaR gaussienne est calculée mais jamais utilisée.** Elle sert de
   repoussoir : quand elle annonce nettement moins que l'historique, c'est
   la démonstration chiffrée qu'un modèle normal sous-estime ce portefeuille.
2. **La mise à l'échelle en √h est signalée comme optimiste.** Elle suppose
   des rendements indépendants et de variance constante ; le crypto viole les
   deux. Une VaR mesurée directement sur fenêtres glissantes de 30 jours est
   fournie en contrôle, et un avertissement se déclenche automatiquement
   quand elle dépasse le √h.
3. **Deux conventions de rebalancement.** `constant` (poids maintenus, la
   convention standard pour le risque d'une allocation) et `periodic` (remise
   à la cible tous les 30 jours, ce que fait réellement le produit). L'écart
   entre les deux chiffre ce que la dérive ajoute.

> **Piège écarté, et il était sérieux.** Mesurer la dérive depuis le premier
> jour de la fenêtre sans jamais remettre les poids à leur cible ne décrit pas
> le produit mais un achat-conservation. Sur un an, un tel portefeuille finit
> dominé par ce qui a le plus monté — ou réfugié dans le stablecoin après une
> baisse — et la volatilité mesurée parle de la dérive, plus de l'allocation.
> La première version faisait cette erreur : 56,9 % contre 36,9 % sur les
> mêmes données. Après correction : 56,9 % contre 55,7 %, ce qui est la vraie
> réponse.

**Structure.** Corrélations, concentration (Herfindahl et nombre effectif
d'actifs), bêta au marché. En crypto c'est souvent là qu'est le vrai risque :
cinq lignes qui corrèlent à 0,9 ne diversifient rien, et le nombre effectif
le dit sans effort — « tu détiens l'équivalent de 1,5 actif ». La paire la
plus corrélée est cherchée **entre actifs risqués uniquement** : le
stablecoin décorrèle mécaniquement et masquerait le défaut réel.

**Stress tests.** Quatre scénarios, et le choix de leur construction compte
plus que leurs chiffres :

- **Pire fenêtre de 30 jours réellement observée.** Le scénario le plus
  défendable de tous : il s'est produit, et il conserve la structure de
  corrélation du moment, ce qu'aucun choc paramétrique ne reproduit.
- **BTC −30 % et −50 %, propagés par les bêtas historiques.** Inventer
  « ETH −40 %, SOL −55 % » serait arbitraire ; mesurer la sensibilité de
  chaque actif à BTC rend le scénario discutable sur ses hypothèses plutôt
  que sur ses chiffres. Réserve affichée : les bêtas montent en crise, donc
  le scénario est optimiste.
- **Décrochage d'USDT.** Tous les autres scénarios traitent le stablecoin
  comme un refuge. C'est le seul qui teste le risque propre au refuge, et
  aucun rapport de risque crypto sérieux ne devrait l'omettre.

Le bêta du stablecoin est **forcé à zéro** dans les scénarios construits : son
bêta mesuré est du bruit, et le laisser bouger dans un krach n'aurait pas de
sens. Le scénario historique, lui, rapporte le mouvement réel d'USDT — le
falsifier serait falsifier une observation.

## `backend/risk_guard.py` — contraindre

Le principe n°4 du projet (« l'IA n'alloue pas ») protège du LLM **en amont**
de l'optimiseur. Il ne protégeait de rien en aval : avec des vues extrêmes,
Black-Litterman sort volontiers un portefeuille à 90 % sur un actif, et rien
ne s'y opposait.

Le garde-fou se place après l'optimiseur, il est déterministe, il ne demande
son avis à personne. Deux usages séparés : `evaluate()` constate sans rien
toucher, `enforce()` corrige **en journalisant chaque geste avec sa raison**.
Une correction non tracée serait pire que pas de correction : on ne saurait
plus si un poids vient du modèle ou du garde-fou.

Trois profils, qui serviront directement au futur profil utilisateur — c'est
là, et nulle part ailleurs, que « quel est ton appétit au risque » se traduit
en contraintes chiffrées :

| | prudent | modéré | offensif |
|---|---|---|---|
| Poids max par actif **risqué** | 35 % | 45 % | 60 % |
| Refuge min / max | 20 % / 50 % | 0 % / 30 % | 0 % / 20 % |
| Volatilité annualisée max | 40 % | 65 % | 90 % |
| Perte max en scénario | 35 % | — | 65 % |
| Actifs effectifs min | 2,5 | 2,0 | 1,5 |

**Trois décisions de conception qui ont demandé une correction :**

1. **Le plafond par actif ne s'applique pas au refuge.** Première version :
   il s'appliquait à tout, si bien qu'un profil prudent plafonné à 35 % par
   ligne ne pouvait pas détenir les 50 % de stablecoin qui le rendent
   prudent. Les deux bornes sont de nature différente — l'une limite une
   conviction, l'autre borne un retrait du marché.
2. **Le remplissage doit respecter le plafond du refuge.** Première version :
   l'excédent raboté sur BTC était redistribué au prorata sur toutes les
   lignes, refuge compris, qui dépassait alors sa propre limite. Le garde-fou
   fabriquait la violation qu'il devait empêcher.
3. **Exiger 50 % de refuge ET trois actifs indépendants est contradictoire.**
   Une grosse poche de refuge concentre mécaniquement le portefeuille sur une
   ligne. Le profil prudent demande 2,5 actifs effectifs, pas 3 — une borne
   infaisable ne protège de rien, elle produit une alarme permanente.

**La tension est assumée, pas masquée.** Réduire la volatilité passe par le
refuge, mais le refuge est plafonné. Quand les deux contraintes deviennent
incompatibles sur un marché donné, `enforce()` applique le transfert maximal
possible et **déclare le reste non résolu**, avec les deux chiffres. Il ne
choisit pas en silence laquelle sacrifier : c'est à l'utilisateur de relever
soit le plafond de risque, soit celui du refuge.

**Propriété testée qui garantit tout le reste : l'idempotence.** Corriger une
allocation déjà corrigée ne change plus rien. C'est la définition d'une
projection sur l'ensemble admissible, et c'est ce qui permet d'appliquer le
garde-fou à plusieurs endroits du pipeline sans obtenir deux portefeuilles
différents.

## Limite à connaître

Le moteur n'a **pas encore été exercé sur de vraies données de marché** : il
a été développé dans un environnement dont la politique réseau bloque Binance
et Kraken. Les tests portent sur des séries construites dont la réponse est
connue analytiquement — ce qui teste le code, pas l'historique — et
`GET /api/risk?profil=...` fera le premier calcul réel dès qu'il tournera sur
une machine ayant accès aux sources.

[[systeme-multi-agents]] [[architecture-produit-stage26]]
