"use client";

/**
 * OrbitLoader — LE loader du produit : un petit camion qui roule.
 *
 * **Pourquoi un camion.** Un spinner dit « ça mouline » ; le camion dit « ça
 * TRANSPORTE » — des prix vers un modèle, un modèle vers des poids. C'est la
 * mascotte de chargement du produit, demandée telle quelle : petit, rouge,
 * il avance sur une route qui défile, sur le noir du site.
 *
 * **Une seule implémentation.** `EnAttente` (produit/commun.tsx), l'écran de
 * compte, l'assistant et la sauvegarde le consomment tous : un état de
 * chargement qui inventerait son propre dessin recréerait exactement la
 * divergence que ce fichier supprime.
 *
 * ⚠️ **Le rouge du camion n'est PAS le rouge sémantique.** `--color-quant-down`
 * (#ff453a) signifie « perte » dans toute la grammaire du site ; peindre le
 * camion avec ferait lire un chargement comme une erreur. Le camion porte son
 * propre rouge de carrosserie, déclaré ici et nulle part ailleurs — c'est un
 * personnage, pas une donnée.
 *
 * ⚠️ **`prefers-reduced-motion` est respecté dans le CSS** (globals.css,
 * section ORBIT LOADER) : les animations s'arrêtent, le camion reste posé sur
 * sa route avec son texte — l'information « ça charge » ne disparaît pas avec
 * le mouvement.
 *
 * Accessibilité : le conteneur est un `role="status"` en `aria-live="polite"`,
 * le SVG est décoratif (`aria-hidden`), le texte est lu — et s'il n'y en a
 * pas, un libellé caché dit « Loading ».
 */

import { cn } from "@/lib/utils";

// La carrosserie. Volontairement distincte de --color-quant-down : voir
// l'en-tête. Deux tons — la caisse, et le châssis plus sombre.
const ROUGE_CAMION = "#d9453a";
const ROUGE_CHASSIS = "#8f2d26";

type Taille = "sm" | "md" | "lg";

// Largeur du SVG par taille. `sm` se pose EN LIGNE à côté de son texte (le
// gabarit d'`EnAttente`) ; md et lg empilent le texte dessous.
const LARGEURS: Record<Taille, number> = { sm: 56, md: 92, lg: 136 };

function Camion({ largeur }: { largeur: number }) {
  return (
    <svg
      aria-hidden="true"
      width={largeur}
      height={(largeur * 64) / 132}
      viewBox="0 0 132 64"
      fill="none"
      className="shrink-0"
    >
      {/* Traits de vitesse — derrière le camion, ils font l'avancée. */}
      <g stroke="#5a5a61" strokeWidth="2" strokeLinecap="round">
        <line className="ol-vitesse" x1="4" y1="20" x2="16" y2="20" />
        <line className="ol-vitesse ol-vitesse-2" x1="0" y1="30" x2="14" y2="30" />
      </g>

      {/* La caisse et la cabine bougent ensemble : la suspension. */}
      <g className="ol-caisse">
        {/* Remorque */}
        <rect x="10" y="12" width="58" height="28" rx="3" fill={ROUGE_CAMION} />
        {/* Liseré haut de la remorque — un reflet, pas une bordure. */}
        <rect x="10" y="12" width="58" height="4" rx="2" fill="#e8695f" />
        {/* Cabine : capot incliné vers l'avant. */}
        <path
          d="M72 40 V22 q0 -3 3 -3 h13 q3 0 5 2.4 l7 8.4 q1.6 2 1.6 4.6 V40 Z"
          fill={ROUGE_CAMION}
        />
        {/* Pare-brise */}
        <path d="M88 24.5 h-8 v8 h13.6 q-0.4 -1.6 -1.4 -2.8 Z" fill="#101012" />
        {/* Châssis */}
        <rect x="10" y="40" width="92" height="3.5" rx="1.5" fill={ROUGE_CHASSIS} />
        {/* Phare */}
        <circle cx="100" cy="36.5" r="1.8" fill="#f5e6c8" />
      </g>

      {/* Roues : pneu, jante, et DEUX rayons — sans eux la rotation est
          invisible et le camion a l'air posé sur des disques. */}
      {[26, 50, 86].map((cx) => (
        <g key={cx} className="ol-roue">
          <circle cx={cx} cy="46" r="8" fill="#101012" stroke="#2c2c31" strokeWidth="2" />
          <circle cx={cx} cy="46" r="2.6" fill="#3c3c42" />
          <line x1={cx} y1="40.5" x2={cx} y2="51.5" stroke="#3c3c42" strokeWidth="1.6" />
          <line x1={cx - 5.5} y1="46" x2={cx + 5.5} y2="46" stroke="#3c3c42" strokeWidth="1.6" />
        </g>
      ))}

      {/* La route — pointillés qui défilent vers l'arrière. */}
      <line
        className="ol-route"
        x1="0"
        y1="58.5"
        x2="132"
        y2="58.5"
        stroke="#3c3c42"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeDasharray="10 8"
      />
    </svg>
  );
}

export function OrbitLoader({
  texte,
  size = "md",
  fullscreen = false,
  className,
}: {
  /** Ce qu'on attend, dit à l'utilisateur — « Computing your portfolio… ».
   *  ⚠️ Ne jamais y écrire que le MOTEUR recalcule si ce n'est pas vrai :
   *  « Loading the frozen campaign » charge un fichier, et le dit. */
  texte?: string;
  size?: Taille;
  /** Voile plein écran — réservé aux attentes qui bloquent tout l'écran. */
  fullscreen?: boolean;
  className?: string;
}) {
  const enLigne = size === "sm" && !fullscreen;
  const corps = (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "orbit-loader flex items-center",
        enLigne ? "flex-row gap-3" : "flex-col gap-3",
        className,
      )}
    >
      <Camion largeur={LARGEURS[size]} />
      {texte ? (
        <p className="font-mono text-[11.5px] uppercase tracking-[0.2em] text-neutral-500">
          {texte}
        </p>
      ) : (
        <span className="sr-only">Loading</span>
      )}
    </div>
  );

  if (!fullscreen) return corps;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 backdrop-blur-sm">
      {corps}
    </div>
  );
}
