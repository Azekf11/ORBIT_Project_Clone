"use client";

/**
 * Un agent, dessiné en pixels.
 *
 * **Pourquoi du pixel dessiné en CSS plutôt qu'un sprite image.** Le projet
 * s'interdit les ressources distantes, et un lot de PNG poserait deux
 * problèmes de plus : il faudrait le régénérer pour chaque nouvel actif, et
 * la palette d'un actif — celle que partagent tous les écrans et les
 * icônes — ne pourrait pas y entrer sans refaire les images. Ici la couleur
 * est un paramètre : le même personnage sert BTC en cyan et SOL en vert.
 *
 * Chaque personnage est une grille de caractères. Un caractère = un pixel,
 * et la table `PALETTE` traduit :
 *
 *   `.` transparent   `o` contour    `p` peau
 *   `c` couleur de l'actif          `d` couleur assombrie (ombre)
 *   `w` blanc (yeux, écran)         `k` noir (pupilles)
 *
 * Écrire les personnages en texte plutôt qu'en coordonnées est délibéré : on
 * les RELIT, donc on peut les corriger. Une liste de rectangles ne se relit
 * pas.
 */

/**
 * `non_atteint` : la course s'est arrêtée AVANT cet agent, il n'aura pas lieu.
 *
 * Distinct de `en_attente`, et la distinction se voit à l'écran. Sur une
 * course finie, « en attente » se lit « il va démarrer » : onze personnages
 * dans cette posture donnaient l'impression d'une vue en direct gelée — c'est
 * exactement le retour « la carte des agents ne fonctionne pas ». Le
 * personnage non atteint garde la posture de repos mais s'efface : présent
 * dans le graphe, absent de CETTE exécution.
 */
// ⚠️ Le type vient de `./types`, la source COMMUNE aux trois visages de la
// salle (pixel art, flux, scène). Une seconde déclaration ici finirait par
// diverger du journal que `backend/agents/progress.py` écrit — et un état
// ajouté côté Python n'apparaîtrait que dans un visage sur deux.
export type { EtatAgent } from "./types";
import type { EtatAgent } from "./types";

/** 12 × 14. Le corps change de posture selon l'état ; la tête ne bouge pas. */
const CORPS: Record<EtatAgent, string[]> = {
  // Jamais atteint : même posture de repos, mais le composant l'affiche à
  // basse opacité. La posture ne change pas parce qu'il ne s'est RIEN passé —
  // inventer une pose « annulé » suggérerait une action qui n'a pas eu lieu.
  get non_atteint() {
    return CORPS.en_attente;
  },
  // Au repos : bras le long du corps, yeux mi-clos.
  en_attente: [
    "....oooo....",
    "...opppo....",
    "..opppppo...",
    "..opkppkpo..",
    "..opppppo...",
    "...oppppo...",
    "....oooo....",
    "...occcco...",
    "..occcccco..",
    ".oc.cccc.co.",
    ".oo.cccc.oo.",
    "....cccc....",
    "....dd.dd...",
    "....oo.oo...",
  ],
  // Au travail : penché en avant, un bras levé — la trame qui alterne donne
  // le mouvement, sans qu'aucune image ne soit rechargée.
  en_cours: [
    "..o.........",
    ".ooooo......",
    "..opppo.....",
    "..opwpwo....",
    "..opppppo...",
    "...oppppo...",
    "....oooo....",
    "..oocccco...",
    ".oc.ccccco..",
    ".oo.cccccco.",
    "....cccc....",
    "....cccc....",
    "...dd..dd...",
    "...oo..oo...",
  ],
  // Rendu : bras levés.
  termine: [
    ".o........o.",
    ".oo.oooo.oo.",
    "..o.oppo.o..",
    "..oopwwpoo..",
    "..opppppo...",
    "...oppppo...",
    "....oooo....",
    "...occcco...",
    "..occcccco..",
    "...cccccc...",
    "....cccc....",
    "....cccc....",
    "....dd.dd...",
    "....oo.oo...",
  ],
  // Échec : affaissé, tête basse.
  echec: [
    "............",
    "............",
    "....oooo....",
    "...opppo....",
    "..opkppkpo..",
    "..oppppppo..",
    "...oooooo...",
    "...odddddo..",
    "..od.dddd.o.",
    "..oo.dddd.oo",
    ".....dddd...",
    ".....dd.dd..",
    ".....oo.oo..",
    "............",
  ],
};

const NOIR = "#0b0d10";
const CONTOUR = "#141920";
const PEAU = "#f2c9a0";

function couleurPixel(c: string, teinte: string, sombre: string): string | null {
  switch (c) {
    case "o": return CONTOUR;
    case "p": return PEAU;
    case "c": return teinte;
    case "d": return sombre;
    case "w": return "#ffffff";
    case "k": return NOIR;
    default: return null;
  }
}

/** Assombrit une couleur hexadécimale, pour l'ombre du personnage. */
function assombrir(hex: string, facteur = 0.55): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const r = Math.round(((n >> 16) & 255) * facteur);
  const v = Math.round(((n >> 8) & 255) * facteur);
  const b = Math.round((n & 255) * facteur);
  return `rgb(${r} ${v} ${b})`;
}

export function PixelAgent({
  etat,
  teinte,
  taille = 4,
  /** Alterne la trame « au travail » : c'est ce qui donne l'animation. */
  image = 0,
}: {
  etat: EtatAgent;
  teinte: string;
  taille?: number;
  image?: number;
}) {
  // Le personnage jamais atteint garde la posture de repos, mais s'efface :
  // il fait partie du graphe, pas de CETTE exécution. Un état inconnu retombe
  // aussi sur le repos — une version antérieure du journal ne doit pas faire
  // planter la page sur un `grille[0]` indéfini.
  const grille = CORPS[etat] ?? CORPS.en_attente;
  const sombre = assombrir(teinte);
  const largeur = grille[0].length;

  // L'animation « au travail » : la grille est décalée d'un pixel vers le
  // haut une image sur deux. Deux poses suffisent à lire un mouvement — c'est
  // la convention des jeux 8 bits, et elle évite d'écrire quatre grilles.
  const decalage = etat === "en_cours" && image % 2 === 1 ? -taille : 0;

  return (
    <div
      className="relative"
      style={{
        width: largeur * taille,
        height: grille.length * taille,
        // `crispEdges` : sans lui le navigateur lisse les bords et le pixel
        // art devient une bouillie floue à l'agrandissement.
        imageRendering: "pixelated",
        transform: `translateY(${decalage}px)`,
        transition: "transform 90ms steps(1)",
        opacity: etat === "non_atteint" ? 0.22 : 1,
      }}
      aria-hidden="true"
    >
      {grille.map((ligne, y) =>
        [...ligne].map((c, x) => {
          const couleur = couleurPixel(c, teinte, sombre);
          if (!couleur) return null;
          return (
            <span
              key={`${x}-${y}`}
              style={{
                position: "absolute",
                left: x * taille,
                top: y * taille,
                width: taille,
                height: taille,
                background: couleur,
              }}
            />
          );
        }),
      )}
    </div>
  );
}
