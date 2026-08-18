/**
 * Les libellés FRANÇAIS que les analyses hors ligne écrivent dans leur JSON,
 * traduits pour l'affichage.
 *
 * **Pourquoi ils ne sont pas traduits à la source.** `fee_sensitivity.json` est
 * un résultat de recherche : il se rejoue à l'octet près, et le rapport cite
 * ses seuils. Renommer ses étiquettes côté Python réécrirait ce fichier pour
 * une raison d'affichage — exactement ce que le gel de la campagne publiée
 * interdit ailleurs. La traduction vit donc du côté qui AFFICHE, comme celle
 * des noms de stratégies.
 *
 * **Pourquoi une table de chaînes exactes est acceptable ICI, et pas partout.**
 * C'est le mode de traduction le plus fragile qui soit : une chaîne qui bouge
 * côté Python passe à travers sans bruit. Il n'est retenu que parce que ces
 * libellés-là sont figés (l'analyse est gelée) ET parce qu'un test Python
 * (`test_contrat_web.py`) vérifie que **chaque** libellé réellement présent
 * dans le JSON a sa traduction. Silencieux → bruyant, comme le reste du dépôt.
 *
 * Pour tout ce qui porte un NOMBRE — les phrases de `lecture`, le verdict de
 * puissance — la table est le mauvais outil : la phrase se périme au premier
 * chiffre qui bouge. Ces phrases-là se reconstruisent depuis les champs
 * numériques, dans la scène qui les affiche.
 */

const TRADUCTIONS: Record<string, string> = {
  // fee_sensitivity.json — `bascules[].libelle`
  "IA passe devant BTC achat-conservation (rang 1)":
    "AI moves ahead of BTC buy-and-hold (rank 1)",
  "IA passe devant Risk Parity (rang 2)": "AI moves ahead of risk parity (rank 2)",
  "IA repasse sous l'équipondéré (rang 4)": "AI falls back below equal weight (rank 4)",
  "IA repasse sous son propre rebalancement partiel":
    "AI falls back below its own partial rebalancing",

  // fee_sensitivity.json — `ancrages[][0]`, les barèmes réels
  "Institutionnel / maker agressif": "Institutional / aggressive maker",
  "Binance spot, taker": "Binance spot, taker",
  "Barème publié du projet": "This project’s published fee schedule",
  "Kraken spot, taker": "Kraken spot, taker",
  "Coinbase particulier, faible volume": "Coinbase retail, low volume",

  // fee_sensitivity.json — `note_modele`
  "Le coût vaut turnover × (frais + glissement) ; seule la somme entre dans le calcul, le partage entre les deux est arbitraire.":
    "Cost is turnover × (fee + slippage); only the sum enters the computation, so splitting it between the two is arbitrary.",
};

/**
 * Traduit un libellé d'analyse, et rend l'original quand il est inconnu.
 *
 * Le repli est délibérément la chaîne d'origine : un libellé français visible à
 * l'écran est un défaut qu'on corrige, un `undefined` est un écran cassé.
 */
export function traduireLibelle(libelle: string): string {
  return TRADUCTIONS[libelle] ?? libelle;
}
