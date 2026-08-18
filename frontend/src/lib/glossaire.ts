/**
 * Les mots que personne ne comprend la première fois — une phrase chacun.
 *
 * **Le retour qui a déclenché ce fichier** : « c'est difficile pour un
 * débutant, des termes comme covariance ou risk parity ne sont expliqués nulle
 * part ». Il est juste, et le défaut est particulier : chaque page emploie ces
 * mots correctement, donc aucun test ne peut le voir. Un site qui a raison et
 * qu'on ne peut pas lire a tort quand même.
 *
 * ## Trois règles d'écriture, et la première est la plus dure à tenir
 *
 * **1. UNE phrase.** Pas deux, pas une phrase à point-virgule qui en cache
 * deux. Une définition qu'on doit lire deux fois ne rend pas le service d'une
 * définition : elle ajoute un deuxième obstacle au premier. Ce qui ne tient
 * pas en une phrase n'a pas sa place ici — ça a sa place dans le récit.
 *
 * **2. Ce que le mot VEUT DIRE, jamais comment il se calcule.** « Covariance :
 * l'espérance du produit des écarts à la moyenne » est exact et n'apprend rien
 * à qui pose la question. « À quel point deux actifs ont tendance à bouger
 * ensemble » est approximatif au sens du statisticien, et c'est exactement ce
 * qu'un lecteur a besoin de savoir pour lire l'écran d'à côté.
 *
 * **3. Jamais un mot du glossaire dans une définition du glossaire.** Une
 * définition qui renvoie à une autre définition est une porte qui ouvre sur
 * une porte. Vérifié par test.
 *
 * ## Pourquoi il ne contient ni Sharpe, ni turnover, ni VaR, ni le prior,
 * ## ni le nom d'une stratégie
 *
 * Parce que `DEFINITIONS` (`components/ui`) les porte déjà, dans un registre
 * plus précis — et `lib/strategies.ts` définit les neuf stratégies, risk
 * parity comprise. Deux définitions du même mot sur le même site, c'est
 * exactement ce que ce dépôt s'interdit. Les deux tables sont DISJOINTES, et
 * un test l'exige — sans quoi elles divergeraient au premier ajustement.
 *
 * Le partage n'est pas arbitraire : `DEFINITIONS` explique une grandeur qu'on
 * est en train de LIRE sur un écran, avec la réserve méthodologique qui va
 * avec ; ce fichier-ci explique un mot du VOCABULAIRE, à quelqu'un qui ne l'a
 * jamais rencontré.
 *
 * ⚠️ **Disjoint ne veut pas dire inaccessible.** Le retour du 2026-08-11
 * demandait que `Sharpe`, `prior` et `risk parity` soient explicables au même
 * marqueur que les autres. Les RECOPIER ici aurait rouvert la divergence que
 * la disjonction ferme ; c'est donc `Terme` qui va les CHERCHER dans leur
 * table d'origine (`EMPRUNTS`, dans `components/ui`). Un mot, une phrase, où
 * qu'elle vive.
 *
 * ## Ce fichier n'est pas de la documentation
 *
 * Il n'existe aucune page « glossaire » à parcourir. Ces phrases apparaissent
 * SOUS le terme, au moment où il est employé, et nulle part ailleurs — c'est
 * de l'UX de produit, pas un lexique en annexe. Le composant qui les affiche
 * est `Terme` (`components/ui`), et il pointe toujours ici : une définition
 * recopiée dans un composant est une définition qui divergera.
 */
export const GLOSSAIRE = {
  covariance:
    "How much two assets tend to move together — the thing that makes a portfolio less risky than the sum of its parts.",
  correlation:
    "Whether two assets move together, on a −1 to +1 scale: +1 means they rise and fall in lockstep, 0 means they ignore each other.",
  volatility:
    "How much an asset's price swings around — high volatility means large moves in both directions, not just downward.",
  drawdown:
    "The largest fall from a previous high — how far down you would have been at the worst moment, before any recovery.",
  "black-litterman":
    "A method that starts from what the market itself already implies, then nudges it with opinions — the stronger the opinion, the bigger the nudge.",
  posterior:
    "The result after the opinions have been folded into the starting point — what the model believes once everything is combined.",
  confidence:
    "How strongly a view is trusted, measured here from how much the model's repeated answers agree with each other.",
  // ⚠️ `diversification` et `hedge` ont été écrits puis RETIRÉS le 2026-08-11.
  // La demande les listait, et la mesure a tranché : aucun des deux mots
  // n'apparaît sur une seule page du site. Une définition sans site d'emploi
  // n'est pas une aide, c'est de la documentation — exactement ce que
  // l'en-tête de ce fichier dit ne pas être. Le jour où l'un des deux est
  // écrit à l'écran, il reviendra ici avec son emploi.
  "expected-return":
    "What an asset is assumed to earn over the period ahead — an assumption the model works with, never a promise it makes to you.",
  "ai-view":
    "A number one agent writes about one asset: how far it thinks that asset moves over the next 30 days, and how sure it is of that.",
  allocation:
    "The answer this whole system exists to produce: what share of your money goes into each asset.",
} as const;

export type CleGlossaire = keyof typeof GLOSSAIRE;

/**
 * « Why does it matter? » — la seconde ligne, et elle est OPTIONNELLE.
 *
 * **Pourquoi une table à part plutôt qu'un second champ.** La règle n°1 du
 * fichier est *une* phrase par mot, et elle est vérifiée par test. Ajouter un
 * champ à chaque entrée aurait transformé cette règle en « une phrase, plus
 * une autre », c'est-à-dire l'aurait supprimée. Séparées, les deux tables
 * gardent chacune sa discipline : `GLOSSAIRE` dit CE QUE le mot veut dire,
 * `IMPORTANCE` dit pourquoi le lecteur devrait s'en soucier ICI — et le
 * second n'existe que là où la réponse n'est pas déjà évidente.
 *
 * Le test de la phrase unique s'applique aux DEUX : une justification de trois
 * lignes sous une définition d'une ligne serait exactement le pavé que ce
 * fichier existe pour éviter.
 *
 * ⚠️ Ces phrases parlent de CE PROJET, pas de la finance en général. « La
 * covariance sert à éviter de concentrer le risque sur des actifs qui tombent
 * ensemble » est vrai ici parce que Black-Litterman en tient compte ; l'écrire
 * pour un système qui ne le ferait pas serait une affirmation gratuite.
 */
export const IMPORTANCE: Partial<Record<CleGlossaire, string>> = {
  covariance:
    "It is what keeps the portfolio from piling risk into holdings that tend to fall on the same day.",
  correlation:
    "Two holdings that always move together protect you from nothing, however different their names look.",
  volatility:
    "It sets how much weight an asset can reasonably carry — the calmer it has been, the larger the share the model is willing to give it.",
  drawdown:
    "It is the number that decides whether you would actually have held on, which no average return can tell you.",
  "black-litterman":
    "It is the step that turns opinions into weights, and it is pure mathematics — no AI takes part in it.",
  posterior:
    "It is what the portfolio is actually built from, so the gap between it and the starting point shows exactly how much the opinions moved.",
  confidence:
    "A weak view barely shifts the portfolio and a strong one shifts it a lot, so this number decides how much say the AI gets.",
  "ai-view":
    "It is the only thing the AI contributes — everything after it is arithmetic.",
  allocation:
    "No order is ever placed from it: this is a research output you read, not a trade you make.",
};

/**
 * Où chaque mot est RÉELLEMENT employé.
 *
 * ⚠️ La palette ⌘K envoyait les dix mots sur `/backtest`, alors que **huit
 * n'y figurent pas** : on cherchait « covariance », on atterrissait sur une
 * page qui ne l'écrit nulle part, et l'on en concluait que la recherche ne
 * marche pas. Une destination fausse est pire qu'une absence de lien —
 * l'absence n'a jamais fait perdre de temps à personne.
 *
 * La page est portée par la DONNÉE, à côté de la définition : deux tables
 * côte à côte ne peuvent pas dériver sans qu'on le voie en les lisant.
 *
 * ⚠️ Chaque entrée est vérifiée par test contre un `<Terme cle="…">`
 * réellement rendu sur cette route. Un mot employé à plusieurs endroits
 * pointe vers celui où il est le plus CHEZ LUI — pas vers le premier trouvé.
 */
export const PAGE_DU_MOT: Record<keyof typeof GLOSSAIRE, string> = {
  covariance: "/markets",
  correlation: "/markets",
  volatility: "/markets",
  drawdown: "/backtest",
  "black-litterman": "/",
  posterior: "/dashboard",
  confidence: "/ai-lab",
  "expected-return": "/markets",
  "ai-view": "/ai-lab",
  allocation: "/",
};
