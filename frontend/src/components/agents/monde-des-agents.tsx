"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { PixelAgent } from "./pixel-agent";
import type { AgentEnDirect } from "./types";
import { tickerColor } from "@/lib/utils";

/**
 * Le monde où les agents travaillent — une salle, pas une grille de cartes.
 *
 * **La règle qui tient toute la scène : rien ne bouge sans raison lue dans
 * les données.** Un décor de jeu vidéo est facile à animer au hasard ; le
 * faire respirer à partir de l'état réel de la chaîne l'est moins, et c'est
 * la seule version qui vaut d'être montrée à un lecteur critique.
 *
 * Ce qui est vrai à l'écran, et d'où ça vient :
 *
 *  - la **position** de chaque personnage suit sa place dans le graphe —
 *    collecte à gauche, spécialistes au centre, arbitre puis optimiseur à
 *    droite, auditeurs au fond. C'est la topologie de `agents/graph.py`,
 *    dessinée ;
 *  - les **paquets qui circulent** suivent les arêtes RÉELLES du graphe, et
 *    seulement quand la source a rendu et que la cible travaille. Aucun
 *    paquet ne part d'un agent qui n'a rien produit ;
 *  - les **bulles** ne contiennent que ce que l'agent a réellement dit : sa
 *    vue et sa dispersion s'il a rendu, son message d'erreur s'il est tombé.
 *    Jamais de phrase inventée pour faire vivant — ce serait exactement le
 *    genre de faux que le reste du projet s'interdit ;
 *  - le **balancement** au repos est la seule chose purement décorative, et
 *    il est de deux pixels.
 */

// ⚠️ Le type n'est PLUS déclaré ici. Il vit dans `./types`, seul bien commun
// des trois visages de la salle : tant qu'il habitait un composant de rendu,
// en supprimer un cassait les autres — ce qui est exactement arrivé quand le
// pixel art a été retiré.

/** Repère du monde, en pixels. Le conteneur le met à l'échelle. */
const L = 1000;
const H = 470;

const TEINTE_PAR_ROLE: Record<string, string> = {
  donnees: "#94a3b8",
  macro: "#8b5cf6",
  arbitre: "#3d9bff",
  maths: "#3d9bff",
  auditeur: "#f472b6",
};

function teinteAgent(agent: AgentEnDirect): string {
  if (agent.role === "specialiste") return tickerColor(agent.nom);
  return TEINTE_PAR_ROLE[agent.role] ?? "#94a3b8";
}

/**
 * Place chaque agent selon son rôle, dans l'ordre du graphe.
 *
 * Les positions sont calculées et non écrites en dur : la chaîne compte cinq
 * spécialistes aujourd'hui, et une liste figée se désaligneraient dès qu'un
 * actif serait ajouté côté Python.
 */
function disposer(agents: AgentEnDirect[]): Map<string, { x: number; y: number }> {
  const pos = new Map<string, { x: number; y: number }>();
  const specialistes = agents.filter((a) => a.role === "specialiste");
  const auditeurs = agents.filter((a) => a.role === "auditeur");

  pos.set("collecte", { x: 74, y: 322 });
  pos.set("macro", { x: 186, y: 208 });

  // Pas de 100 px : une bulle mesure environ 110 px, et un pas plus
  // serré les faisait se recouvrir deux à deux — constaté au rendu.
  const x0 = 286;
  const pas = specialistes.length > 1 ? 400 / (specialistes.length - 1) : 0;
  specialistes.forEach((a, i) => pos.set(a.nom, { x: x0 + i * pas, y: 348 }));

  pos.set("mere", { x: 726, y: 206 });
  pos.set("optimiseur", { x: 838, y: 330 });
  auditeurs.forEach((a, i) =>
    pos.set(a.nom, { x: 940, y: 150 + i * 96 }),
  );
  return pos;
}

/** Les arêtes du graphe. Ce sont celles de `agents/graph.py`, pas un décor. */
function aretes(agents: AgentEnDirect[]): Array<[string, string]> {
  const specialistes = agents.filter((a) => a.role === "specialiste").map((a) => a.nom);
  const auditeurs = agents.filter((a) => a.role === "auditeur").map((a) => a.nom);
  return [
    ["collecte", "macro"],
    ...specialistes.map((s) => ["macro", s] as [string, string]),
    ...specialistes.map((s) => [s, "mere"] as [string, string]),
    ["mere", "optimiseur"],
    ...auditeurs.map((a) => ["optimiseur", a] as [string, string]),
  ];
}

/**
 * Le battement d'animation, porté PAR LA SALLE et non par son parent.
 *
 * ⚠️ Il l'était autrefois : `salle-des-agents` incrémentait un compteur et
 * re-rendait toute la section à chaque image. Deux raisons de ne pas y
 * revenir — la salle porte le sondage du journal, et le dépôt n'y tolère
 * qu'UN `setInterval` (un second, sans condition d'arrêt, avait déjà rouvert
 * une fuite de requêtes) ; et re-rendre la page entière pour balancer des
 * personnages de deux pixels est un coût qu'on paie pour rien.
 *
 * 6 images/seconde : c'est la cadence d'un sprite, pas celle d'un écran. La
 * monter n'ajouterait aucune information et ferait travailler le navigateur.
 */
function useBattement(actif: boolean): number {
  const [image, setImage] = useState(0);
  useEffect(() => {
    // Sous mouvement réduit, la scène reste LISIBLE mais ne balance plus :
    // l'information est dans la posture, jamais dans l'oscillation.
    if (!actif || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const t = setInterval(() => setImage((i) => (i + 1) % 60), 166);
    return () => clearInterval(t);
  }, [actif]);
  return image;
}

export function MondeDesAgents({
  agents,
}: {
  agents: AgentEnDirect[];
}) {
  // On n'anime que s'il y a quelque chose à regarder : une course terminée
  // ou jamais lancée n'a aucune raison de faire tourner un minuteur.
  const image = useBattement(agents.some((x) => x.etat === "en_cours"));
  const pos = disposer(agents);
  const parNom = new Map(agents.map((a) => [a.nom, a]));
  const liens = aretes(agents).filter(([a, b]) => pos.has(a) && pos.has(b));

  return (
    <div
      className="relative w-full overflow-hidden"
      style={{
        aspectRatio: `${L} / ${H}`,
        background:
          "linear-gradient(180deg, #0c1018 0%, #0a0d13 55%, #080a0f 100%)",
      }}
    >
      <div
        className="absolute left-0 top-0 origin-top-left"
        style={{
          width: L,
          height: H,
          // Mise à l'échelle par transformation plutôt que par unités
          // relatives : les pixels des personnages restent des multiples
          // entiers du même facteur, donc l'art ne bave pas.
          transform: `scale(var(--echelle))`,
        }}
        ref={(n) => {
          if (!n?.parentElement) return;
          const parent = n.parentElement;
          const appliquer = () =>
            n.style.setProperty("--echelle", String(parent.clientWidth / L));
          appliquer();
          const ro = new ResizeObserver(appliquer);
          ro.observe(parent);
          // ⚠️ CEINTURE, et pas un correctif : la mise à l'échelle de la
          // pièce maîtresse du produit ne doit pas reposer sur un mécanisme
          // unique. Mesuré le 2026-08-13 — un `ResizeObserver` n'est PAS
          // livré dans un pane de navigateur gelé (témoin indépendant : 0
          // notification), et la scène restait alors à l'échelle du bureau
          // dans un cadre de téléphone. Le pane gelé est un artefact
          // d'instrumentation ; un onglet en arrière-plan, lui, est réel.
          window.addEventListener("resize", appliquer);
          // Le nettoyage RENVOYÉ par la callback de ref — React 19 l'appelle
          // au détachement. Sans lui, chaque rendu laissait un observateur de
          // plus derrière lui, et la salle se rend toutes les 1,2 s pendant
          // toute la durée d'une course : trois minutes de course, cent
          // cinquante observateurs vivants sur le même élément.
          return () => {
            ro.disconnect();
            window.removeEventListener("resize", appliquer);
          };
        }}
      >
        <Decor />

        <svg width={L} height={H} className="absolute inset-0">
          {liens.map(([a, b]) => (
            <Lien
              key={`${a}->${b}`}
              de={pos.get(a)!}
              vers={pos.get(b)!}
              source={parNom.get(a)}
              cible={parNom.get(b)}
            />
          ))}
        </svg>

        {agents.map((agent, i) => {
          const p = pos.get(agent.nom);
          if (!p) return null;
          return (
            <Personnage
              key={agent.nom}
              agent={agent}
              x={p.x}
              y={p.y}
              image={image}
              rang={i}
            />
          );
        })}
      </div>
    </div>
  );
}

/**
 * Le fond : sol quadrillé, horizon, et une fenêtre sur le marché.
 *
 * Il ne porte aucune donnée — c'est le seul endroit de la scène où le
 * décoratif est assumé. Son rôle est de donner un SOL : sans lui, les
 * personnages flottent et la salle ne se lit pas comme un lieu.
 */
function Decor() {
  return (
    <div className="pointer-events-none absolute inset-0">
      {/* Ligne d'horizon : sépare le mur du sol. */}
      <div
        className="absolute inset-x-0"
        style={{ top: 128, height: 1, background: "rgb(255 255 255 / 0.07)" }}
      />
      {/* Sol en damier, en fuite vers l'horizon. */}
      <div
        className="absolute inset-x-0"
        style={{
          top: 128,
          bottom: 0,
          backgroundImage:
            "repeating-linear-gradient(90deg, rgb(255 255 255 / 0.035) 0 1px, transparent 1px 56px)," +
            "repeating-linear-gradient(0deg, rgb(255 255 255 / 0.03) 0 1px, transparent 1px 44px)",
          maskImage: "linear-gradient(180deg, transparent, black 30%, black)",
        }}
      />
      {/* Fenêtre du fond : des chandeliers, purement d'ambiance — ils ne
          prétendent afficher aucun prix, et n'en portent donc aucun. */}
      <div
        className="absolute rounded-sm border"
        style={{
          left: 40, top: 26, width: 250, height: 84,
          borderColor: "rgb(255 255 255 / 0.08)",
          background: "rgb(34 211 238 / 0.03)",
        }}
      >
        {[14, 34, 54, 74, 94, 114, 134, 154, 174, 194, 214, 234].map((x, i) => {
          const h = 14 + ((i * 37) % 46);
          const hausse = i % 3 !== 1;
          return (
            <span
              key={x}
              className="absolute"
              style={{
                left: x, bottom: 12 + ((i * 13) % 18), width: 6, height: h,
                background: hausse ? "rgb(52 211 153 / 0.45)" : "rgb(248 113 113 / 0.45)",
              }}
            />
          );
        })}
      </div>
      <div
        className="absolute font-mono uppercase"
        style={{ left: 44, top: 116, fontSize: 8, letterSpacing: "0.2em", color: "rgb(255 255 255 / 0.2)" }}
      >
        market
      </div>
    </div>
  );
}

/**
 * Une arête du graphe, et le paquet qui la parcourt.
 *
 * **Le paquet ne circule que si la source a rendu ET que la cible travaille.**
 * C'est ce qui fait la différence entre une animation de flux et un flux :
 * quand un spécialiste échoue, aucun paquet ne part de lui vers l'arbitre, et
 * on voit à l'écran que l'arbitre travaille avec une opinion de moins.
 */
function Lien({
  de,
  vers,
  source,
  cible,
}: {
  de: { x: number; y: number };
  vers: { x: number; y: number };
  source?: AgentEnDirect;
  cible?: AgentEnDirect;
}) {
  const transmet =
    source?.etat === "termine" &&
    (cible?.etat === "en_cours" || cible?.etat === "termine");
  const actif = source?.etat === "termine" && cible?.etat === "en_cours";
  const teinte = source ? teinteAgent(source) : "#94a3b8";

  return (
    <g>
      <line
        x1={de.x} y1={de.y - 14} x2={vers.x} y2={vers.y - 14}
        stroke={transmet ? `${teinte}55` : "rgb(255 255 255 / 0.05)"}
        strokeWidth={1}
        strokeDasharray={transmet ? undefined : "3 5"}
      />
      {actif && (
        <motion.circle
          r={3}
          fill={teinte}
          initial={{ cx: de.x, cy: de.y - 14 }}
          animate={{ cx: [de.x, vers.x], cy: [de.y - 14, vers.y - 14] }}
          transition={{ duration: 1.6, repeat: Infinity, ease: "linear" }}
        />
      )}
    </g>
  );
}

function Personnage({
  agent,
  x,
  y,
  image,
  rang,
}: {
  agent: AgentEnDirect;
  x: number;
  y: number;
  image: number;
  rang: number;
}) {
  const teinte = teinteAgent(agent);
  const travaille = agent.etat === "en_cours";
  const tombe = agent.etat === "echec";

  // Balancement au repos : deux pixels, et déphasé par agent pour que la
  // salle ne respire pas d'un seul bloc — c'est la seule chose purement
  // décorative de la scène, et elle est volontairement minuscule.
  const dephasage = agent.nom.charCodeAt(0) % 3;
  const balancement = travaille ? 0 : ((image + dephasage) % 4 < 2 ? 0 : 1);

  return (
    <div className="absolute" style={{ left: x, top: y, transform: "translate(-50%, -100%)" }}>
      <Bulle agent={agent} teinte={teinte} rang={rang} />

      <div style={{ transform: `translateY(${balancement}px)` }}>
        <PixelAgent etat={agent.etat} teinte={teinte} taille={3} image={image} />
      </div>

      {/* Le poste de travail : un bureau sous chaque personnage. C'est lui
          qui transforme cinq silhouettes alignées en une salle. */}
      <div
        className="absolute left-1/2 -translate-x-1/2"
        style={{ top: 42, width: 44, height: 6, background: "#151a22",
                 borderTop: `1px solid ${travaille ? teinte : "#222a35"}` }}
      />
      {/* L'ombre portée : elle ancre le personnage au sol. */}
      <div
        className="absolute left-1/2 -translate-x-1/2 rounded-full"
        style={{
          top: 48, width: 34, height: 4,
          background: travaille ? `${teinte}33` : "rgb(0 0 0 / 0.5)",
          filter: "blur(2px)",
        }}
      />

      <div
        className="absolute left-1/2 w-[92px] -translate-x-1/2 text-center font-mono"
        style={{ top: 56, fontSize: 9, letterSpacing: "0.06em",
                 color: tombe ? "#f87171" : travaille ? teinte : "#8b929e" }}
      >
        {agent.libelle}
      </div>
    </div>
  );
}

/**
 * La bulle de dialogue.
 *
 * Elle ne contient QUE ce que l'agent a réellement produit. Écrire « je
 * pense que le Bitcoin va monter » ferait vivant et serait faux : l'agent n'a
 * jamais écrit cette phrase, il a rendu un nombre et une dispersion. C'est ce
 * nombre qu'on affiche.
 */
function Bulle({
  agent,
  teinte,
  rang,
}: {
  agent: AgentEnDirect;
  teinte: string;
  rang: number;
}) {
  let texte: string | null = null;
  let ton = teinte;

  if (agent.etat === "echec") {
    texte = agent.message?.slice(0, 22) ?? "failed";
    ton = "#f87171";
  } else if (agent.etat === "en_cours") {
    texte = (agent.detail ?? "…").slice(0, 20);
  } else if (agent.etat === "termine") {
    if (agent.vue_pct !== null) {
      const signe = agent.vue_pct >= 0 ? "+" : "−";
      const vue = `${signe}${Math.abs(agent.vue_pct).toFixed(1)}%`;
      texte =
        agent.dispersion_pct !== null
          ? `${vue} ±${Math.abs(agent.dispersion_pct).toFixed(2)}`
          : vue;
    } else if (agent.detail) {
      texte = agent.detail.slice(0, 20);
    }
  }

  if (!texte) return null;

  return (
    <motion.div
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap rounded-[3px] border px-1.5 py-[3px] font-mono"
      style={{
        // Décalage alterné : sur une rangée, deux bulles voisines ne
        // doivent jamais être à la même hauteur, sinon elles se recouvrent
        // dès que le texte dépasse l'écart entre deux personnages.
        bottom: 50 + (rang % 2) * 17,
        fontSize: 9,
        lineHeight: 1.35,
        color: ton,
        borderColor: `${ton}44`,
        background: "#0c0f14",
      }}
    >
      {texte}
      {/* La pointe de la bulle, en pixels pleins pour rester dans le style. */}
      <span
        className="absolute left-1/2 -translate-x-1/2"
        style={{ bottom: -4, width: 4, height: 4, background: "#0c0f14",
                 borderRight: `1px solid ${ton}44`, borderBottom: `1px solid ${ton}44`,
                 transform: "translateX(-50%) rotate(45deg)" }}
      />
    </motion.div>
  );
}
