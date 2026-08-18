# Remonter d'un poids jusqu'à la donnée qui l'a produit

**Priorité n°1 de la revue externe**, traitée le 2026-08-13 :
*« Provenance complète des décisions IA — remonter d'un poids final jusqu'à la
donnée horodatée qui l'a produit. »*

Rejouable : `python3 -m backend.provenance --date 2024-01-01 --actif BTC-USD`
et `--couverture`. Hors ligne, zéro appel de modèle.

---

> ### ✅ MISE À JOUR DU MÊME JOUR — l'amont est RECONSTRUCTIBLE
>
> Cette note conclut que les entrées des agents ne sont pas conservées. C'est
> exact, et c'était **incomplet** : l'[audit des sources](audit-des-sources.md)
> a montré qu'elles se **reconstruisent**, et que la reconstruction se
> **prouve** en reproduisant la covariance stockée — **31/31 périodes**.
>
> Le chiffre « 439 nombres cités sur 450 non reproductibles » reste vrai **du
> DOSSIER SEUL**. Depuis les **sources reconstruites**, il tombe à 79 : **371
> sur 450 (82,4 %) sont retrouvés** dans les entrées de l'agent. Lire les deux
> notes ensemble ; celle-ci mesure ce que le fichier contient, l'autre ce que
> le monde permet de retrouver.

## La réponse, en une ligne

**L'aval est parfait, l'amont n'est pas stocké.** La chaîne se reproduit au
bit près depuis les vues jusqu'au poids ; elle s'arrête net aux **entrées**
des agents — qui sont toutefois reconstructibles depuis les sources, voir
l'encadré ci-dessus.

| | Couverture |
|---|---|
| Aval rejoué, écart maximal aux poids stockés | **0,00e+00** — exact, 31 périodes |
| Couples avec les échantillons bruts du modèle | **155 / 155** |
| Couples avec le raisonnement de l'agent | **155 / 155** |
| Couples avec les **entrées** de l'agent | **0 / 155** ← le trou |
| Couples avec les **prix horodatés** | **0 / 155** ← le trou |

## La chaîne de possession, maillon par maillon

Exemple réel — BTC au 2024-01-01, poids final **0,070800** :

| | Maillon | État | Valeur |
|---|---|---|---|
| 1 | Poids final | ✓ stocké | 0,070800 |
| 2 | Rendement posterior | ✓ stocké | +0,017893 |
| 3 | Prior d'équilibre | ✓ stocké | +0,047834 (δ = 2,5, cap 6,121e11) |
| 4 | Covariance | ✓ stocké | σ = 0,177302 à l'horizon 30 j |
| 5 | Vue retenue | ✓ stocké | +0,016670 · confiance 0,9700 |
| 6 | Vue du spécialiste | ✓ stocké | 1,667 pts · dispersion 0,577 · atténuation 1,0 |
| 7 | Échantillons bruts | ✓ stocké | `[1.0, 2.0, 2.0]`, 3 appels, llama-3.1-8b |
| 8 | **Entrées de l'agent** | ✗ **PERDU** | indicateurs, note macro |
| 9 | **Prix horodatés** | ✗ **PERDU** | Binance/Kraken à la date |

Les maillons 1 à 7 se rejouent sans réseau. Les maillons 8 et 9 n'ont jamais
été écrits.

## Le trou, mesuré par les agents eux-mêmes

C'est la partie la plus parlante, et elle ne demande aucune interprétation :
on extrait les nombres que l'agent cite **dans son propre raisonnement**, et
on regarde lesquels figurent au dossier.

> *« Le rendement total attendu de BTC-USD sur les 30 prochains jours est de
> **2 %** en raison de la tendance à la hausse observée sur les 30 derniers
> jours (**+11,99 %**) et la volatilité annualisée relativement élevée de
> **38,89 %** […] »*

| Nombre cité | Au dossier ? |
|---|---|
| **2 %** | ✓ oui — c'est l'un de ses trois échantillons `[1, 2, 2]` |
| **+11,99 %** | ✗ non — performance à 30 jours, une ENTRÉE |
| **38,89 %** | ✗ non — volatilité annualisée, une ENTRÉE |

Sur toute la campagne : **450 nombres cités, 439 non reproductibles depuis le
dossier — 97,6 %.**

⚠️ **Ce constat ne dit PAS qu'un nombre est faux.** Le dossier contient une
volatilité, mais ce n'est pas la même : ramenée à l'échelle annuelle elle vaut
**61,84 %** quand l'agent cite 38,89 %. Deux **estimateurs** coexistent — brut
×√365 sur la fenêtre de l'agent, Ledoit-Wolf à l'horizon pour le modèle — et
seul celui du modèle est conservé. Le traceur dit seulement : *cette valeur
n'est pas vérifiable*. C'est exactement le trou de provenance, et c'est déjà
beaucoup.

## Pourquoi c'est une vraie limite, et pas une coquetterie

Trois conséquences concrètes, à écrire dans le rapport :

1. **Une affirmation d'agent n'est pas auditable.** Si un spécialiste
   justifiait sa vue par une donnée erronée, rien dans le dossier ne
   permettrait de le montrer. La chaîne prouve *quel* nombre est entré dans le
   modèle, jamais *pourquoi* l'agent l'a produit.
2. **Une réfutation partielle est impossible.** On ne peut pas demander
   « qu'aurait dit l'agent avec la bonne volatilité ? » — l'entrée n'existe
   plus, et la reposer exigerait un nouvel appel de modèle, donc un autre
   modèle, donc une autre expérience.
3. **Le principe n°2 est tenu par le CODE, pas par la trace.** L'anti-fuite du
   futur est appliquée par `ProviderPolicy` à la sélection du fournisseur. Le
   dossier ne permet pas de vérifier *après coup* que l'agent n'a vu que du
   passé — il faut faire confiance au code, et c'est justement ce qu'une
   provenance complète éviterait.

## Ce qu'il faudrait stocker pour fermer le trou

Spécification concrète, **non implémentée** — la fermer exige une nouvelle
campagne, donc plusieurs jours de quota, et modifier le chemin de collecte la
veille d'une dépense est précisément ce que ce dépôt s'interdit.

| À ajouter par période | Volume estimé | Ce que ça débloque |
|---|---|---|
| Les **indicateurs** passés à chaque agent (perf 7/30/90 j, volatilité, drawdown, position dans la fenêtre) | ~30 flottants | maillon 8 — l'audit des affirmations d'agent |
| Le **texte macro exact** reçu (titres RSS, phrases FRED et Fear & Greed) | ~1 Ko | maillon 8 — et la vérification anti-fuite *a posteriori* |
| La **fenêtre de prix** utilisée (5 séries × 181 jours) | ~905 flottants, ~15 Ko | maillon 9 — tout se recalcule alors hors ligne |

Coût total : de l'ordre de **20 Ko par période**, soit ~600 Ko pour 31
périodes. À comparer aux 105 Ko du fichier actuel — c'est un facteur 6, pour
une propriété que le projet met en avant.

> **La règle du dépôt s'applique ici mot pour mot** : *« quelle question
> voudrai-je poser dans deux mois, et ce fichier y répondra-t-il sans
> réseau ? »* Pour les vues, la réponse est oui. Pour les entrées d'agent,
> elle est non — et c'est la troisième fois que ce piège se présente, après
> les confiances absentes de la v1 et la covariance absente du bras B.

## Ce que ce module ne fait PAS

- Il **ne recalcule pas** les indicateurs : sans les prix, c'est impossible,
  et les reconstituer depuis des prix téléchargés aujourd'hui donnerait des
  valeurs *actuelles* pour une période passée — une fuite du futur déguisée en
  vérification.
- Il **ne juge pas** la qualité d'un raisonnement. Il mesure ce qui est
  vérifiable, pas ce qui est vrai.
- Il **ne couvre que le bras C**. Le bras B publié ne stocke aucune donnée de
  marché ; sa provenance s'arrête un maillon plus haut encore.
