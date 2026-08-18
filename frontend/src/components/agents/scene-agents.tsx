"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";

import { tickerColor } from "@/lib/utils";
import type { AgentEnDirect } from "./types";

/**
 * La chaîne d'agents en volume — la salle, refaite en 3D.
 *
 * **Ce qui remplace quoi, et pourquoi.** La version précédente était une salle
 * en pixel art : des personnages assis à des bureaux. Elle disait vrai (chaque
 * posture venait du journal), mais elle disait aussi autre chose — un registre
 * de jeu vidéo, dans un produit dont l'argument est la rigueur. La scène 3D
 * garde EXACTEMENT la même règle et change de registre.
 *
 * **La règle, inchangée : rien ne s'affiche qui ne soit lu dans le journal.**
 * Un nœud = un agent déclaré par `agents/progress.py`. Sa couleur vient de son
 * rôle (celle de l'ACTIF pour un spécialiste, partagée avec le reste du site),
 * son état vient du journal, et le chiffre affiché sous lui est la vue qu'il a
 * réellement produite avec sa dispersion. Un agent tombé montre SON message
 * d'erreur. Rien n'est écrit pour faire vivant.
 *
 * **Trois positions de conception, chacune avec sa raison :**
 *
 *  1. **La profondeur code l'ÉTAGE du graphe**, jamais un effet. La collecte
 *     est au fond, les auditeurs au premier plan : ce qu'on lit en s'enfonçant
 *     dans l'image est l'ordre d'arêtes de `agents/graph.py`. C'est la règle
 *     que `space-3d.tsx` tient déjà dans le récit — une 3D dont la profondeur
 *     ne signifie rien ment sur la donnée.
 *  2. **La rotation vient du POINTEUR, jamais d'une boucle.** Une scène qui
 *     tourne toute seule attire l'œil en permanence, sur un écran dont le
 *     sujet est ailleurs (le journal met deux à trois minutes). Ici, l'angle
 *     ne bouge que si l'utilisateur bouge — et sous `prefers-reduced-motion`
 *     il ne bouge pas du tout.
 *  3. **Projection calculée à la main, pas de WebGL ni de `preserve-3d`.**
 *     three.js pèserait plus que tout le front réuni, et un empilement de
 *     couches CSS 3D coûte une couche de composition par nœud. Ici : une
 *     projection perspective de treize points (dix lignes d'arithmétique), un
 *     seul SVG, aucune dépendance ajoutée. La contrainte a donné le meilleur
 *     choix — c'est le même raisonnement que `space-3d.tsx`.
 *
 * ⚠️ **Le SVG est décoratif pour un lecteur d'écran** (`aria-hidden`), et
 * l'état réel est servi À CÔTÉ en liste `sr-only`. Une scène en volume n'est
 * pas lisible au clavier ni à la voix ; la cacher sans rien mettre à la place
 * aurait retiré l'information à ceux qui en ont le plus besoin — la salle en
 * pixel art ne proposait, elle, rien du tout.
 */

/* ─────────────────────────── La topologie ────────────────────────────────
   Les étages sont ceux de `agents/graph.py`, dans son ordre d'arêtes. Les
   rôles sont les identifiants réels du journal (`run_agents.py` les déclare) :
   un rôle inventé ici produirait un étage éternellement vide, sans erreur. */
const ETAGES: readonly (readonly string[])[] = [
  ["donnees"],
  ["macro"],
  ["specialiste"],
  ["arbitre"],
  ["maths"],
  ["auditeur"],
];

const TEINTE_PAR_ROLE: Record<string, string> = {
  donnees: "#94a3b8",
  macro: "#8b5cf6",
  arbitre: "#3d9bff",
  maths: "#3d9bff",
  auditeur: "#f472b6",
};

export function teinteAgent(agent: AgentEnDirect): string {
  // Un spécialiste porte la couleur de SON actif — le contrat partagé avec le
  // reste des écrans. La recopier ici la ferait diverger.
  if (agent.role === "specialiste") return tickerColor(agent.nom);
  return TEINTE_PAR_ROLE[agent.role] ?? "#94a3b8";
}

type Point3 = { x: number; y: number; z: number };

/**
 * Place chaque agent dans l'espace, en coordonnées de monde.
 *
 * **Deux orientations, et ce n'est pas un choix esthétique.** En large, la
 * chaîne s'enfonce dans la PROFONDEUR : c'est la lecture la plus juste, chaque
 * étage derrière le précédent. Sous 640 px, ce même axe ne laisse plus que
 * quelques dizaines de pixels par étage — cinq spécialistes s'y recouvrent, et
 * une scène illisible ne dit plus rien de vrai. La chaîne descend alors
 * verticalement, et la profondeur ne porte plus que l'écart INTERNE à un
 * étage. On perd un peu de sens plutôt que toute la lisibilité.
 *
 * Fonction pure : c'est elle qui porte la règle « profondeur = étage », et
 * c'est donc elle qu'un test doit pouvoir interroger.
 */
export function disposer3d(
  agents: AgentEnDirect[],
  vertical: boolean,
): Map<string, Point3 & { etage: number; rang: number; voisins: number }> {
  const pos = new Map<
    string,
    Point3 & { etage: number; rang: number; voisins: number }
  >();
  // ⚠️ En vertical, la bande d'un étage doit loger SES libellés décalés,
  // sinon le dernier cran mord sur l'étage du dessous — mesuré en 390 px, deux
  // recouvrements (« SOL × Arbiter »). Les crans se déduisent des effectifs,
  // donc l'écart entre étages aussi : rien à réajuster à la main.
  const cransMax = Math.max(
    1,
    ...ETAGES.map((roles) =>
      cransDeLibelle(agents.filter((a) => roles.includes(a.role)).length),
    ),
  );
  const PAS_ETAGE = vertical ? 96 + (cransMax - 1) * 52 : 210;
  const ECART = vertical ? 118 : 132;

  ETAGES.forEach((roles, etage) => {
    const siens = agents.filter((a) => roles.includes(a.role));
    // Le rang de l'étage, ramené autour de 0 pour que la scène reste centrée
    // quel que soit le nombre d'étages atteints.
    const rang = etage - (ETAGES.length - 1) / 2;
    siens.forEach((a, i) => {
      const decalage = (i - (siens.length - 1) / 2) * ECART;
      pos.set(a.nom, {
        x: decalage,
        // En vertical, l'étage descend ; en large, il s'éloigne.
        y: vertical ? rang * PAS_ETAGE : 0,
        // Le signe : l'étage 0 (collecte) est le PLUS LOIN, les auditeurs au
        // premier plan. La chaîne vient donc vers le lecteur.
        z: vertical
          ? (i - (siens.length - 1) / 2) * 46
          : rang * PAS_ETAGE,
        etage,
        rang: i,
        voisins: siens.length,
      });
    });
  });
  return pos;
}

/** Les arêtes du graphe — celles de `agents/graph.py`, pas un décor. */
export function aretes3d(agents: AgentEnDirect[]): Array<[string, string]> {
  const noms = (role: string) =>
    agents.filter((a) => a.role === role).map((a) => a.nom);
  const collecte = noms("donnees");
  const macro = noms("macro");
  const specialistes = noms("specialiste");
  const arbitres = noms("arbitre");
  const maths = noms("maths");
  const auditeurs = noms("auditeur");
  const relier = (de: string[], vers: string[]): Array<[string, string]> =>
    de.flatMap((a) => vers.map((b) => [a, b] as [string, string]));
  return [
    ...relier(collecte, macro),
    ...relier(macro, specialistes),
    ...relier(specialistes, arbitres),
    ...relier(arbitres, maths),
    ...relier(maths, auditeurs),
  ];
}

/**
 * Projection perspective : monde → plan de l'image, SANS cadrage.
 *
 * Rotation autour de Y (l'angle que le pointeur pilote), puis autour de X
 * (l'inclinaison), puis division perspective. `s` est le facteur d'échelle du
 * point : il sert au rayon des nœuds ET à leur atténuation — un point lointain
 * est plus petit ET plus sombre, c'est ce qui fait lire la profondeur sans
 * ombre ni brouillard.
 *
 * ⚠️ **Le signe de l'inclinaison n'est pas libre** : un point LOINTAIN doit
 * monter dans l'image, un point proche descendre — c'est ce que fait une
 * caméra qui regarde une table en légère plongée. La première version faisait
 * l'inverse, et la chaîne semblait plonger vers le haut.
 */
function projeter(p: Point3, theta: number, phi: number, focale: number) {
  const ct = Math.cos(theta);
  const st = Math.sin(theta);
  const x1 = p.x * ct + p.z * st;
  const z1 = -p.x * st + p.z * ct;
  const cp = Math.cos(phi);
  const sp = Math.sin(phi);
  const y2 = p.y * cp + z1 * sp;
  const z2 = p.y * sp + z1 * cp;
  const s = focale / (focale - z2);
  return { X0: x1 * s, Y0: y2 * s, s, z: z2 };
}

type Brut = ReturnType<typeof projeter>;
type Projete = { X: number; Y: number; s: number; z: number };

/** Ce qu'il faut réserver AUTOUR du nuage de nœuds : de quoi loger un libellé
 *  centré à gauche comme à droite, et deux lignes de texte sous le plus bas. */
const MARGES = { x: 66, haut: 22, bas: 46 };

/** Le pas d'un cran de décalage de libellé, en pixels d'écran. */
const CRAN = 26;

/**
 * Sur combien de HAUTEURS répartir les libellés d'un étage.
 *
 * ⚠️ Mesuré en 390 px, et le décalage à deux crans ne suffisait pas : cinq
 * spécialistes y disposent de 68 px chacun, quand « rate limit (429) » en
 * mesure 90. Deux crans séparent les voisins immédiats mais ramènent i et i+2
 * à la même ligne, soit 136 px d'écart — encore trop peu pour deux libellés
 * longs. À trois crans, deux libellés de même hauteur sont distants de trois
 * colonnes, et le recouvrement disparaît.
 *
 * Le nombre de crans se DÉDUIT du nombre d'agents de l'étage : il n'y a pas de
 * seuil d'écran écrit à la main, donc rien à réajuster le jour où un sixième
 * actif entre dans la chaîne.
 */
export function cransDeLibelle(voisins: number): number {
  if (voisins >= 4) return 3;
  if (voisins === 3) return 2;
  return 1;
}

/**
 * Cadre la scène dans sa boîte — le calcul qui rend la 3D robuste.
 *
 * ⚠️ **Mesuré au navigateur, et c'était grave** : sans lui, la scène débordait
 * de sa boîte en 390 px — deux nœuds visibles sur treize, le reste dessiné
 * hors cadre — et l'étage des auditeurs se faisait rogner en 1440 px dès que
 * le pointeur poussait l'inclinaison au maximum. Aucune constante réglée à
 * l'œil ne tient cette promesse : l'étendue de l'image dépend de l'angle, du
 * nombre d'agents et de la largeur disponible, donc les trois doivent entrer
 * dans le calcul.
 *
 * On projette d'abord, on mesure l'étendue obtenue, et on l'amène dans la
 * boîte. Le plafond empêche une chaîne à deux agents de se transformer en deux
 * disques géants ; il n'y a pas de plancher, parce qu'une scène compressée
 * reste lisible là où une scène coupée ne l'est pas.
 */
function cadrer(
  points: Brut[],
  boite: { w: number; h: number },
  /** Les crans de libellé descendent SOUS le nœud le plus bas : sans les
   *  compter, le cadrage réserverait une place qui n'est pas la vraie et le
   *  dernier libellé sortirait par le bas. */
  cransMax: number,
): { k: number; dx: number; dy: number } {
  const bas = MARGES.bas + (cransMax - 1) * CRAN;
  if (points.length === 0) return { k: 1, dx: boite.w / 2, dy: boite.h / 2 };
  const xs = points.map((p) => p.X0);
  const ys = points.map((p) => p.Y0);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const utileL = Math.max(1, boite.w - 2 * MARGES.x);
  const utileH = Math.max(1, boite.h - MARGES.haut - bas);
  const k = Math.min(
    1.15,
    utileL / Math.max(1, maxX - minX),
    utileH / Math.max(1, maxY - minY),
  );
  return {
    k,
    dx: boite.w / 2 - ((minX + maxX) / 2) * k,
    dy: MARGES.haut + utileH / 2 - ((minY + maxY) / 2) * k,
  };
}

/** La vue réellement produite, format court : « +2.1% ±0.40 ». */
function vueCourte(a: AgentEnDirect): string | null {
  if (a.vue_pct === null) return null;
  const signe = a.vue_pct >= 0 ? "+" : "−";
  const vue = `${signe}${Math.abs(a.vue_pct).toFixed(1)}%`;
  return a.dispersion_pct !== null
    ? `${vue} ±${Math.abs(a.dispersion_pct).toFixed(2)}`
    : vue;
}

const LIBELLE_ETAT: Record<AgentEnDirect["etat"], string> = {
  en_attente: "waiting",
  en_cours: "working",
  termine: "delivered",
  echec: "failed",
  non_atteint: "never reached",
};

export function SceneAgents({ agents }: { agents: AgentEnDirect[] }) {
  const mouvementReduit = useReducedMotion();
  const boite = useRef<HTMLDivElement>(null);
  const [largeur, setLargeur] = useState(1000);
  // L'angle de vue. Les valeurs de repos ne sont pas nulles : à θ = 0 la
  // chaîne pointe droit vers la caméra et tous les étages se superposent.
  const [angle, setAngle] = useState({ theta: 0.42, phi: 0.24 });
  const enAttenteDeFrame = useRef(false);

  useEffect(() => {
    const n = boite.current;
    if (!n) return;
    const mesurer = () => setLargeur(n.clientWidth || 1000);
    mesurer();
    const ro = new ResizeObserver(mesurer);
    ro.observe(n);
    return () => ro.disconnect();
  }, []);

  /**
   * Le pointeur incline la scène — et SEULEMENT la souris.
   *
   * ⚠️ Au doigt, `pointermove` arrive pendant le défilement de la page : la
   * scène basculerait à chaque geste de lecture, ce qui donne exactement
   * l'impression d'un écran instable qu'on cherche à éviter. Et `touch-action`
   * ne peut pas être la réponse : le bloc fait plus d'un écran de haut, en
   * capturer le geste emprisonnerait le défilement.
   *
   * Le calcul est repoussé à l'image suivante (`requestAnimationFrame`) : sans
   * ça, un `setState` par événement de pointeur rend la scène dix fois plus
   * souvent que l'écran ne s'affiche.
   */
  const suivrePointeur = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (mouvementReduit || e.pointerType !== "mouse") return;
      const n = boite.current;
      if (!n || enAttenteDeFrame.current) return;
      const r = n.getBoundingClientRect();
      const u = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
      const v = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
      enAttenteDeFrame.current = true;
      requestAnimationFrame(() => {
        enAttenteDeFrame.current = false;
        setAngle({ theta: 0.24 + u * 0.36, phi: 0.12 + v * 0.26 });
      });
    },
    [mouvementReduit],
  );

  const vertical = largeur < 640;
  const hauteur = vertical ? 620 : 430;
  const focale = vertical ? 1500 : 2100;

  const pos = disposer3d(agents, vertical);
  const parNom = new Map(agents.map((a) => [a.nom, a]));
  const liens = aretes3d(agents).filter(([a, b]) => pos.has(a) && pos.has(b));

  // Projeter d'abord, cadrer ensuite — l'étendue de l'image n'est connue
  // qu'une fois l'angle appliqué.
  const bruts = agents
    .map((a) => ({ a, q: pos.get(a.nom) }))
    .filter((n): n is { a: AgentEnDirect; q: NonNullable<typeof n.q> } => !!n.q)
    .map(({ a, q }) => ({ a, q, b: projeter(q, angle.theta, angle.phi, focale) }));
  const cransMax = Math.max(
    1,
    ...bruts.map((n) => cransDeLibelle(n.q.voisins)),
  );
  const cadre = cadrer(bruts.map((n) => n.b), { w: largeur, h: hauteur }, cransMax);
  const poser = (b: Brut): Projete => ({
    X: b.X0 * cadre.k + cadre.dx,
    Y: b.Y0 * cadre.k + cadre.dy,
    s: b.s,
    z: b.z,
  });
  // Les nœuds sont dessinés du plus LOINTAIN au plus proche : sans ce tri, un
  // agent du fond se dessinerait par-dessus un agent de devant et la
  // profondeur se contredirait elle-même.
  const noeuds = bruts
    .map(({ a, q, b }) => ({ a, q, p: poser(b) }))
    .sort((x, y) => x.p.z - y.p.z);

  // Les arêtes LISENT la position des nœuds au lieu de la recalculer : une
  // seconde projection donnerait aujourd'hui le même point, et divergerait le
  // jour où l'une des deux gagnerait un décalage.
  const placer = new Map(noeuds.map(({ a, p }) => [a.nom, p]));

  return (
    <div className="relative w-full">
      <div
        ref={boite}
        onPointerMove={suivrePointeur}
        className="relative w-full overflow-hidden rounded-sm"
        style={{
          height: hauteur,
          background:
            "radial-gradient(120% 90% at 50% 12%, #0e131c 0%, #0a0d13 48%, #07080c 100%)",
        }}
      >
        <svg
          aria-hidden="true"
          width="100%"
          height={hauteur}
          className="absolute inset-0 font-mono"
        >
          <Sol
            theta={angle.theta}
            phi={angle.phi}
            focale={focale}
            poser={poser}
            vertical={vertical}
          />

          {liens.map(([a, b]) => {
            const pa = placer.get(a);
            const pb = placer.get(b);
            if (!pa || !pb) return null;
            return (
              <Arete
                key={`${a}->${b}`}
                de={pa}
                vers={pb}
                source={parNom.get(a)}
                cible={parNom.get(b)}
                anime={!mouvementReduit}
              />
            );
          })}

          {/* DEUX passes, et l'ordre est le correctif d'un défaut trouvé à la
              loupe : le disque OPAQUE d'un nœud proche effaçait le libellé
              d'un nœud lointain — « SOL » et son message d'erreur étaient
              recouverts par l'arbitre. Mon détecteur de recouvrement ne
              comparait que du texte à du texte, il ne pouvait pas le voir.
              Les formes d'abord, TOUS les libellés ensuite : le texte est
              l'information, le disque n'est que la géométrie. */}
          {noeuds.map(({ a, p }) => (
            <FormeDuNoeud key={a.nom} agent={a} p={p} cadre={cadre.k} anime={!mouvementReduit} />
          ))}

          {noeuds.map(({ a, q, p }) => (
            <LibelleDuNoeud
              key={a.nom}
              agent={a}
              p={p}
              // ⚠️ Sur une rangée, deux libellés voisins ne doivent jamais
              // être à la même hauteur : à trois agents et plus, la place par
              // agent tombe sous la largeur d'un libellé, et ils se
              // recouvrent. Le même geste que les bulles de la salle qu'on
              // remplace, avec un nombre de crans déduit de l'étage.
              cran={q.rang % cransDeLibelle(q.voisins)}
              cadre={cadre.k}
            />
          ))}
        </svg>
      </div>

      {/* L'état RÉEL, en texte, pour qui ne voit pas la scène. Ce n'est pas une
          traduction approximative : ce sont les mêmes champs du journal que
          les nœuds affichent. */}
      <ul className="sr-only">
        {agents.map((a) => (
          <li key={a.nom}>
            {`${a.libelle} — ${LIBELLE_ETAT[a.etat]}`}
            {a.etat === "termine" && vueCourte(a) ? `, view ${vueCourte(a)}` : ""}
            {a.etat === "echec" && a.message ? `, ${a.message}` : ""}
          </li>
        ))}
      </ul>

      {/* ⚠️ La seconde moitié de cette phrase n'est vraie QUE pour une souris :
          au doigt la scène ne bouge pas (voir `suivrePointeur`), et sous
          mouvement réduit non plus. Annoncer un geste qui ne fait rien envoie
          le lecteur essayer, échouer, et conclure que l'écran est cassé. La
          garde est en CSS parce qu'elle dépend de l'ÉQUIPEMENT, que le rendu
          serveur ne connaît pas — la deviner en JS ferait clignoter la
          phrase. */}
      <p className="mt-3 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-600">
        depth = stage in the chain
        <span className="indice-pointeur"> · move the pointer to look around</span>
      </p>
    </div>
  );
}

/**
 * Le sol : une grille projetée dans le MÊME espace que les nœuds.
 *
 * C'est la seule chose décorative de la scène, et elle a un travail précis —
 * sans plan de référence, des points en perspective flottent et la profondeur
 * ne se lit plus. Elle ne porte aucune donnée, et n'en affiche donc aucune.
 */
function Sol({
  theta,
  phi,
  focale,
  poser,
  vertical,
}: {
  theta: number;
  phi: number;
  focale: number;
  /** Le MÊME cadrage que les nœuds — le passer en paramètre plutôt que le
   *  recalculer est ce qui garantit que la grille et les agents restent dans
   *  un seul espace. Deux cadrages voisins donneraient un sol qui glisse. */
  poser: (b: Brut) => Projete;
  vertical: boolean;
}) {
  const y = vertical ? 340 : 150;
  const demiX = 420;
  const demiZ = vertical ? 240 : 640;
  const p = (x: number, z: number) =>
    poser(projeter({ x, y, z }, theta, phi, focale));
  const lignes: Array<[ReturnType<typeof p>, ReturnType<typeof p>]> = [];
  for (let i = -3; i <= 3; i++) {
    const x = (i / 3) * demiX;
    lignes.push([p(x, -demiZ), p(x, demiZ)]);
  }
  for (let i = -3; i <= 3; i++) {
    const z = (i / 3) * demiZ;
    lignes.push([p(-demiX, z), p(demiX, z)]);
  }
  return (
    <g>
      {lignes.map(([a, b], i) => (
        <line
          key={i}
          x1={a.X}
          y1={a.Y}
          x2={b.X}
          y2={b.Y}
          stroke="rgb(255 255 255 / 0.055)"
          strokeWidth={1}
        />
      ))}
    </g>
  );
}

/**
 * Une arête, et le paquet qui la parcourt.
 *
 * **Le paquet ne circule que si la source a rendu ET que la cible travaille.**
 * C'est ce qui sépare une animation de flux d'un flux : quand un spécialiste
 * tombe, aucun paquet ne part de lui vers l'arbitre, et on VOIT à l'écran que
 * l'arbitre travaille avec une opinion de moins. Cette règle vient de la salle
 * qu'elle remplace, et elle n'a pas bougé.
 */
function Arete({
  de,
  vers,
  source,
  cible,
  anime,
}: {
  de: Projete;
  vers: Projete;
  source?: AgentEnDirect;
  cible?: AgentEnDirect;
  anime: boolean;
}) {
  const transmet =
    source?.etat === "termine" &&
    (cible?.etat === "en_cours" || cible?.etat === "termine");
  const actif = source?.etat === "termine" && cible?.etat === "en_cours";
  const teinte = source ? teinteAgent(source) : "#94a3b8";

  return (
    <g>
      <line
        x1={de.X}
        y1={de.Y}
        x2={vers.X}
        y2={vers.Y}
        stroke={transmet ? `${teinte}4d` : "rgb(255 255 255 / 0.07)"}
        strokeWidth={transmet ? 1.1 : 1}
        strokeDasharray={transmet ? undefined : "3 6"}
      />
      {actif && anime && (
        <motion.circle
          r={2.6}
          fill={teinte}
          initial={false}
          animate={{ cx: [de.X, vers.X], cy: [de.Y, vers.Y] }}
          transition={{ duration: 1.6, repeat: Infinity, ease: "linear" }}
        />
      )}
    </g>
  );
}

/**
 * Le rayon d'un nœud — calculé UNE fois, par la forme comme par le libellé.
 *
 * Le libellé se pose sous le disque, donc il a besoin de son rayon. Recopier
 * la formule dans les deux composants suffirait à ce qu'un ajustement d'un
 * côté décolle les libellés de l'autre.
 */
function rayon(p: Projete, cadre: number): number {
  // Il suit la profondeur ET le cadrage : sur une scène très compressée
  // (mobile), des disques à taille pleine se toucheraient.
  return 13 * p.s * Math.min(1, Math.max(0.55, cadre * 1.7));
}

/** L'opacité d'un agent : la profondeur, et l'effacement de ceux que la
 *  course n'a jamais atteints. */
function opaciteDe(agent: AgentEnDirect, p: Projete): number {
  return agent.etat === "non_atteint" ? 0.28 : Math.min(1, 0.55 + p.s * 0.45);
}

/**
 * La FORME d'un agent : son anneau, son point, sa croix.
 *
 * Séparée du libellé parce que l'ordre de dessin n'est pas le même — voir la
 * raison écrite au point d'appel : un disque opaque de premier plan effaçait
 * le libellé d'un agent du fond.
 */
function FormeDuNoeud({
  agent,
  p,
  cadre,
  anime,
}: {
  agent: AgentEnDirect;
  p: Projete;
  /** Le facteur de cadrage, pour que la taille des disques suive la
   *  compression de la scène. */
  cadre: number;
  anime: boolean;
}) {
  const teinte = teinteAgent(agent);
  const travaille = agent.etat === "en_cours";
  const tombe = agent.etat === "echec";
  const rendu = agent.etat === "termine";
  const r = rayon(p, cadre);
  const couleur = tombe ? "#ff453a" : travaille || rendu ? teinte : "#6b7280";

  return (
    <g opacity={opaciteDe(agent, p)}>
      {/* L'anneau qui bat, et uniquement pendant que l'agent TRAVAILLE.
          L'animation vit dans `globals.css` (`.agent-pouls`) : elle y est une
          TRANSFORMATION, pas un rayon animé — voir la raison écrite là-bas,
          c'est un défaut que le parcours a trouvé. */}
      {travaille && anime && (
        <circle
          className="agent-pouls"
          cx={p.X}
          cy={p.Y}
          r={r}
          fill="none"
          stroke={teinte}
          strokeWidth={1}
        />
      )}
      <circle
        cx={p.X}
        cy={p.Y}
        r={r}
        fill="#0a0d13"
        stroke={couleur}
        strokeWidth={travaille ? 1.6 : 1}
        strokeDasharray={agent.etat === "en_attente" ? "2 3" : undefined}
      />
      {rendu && <circle cx={p.X} cy={p.Y} r={r * 0.34} fill={couleur} />}
      {tombe && (
        <g stroke={couleur} strokeWidth={1.4}>
          <line x1={p.X - r * 0.4} y1={p.Y - r * 0.4} x2={p.X + r * 0.4} y2={p.Y + r * 0.4} />
          <line x1={p.X + r * 0.4} y1={p.Y - r * 0.4} x2={p.X - r * 0.4} y2={p.Y + r * 0.4} />
        </g>
      )}
    </g>
  );
}

/**
 * Le NOM d'un agent et ce qu'il a produit.
 *
 * Le texte garde une taille FIXE quand tout le reste suit la profondeur : un
 * chiffre qu'on doit pouvoir lire ne rapetisse pas parce qu'il est loin, et
 * une vue à 6 px ne serait plus une information.
 *
 * ⚠️ Le liseré (`paintOrder="stroke"`) peint le fond SOUS le glyphe : sans lui,
 * les arêtes du graphe barrent les mots. C'est la même raison qui met tous les
 * libellés en seconde passe.
 */
function LibelleDuNoeud({
  agent,
  p,
  cran,
  cadre,
}: {
  agent: AgentEnDirect;
  p: Projete;
  cran: number;
  cadre: number;
}) {
  const teinte = teinteAgent(agent);
  const travaille = agent.etat === "en_cours";
  const tombe = agent.etat === "echec";
  const absent = agent.etat === "non_atteint";
  const rendu = agent.etat === "termine";
  const r = rayon(p, cadre);

  const valeur = rendu
    ? (vueCourte(agent) ?? agent.detail?.slice(0, 26) ?? null)
    : tombe
      ? (agent.message ?? "failed").slice(0, 30)
      : travaille
        ? (agent.detail?.slice(0, 26) ?? "working…")
        : null;

  return (
    <g opacity={opaciteDe(agent, p)}>
      <text
        x={p.X}
        y={p.Y + r + 15 + cran * CRAN}
        textAnchor="middle"
        fontSize={10.5}
        letterSpacing="0.04em"
        fill={tombe ? "#ff453a" : absent ? "#6b7280" : "#d4d4d8"}
        stroke="#0a0d13"
        strokeWidth={3}
        paintOrder="stroke"
      >
        {agent.libelle}
      </text>
      {valeur && (
        <text
          x={p.X}
          y={p.Y + r + 28 + cran * CRAN}
          textAnchor="middle"
          fontSize={10}
          fill={tombe ? "rgb(255 69 58 / 0.85)" : travaille ? teinte : "#9d9da6"}
          stroke="#0a0d13"
          strokeWidth={3}
          paintOrder="stroke"
        >
          {valeur}
        </text>
      )}
    </g>
  );
}
