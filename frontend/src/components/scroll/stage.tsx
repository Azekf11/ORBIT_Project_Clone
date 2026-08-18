"use client";

import { useRef, type ReactNode } from "react";
import { motion, useScroll, useTransform, type MotionValue } from "motion/react";
import { cn, fenetreDeFondu } from "@/lib/utils";

/**
 * Primitive de scrollytelling : une scène qui occupe tout l'écran et reste
 * fixe pendant qu'on la traverse.
 *
 * Le mécanisme, en deux couches :
 *  - un conteneur HAUT (plusieurs hauteurs d'écran) qui donne la « durée »
 *    de la scène en distance de défilement ;
 *  - un enfant `sticky` d'exactement 100vh qui reste collé à l'écran pendant
 *    toute la traversée.
 *
 * Résultat : l'utilisateur défile, mais l'image reste — seul son CONTENU
 * évolue, piloté par la progression. C'est la mécanique des pages produit
 * d'Apple, et elle ne demande aucune librairie de plus que Framer Motion.
 *
 * `height` règle la lenteur perçue : plus la scène est haute, plus il faut
 * défiler pour la traverser, donc plus l'animation paraît posée.
 */
export function Stage({
  children,
  height = "260vh",
  className,
  id,
}: {
  children: (progress: MotionValue<number>) => ReactNode;
  height?: string;
  className?: string;
  id?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);

  // offset ["start start", "end end"] : la progression vaut 0 quand le haut
  // de la scène atteint le haut de l'écran, et 1 quand son bas y arrive.
  // C'est exactement la fenêtre pendant laquelle l'enfant est collé.
  const { scrollYProgress } = useScroll({
    target: ref,
    offset: ["start start", "end end"],
  });

  return (
    <section
      ref={ref}
      id={id}
      style={{ height }}
      // **La classe `scene` ferme le trou noir entre deux scènes**, et ce trou
      // était réel : mesuré à 900–1200 px, soit plus d'un écran plein de vide
      // au milieu du récit.
      //
      // La cause est mécanique. L'enfant collant est haut d'un écran et reste
      // épinglé tant que `scrollY` est dans `[haut, haut + hauteur − écran]`.
      // Au-delà, il se DÉCOLLE et parcourt encore un écran entier vers le haut
      // avant que la section suivante ne commence — pendant tout ce trajet la
      // progression vaut 1, donc les fondus de sortie l'ont déjà éteint. On
      // défile un écran complet sur du noir.
      //
      // `globals.css` porte la règle : `.scene + .scene { margin-top: -100vh }`.
      // La section suivante démarre donc exactement là où celle-ci se décolle,
      // et son propre enfant s'épingle au même instant.
      //
      // ⚠️ **La règle vise l'espace ENTRE deux scènes, pas la fin de la
      // dernière.** Une marge basse posée sur chaque scène — la première
      // version — remontait aussi le contenu qui SUIT le récit : l'atelier de
      // recommandation se retrouvait sous l'enfant collant de la scène du
      // risque, qui le recouvrait en s'en allant. Le sélecteur d'adjacence
      // n'a pas ce défaut, et il ne demande à personne de se souvenir quelle
      // scène est la dernière — question qui n'a pas de réponse stable, les
      // scènes étant conditionnelles.
      className={cn("scene relative", className)}
    >
      <div className="sticky top-0 flex h-screen w-full items-center justify-center overflow-hidden">
        {children(scrollYProgress)}
      </div>
    </section>
  );
}

/**
 * Enveloppe d'apparition/disparition liée au défilement.
 *
 * Le rythme est toujours le même dans cette page : l'élément monte en fondu
 * au premier quart, tient au milieu, puis s'estompe VERS LE HAUT sur le
 * dernier quart. Le départ vers le haut est important — il donne
 * l'impression que le contenu s'efface pour laisser passer le suivant,
 * plutôt que de simplement disparaître.
 */
export function ScrollFade({
  progress,
  children,
  className,
  /** Décale la fenêtre d'apparition, pour faire entrer des éléments en cascade. */
  offset = 0,
  /** Amplitude du grossissement pendant la traversée. */
  scaleTo = 1.08,
  scaleFrom = 0.94,
  /**
   * Visible dès l'arrêt, sans avoir à défiler.
   *
   * **Nécessaire sur la première scène, et le défaut qu'elle corrige est le
   * pire possible** : à progression nulle l'opacité vaut zéro, donc l'écran
   * d'accueil restait NOIR jusqu'au premier coup de molette. Le défaut ne se
   * voyait pas en capture rapide — avant l'hydratation, Motion rend encore
   * l'état non animé, donc le titre apparaissait puis disparaissait une
   * seconde plus tard. Constaté en attendant neuf secondes au lieu de deux.
   */
  visibleAuRepos = false,
}: {
  progress: MotionValue<number>;
  children: ReactNode;
  className?: string;
  offset?: number;
  scaleTo?: number;
  scaleFrom?: number;
  visibleAuRepos?: boolean;
}) {
  const o = Math.min(Math.max(offset, 0), 0.3);

  // **La dernière borne d'opacité vaut 1, et ce n'est pas un détail de
  // réglage.** Le défaut, trouvé en lisant l'opacité CALCULÉE dans le
  // navigateur sur onze positions : l'accueil descendait bien à 0 vers 90 %
  // de sa scène, puis remontait à 1 tout au bas de la fenêtre de défilement —
  // le titre réapparaissait en éclair au moment exact où la scène suivante
  // prenait la main.
  //
  // À progression 1, plus AUCUN élément de la chaîne ne portait d'opacité
  // inférieure à 1 : le style en ligne avait disparu, et la propriété était
  // retombée sur sa valeur de base. Une liste d'images qui s'arrête avant la
  // fin de la piste peut donc cesser de s'appliquer au-delà de sa dernière
  // borne, au lieu de la tenir. La faire finir exactement à 1 supprime le
  // problème, et c'est vérifié par la même mesure.
  //
  // Le cas « déjà visible » n'a pas de fondu d'entrée du tout : deux bornes,
  // deux valeurs. Un élément visible à l'arrêt n'a rien à faire apparaître —
  // c'était l'origine de l'écran d'accueil noir avant le premier défilement.
  const opacity = useTransform(
    progress,
    visibleAuRepos ? [0.7, 1] : fenetreDeFondu(o + 0.09, 0.85, 0.09, 0.15),
    visibleAuRepos ? [1, 0] : [0, 1, 1, 0],
  );
  const scale = useTransform(progress, [o, 0.9], [scaleFrom, scaleTo]);
  const y = useTransform(progress, [0, 0.7, 1], [40, 0, -110]);
  const blur = useTransform(progress, [0.7, 0.95], [0, 8]);
  const filter = useTransform(blur, (b) => `blur(${b}px)`);

  return (
    <motion.div style={{ opacity, scale, y, filter }} className={className}>
      {children}
    </motion.div>
  );
}

/** Indicateur de défilement, visible seulement tant qu'on n'a pas commencé. */
export function ScrollCue({ progress }: { progress: MotionValue<number> }) {
  // **La liste va jusqu'à 1, et l'omission se voyait à l'écran.** Avec
  // `[0, 0.12]`, l'indicateur s'éteignait bien au premier coup de molette,
  // puis REVENAIT en bas de la scène : au-delà de sa dernière borne, le style
  // en ligne cesse de s'appliquer et l'opacité retombe sur sa valeur de base,
  // qui vaut 1. Le mot « défiler » réapparaissait donc par-dessus la scène
  // suivante — invisible tant qu'une image pleine largeur le recouvrait,
  // flagrant dès que la carte de chapitre a cessé de le faire.
  //
  // C'est le même défaut que celui corrigé sur le titre d'accueil, au même
  // endroit du fichier. Deux occurrences valent une règle : toute fenêtre
  // dont la sortie finit à 0 doit avoir sa dernière borne à 1, et
  // `test_contrat_web.py` l'exige désormais sur toutes les scènes.
  const opacity = useTransform(progress, [0, 0.12, 1], [1, 0, 0]);

  return (
    <motion.div
      style={{ opacity }}
      className="absolute bottom-8 left-1/2 -translate-x-1/2 flex flex-col items-center gap-3"
    >
      <span className="surtitre text-white/30">scroll</span>
      <motion.div
        className="h-9 w-[1px] bg-gradient-to-b from-quant-cyan/70 to-transparent"
        animate={{ scaleY: [0.3, 1, 0.3], opacity: [0.4, 1, 0.4] }}
        transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
        style={{ transformOrigin: "top" }}
      />
    </motion.div>
  );
}
