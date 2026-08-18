/**
 * Le nom ANGLAIS de chaque stratégie comparée.
 *
 * **Pourquoi cette table existe, et pourquoi elle ne pouvait pas être évitée.**
 * Les libellés viennent de `backtest_results.json`, qui porte
 * `strategy_labels` en français — « Équipondéré », « BTC achat-conservation ».
 * Ce fichier est **gelé par principe** (principe n°5) et `test_resultats_publies`
 * le compare octet par octet : le traduire à la source réécrirait la campagne
 * publiée pour une raison d'affichage, ce qui est exactement ce que le gel
 * interdit. La traduction vit donc du côté qui AFFICHE.
 *
 * ⚠️ **Le repli est le libellé du JSON, pas la clé.** Une stratégie ajoutée
 * plus tard côté Python s'afficherait alors en français — visible, corrigible —
 * là où un repli sur la clé afficherait `sixty_forty` en pleine page sans que
 * personne comprenne d'où ça sort. Un test épingle la couverture des neuf
 * stratégies publiées.
 */
const LIBELLES_ANGLAIS: Record<string, string> = {
  ia: "AI (Black-Litterman + LLM)",
  ia_partial: "AI — partial rebalancing",
  equal_weight: "Equal weight",
  markowitz: "Markowitz mean-variance",
  risk_parity: "Risk parity (ERC)",
  btc_hold: "BTC buy-and-hold",
  eth_hold: "ETH buy-and-hold",
  sixty_forty: "60/40 crypto-stable",
  momentum: "30-day momentum",
};

/**
 * Traduit une clé de stratégie, en se rabattant sur le libellé publié.
 *
 * `libellePublie` est ce que le JSON porte pour cette clé ; il sert de dernier
 * recours pour qu'une stratégie inconnue reste NOMMÉE plutôt qu'affichée sous
 * son identifiant technique.
 */
export function nomStrategie(cle: string, libellePublie?: string): string {
  return LIBELLES_ANGLAIS[cle] ?? libellePublie ?? cle;
}

/**
 * Ce que fait chaque stratégie, en une phrase — écrite depuis l'IMPLÉMENTATION.
 *
 * Ajouté le 2026-08-10 : le tableau comparatif alignait neuf noms qu'un
 * lecteur non quantitatif ne pouvait pas départager. « Risk parity » ne dit
 * rien à qui ne connaît pas la finance quantitative ; « chaque actif
 * contribue autant au risque total » se comprend en cinq secondes.
 *
 * ⚠️ Chaque ligne a été confrontée au code de `backend/noyau/benchmarks.py`,
 * pas rédigée de mémoire. Deux exemples où l'intuition aurait menti :
 * Markowitz emploie ici la MÊME covariance et les mêmes bornes que
 * Black-Litterman — la seule différence est l'espérance de rendement ; et le
 * momentum ignore les actifs en baisse (convention « long only ») au lieu de
 * les vendre à découvert.
 */
const DEFINITIONS_ANGLAIS: Record<string, string> = {
  ia: "Black-Litterman: market equilibrium blended with the agents' views, re-optimised at every evaluation date.",
  ia_partial:
    "The same target allocation, but only moving part of the way there each time — fewer trades, less friction.",
  equal_weight: "Splits capital equally across the five assets. No forecast at all.",
  markowitz:
    "Mean-variance optimisation using the window's average historical return as its expectation — same covariance and bounds as Black-Litterman, only the expected return differs.",
  risk_parity:
    "Weights chosen so every asset contributes as equally as possible to total portfolio risk. Uses no return forecast.",
  btc_hold: "Buys Bitcoin at the start and holds it throughout — the hardest benchmark to beat in crypto.",
  eth_hold: "Buys Ether at the start and holds it throughout.",
  sixty_forty:
    "60% major crypto (BTC and ETH equally), 40% stablecoin — the crypto equivalent of a 60/40 portfolio.",
  momentum:
    "Weights proportional to recent performance, ignoring assets that are falling; falls back to the stablecoin when everything drops.",
};

export function definitionStrategie(cle: string): string | null {
  return DEFINITIONS_ANGLAIS[cle] ?? null;
}
