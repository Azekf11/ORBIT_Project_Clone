"use client";

import { cn } from "@/lib/utils";
import { tickerColor, tickerLabel } from "@/lib/utils";

/**
 * Marque d'actif, dessinée en SVG dans le fichier.
 *
 * Deux raisons de ne PAS aller chercher des logos ailleurs, et la seconde
 * compte autant que la première :
 *
 *  - le projet n'a aucune dépendance CDN, par principe : un dashboard censé
 *    tourner en local ne doit pas s'appuyer sur un serveur distant pour
 *    s'afficher. Un logo manquant, c'est un trou visible au moment précis où
 *    on présente le travail ;
 *  - ces marques sont des formes géométriques simples (deux triangles pour
 *    Ether, trois barres inclinées pour Solana). Les redessiner donne un jeu
 *    d'icônes cohérent — même grille, même épaisseur de trait, même
 *    traitement de couleur — là où des fichiers récupérés un par un
 *    jureraient entre eux.
 *
 * La couleur vient de `tickerColor`, la table partagée par tous les écrans
 * iOS : un actif garde la même teinte partout, sinon la lecture croisée entre
 * les trois interfaces devient un exercice de mémoire.
 */

const GLYPHES: Record<string, React.ReactNode> = {
  // Ether : les deux losanges canoniques, haut plein, bas évidé.
  "ETH-USD": (
    <>
      <path d="M12 2.4 19 12.1 12 16.2 5 12.1Z" fill="currentColor" opacity={0.95} />
      <path d="M12 17.7 19 13.5 12 21.8 5 13.5Z" fill="currentColor" opacity={0.55} />
    </>
  ),
  // Solana : trois barres inclinées, décalées en sens alterné.
  "SOL-USD": (
    <>
      <path d="M6.4 6.6h11.1l-2.2 2.6H4.2Z" fill="currentColor" />
      <path d="M4.2 11.1h11.1l2.2 2.6H6.4Z" fill="currentColor" opacity={0.75} />
      <path d="M6.4 15.6h11.1l-2.2 2.6H4.2Z" fill="currentColor" opacity={0.55} />
    </>
  ),
  // Bitcoin : le B barré. Deux ticks verticaux, deux lobes.
  "BTC-USD": (
    <>
      <path
        d="M10.1 3.6v2.2M13.1 3.6v2.2M10.1 18.2v2.2M13.1 18.2v2.2"
        stroke="currentColor"
        strokeWidth={1.7}
        strokeLinecap="round"
      />
      <path
        d="M7.6 5.8h5.6a3.1 3.1 0 0 1 0 6.2H7.6Zm0 6.2h6.1a3.1 3.1 0 0 1 0 6.2H7.6Z"
        fill="none"
        stroke="currentColor"
        strokeWidth={1.9}
        strokeLinejoin="round"
      />
    </>
  ),
  // XRP : les deux chevrons opposés du signe.
  "XRP-USD": (
    <>
      <path
        d="M5 5.2 10.4 10.6a2.3 2.3 0 0 0 3.2 0L19 5.2"
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
      />
      <path
        d="M5 18.8 10.4 13.4a2.3 2.3 0 0 1 3.2 0L19 18.8"
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
      />
    </>
  ),
  // Tether : le T barré du signe ₮.
  "USDT-USD": (
    <>
      <path
        d="M5.6 5.4h12.8M12 5.4v14M8.2 9.6h7.6"
        stroke="currentColor"
        strokeWidth={1.9}
        strokeLinecap="round"
      />
    </>
  ),
};

export function AssetIcon({
  ticker,
  size = 28,
  className,
}: {
  ticker: string;
  size?: number;
  className?: string;
}) {
  const couleur = tickerColor(ticker);
  const glyphe = GLYPHES[ticker];

  return (
    <span
      className={cn(
        "inline-grid shrink-0 place-items-center rounded-full border transition-transform duration-300",
        className,
      )}
      style={{
        width: size,
        height: size,
        color: couleur,
        borderColor: `${couleur}44`,
        // Le fond reste très sourd : sur un thème sombre, une pastille pleine
        // attirerait l'œil plus que le chiffre qu'elle accompagne.
        background: `radial-gradient(circle at 30% 25%, ${couleur}2e, transparent 70%)`,
      }}
      aria-hidden="true"
    >
      {glyphe ? (
        <svg
          viewBox="0 0 24 24"
          width={size * 0.62}
          height={size * 0.62}
          fill="none"
        >
          {glyphe}
        </svg>
      ) : (
        // Repli explicite : un actif ajouté côté Python ne doit pas faire un
        // trou dans l'interface. Ses initiales valent mieux qu'un vide.
        <span
          className="font-mono font-semibold leading-none"
          style={{ fontSize: size * 0.34 }}
        >
          {tickerLabel(ticker).slice(0, 3)}
        </span>
      )}
    </span>
  );
}

