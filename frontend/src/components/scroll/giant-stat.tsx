"use client";

import { useEffect, useRef } from "react";
import { motion, useMotionValueEvent, useTransform, type MotionValue } from "motion/react";
import { cn } from "@/lib/utils";
import { MINUS } from "@/lib/utils";

/**
 * Le chiffre géant, pièce centrale de chaque scène.
 *
 * Il ne se contente pas d'apparaître : sa VALEUR compte de zéro jusqu'à sa
 * cible au fil du défilement. L'utilisateur ne regarde donc pas un nombre,
 * il le voit se construire — et il contrôle la vitesse à laquelle ça se
 * produit, ce qui est exactement la sensation recherchée.
 *
 * Détail d'implémentation qui évite un écueil : le texte est écrit dans le
 * DOM via une ref, jamais via un état React. Un chiffre lié au défilement se
 * met à jour à chaque image ; passer par `useState` re-rendrait tout le
 * sous-arbre soixante fois par seconde et ferait chuter la fluidité, ce qui
 * ruinerait précisément l'effet.
 */
export function GiantStat({
  progress,
  value,
  digits = 2,
  // ⚠️ `"%"` collé, et le point décimal plus bas : la convention ANGLAISE, la
  // même que `formatPercent` dans `lib/utils.ts`. Ces deux valeurs étaient
  // restées à la française (`" %"` et `.replace(".", ",")`) après le passage du
  // site en anglais, parce que ce composant fabrique sa chaîne à la main au
  // lieu d'appeler le formateur commun. Le chiffre GÉANT de chaque scène
  // s'affichait donc « +36,06 % » au milieu d'une page qui écrit « +3.3% »
  // partout ailleurs — vérifié au navigateur, `+0,00 %` dans le DOM.
  suffix = "%",
  showSign = true,
  className,
  /** Fenêtre de progression pendant laquelle le compteur monte. */
  window: countWindow = [0.05, 0.55] as [number, number],
}: {
  progress: MotionValue<number>;
  value: number;
  digits?: number;
  suffix?: string;
  showSign?: boolean;
  className?: string;
  window?: [number, number];
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const counted = useTransform(progress, countWindow, [0, value * 100], {
    clamp: true,
  });

  const format = (n: number) => {
    const sign = n < 0 ? MINUS : showSign ? "+" : "";
    return `${sign}${Math.abs(n).toFixed(digits)}${suffix}`;
  };

  useMotionValueEvent(counted, "change", (latest) => {
    if (ref.current) ref.current.textContent = format(latest);
  });

  // Valeur finale rendue côté serveur : lisible par les lecteurs d'écran et
  // les moteurs de recherche, et pas de saut de mise en page avant que le
  // défilement ne commence.
  useEffect(() => {
    if (ref.current) ref.current.textContent = format(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <span
      ref={ref}
      className={cn(
        "tnum block font-semibold leading-[0.85] tracking-[-0.045em]",
        className,
      )}
    >
      {format(value * 100)}
    </span>
  );
}

/**
 * Ligne de contexte sous le chiffre. Elle arrive APRÈS lui, une fois le
 * compteur presque arrivé : le chiffre frappe d'abord, l'explication suit.
 */
export function StatCaption({
  progress,
  children,
  className,
}: {
  progress: MotionValue<number>;
  children: React.ReactNode;
  className?: string;
}) {
  const opacity = useTransform(progress, [0.42, 0.58, 0.72, 0.88], [0, 1, 1, 0]);
  const y = useTransform(progress, [0.42, 0.6], [24, 0]);

  return (
    <motion.p style={{ opacity, y }} className={className}>
      {children}
    </motion.p>
  );
}

/** Sur-titre de scène : petites capitales très espacées, arrive en premier. */
export function StageEyebrow({
  progress,
  children,
}: {
  progress: MotionValue<number>;
  children: React.ReactNode;
}) {
  const opacity = useTransform(progress, [0, 0.1, 0.68, 0.85], [0, 1, 1, 0]);
  const letterSpacing = useTransform(progress, [0, 0.35], ["0.5em", "0.24em"]);

  return (
    <motion.p
      style={{ opacity, letterSpacing }}
      className="font-mono text-[11px] uppercase text-quant-cyan/80"
    >
      {children}
    </motion.p>
  );
}
