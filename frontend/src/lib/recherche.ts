/**
 * L'index de la recherche globale (⌘K) — construit depuis les SOURCES.
 *
 * Chaque entrée pointe vers une table qui existe déjà : les routes vers la
 * carte de navigation, les mots vers le glossaire, les stratégies vers
 * `strategies.ts`, les actifs vers `TICKER_COLORS`. Écrire ici une
 * description à la main recréerait la divergence que ces tables suppriment —
 * une palette qui définit « Sharpe » autrement que le glossaire est une
 * contradiction que le lecteur remarque avant nous.
 *
 * Les portefeuilles SAUVEGARDÉS ne sont pas dans cet index statique : ils
 * appartiennent à un utilisateur, se chargent par PostgREST avec SON jeton
 * (RLS arbitre), et la palette les ajoute à l'ouverture quand une session
 * existe.
 */

import { GLOSSAIRE, IMPORTANCE, PAGE_DU_MOT } from "./glossaire";
import { nomStrategie, definitionStrategie } from "./strategies";
import { TICKER_COLORS, tickerLabel } from "./utils";

export type Resultat = {
  groupe: "Pages" | "Assets" | "Strategies" | "Glossary" | "Your portfolios";
  titre: string;
  detail: string;
  /** Où mène Entrée. Les mots du glossaire mènent à la page qui les emploie. */
  href: string;
  /** Ce que la recherche fouille, EN PLUS du titre. */
  texte: string;
};

/**
 * Les routes du produit, déclarées UNE fois.
 *
 * Exportée parce que trois surfaces en dépendent et qu'aucune ne doit
 * retaper la liste : la palette, le plan du site (`app/sitemap.ts`) et
 * l'écran 404. Une route renommée à un seul endroit produirait sinon un lien
 * mort exactement là où le visiteur est déjà perdu — et un plan du site qui
 * annonce aux moteurs une page qui n'existe plus.
 */
export const PAGES: Resultat[] = [
  { groupe: "Pages", titre: "Overview", detail: "Today's market, views and posterior", href: "/dashboard", texte: "dashboard home today market views" },
  { groupe: "Pages", titre: "Markets", detail: "The five assets and their estimation window", href: "/markets", texte: "prices chart history btc eth" },
  { groupe: "Pages", titre: "Build a portfolio", detail: "Capital, risk profile → allocation in euros", href: "/portfolio", texte: "portfolio recommend capital allocate risk profile workshop" },
  { groupe: "Pages", titre: "Backtest", detail: "31 periods, nine strategies, fees deducted", href: "/backtest", texte: "backtest performance wealth drawdown returns" },
  { groupe: "Pages", titre: "AI Lab", detail: "The agent chain, explained step by step", href: "/ai-lab", texte: "ai lab agents pipeline chain explained" },
  { groupe: "Pages", titre: "Live demo", detail: "The agent chain running on the real journal", href: "/ai", texte: "ai live demo agents run" },
  { groupe: "Pages", titre: "Research", detail: "The full scrollytelling study", href: "/research", texte: "research story scrollytelling study" },
  { groupe: "Pages", titre: "My account", detail: "Preferences and saved portfolios", href: "/account", texte: "account sign in login preferences saved history" },
  { groupe: "Pages", titre: "Legal & privacy", detail: "What runs where, and what is never collected", href: "/legal", texte: "legal privacy cookies data" },
];

const ACTIFS: Resultat[] = Object.keys(TICKER_COLORS).map((ticker) => ({
  groupe: "Assets",
  titre: tickerLabel(ticker),
  detail: `${ticker} — price history and consistency`,
  href: "/markets",
  texte: ticker.toLowerCase(),
}));

// Les neuf clés publiées. La palette n'invente pas la liste : elle interroge
// `nomStrategie`/`definitionStrategie`, les mêmes fonctions que le backtest.
const CLES_STRATEGIES = [
  "ia", "ia_partial", "equal_weight", "markowitz", "risk_parity",
  "btc_hold", "eth_hold", "sixty_forty", "momentum",
] as const;

const STRATEGIES: Resultat[] = CLES_STRATEGIES.map((cle) => ({
  groupe: "Strategies",
  titre: nomStrategie(cle),
  detail: definitionStrategie(cle) ?? "",
  href: "/backtest",
  texte: cle.replace(/_/g, " "),
}));

const MOTS: Resultat[] = (
  Object.entries(GLOSSAIRE) as [keyof typeof GLOSSAIRE, string][]
).map(([mot, definition]) => ({
  groupe: "Glossary",
  titre: mot,
  detail: definition,
  // La page où le mot est employé, portée par la donnée. Un littéral ici
  // envoyait les dix mots sur la même route, dont huit ne les écrivent pas.
  href: PAGE_DU_MOT[mot],
  texte: IMPORTANCE[mot] ?? "",
}));

export const INDEX_STATIQUE: Resultat[] = [
  ...PAGES,
  ...ACTIFS,
  ...STRATEGIES,
  ...MOTS,
];

/**
 * La recherche : sous-chaînes, insensible à la casse, le TITRE pèse plus que
 * le corps. Pas de bibliothèque floue — sur ~30 entrées elle n'apporterait
 * que du poids de bundle et des correspondances inexplicables.
 */
export function chercher(index: Resultat[], question: string): Resultat[] {
  const q = question.trim().toLowerCase();
  if (!q) return [];
  const mots = q.split(/\s+/);
  return index
    .map((r) => {
      const titre = r.titre.toLowerCase();
      const corps = `${r.detail} ${r.texte}`.toLowerCase();
      let score = 0;
      for (const mot of mots) {
        if (titre.startsWith(mot)) score += 4;
        else if (titre.includes(mot)) score += 3;
        else if (corps.includes(mot)) score += 1;
        else return null; // TOUS les mots doivent correspondre quelque part.
      }
      return { r, score };
    })
    .filter((x): x is { r: Resultat; score: number } => x !== null)
    .sort((a, b) => b.score - a.score)
    .map((x) => x.r)
    .slice(0, 12);
}
