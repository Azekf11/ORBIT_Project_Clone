"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion, useMotionValueEvent, useScroll } from "motion/react";
import { allerA, useLenis } from "@/components/scroll/lenis-provider";
import { NAVIGATEUR_RECHERCHE } from "@/lib/chapitres";
import { cn } from "@/lib/utils";

/**
 * Le sommaire du récit — au bord DROIT, révélé à l'approche.
 *
 * **Le problème, en une phrase** : le récit fait des dizaines d'écrans, et
 * un lecteur qui cherche « les frais » ou « le bootstrap » n'avait que deux
 * choix — tout traverser, ou remonter au sommaire de l'accueil.
 *
 * **Pourquoi au bord et pas en permanence.** Le défilement EST la structure
 * du récit ; un menu affiché en continu le transformerait en site à onglets
 * et volerait une colonne aux scènes, qui sont composées pleine largeur. Le
 * sommaire n'occupe donc RIEN par défaut : une lisière au bord droit, qui
 * s'ouvre quand le pointeur approche et se referme dès qu'il s'en éloigne.
 *
 * **La section courante est mise en évidence**, et c'est ce qui distingue un
 * sommaire d'une simple liste de liens : on sait où l'on est dans un récit
 * dont on ne voit qu'un écran. Elle est calculée par `IntersectionObserver`
 * avec une marge qui ne retient que ce qui croise le MILIEU de l'écran — lire
 * `getBoundingClientRect` sur dix-sept éléments à chaque événement de
 * défilement coûterait cher sur une page qui se rend déjà à 60 images/s.
 *
 * Quatre contraintes tenues, chacune héritée d'un piège déjà payé :
 *
 *  - le déplacement passe par **`allerA`, jamais `lenis?.scrollTo`** — sous
 *    mouvement réduit Lenis n'est pas monté, et l'optional chaining ferait de
 *    ces liens des liens MORTS pour exactement les utilisateurs qui ont
 *    demandé moins de mouvement ;
 *  - le seuil d'apparition lit `scrollY` en PIXELS ABSOLUS, jamais une
 *    progression `[0,1]` du document : la page GRANDIT après le premier rendu
 *    (les analyses ajoutent quatre scènes), et toute fenêtre liée à la
 *    hauteur totale se périme — c'est le piège qui a rendu le pied de page
 *    invisible ;
 *  - **les sujets sont filtrés sur les `id` réellement présents.** Plusieurs
 *    scènes ne se montent que quand leurs données arrivent : lister un sujet
 *    absent produirait un lien qui ne fait rien, sans erreur ;
 *  - **le survol n'existe pas au doigt.** Sur mobile, la lisière est
 *    remplacée par un bouton franc — une zone qui ne s'ouvre qu'au survol y
 *    serait un sommaire invisible.
 *
 * ── Trois défauts d'usage corrigés le 2026-08-10 au soir, tous signalés par
 * l'auteur après usage réel, aucun visible à la relecture :
 *
 *  1. **la zone d'ouverture demandait une visée au pixel** — 48 px de large
 *     sur 46 % de la hauteur, donc centrée verticalement : il fallait viser
 *     une fenêtre. Elle couvre désormais 76 % de la hauteur sur 56 px, et un
 *     libellé `INDEX` au repos dit qu'il y a quelque chose à ouvrir. Une zone
 *     invisible que rien n'annonce n'est pas une affordance ;
 *  2. **`data-lenis-prevent` sur le panneau, et c'est LA correction du point
 *     « la molette défile la page au lieu du menu ».** `overflow-y: auto` ne
 *     suffit pas quand Lenis tourne : il écoute la molette sur `window` et
 *     appelle `preventDefault`, donc l'événement n'atteint jamais le conteneur
 *     défilant. L'attribut est le seul mécanisme par lequel Lenis rend la
 *     main à un sous-arbre (vérifié dans sa source installée, `lenis.mjs`) ;
 *  3. **les actes se replient.** Dix-sept sujets affichés d'un coup, c'est
 *     une table des matières, pas un repère. L'acte où l'on se trouve est
 *     déplié, les autres tiennent sur une ligne — aucune destination n'est
 *     retirée, elles sont à un clic.
 */

/** Le repli mobile bascule sous cette largeur — la même bascule que la nav. */
const SEUIL_TACTILE = 768;

/**
 * Le délai avant fermeture, en millisecondes.
 *
 * Il ne sert pas à « laisser le temps de lire » : il ferme le trou entre la
 * lisière et le panneau, que le pointeur traverse forcément. À 260 ms, un
 * mouvement un peu lent refermait le menu sous le curseur ; à 550 ms le geste
 * pardonne, sans que le panneau traîne quand on s'en va vraiment.
 */
const DELAI_DE_FERMETURE = 550;

export function RaccourcisFlottants() {
  const lenis = useLenis();
  const { scrollY } = useScroll();
  const [visible, setVisible] = useState(false);
  const [ouvert, setOuvert] = useState(false);
  const [tactile, setTactile] = useState(false);
  const [presents, setPresents] = useState<Set<string>>(new Set());
  const [courant, setCourant] = useState<string | null>(null);
  // `null` = le panneau SUIT la lecture (l'acte courant est déplié). Une
  // chaîne = choix explicite du lecteur, qui prime jusqu'au prochain clic ;
  // `""` = tout replié. Sans cette distinction, déplier un autre acte se
  // ferait défaire au premier défilement.
  const [deplie, setDeplie] = useState<string | null>(null);
  const fermeture = useRef<ReturnType<typeof setTimeout> | null>(null);

  useMotionValueEvent(scrollY, "change", (y) => {
    // Un écran : sur l'accueil, le sommaire cliquable fait déjà ce travail —
    // le bord droit n'apparaît que là où lui n'existe plus.
    setVisible(y > window.innerHeight);
  });

  useEffect(() => {
    const mesurer = () => setTactile(window.innerWidth < SEUIL_TACTILE);
    mesurer();
    window.addEventListener("resize", mesurer);
    return () => window.removeEventListener("resize", mesurer);
  }, []);

  // ⚠ La position INITIALE, lue au montage — et pas seulement au premier
  // changement. `useMotionValueEvent(scrollY, "change")` ne se déclenche que
  // sur un mouvement : une arrivée directe en milieu de page (lien profond
  // `#frais`, restauration de position par le navigateur, retour arrière)
  // laissait le sommaire absent jusqu'au premier coup de molette — un
  // sommaire invisible exactement là où il sert. Constaté à la mesure.
  useEffect(() => {
    const relire = () => setVisible(window.scrollY > window.innerHeight);
    relire();
    window.addEventListener("scroll", relire, { passive: true });
    return () => window.removeEventListener("scroll", relire);
  }, []);

  useEffect(() => {
    if (!visible) setOuvert(false);
  }, [visible]);

  // Ce qui est réellement atteignable, ET la section courante. Les deux se
  // mesurent ensemble parce qu'ils lisent le même DOM.
  useEffect(() => {
    let observateur: IntersectionObserver | null = null;

    const mesurer = () => {
      const tous = NAVIGATEUR_RECHERCHE.flatMap((a) =>
        a.sujets.map((s) => s.ancre),
      );
      const elements = tous
        .map((ancre) => document.getElementById(ancre))
        .filter((e): e is HTMLElement => e !== null);
      setPresents(new Set(elements.map((e) => e.id)));

      // `-45%` en haut et en bas : ne reste « visible » que ce qui croise la
      // bande centrale de l'écran. Sans cette marge, trois scènes hautes
      // seraient actives en même temps et la mise en évidence sauterait.
      observateur?.disconnect();
      observateur = new IntersectionObserver(
        (entrees) => {
          const vue = entrees.find((e) => e.isIntersecting);
          if (vue) setCourant(vue.target.id);
        },
        { rootMargin: "-45% 0px -45% 0px", threshold: 0 },
      );
      elements.forEach((e) => observateur!.observe(e));
    };

    mesurer();
    // ⚠ REMESURE SUR `resize`, et ce n'est pas un choix arbitraire : c'est le
    // signal que la page du récit émet DÉJÀ après chaque arrivée de données
    // (`remesurer()` dans `app/research/page.tsx`, qui existe pour que
    // `useScroll` recale ses bornes). Les scènes d'analyses — calibration,
    // frais, risque, puissance, régimes — ne se montent que plusieurs
    // secondes après le récit : mesuré, le sommaire n'en listait que 11 sur
    // 17, et il manquait exactement les sujets qu'on vient chercher.
    window.addEventListener("resize", mesurer);
    return () => {
      window.removeEventListener("resize", mesurer);
      observateur?.disconnect();
    };
  }, [visible, ouvert]);

  useEffect(() => {
    if (!ouvert) return;
    const auClavier = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOuvert(false);
    };
    window.addEventListener("keydown", auClavier);
    return () => window.removeEventListener("keydown", auClavier);
  }, [ouvert]);

  const aller = useCallback(
    (ancre: string) => {
      setOuvert(false);
      allerA(lenis, ancre);
    },
    [lenis],
  );

  // Fermeture DIFFÉRÉE : sans ce délai, traverser un pixel de vide entre la
  // lisière et le panneau le referme sous le pointeur.
  const annulerFermeture = () => {
    if (fermeture.current) clearTimeout(fermeture.current);
  };
  const fermerBientot = () => {
    annulerFermeture();
    fermeture.current = setTimeout(() => setOuvert(false), DELAI_DE_FERMETURE);
  };
  useEffect(() => () => annulerFermeture(), []);

  const actes = useMemo(
    () =>
      NAVIGATEUR_RECHERCHE.map((a) => ({
        ...a,
        sujets: a.sujets.filter((s) => presents.has(s.ancre)),
      })).filter((a) => a.sujets.length > 0),
    [presents],
  );

  // L'acte où l'on LIT — celui qui contient la section courante. C'est lui
  // qui est déplié par défaut, et c'est tout l'intérêt du repli : le panneau
  // s'ouvre déjà positionné, sans demander au lecteur de se retrouver.
  const acteCourant = useMemo(
    () =>
      actes.find((a) => a.sujets.some((s) => s.ancre === courant))?.acte ??
      actes[0]?.acte ??
      null,
    [actes, courant],
  );
  const acteDeplie = deplie ?? acteCourant;

  // ⚠ PAS de `return null` quand le sommaire est masqué, et ce n'est pas un
  // détail de style : démonter tout le composant le rendrait tributaire d'un
  // état dérivé du défilement, donc absent dans toute situation où cet état
  // ne se met pas à jour. Le motif éprouvé du dépôt est celui-ci — toujours
  // monté, visibilité par l'opacité, et les pointeurs qui SUIVENT l'opacité
  // pour que des éléments invisibles ne captent pas les clics.
  return (
    <>
      {/* ── La lisière : la zone d'OUVERTURE, généreuse et invisible ──
          Sur desktop uniquement — au doigt, une zone qui ne s'ouvre qu'au
          survol serait un sommaire que personne ne trouve. */}
      {!tactile && (
        <div
          style={{ pointerEvents: visible ? "auto" : "none", opacity: visible ? 1 : 0 }}
          onMouseEnter={() => {
            annulerFermeture();
            setOuvert(true);
          }}
          onMouseLeave={fermerBientot}
          onFocus={() => setOuvert(true)}
          className="fixed right-0 top-[12vh] bottom-[12vh] z-40 flex w-14 items-center justify-end pr-2 transition-opacity duration-300"
        >
          {/* Le repère au repos. Une zone d'ouverture qui n'annonce rien
              n'est trouvée que par accident : le filet dit « il y a un bord »,
              le mot dit ce qu'on y trouve. Les deux s'effacent à l'ouverture,
              le panneau prenant le relais. */}
          <motion.div
            aria-hidden
            animate={{ opacity: ouvert ? 0 : 1 }}
            transition={{ duration: 0.2 }}
            className="flex flex-col items-center gap-3"
          >
            <span className="block h-[18vh] w-[1px] bg-gradient-to-b from-transparent to-white/20" />
            <span
              className="font-mono text-[9px] uppercase tracking-[0.28em] text-neutral-500"
              style={{ writingMode: "vertical-rl" }}
            >
              index
            </span>
            <span className="block h-[18vh] w-[1px] bg-gradient-to-b from-white/20 to-transparent" />
          </motion.div>
        </div>
      )}

      {/* ── Le panneau ──
          `data-lenis-prevent` : sans lui, la molette au-dessus du menu
          défile la PAGE. Lenis écoute la molette sur `window` et appelle
          `preventDefault` ; l'événement n'atteint donc jamais ce conteneur,
          quel que soit son `overflow`. */}
      <motion.nav
        aria-label="Research contents"
        data-lenis-prevent
        initial={false}
        animate={{
          opacity: ouvert && visible ? 1 : 0,
          x: ouvert && visible ? 0 : 16,
        }}
        transition={{ duration: 0.22, ease: "easeOut" }}
        style={{ pointerEvents: ouvert && visible ? "auto" : "none" }}
        onMouseEnter={annulerFermeture}
        onMouseLeave={fermerBientot}
        className={cn(
          "fixed right-4 z-40 max-h-[min(72vh,540px)] w-[236px] overflow-y-auto",
          "overscroll-contain border border-white/12 bg-black/95 px-4 py-3.5 backdrop-blur-md",
          tactile ? "bottom-20" : "top-1/2 -translate-y-1/2",
        )}
      >
        <p className="mb-3 font-mono text-[9px] uppercase tracking-[0.26em] text-neutral-600">
          research index
        </p>
        {actes.map((acte) => {
          const ouvertActe = acte.acte === acteDeplie;
          return (
            <div key={acte.acte} className="filet pt-2.5 first:border-t-0 first:pt-0">
              <button
                type="button"
                aria-expanded={ouvertActe}
                onClick={() => setDeplie(ouvertActe ? "" : acte.acte)}
                className={cn(
                  "flex w-full items-center justify-between gap-2 py-1 text-left transition-colors",
                  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                  ouvertActe ? "text-neutral-300" : "text-neutral-500 hover:text-neutral-300",
                )}
              >
                <span className="font-mono text-[9.5px] uppercase tracking-[0.2em]">
                  {acte.acte}
                </span>
                <span
                  aria-hidden
                  className="font-mono text-[9px] tabular-nums text-neutral-600"
                >
                  {ouvertActe ? "−" : acte.sujets.length}
                </span>
              </button>
              {ouvertActe && (
                <ul className="mb-2.5 mt-1.5 space-y-1">
                  {acte.sujets.map((s) => {
                    const actif = s.ancre === courant;
                    return (
                      <li key={s.ancre}>
                        <button
                          type="button"
                          aria-current={actif ? "true" : undefined}
                          onClick={() => aller(`#${s.ancre}`)}
                          className={cn(
                            "flex w-full items-center gap-2 py-0.5 text-left text-[12.5px] leading-snug transition-colors",
                            "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                            actif ? "text-white" : "text-neutral-400 hover:text-neutral-100",
                          )}
                        >
                          {/* Le repère de position courante — un filet, pas
                              une pastille : la direction visuelle exclut la
                              boîte. */}
                          <span
                            aria-hidden
                            className={cn(
                              "block h-[1px] shrink-0 transition-all duration-200",
                              actif ? "w-3 bg-quant-cyan" : "w-1.5 bg-white/20",
                            )}
                          />
                          {s.libelle}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
      </motion.nav>

      {/* ── Les deux écrans où l'on AGIT, plus l'ouverture au doigt ── */}
      <nav
        aria-label="Interactive screens"
        style={{ pointerEvents: visible ? "auto" : "none", opacity: visible ? 1 : 0 }}
        className="fixed bottom-5 right-4 transition-opacity duration-300 z-40 flex items-center gap-3 font-mono text-[10px] uppercase tracking-[0.18em] sm:right-6 sm:gap-4"
      >
        {tactile && (
          <>
            {/* ⚠️ **Cible tactile mesurée à 62 × 15 px** — le doigt en rate
                une sur deux, et c'est le SEUL accès au sommaire sous 768 px.
                Le libellé garde sa taille (l'identité tient à cette
                typographie) ; c'est la ZONE qui grandit, par du remplissage
                et un `min-h` : 44 px est le plancher tactile, et la marge
                négative annule le décalage visuel que le remplissage
                introduirait dans la barre. */}
            <button
              type="button"
              aria-expanded={ouvert}
              onClick={() => setOuvert((o) => !o)}
              className="-my-3 flex min-h-11 min-w-11 items-center justify-center px-3 text-neutral-400 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
            >
              {ouvert ? "close" : "contents"}
            </button>
            <span aria-hidden className="text-neutral-700">
              ·
            </span>
          </>
        )}
        <button
          type="button"
          onClick={() => aller("#atelier")}
          className="text-neutral-400 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          {"try the workshop"}
        </button>
        <span aria-hidden className="text-neutral-700">
          ·
        </span>
        <button
          type="button"
          onClick={() => aller("#salle-des-agents")}
          className="text-neutral-400 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          {"the agents"}
        </button>
      </nav>
    </>
  );
}
