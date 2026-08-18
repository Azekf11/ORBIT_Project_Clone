"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  motion,
  useReducedMotion,
  useTransform,
  type MotionValue,
} from "motion/react";
import { CHAPITRES, type Transition } from "@/lib/chapitres";

/**
 * LES CARTES DE CHAPITRE — une image de synthèse qui ouvre un chapitre.
 *
 * ## Ce qui a changé, et pourquoi
 *
 * La première version empilait les trois images en un seul bloc, entre
 * l'accueil et les données du jour, sous une étiquette « Ouverture ». Le
 * retour a été juste : *« tu as mis les images en plein milieu sans aucun
 * contexte »*. Trois rendus abstraits d'affilée, sans rien qui dise de quoi
 * ils parlent, ne racontent rien — et sur un site dont chaque écran porte un
 * argument, un bloc qui n'en porte aucun se remarque.
 *
 * Elles sont donc RÉPARTIES : chacune ouvre l'un des trois chapitres où le
 * récit change de nature d'argument, et porte son numéro, son titre et sa
 * ligne de contexte — les mêmes que le sommaire de l'accueil, lus depuis
 * `lib/chapitres.ts` pour qu'ils ne puissent pas diverger. L'image cesse
 * d'être un intermède : elle devient la page de garde d'un chapitre.
 *
 * ## Ce que ces images ne sont pas
 *
 * De l'habillage. Elles n'illustrent aucun résultat, et une mention permanente
 * le dit à l'écran pendant toute la carte. Posée entre des graphiques mesurés,
 * une image de synthèse se lit comme une visualisation de résultats si rien ne
 * l'en empêche — c'est le seul dommage que ces cartes puissent causer, et il
 * porterait sur la crédibilité de tout le reste. `test_contrat_web.py` interdit
 * qu'un chiffre apparaisse ici.
 *
 * ## Le mouvement
 *
 * Le cadre bascule vers le spectateur au défilement — `rotateX` qui se
 * redresse — puis chaque carte joue SA transition, et la transition dit ce que
 * le chapitre fait (voir `CHAPITRES_ILLUSTRES`). CSS 3D uniquement, aucune
 * dépendance ajoutée, dans la ligne de `space-3d.tsx`.
 *
 * Aucun mouvement n'est autonome : tout vient de `progress`, donc du
 * défilement.
 */

/* ─────────────────────────── Les fichiers ─────────────────────────── */

/** Les trois plans, dans l'ordre des chapitres qu'ils ouvrent. */
const PLANS = ["plan-1", "plan-2", "plan-3"] as const;

/**
 * Extensions essayées, dans l'ordre de préférence.
 *
 * Accepter plusieurs formats évite le mode de panne le plus bête possible :
 * déposer `plan-1.png` là où le code attend `.webp`, et ne rien voir sans
 * qu'aucun message ne l'explique.
 */
const EXTENSIONS = ["webp", "avif", "jpg", "jpeg", "png"] as const;

const RACINE = "/assets/3d";

/** Un plan chargé, avec ses dimensions RÉELLES. */
export type PlanCharge = {
  url: string;
  /** Largeur / hauteur. Sert au découpage exact en tuiles — voir `Tuile`. */
  ratio: number;
  largeur: number;
  hauteur: number;
};

/**
 * Charge une URL et renvoie ses dimensions, ou `null` si elle ne décode pas.
 *
 * `decode()` plutôt que le seul `onload` : `onload` signale que les octets
 * sont arrivés, pas que l'image est décodée. Sans lui, la première image se
 * décode PENDANT le rendu de la carte — un à-coup au pire moment possible,
 * celui où l'on regarde. Le repli sur `onload` couvre les rares navigateurs
 * sans `decode()`.
 */
function charger(url: string): Promise<PlanCharge | null> {
  return new Promise((resoudre) => {
    const img = new Image();
    const rendre = () =>
      resoudre({
        url,
        ratio: img.naturalWidth / (img.naturalHeight || 1),
        largeur: img.naturalWidth,
        hauteur: img.naturalHeight,
      });
    img.onload = () => {
      if (typeof img.decode !== "function") return rendre();
      img.decode().then(rendre, rendre);
    };
    img.onerror = () => resoudre(null);
    img.src = url;
  });
}

/**
 * Premier format qui se charge pour un plan donné.
 *
 * `prefere` est le format déjà trouvé pour un plan précédent, et il est essayé
 * en premier. Ce n'est pas une micro-optimisation : chaque extension qui ne
 * répond pas laisse un `Failed to load resource 404` dans la console du
 * navigateur. Trois plans × cinq formats, c'est douze lignes rouges permanentes
 * sur un site dont l'argument est la rigueur — mesuré, pas supposé. Trois
 * images exportées ensemble ont le même format, donc apprendre celui du premier
 * plan suffit, et la recherche complète reste là pour le cas contraire.
 */
async function premierChargeable(
  base: string,
  prefere?: string,
): Promise<PlanCharge | null> {
  const ordre = prefere
    ? [prefere, ...EXTENSIONS.filter((e) => e !== prefere)]
    : [...EXTENSIONS];
  for (const ext of ordre) {
    const trouve = await charger(`${RACINE}/${base}.${ext}`);
    if (trouve) return trouve;
  }
  return null;
}

/** L'extension d'une URL trouvée, pour la réessayer en premier sur la suivante. */
function extensionDe(url: string): string | undefined {
  return url.split(".").pop();
}

/**
 * Les trois plans, ou `null` tant qu'ils ne sont pas TOUS disponibles.
 *
 * **Le test est un chargement réel, pas une requête `HEAD`.** Un fichier
 * tronqué ou corrompu répond 200 et donnerait trois rectangles noirs — soit
 * exactement la panne qu'on veut éviter. `Image.onload` prouve que le
 * navigateur a su décoder l'image, et il renvoie au passage ses dimensions,
 * dont le découpage en tuiles a besoin pour être exact.
 */
export function usePlansCinematiques(): PlanCharge[] | null {
  const [plans, setPlans] = useState<PlanCharge[] | null>(null);

  useEffect(() => {
    let annule = false;
    void (async () => {
      // Séquentiel, et c'est le prix à payer pour que le format appris sur le
      // premier plan serve aux deux suivants. Trois requêtes locales à la
      // suite : l'écart avec un `Promise.all` ne se mesure pas.
      const trouves: PlanCharge[] = [];
      let format: string | undefined;
      for (const base of PLANS) {
        const trouve = await premierChargeable(base, format);
        if (!trouve) return; // tout ou rien
        format ??= extensionDe(trouve.url);
        trouves.push(trouve);
      }
      if (annule) return;
      setPlans(trouves);

      // Les cartes AJOUTENT trois scènes après le premier rendu, donc toutes
      // celles qui les suivent descendent. `useScroll({ target })` a mis en
      // cache la position de chacune : sans remesure, elles répondraient aux
      // mauvaises bornes de défilement. C'est le remède que la page applique
      // déjà quand les analyses ajoutent leurs quatre scènes.
      requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    })();
    return () => {
      annule = true;
    };
  }, []);

  return plans;
}

/* ───────────────────────────── Le découpage ───────────────────────────── */

const COLONNES = 7;
const LIGNES = 4;

/**
 * Pseudo-aléatoire DÉTERMINISTE, indexé par le numéro de tuile.
 *
 * `Math.random()` serait un bug d'hydratation garanti : le serveur rendrait un
 * éclatement, le client un autre, et React remplacerait tout l'arbre en
 * signalant une divergence. Une fonction de l'indice donne la même valeur des
 * deux côtés, et reste identique d'un rechargement à l'autre — donc le montage
 * est reproductible, ce qui compte quand on le montre à un lecteur critique.
 */
function bruit(i: number): number {
  const x = Math.sin(i * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
}

/** Taille en pixels du cadre, mesurée et tenue à jour. */
function useTailleDuCadre(ref: React.RefObject<HTMLDivElement | null>) {
  const [taille, setTaille] = useState({ l: 0, h: 0 });

  useLayoutEffect(() => {
    const noeud = ref.current;
    if (!noeud) return;
    const mesurer = () =>
      setTaille({ l: noeud.clientWidth, h: noeud.clientHeight });
    mesurer();
    const observateur = new ResizeObserver(mesurer);
    observateur.observe(noeud);
    return () => observateur.disconnect();
  }, [ref]);

  return taille;
}

/**
 * Le cadrage « cover » d'une image dans une boîte, en pixels.
 *
 * Le calcul est fait à la main plutôt que délégué à `background-size: cover`
 * parce que les tuiles ont besoin des CHIFFRES : chacune doit décaler le fond
 * exactement de sa position dans la grille, sinon les morceaux ne se
 * recollent pas et l'image assemblée est visiblement fausse.
 */
function cadrer(
  plan: PlanCharge,
  cadre: { l: number; h: number },
): { l: number; h: number; x: number; y: number } {
  const echelle = Math.max(cadre.l / plan.largeur, cadre.h / plan.hauteur);
  const l = plan.largeur * echelle;
  const h = plan.hauteur * echelle;
  return { l, h, x: (cadre.l - l) / 2, y: (cadre.h - h) / 2 };
}

/**
 * Une tuile de l'image.
 *
 * Elle porte un morceau de l'image et fuit vers l'extérieur quand `eclat`
 * monte de 0 à 1. La direction est RADIALE — depuis le centre du cadre vers la
 * position de la tuile — donc l'image s'ouvre au lieu de glisser d'un bloc.
 *
 * **La recomposition ne demande AUCUN code en plus** : on lui passe un `eclat`
 * qui descend de 1 vers 0, et les mêmes interpolations jouent à l'envers.
 * Écrire une seconde variante « qui converge » aurait dupliqué une mécanique
 * délicate pour rien, avec deux occasions de la casser au lieu d'une.
 *
 * Le `scale(1.01)` permanent est un détail qui se voit s'il manque : sans lui,
 * l'arrondi sous-pixel laisse des filets noirs entre les tuiles et l'image
 * assemblée a l'air quadrillée. Un pour cent de recouvrement les supprime et
 * ne se perçoit pas.
 */
function Tuile({
  plan,
  cadre,
  colonne,
  ligne,
  eclat,
}: {
  plan: PlanCharge;
  cadre: { l: number; h: number };
  colonne: number;
  ligne: number;
  eclat: MotionValue<number>;
}) {
  const n = ligne * COLONNES + colonne;
  const image = cadrer(plan, cadre);

  const largeurTuile = cadre.l / COLONNES;
  const hauteurTuile = cadre.h / LIGNES;

  // Direction de fuite : du centre du cadre vers le centre de la tuile.
  const dx = (colonne + 0.5) / COLONNES - 0.5;
  const dy = (ligne + 0.5) / LIGNES - 0.5;
  const norme = Math.hypot(dx, dy) || 1;

  // Départ échelonné : les tuiles ne partent pas toutes au même instant,
  // sinon l'image se translate au lieu de se disloquer.
  const retard = bruit(n) * 0.3;
  const amplitude = 300 + bruit(n + 91) * 420;

  const x = useTransform(eclat, [retard, 1], [0, (dx / norme) * amplitude]);
  const y = useTransform(eclat, [retard, 1], [0, (dy / norme) * amplitude * 0.62]);
  const z = useTransform(eclat, [retard, 1], [0, (bruit(n + 13) - 0.45) * 600]);
  const rotate = useTransform(eclat, [retard, 1], [0, (bruit(n + 7) - 0.5) * 44]);
  // La tuile s'éteint sur la seconde moitié de sa course : elle disparaît
  // pendant qu'elle s'éloigne, elle ne s'évanouit pas sur place.
  const opacity = useTransform(eclat, [retard, retard + 0.45, 1], [1, 1, 0]);

  return (
    <motion.div
      style={{
        position: "absolute",
        left: colonne * largeurTuile,
        top: ligne * hauteurTuile,
        width: largeurTuile,
        height: hauteurTuile,
        backgroundImage: `url(${plan.url})`,
        backgroundSize: `${image.l}px ${image.h}px`,
        backgroundPosition: `${image.x - colonne * largeurTuile}px ${image.y - ligne * hauteurTuile}px`,
        backgroundRepeat: "no-repeat",
        x,
        y,
        z,
        rotate,
        opacity,
        scale: 1.01,
      }}
    />
  );
}

/* ────────────────────────────── La carte ────────────────────────────── */

/**
 * Le masque de bord, appliqué à toutes les images.
 *
 * Il porte une règle du site, pas un effet : « pas de boîte ». Une image
 * rectangulaire posée sur du vrai noir dessine exactement le cadre que la
 * direction visuelle s'interdit ; fondue sur ses bords, elle devient une
 * matière du fond.
 */
const MASQUE_DE_BORD =
  "radial-gradient(ellipse 88% 88% at 50% 50%, #000 44%, rgba(0,0,0,0.6) 74%, transparent 96%)";

export function CarteDeChapitre({
  progress,
  plan,
  index,
  transition,
}: {
  progress: MotionValue<number>;
  plan: PlanCharge;
  /** Rang du chapitre dans `CHAPITRES` — c'est lui qui porte le texte. */
  index: number;
  transition: Transition;
}) {
  const cadreRef = useRef<HTMLDivElement>(null);
  const cadre = useTailleDuCadre(cadreRef);
  const mouvementReduit = useReducedMotion();
  const chapitre = CHAPITRES[index];

  /* Toutes les fenêtres restent dans [0,1] et ne décroissent jamais — les deux
     règles qui, violées, lèvent une exception Motion et emportent le
     défilement de TOUTE la page avec elle, sans message. */

  // L'image. Elle entre vite et sort tard : c'est le sujet de l'écran.
  const opImage = useTransform(progress, [0, 0.06, 0.86, 1], [0, 1, 1, 0]);
  // Le cadre se redresse vers le spectateur, puis repart légèrement — c'est ce
  // basculement qui donne au plat une profondeur, sans canevas ni WebGL.
  const rotateX = useTransform(progress, [0, 0.4, 1], [15, 0, -7]);
  const echelle = useTransform(progress, [0, 0.4, 1], [1.06, 1, 1.03]);
  const y = useTransform(progress, [0, 1], [34, -34]);

  // Le texte arrive APRÈS l'image, comme les légendes du reste du site.
  const opTexte = useTransform(progress, [0.1, 0.24, 0.76, 0.92], [0, 1, 1, 0]);
  const yTexte = useTransform(progress, [0.1, 0.28], [26, 0]);
  const opMention = useTransform(progress, [0, 0.1, 0.9, 1], [0, 1, 1, 0]);

  /* La dislocation part TARD (l'image a été regardée), la recomposition
     arrive TÔT (elle est l'entrée en matière). Les deux se pilotent avec le
     même `Tuile`, en inversant simplement le sens de `eclat`. */
  const eclat = useTransform(
    progress,
    transition === "recomposition" ? [0.06, 0.44] : [0.56, 0.9],
    transition === "recomposition" ? [1, 0] : [0, 1],
    { clamp: true },
  );

  /* Révélation : un disque qui s'ouvre depuis le centre. */
  const rayon = useTransform(progress, [0.08, 0.42], [0, 135], { clamp: true });
  const masque = useTransform(
    rayon,
    (r) => `radial-gradient(circle at 50% 50%, #000 ${r}%, transparent ${r + 16}%)`,
  );

  const enTuiles = transition !== "revelation" && cadre.l > 0 && !mouvementReduit;

  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center px-6">
      {/* L'IMAGE — 62 % de la hauteur, jamais plein cadre. C'est ce qui la
          fait lire comme une page de garde et non comme un fond d'écran, et
          c'est précisément ce qui manquait à la première version. */}
      <motion.div
        style={{
          opacity: opImage,
          rotateX: mouvementReduit ? 0 : rotateX,
          scale: mouvementReduit ? 1 : echelle,
          y: mouvementReduit ? 0 : y,
          transformPerspective: 1300,
          maskImage: MASQUE_DE_BORD,
          WebkitMaskImage: MASQUE_DE_BORD,
        }}
        className="relative h-[54vh] w-full max-w-[1080px] opacity-0"
        aria-hidden
      >
        <div ref={cadreRef} className="absolute inset-0">
          {enTuiles ? (
            // La perspective est posée ICI, à l'intérieur : un masque aplatit
            // le contexte 3D de ses descendants, donc la profondeur des tuiles
            // serait perdue s'il l'englobait.
            <div
              className="absolute inset-0"
              style={{ perspective: 1400, transformStyle: "preserve-3d" }}
            >
              {Array.from({ length: LIGNES }, (_, ligne) =>
                Array.from({ length: COLONNES }, (_, colonne) => (
                  <Tuile
                    key={`${ligne}-${colonne}`}
                    plan={plan}
                    cadre={cadre}
                    colonne={colonne}
                    ligne={ligne}
                    eclat={eclat}
                  />
                )),
              )}
            </div>
          ) : (
            <motion.div
              style={
                transition === "revelation" && !mouvementReduit
                  ? { maskImage: masque, WebkitMaskImage: masque }
                  : undefined
              }
              className="absolute inset-0 bg-cover bg-center"
            >
              <div
                className="absolute inset-0 bg-cover bg-center"
                style={{ backgroundImage: `url(${plan.url})` }}
              />
            </motion.div>
          )}
        </div>
      </motion.div>

      {/* LE CHAPITRE — son numéro, son titre, sa ligne de contexte. Ils
          viennent de `lib/chapitres.ts`, donc du MÊME endroit que le sommaire
          de l'accueil : impossible d'annoncer un titre et d'en ouvrir un
          autre. */}
      <motion.div
        style={{ opacity: opTexte, y: yTexte }}
        className="mt-10 flex max-w-[52ch] flex-col items-center text-center opacity-0"
      >
        <p className="font-mono text-[11px] tracking-[0.3em] text-white/35">
          {String(index + 1).padStart(2, "0")}
        </p>
        <h2 className="display-m mt-4 text-white">{chapitre.titre}</h2>
        <p className="mt-4 text-[15px] leading-[1.6] text-white/55">
          {chapitre.detail}
        </p>
      </motion.div>

      <Mention opacity={opMention} />
    </div>
  );
}

/**
 * La mention permanente, et elle n'est pas négociable.
 *
 * Une image de synthèse insérée entre des graphiques mesurés sera lue comme
 * une visualisation de résultats si rien ne dit le contraire. Elle reste donc
 * affichée pendant toute la carte, pas seulement à son entrée.
 */
function Mention({ opacity }: { opacity: MotionValue<number> }) {
  return (
    <motion.p
      style={{ opacity }}
      className="absolute inset-x-0 bottom-7 px-6 text-center font-mono text-[10px] uppercase tracking-[0.22em] text-white/25 opacity-0"
    >
      Rendered image — illustration, no data
    </motion.p>
  );
}
