"use client";

import { motion } from "motion/react";

/**
 * Le décor de fond.
 *
 * **Ce qui a été retiré, et pourquoi.** La version précédente posait deux
 * halos très flous — un cyan, un violet — qui respiraient lentement, plus une
 * grille technique bien visible. C'est le fond par défaut de tout dashboard
 * sombre composé par un assistant : on le reconnaît avant d'avoir lu un mot,
 * et il tire toute la page vers le générique.
 *
 * Ce qui le remplace ne cherche pas à se faire remarquer. Un fond de page
 * n'est pas un sujet ; son travail est de donner de la MATIÈRE au noir et de
 * la profondeur au texte, puis de disparaître.
 *
 * Quatre couches, de la plus lointaine à la plus proche :
 *
 *  1. **le noir**, vrai noir. Sur un écran OLED il s'éteint réellement, et le
 *     blanc du texte y gagne un contraste qu'aucun gris ne donne ;
 *  2. **une lueur haute**, quasi incolore, très large et très lente. Elle
 *     suggère une source de lumière hors champ, et c'est elle qui empêche le
 *     haut de page de se lire comme un aplat ;
 *  3. **une grille**, quatre fois plus discrète et deux fois plus large
 *     qu'avant. On ne doit pas la voir : on doit sentir que la page est
 *     alignée sur quelque chose ;
 *  4. **le grain**, la couche qui change le plus. Un dégradé sur fond noir
 *     montre toujours des bandes ; le grain les casse et donne au noir une
 *     texture de pellicule plutôt que de rendu.
 *
 * Les mouvements durent 26 et 34 secondes. À cette échelle on ne perçoit pas
 * l'animation, seulement le fait que l'image n'est pas figée — c'est le but.
 */
export function AmbientBackground() {
  return (
    <div
      aria-hidden
      className="grain pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-black"
    >
      {/* Lueur haute. Presque blanche : une teinte franche ici et toute la
          page reprendrait cette dominante, ce qui est précisément l'effet
          « thème coloré » qu'on cherche à éviter. */}
      <motion.div
        className="absolute left-1/2 top-[-46vh] h-[92vh] w-[132vw] -translate-x-1/2 rounded-[50%]"
        style={{
          background:
            "radial-gradient(closest-side, rgba(255,255,255,0.085), rgba(255,255,255,0.02) 55%, transparent 78%)",
        }}
        animate={{ opacity: [0.72, 1, 0.72], scale: [1, 1.05, 1] }}
        transition={{ duration: 26, repeat: Infinity, ease: "easeInOut" }}
      />

      {/* Contre-jour bas, à peine teinté. Il évite que le bas de page tombe
          dans un noir mort une fois le récit terminé. */}
      <motion.div
        className="absolute bottom-[-38vh] left-[58%] h-[70vh] w-[100vw] -translate-x-1/2 rounded-[50%]"
        style={{
          background:
            "radial-gradient(closest-side, rgba(41,151,255,0.07), transparent 72%)",
        }}
        animate={{ opacity: [0.5, 0.85, 0.5] }}
        transition={{ duration: 34, repeat: Infinity, ease: "easeInOut", delay: 3 }}
      />

      <div className="grid-backdrop absolute inset-0" />

      {/* Vignette : elle referme la composition et empêche les lueurs de
          baver jusqu'aux bords, où elles feraient « fond d'écran ». */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_45%,rgba(0,0,0,0.9)_100%)]" />
    </div>
  );
}
