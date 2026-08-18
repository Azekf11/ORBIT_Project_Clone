"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import Lenis from "lenis";

/**
 * L'instance, pour qui a besoin de DÉPLACER la page.
 *
 * Lenis intercepte `window.scrollTo` et tient sa propre position cible. Un
 * `element.scrollIntoView()` natif déplace donc la page sans que Lenis le
 * sache : au premier coup de molette suivant, il rattrape sa cible d'avant et
 * la page saute en arrière. Tout déplacement programmé doit passer par lui.
 *
 * `null` quand le mouvement réduit est demandé — c'est un état NORMAL, et
 * l'appelant se replie alors sur le défilement natif, qui est exactement ce
 * qu'il faut dans ce cas.
 */
const ContexteLenis = createContext<Lenis | null>(null);

export function useLenis(): Lenis | null {
  return useContext(ContexteLenis);
}

/**
 * La progression à laquelle un saut DÉPOSE le lecteur dans une scène.
 *
 * ⚠️ **Sans ce décalage, tout saut vers une scène atterrit sur du NOIR**, et
 * le défaut est mécanique, pas esthétique. `Stage` mesure sa progression sur
 * `["start start", "end end"]` : la progression vaut donc exactement 0 quand
 * le haut de la scène touche le haut de l'écran — c'est-à-dire précisément là
 * où un `scrollTo(#ancre)` dépose. Or `ScrollFade` ouvre son fondu d'entrée
 * sur `fenetreDeFondu(0.09, …) = [0, 0.18, 0.70, 1]` : **à progression 0,
 * l'opacité vaut zéro.** Le lecteur arrive au bon endroit et ne voit rien.
 *
 * En défilement naturel le défaut n'existe pas — on TRAVERSE ces 18 % en
 * continu, donc la scène monte en fondu comme prévu. Il n'apparaît qu'au saut,
 * qui est la seule façon de s'ARRÊTER à progression nulle.
 *
 * **0,25 est MESURÉ, pas estimé.** Balayage au navigateur sur les 14 scènes
 * du récit, en lisant l'opacité EFFECTIVE (le produit des opacités de tous les
 * ancêtres) du texte réellement à l'écran :
 *
 * | Arrivée | Scènes lisibles |
 * |---|---|
 * | **0 %** (l'ancien comportement) | **1 sur 14** — et encore, à 0,28 |
 * | 15 % | 8 sur 14 pleines, 6 à mi-fondu |
 * | 20 % | 10 sur 14 |
 * | **25 %** | **13 sur 14 à 1,000** |
 *
 * La quatorzième est le bootstrap, dont le texte se révèle plus tard par
 * construction — sa visualisation, elle, est déjà à 1,000. C'est son rythme
 * propre, pas un écran noir.
 *
 * Volontairement au DÉBUT de la scène et pas au milieu : les scènes à
 * révélations séquentielles — calibration, frais, puissance, classement,
 * régimes — déroulent leur argument sur toute leur hauteur, et déposer à 0,5
 * ferait manquer la moitié de la démonstration. L'arrivée doit ressembler à
 * « on vient de franchir le seuil de la scène », pas à « on a sauté au
 * milieu ».
 */
const PROGRESSION_D_ARRIVEE = 0.25;

/**
 * De combien décaler l'arrivée sur `cible`, en pixels.
 *
 * Zéro pour tout ce qui n'est pas une scène collante : l'atelier et la salle
 * des agents sont des blocs ordinaires, leur haut EST le bon point d'arrivée.
 * La classe `scene` est posée par `Stage` et par personne d'autre.
 */
function decalageDArrivee(cible: Element): number {
  if (!(cible instanceof HTMLElement) || !cible.classList.contains("scene")) return 0;
  // La course de l'enfant collant : la scène fait plusieurs écrans, mais la
  // progression ne parcourt que `hauteur − un écran`.
  const parcours = cible.offsetHeight - window.innerHeight;
  return parcours > 0 ? Math.round(parcours * PROGRESSION_D_ARRIVEE) : 0;
}

/**
 * Déplace la page vers `#ancre` — par Lenis quand il tourne, en natif sinon.
 *
 * **Le premier bug que cette fonction ferme** : sous `prefers-reduced-motion`,
 * Lenis n'est pas monté (voulu — l'inertie est une cause directe de nausée
 * pour certaines personnes), et tous les appelants écrits `lenis?.scrollTo(…)`
 * ne faisaient RIEN. Le sommaire, les raccourcis et le lien des horloges
 * étaient des liens morts pour exactement les utilisateurs qui ont demandé
 * moins de mouvement — une pénalité, pas un respect de leur préférence.
 *
 * Le repli est un saut natif SANS animation : c'est le comportement correct
 * quand le mouvement réduit est demandé, pas un pis-aller. Et il passe par
 * `window.scrollTo`, jamais `scrollIntoView` : quand Lenis tourne, seul lui
 * a le droit de déplacer la page — ici il ne tourne pas, le natif est sûr.
 *
 * **Le second est l'écran noir à l'arrivée**, expliqué sur
 * `PROGRESSION_D_ARRIVEE`. Il est corrigé ICI et nulle part ailleurs : les
 * quatre chemins de saut du récit — sommaire de l'accueil, panneau du bord
 * droit, raccourcis, lien des deux horloges — passent tous par cette
 * fonction, donc une correction unique les couvre tous. Aucune animation
 * n'est désactivée : le défilement naturel garde exactement son rythme.
 */
export function allerA(lenis: Lenis | null, ancre: string): void {
  const cible = document.querySelector(ancre);
  if (!cible) return;
  const offset = decalageDArrivee(cible);
  if (lenis) {
    // ⚠️ **Lenis borne la cible sur les dimensions qu'il a MESURÉES**, et
    // c'est la troisième fois que ce piège se paie dans ce dépôt. Sur un lien
    // profond, la page grandit de 19 987 à 30 517 px pendant que les analyses
    // arrivent ; sans ce `resize()`, `scrollTo` était écrêté à l'ancienne
    // limite — mesuré : bloqué à `scrollY = 19 627` pour une cible à 28 800,
    // sur les six dernières ancres du récit. Le saut avait l'air d'échouer
    // alors qu'il partait juste.
    lenis.resize();
    lenis.scrollTo(ancre, { duration: 1.2, offset });
    return;
  }
  window.scrollTo(0, cible.getBoundingClientRect().top + window.scrollY + offset);
}

/**
 * Rejoue un lien profond (`/research#frais`) une fois la scène montée.
 *
 * Trois situations, un seul remède. **Le navigateur saute lui-même** sur le
 * `#` de l'URL au chargement, sur un rechargement en cours de page et sur
 * retour/avance — et son saut est le saut NATIF, celui qui dépose à
 * progression 0, donc sur du noir. Pire, ce saut n'a même pas lieu quand la
 * scène visée n'est pas encore montée : calibration, frais, robustesse,
 * puissance et régimes n'apparaissent qu'à l'arrivée des analyses, plusieurs
 * secondes après le récit — d'ici là l'ancre ne désigne rien.
 *
 * D'où les déclencheurs : `jalon` change à chaque arrivée de données, et
 * `hashchange` couvre retour/avance.
 *
 * ## ⚠️ Un saut JUSTE devient faux quand la page grandit — mesuré 2026-08-11
 *
 * La version précédente ne rejouait qu'UNE fois par ancre. Le saut partait
 * bien, à la bonne progression (0,250 mesuré) — puis le document passait de
 * **19 987 à 30 517 px** en montant les scènes d'analyse. Le haut de la scène
 * visée descendait avec, `scrollY` ne bougeait pas, et le lecteur se
 * retrouvait 600 à 4 000 px AU-DESSUS de sa cible : dans la scène précédente,
 * à progression 1, donc éteinte par son propre fondu de sortie. **Écran noir,
 * sur neuf ancres des dix-sept.**
 *
 * Le remède n'est pas de rejouer à chaque fois — ramener de force un lecteur
 * qui a défilé depuis est pire que le défaut qu'on corrige. C'est de tenir la
 * position **tant que la page grandit ET que personne n'a repris la main** :
 *
 *  - un `ResizeObserver` sur `document.body` est le déclencheur GÉNÉRAL (la
 *    croissance ne vient pas toujours d'un `jalon` — une police, une image ou
 *    une scène conditionnelle suffisent) ;
 *  - le premier geste de l'utilisateur — molette, doigt, touche, clic — rend
 *    la main définitivement. Un `hashchange` la reprend, puisqu'il exprime
 *    une nouvelle intention de navigation.
 *
 * ⚠️ `document.body` et non `documentElement` : sur cette page la boîte de
 * `<html>` fait la hauteur de l'ÉCRAN et ne grandit jamais — le même piège
 * que celui qui bloquait la molette de Lenis.
 */
export function ArriveeParAncre({ jalon }: { jalon: unknown }) {
  const lenis = useLenis();
  const mainMise = useRef(false);

  useEffect(() => {
    let prevu = 0;
    const arriver = () => {
      const ancre = window.location.hash;
      if (!ancre || ancre.length < 2) return;
      if (mainMise.current) return;
      // La scène n'est pas encore montée : ne rien faire, la prochaine
      // croissance du document rappellera cette fonction.
      if (!document.querySelector(ancre)) return;
      // Deux images d'attente : la scène vient d'être insérée et `useScroll`
      // n'a pas encore remesuré ses bornes — sauter tout de suite viserait la
      // position d'AVANT le montage.
      cancelAnimationFrame(prevu);
      prevu = requestAnimationFrame(() =>
        requestAnimationFrame(() => allerA(lenis, ancre)),
      );
    };

    const rendreLaMain = () => {
      mainMise.current = true;
    };
    const GESTES = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
    for (const g of GESTES)
      window.addEventListener(g, rendreLaMain, { passive: true });

    arriver();
    const observateur = new ResizeObserver(() => arriver());
    observateur.observe(document.body);

    // Un `hashchange` est une intention de navigation NEUVE : elle reprend la
    // main même si le lecteur avait défilé auparavant.
    const surHash = () => {
      mainMise.current = false;
      arriver();
    };
    window.addEventListener("hashchange", surHash);

    return () => {
      cancelAnimationFrame(prevu);
      observateur.disconnect();
      window.removeEventListener("hashchange", surHash);
      for (const g of GESTES) window.removeEventListener(g, rendreLaMain);
    };
  }, [lenis, jalon]);

  return null;
}

/**
 * Défilement inertiel (Lenis).
 *
 * Le défilement natif s'arrête net quand la molette s'arrête. Lenis
 * interpole la position vers une cible, ce qui donne au mouvement une masse :
 * la page continue brièvement, puis se pose. C'est cette inertie qui fait
 * lire « cinématique » plutôt que « page web ».
 *
 * Deux réglages qui comptent :
 *  - `lerp` à 0.09 : plus bas = plus lourd. En dessous de ~0.06 la page
 *    devient poisseuse et l'utilisateur a l'impression que ça rame ;
 *    au-dessus de ~0.15 l'effet disparaît.
 *  - `wheelMultiplier` légèrement sous 1 : un cran de molette parcourt un
 *    peu moins de distance, ce qui laisse le temps aux animations liées au
 *    défilement de se jouer au lieu d'être traversées.
 *
 * Le mouvement est intégralement désactivé si l'utilisateur a demandé à
 * réduire les animations : une inertie non désirée est, pour certaines
 * personnes, une cause directe de nausée.
 */
export function LenisProvider({ children }: { children: React.ReactNode }) {
  const [instance, setInstance] = useState<Lenis | null>(null);

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    const lenis = new Lenis({
      lerp: 0.09,
      wheelMultiplier: 0.9,
      // Le défilement tactile reste natif : le remplacer donne toujours une
      // sensation fausse sur mobile, où le système gère déjà l'inertie.
      syncTouch: false,
      // **`content: document.body`, et c'est une correction, pas un réglage.**
      //
      // Le symptôme, constaté sur la salle des agents : la molette refusait de
      // descendre jusqu'au bas de la page, alors que la sélection de texte y
      // arrivait. La sélection passe par le défilement NATIF ; la molette
      // passe par Lenis — si l'un marche et pas l'autre, c'est Lenis qui
      // clampe.
      //
      // La cause, mesurée au navigateur : par défaut Lenis observe
      // `document.documentElement` pour suivre la taille du contenu. Or sur
      // cette page la boîte de `<html>` fait la hauteur de l'ÉCRAN (900 px,
      // `getComputedStyle(html).height` le confirme) et ne bouge jamais —
      // c'est `body` qui porte les ~46 000 px du récit. Son observateur ne
      // tire donc JAMAIS (zéro déclenchement mesuré sur une croissance de
      // 620 px), ses dimensions datent du chargement, et sa limite de
      // défilement aussi.
      //
      // Toute section qui APPARAÎT après le premier rendu devient alors
      // inaccessible à la molette — et le journal des agents apparaît
      // précisément après coup, au premier sondage réussi. Blocage mesuré à
      // 620 px du bas : exactement la hauteur ajoutée.
      //
      // `body`, lui, grandit avec son contenu ; l'observateur de Lenis tire,
      // et la limite suit. Lenis n'utilise `content` que pour cet observateur
      // et pour lire `scrollHeight` — vérifié dans sa source installée.
      content: document.body,
    });

    let frame = 0;
    const raf = (time: number) => {
      lenis.raf(time);
      frame = requestAnimationFrame(raf);
    };
    frame = requestAnimationFrame(raf);
    setInstance(lenis);

    return () => {
      cancelAnimationFrame(frame);
      lenis.destroy();
      setInstance(null);
    };
  }, []);

  return (
    <ContexteLenis.Provider value={instance}>{children}</ContexteLenis.Provider>
  );
}
