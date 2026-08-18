"use client";

import { motion, useMotionValue, useTransform, type MotionValue } from "motion/react";
import type { ReactNode } from "react";

/**
 * Primitive de mise en scène 3D, partagée par les scènes qui portent un
 * OBJET central plutôt qu'une pile de cartes.
 *
 * Position de conception, assumée : l'empilement de cartes centrées — le
 * « bento » — range de l'information, il ne la met pas en scène. Il lit tout
 * à plat, chaque bloc au même rang, et le regard ne sait pas où commencer.
 * Une scène de scrollytelling doit au contraire avoir UN sujet : un objet
 * qu'on tourne, dans lequel on entre, et dont le texte n'est que la légende.
 *
 * **Pourquoi des transformations CSS et pas WebGL.** Le projet s'interdit les
 * dépendances lourdes et les ressources distantes ; three.js pèserait plus
 * que tout le reste du front réuni. Or `perspective` + `translate3d` donnent
 * une vraie profondeur — occlusion, parallaxe, raccourci — sur des éléments
 * qui restent du DOM : sélectionnables, lisibles par un lecteur d'écran, et
 * qui n'ont pas besoin d'un canevas pour afficher du texte net. La contrainte
 * a produit le meilleur choix, ce qui arrive plus souvent qu'on ne l'admet.
 *
 * Deux règles tenues partout :
 *  1. la rotation vient du DÉFILEMENT, jamais d'une boucle autonome. Un objet
 *     qui tourne tout seul distrait de ce qu'on lit à côté ;
 *  2. la profondeur code une VALEUR (une date, une contribution, un rang),
 *     jamais un simple effet. Sinon la 3D ment sur la donnée.
 */

export function Space3D({
  children,
  progress,
  /** Rotation horizontale parcourue pendant la traversée, en degrés. */
  balayageY = 34,
  /** Inclinaison initiale et finale, en degrés. */
  inclinaison = [22, 6] as [number, number],
  profondeur = 1500,
  className = "",
}: {
  children: ReactNode;
  progress: MotionValue<number>;
  balayageY?: number;
  inclinaison?: [number, number];
  profondeur?: number;
  className?: string;
}) {
  const rotateY = useTransform(progress, [0, 1], [-balayageY / 2, balayageY / 2]);
  const rotateX = useTransform(progress, [0, 0.5, 1], [inclinaison[0], inclinaison[1], inclinaison[0] * 0.4]);

  return (
    <div
      className={`relative ${className}`}
      style={{ perspective: profondeur, perspectiveOrigin: "50% 45%" }}
    >
      <motion.div
        style={{ rotateY, rotateX, transformStyle: "preserve-3d" }}
        className="relative h-full w-full"
      >
        {children}
      </motion.div>
    </div>
  );
}

/**
 * Un élément placé dans l'espace de la scène.
 *
 * `z` est la profondeur en pixels : positif vers le spectateur. Le navigateur
 * gère seul le raccourci et l'ordre d'occlusion tant que tous les ancêtres
 * portent `transformStyle: preserve-3d`.
 *
 * `contreRotation` remet l'élément face à la caméra malgré la rotation du
 * parent. Indispensable pour le TEXTE : sans elle, une légende placée sur le
 * côté de l'objet part en fuyante et devient illisible — ce qui est
 * acceptable pour une forme, jamais pour un chiffre qu'on doit pouvoir lire.
 */
export function Node3D({
  x = 0,
  y = 0,
  z = 0,
  contreRotation,
  children,
  className = "",
  style,
}: {
  x?: number;
  y?: number;
  z?: number;
  contreRotation?: MotionValue<number>;
  children: ReactNode;
  className?: string;
  style?: React.CSSProperties;
}) {
  // `useMotionValue` est appelé inconditionnellement — règle des hooks — et
  // sert de valeur neutre quand aucune contre-rotation n'est demandée.
  const neutre = useMotionValue(0);
  const contre = useTransform(contreRotation ?? neutre, (v) => -v);

  return (
    <div
      className={`absolute left-1/2 top-1/2 ${className}`}
      style={{
        transform: `translate3d(${x}px, ${y}px, ${z}px)`,
        transformStyle: "preserve-3d",
        ...style,
      }}
    >
      {contreRotation ? (
        <motion.div style={{ rotateY: contre, transformStyle: "preserve-3d" }}>
          {children}
        </motion.div>
      ) : (
        children
      )}
    </div>
  );
}

/**
 * Place N points sur un anneau, dans le plan horizontal de la scène.
 *
 * Renvoie des coordonnées, pas des composants : les scènes décident de ce
 * qu'elles y accrochent. Le décalage d'un demi-pas évite qu'un point tombe
 * pile devant la caméra au départ, où il masquerait le centre.
 */
export function anneau(n: number, rayon: number, decalage = 0) {
  return Array.from({ length: n }, (_, i) => {
    const angle = (i / n) * Math.PI * 2 + decalage;
    return {
      x: Math.sin(angle) * rayon,
      z: Math.cos(angle) * rayon,
      angle,
      /** Profondeur normalisée [0,1] : 1 = au premier plan. */
      avant: (Math.cos(angle) + 1) / 2,
    };
  });
}

/**
 * Place N points sur une hélice qui s'enfonce dans la profondeur.
 *
 * C'est la forme qui convient à une SÉRIE TEMPORELLE en 3D : le temps avance
 * en z, et l'enroulement empêche les points lointains de se cacher les uns
 * derrière les autres, ce qu'un simple alignement en profondeur ferait.
 */
export function helice(n: number, rayon: number, pas: number, tours = 1.6) {
  return Array.from({ length: n }, (_, i) => {
    const t = n === 1 ? 0 : i / (n - 1);
    const angle = t * Math.PI * 2 * tours;
    return {
      x: Math.sin(angle) * rayon,
      y: Math.cos(angle) * rayon * 0.32,
      z: -t * pas,
      t,
    };
  });
}
