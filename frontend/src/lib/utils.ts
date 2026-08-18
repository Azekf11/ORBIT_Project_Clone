import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/**
 * Fusion de classes Tailwind (convention Shadcn) : `clsx` gère les classes
 * conditionnelles, `twMerge` résout les conflits pour que la dernière classe
 * l'emporte réellement (sans lui, `px-4` et `px-8` coexistent et c'est
 * l'ordre du CSS généré qui tranche, pas celui de l'appel).
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Le vrai signe moins (U+2212) plutôt que le trait d'union : il a la même
 * chasse que les chiffres, donc les colonnes de nombres négatifs restent
 * alignées. Détail invisible tant qu'on ne l'a pas fait, criant ensuite.
 */
export const MINUS = "−";

/**
 * Ramène une borne d'animation dans [0,1].
 *
 * **Une seule borne hors de [0,1] tue toute la page.** Motion lève « Offsets
 * must be null or in the range [0,1] » et l'exception emporte le défilement
 * avec elle : Lenis ne s'initialise plus, la page s'affiche mais reste figée,
 * sans message. Toute borne CALCULÉE passe donc par ici — la dernière étape
 * d'une séquence dépasse 1 par construction.
 */
export function borne(x: number): number {
  return Math.min(Math.max(x, 0), 1);
}

/**
 * Une fenêtre de fondu croisé en quatre bornes, garantie utilisable par Motion.
 *
 * Deux règles, apprises chacune par une panne, et tenues ici plutôt que sur
 * chaque site d'appel :
 *
 * 1. **toutes les bornes dans [0,1]** (voir `borne` ci-dessus) ;
 * 2. **strictement non décroissantes.** Border indépendamment quatre valeurs
 *    peut les faire se croiser — `[-0,4 ; -0,2]` devient `[0 ; 0]`, ce qui
 *    passe encore, mais un chevauchement réel lève « Offsets must be
 *    monotonically non-decreasing » et tue la page de la même façon.
 *
 * S'utilise avec la forme `[0, 1, 1, 0]`. Les cas particuliers — élément déjà
 * visible à l'arrivée, ou encore visible à la sortie — se traitent en
 * RAPPROCHANT les bornes des extrémités, jamais en dupliquant une valeur dans
 * la sortie : mesuré dans le navigateur, `[1, 1, 1, 0]` et `[0, 1, 1, 1]` ne
 * suivent pas leurs bornes, là où `[0, 1, 1, 0]` les suit exactement.
 *
 * ⚠️ **Troisième règle, découverte à la mesure et non couverte par ce
 * helper** : une liste d'images dont la dernière borne est inférieure à 1
 * peut cesser de s'appliquer au-delà de cette borne — le style en ligne
 * disparaît et la propriété retombe sur sa valeur de base, ce qui fait
 * RÉAPPARAÎTRE un élément qu'on croyait éteint. Constaté sur `ScrollFade`,
 * corrigé en faisant finir la fenêtre exactement à 1. Toute nouvelle
 * animation de sortie doit donc se vérifier en lisant l'opacité calculée dans
 * le navigateur, pas en relisant le code.
 */
export function fenetreDeFondu(
  debut: number,
  fin: number,
  marge: number,
  /** Marge de sortie, quand elle diffère de l'entrée. */
  margeFin: number = marge,
): [number, number, number, number] {
  const b = [
    borne(debut - marge),
    borne(debut + marge),
    borne(fin - margeFin),
    borne(fin + margeFin),
  ];
  for (let i = 1; i < b.length; i++) {
    if (b[i] < b[i - 1]) b[i] = b[i - 1];
  }
  return b as [number, number, number, number];
}

/**
 * ⚠️ **Les nombres s'écrivent à l'anglaise depuis le passage du site en
 * anglais.** Ces trois fonctions posaient une virgule décimale et un espace
 * avant le `%` — les règles françaises. Sur une page anglaise, « 36,06 % » se
 * lit au mieux comme une coquille, au pire comme trente-six mille : la virgule
 * y est le séparateur des MILLIERS. C'est le seul endroit du dépôt qui décide
 * de cette écriture ; la traduire ici plutôt qu'aux cinquante sites d'appel
 * évite qu'une scène oubliée garde l'ancienne convention à côté d'une autre.
 *
 * Rien de numérique ne change : `toFixed` produisait déjà le point, on cessait
 * simplement de le remplacer.
 */
export function formatPercent(value: number, digits = 2): string {
  const sign = value >= 0 ? "+" : MINUS;
  return `${sign}${Math.abs(value * 100).toFixed(digits)}%`;
}

export function formatPercentPlain(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatNumber(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return "—";
  return value.toFixed(digits);
}


export function tickerLabel(ticker: string): string {
  return ticker.replace("-USD", "");
}

/**
 * Prix en dollars, avec une précision qui suit l'ordre de grandeur.
 *
 * Une décimale fixe est fausse dans les deux sens sur ce panier : deux
 * décimales sur le Bitcoin ajoutent du bruit à un nombre à six chiffres, et
 * l'arrondi au millième affiche l'USDT à « 1 $ » — un stablecoin à un dollar
 * rond donne l'impression que la colonne est cassée, alors que c'est
 * justement l'écart au dollar qui est intéressant.
 */
export function formatPrice(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const decimales = value >= 1000 ? 0 : value >= 1 ? 2 : 4;
  return value.toLocaleString("en-US", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  });
}

/** Palette par actif — la table de référence, partagée par tous les écrans. */
export const TICKER_COLORS: Record<string, string> = {
  "BTC-USD": "#22d3ee",
  "ETH-USD": "#a78bfa",
  "SOL-USD": "#34d399",
  "XRP-USD": "#fbbf24",
  "USDT-USD": "#f472b6",
};

export function tickerColor(ticker: string): string {
  return TICKER_COLORS[ticker] ?? "#94a3b8";
}

/**
 * Une date longue, en anglais britannique — « 6 August 2026 ».
 *
 * **`en-GB` et non `en-US`, pour une raison de lecture et non de goût** : le
 * site affiche des dates de rebalancement à côté de nombres, et le format
 * américain (`August 6, 2026`) porte une virgule qui, dans une colonne de
 * chiffres, se confond avec un séparateur décimal. L'ordre jour-mois-année
 * évite aussi l'ambiguïté 06/08 que ce projet a déjà en tête pour ses dates
 * ISO.
 *
 * ⚠️ La fonction s'appelait « formatDate » suffixée FR. Renommée : un nom
 * qui annonce le français au-dessus d'une sortie anglaise est exactement le
 * genre de mensonge de code que la prochaine session paierait.
 */
/**
 * Date courte pour les GRADUATIONS d'axe : « Jan 24 », « Mar 26 ».
 *
 * Même règle que le reste du fichier : le seul endroit qui décide du format
 * des dates est ici — une graduation composée à la main dans un composant
 * divergerait au premier changement de locale.
 */
export function formatMoisCourt(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", {
    month: "short",
    year: "2-digit",
    timeZone: "UTC",
  });
}

export function formatDateLongue(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/**
 * Une attente, dite comme un humain la dirait : « 4 h », « 25 min », « 40 s ».
 *
 * Vit ici parce que `lib/utils` est le seul décideur des formats du produit —
 * une seconde implémentation dans un composant afficherait « 240 minutes » à
 * côté de « 4 h » sans que rien ne soit faux.
 *
 * ⚠️ On ARRONDIT vers le bas et on ne descend jamais sous 1 : le nombre sert à
 * dire « reviens plus tard », pas à faire un compte à rebours. Annoncer
 * « 0 min » ferait croire que c'est ouvert.
 */
export function enDuree(secondes: number): string {
  const s = Math.max(1, Math.floor(secondes));
  if (s >= 3600) return `${Math.floor(s / 3600)} h`;
  if (s >= 60) return `${Math.floor(s / 60)} min`;
  return `${s} s`;
}
