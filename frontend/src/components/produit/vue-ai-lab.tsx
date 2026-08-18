"use client";

import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { EnTetePage } from "@/components/produit/commun";
import { Terme } from "@/components/ui";
import { cn } from "@/lib/utils";

/**
 * L'AI Lab — la chaîne d'agents expliquée, en abstrait.
 *
 * **Pourquoi cette page existe alors que `/ai` montre déjà la chaîne.** `/ai`
 * porte la salle des agents : des personnages en pixel art branchés sur le
 * journal RÉEL d'une exécution. C'est une démonstration technique, et elle est
 * honnête — un agent qui tombe s'affaisse à l'écran parce qu'il est vraiment
 * tombé. Mais elle ne répond pas à la question qu'un visiteur pose d'abord :
 * *qu'est-ce que ces dix agents FONT, et lequel décide ?* Elle ne peut pas y
 * répondre, d'ailleurs : elle est vide tant qu'aucune exécution n'a eu lieu,
 * et une exécution coûte trois minutes et une part du quota du jour.
 *
 * Cette page-ci ne dépend d'AUCUNE donnée. Elle se rend toujours, à l'identique,
 * sans un appel réseau — parce qu'expliquer un mécanisme ne doit pas dépendre
 * de son exécution. C'est aussi ce qui permet de la lire avant de décider si
 * l'on veut dépenser un lancement.
 *
 * **La grammaire visuelle est celle du reste du site**, pas celle des
 * personnages : nœuds géométriques, filets d'un pixel, monospace pour les
 * identifiants, une seule teinte d'accent. Le pixel art était un choix juste
 * pour une salle qu'on regarde travailler ; il jure partout ailleurs.
 *
 * ⚠️ **Les six étapes sont celles de `backend/agents/graph.py`, dans son ordre
 * d'arêtes** — `collecte_donnees → agent_macro → agent_actif → agent_mere →
 * optimiseur → {auditeur_donnees, auditeur_calculs, analyste_resultats}`. Une
 * page pédagogique qui simplifierait le graphe raconterait un système qui
 * n'existe pas, et c'est précisément le reproche que ce projet adresse aux
 * schémas d'architecture.
 *
 * **La colonne `nature` porte l'argument central du dépôt.** Sur six étapes,
 * deux sont entièrement déterministes — dont celle qui DÉCIDE de l'allocation.
 * C'est le principe n°4, lisible d'un coup d'œil au lieu d'être asséné.
 */

type Nature = "modele" | "code" | "mixte";

const NATURES: Record<Nature, { libelle: string; classe: string }> = {
  modele: { libelle: "AI", classe: "text-quant-cyan border-quant-cyan/40" },
  code: { libelle: "Deterministic", classe: "text-neutral-300 border-white/25" },
  mixte: { libelle: "AI + checks", classe: "text-neutral-400 border-white/15" },
};

const ETAPES: {
  cle: string;
  numero: string;
  titre: string;
  /** Une phrase, compréhensible sans rien connaître du domaine. */
  simple: string;
  /** Ce qui se passe vraiment, pour qui veut savoir. */
  precis: string;
  nature: Nature;
  /** Ce que l'étape REÇOIT et ce qu'elle REND — dit avec les mots des
   *  données réelles, jamais un schéma idéalisé. */
  entree: string;
  sortie: string;
  /** Le nœud correspondant dans `backend/agents/graph.py`. */
  noeud: string;
  /** Combien d'exemplaires tournent réellement. */
  compte?: string;
}[] = [
  {
    cle: "collecte",
    entree: "network requests to Binance, Kraken, CoinGecko, FRED",
    sortie: "prices, capitalisations, rates",
    numero: "01",
    titre: "Data collection",
    simple: "Goes and gets the real numbers.",
    precis:
      "Prices from Binance and Kraken, market capitalisations from CoinGecko, rates from FRED. No model is called here. If a source is unavailable the run stops — it never substitutes a made-up value.",
    nature: "code",
    noeud: "collecte_donnees",
  },
  {
    cle: "macro",
    entree: "the rate and macro series just collected",
    sortie: "one shared macro note",
    numero: "02",
    titre: "Macro agent",
    simple: "Reads the wider picture, once, for everybody.",
    precis:
      "One agent reads the rate and macro series and writes the shared context. Running it once rather than per asset is what keeps the five asset agents looking at the same world.",
    nature: "modele",
    noeud: "agent_macro",
  },
  {
    cle: "actifs",
    entree: "180 days of market history + the macro note",
    sortie: "a numeric 30-day view per asset, with its consistency",
    numero: "03",
    titre: "Asset agents",
    simple: "One specialist per coin, each asked the same question three times.",
    precis:
      "Each agent returns a numeric view — “this asset should return x % over 30 days”. Asking three times is the measurement: the spread between the answers becomes the consistency score. A model is never asked how confident it is.",
    nature: "modele",
    noeud: "agent_actif",
    compte: "× 5",
  },
  {
    cle: "mere",
    entree: "the five specialist views",
    sortie: "consolidated views — attenuated at most, never amplified",
    numero: "04",
    titre: "Chief agent",
    simple: "Settles the five opinions into one — and the code holds its hand.",
    precis:
      "It may attenuate a specialist's view. It may not flip a sign, exceed a specialist on that specialist's own asset, or raise a confidence — these bounds are enforced in code, not asked for in a prompt. Measured on the published campaign: 17 attempted overshoots out of 155 were refused.",
    nature: "modele",
    noeud: "agent_mere",
  },
  {
    cle: "optimiseur",
    entree: "views, confidences, covariance, market capitalisations",
    sortie: "portfolio weights",
    numero: "05",
    titre: "Portfolio optimiser",
    simple: "Turns opinions into actual weights. No AI in this step.",
    precis:
      "Black-Litterman blends the market's own equilibrium with the views, weighted by their measured consistency. This is the step that decides the allocation, and it is pure mathematics — the same inputs always produce the same weights.",
    nature: "code",
    noeud: "optimiseur",
  },
  {
    cle: "auditeurs",
    entree: "the allocation and everything that produced it",
    sortie: "three verdicts, computed from deterministic checks",
    numero: "06",
    titre: "Reviewers",
    simple: "Three checks on what just came out.",
    precis:
      "Data, arithmetic and results. The verdict itself is computed from deterministic checks — the model writes the summary but cannot declare a result compliant when a critical check failed. That rule exists because it once did.",
    nature: "mixte",
    noeud: "auditeur_donnees · auditeur_calculs · analyste_resultats",
    compte: "× 3",
  },
];

export function VueAiLab() {
  const mouvementReduit = useReducedMotion();

  return (
    <main className="relative mx-auto w-full max-w-[1280px] px-5 pb-24 pt-24 sm:px-6">
      <EnTetePage
        surtitre="AI Lab"
        titre="Ten agents, and not one of them allocates."
        intro="The chain that produces the model's market views, step by step. Two of the six steps are pure code — including the one that decides the portfolio."
      />

      {/* ── La chaîne ──────────────────────────────────────────────────────
          Une colonne, pas un organigramme : la chaîne est SÉQUENTIELLE, et un
          schéma en deux dimensions suggérerait des chemins qui n'existent pas.
          Les seuls embranchements réels — cinq spécialistes, trois relecteurs —
          sont dits par un compteur plutôt que dessinés cinq fois. */}
      <ol className="mt-16">
        {ETAPES.map((e, i) => (
          <li key={e.cle} className="relative grid grid-cols-[auto_1fr] gap-x-6 sm:gap-x-9">
            {/* La colonne de gauche : le nœud, et le lien vers le suivant. */}
            <div className="flex flex-col items-center">
              <div
                className={cn(
                  "flex h-11 w-11 shrink-0 items-center justify-center border font-mono text-[11px] tabular-nums",
                  NATURES[e.nature].classe,
                )}
              >
                {e.numero}
              </div>
              {i < ETAPES.length - 1 && (
                <div className="relative my-1 w-[1px] flex-1 bg-white/12">
                  {/* Le flux : un seul point qui descend. Il ne représente
                      aucune donnée réelle — il dit le SENS de la chaîne, et
                      c'est tout ce qu'on lui demande. Coupé sous mouvement
                      réduit : une boucle infinie est exactement ce qu'on
                      demande d'éteindre. */}
                  {!mouvementReduit && (
                    <motion.span
                      aria-hidden
                      className="absolute left-1/2 h-6 w-[1px] -translate-x-1/2 bg-gradient-to-b from-transparent via-quant-cyan/70 to-transparent"
                      animate={{ top: ["-6%", "100%"] }}
                      transition={{
                        duration: 2.6,
                        repeat: Infinity,
                        ease: "linear",
                        delay: i * 0.42,
                      }}
                    />
                  )}
                </div>
              )}
            </div>

            <div className="pb-12">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <h2 className="text-[20px] font-medium tracking-[-0.01em] text-neutral-100 sm:text-[22px]">
                  {e.titre}
                </h2>
                {e.compte && (
                  <span className="font-mono text-[11px] tabular-nums text-neutral-500">
                    {e.compte}
                  </span>
                )}
                <span
                  className={cn(
                    "border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.16em]",
                    NATURES[e.nature].classe,
                  )}
                >
                  {NATURES[e.nature].libelle}
                </span>
              </div>

              {/* La phrase simple d'abord, en gros. C'est elle qu'on lit ; le
                  paragraphe précis est pour qui continue. */}
              <p className="mt-2.5 text-[15.5px] leading-relaxed text-neutral-300 sm:text-[16.5px]">
                {e.simple}
              </p>
              <p className="mesure mt-3 text-[13.5px] leading-relaxed text-neutral-500">
                {e.precis}
              </p>
              <div className="mt-3 space-y-0.5 font-mono text-[10.5px] leading-relaxed">
                <p>
                  <span className="uppercase tracking-[0.14em] text-neutral-600">in&nbsp;&nbsp;</span>
                  <span className="text-neutral-400">{e.entree}</span>
                </p>
                <p>
                  <span className="uppercase tracking-[0.14em] text-neutral-600">out</span>
                  <span className="text-neutral-400">{" " + e.sortie}</span>
                </p>
              </div>
              <p className="mt-3 font-mono text-[10px] tracking-[0.06em] text-neutral-700">
                {e.noeud}
              </p>
            </div>
          </li>
        ))}
      </ol>

      {/* ── Ce que la chaîne ne fait pas ────────────────────────────────── */}
      <section aria-labelledby="titre-limites" className="filet pt-10">
        <h2 id="titre-limites" className="surtitre text-neutral-600">
          What the chain never does
        </h2>
        <ul className="mesure mt-5 space-y-3 text-[13.5px] leading-relaxed text-neutral-400">
          <li>
            It never chooses the weights. An{" "}
            <Terme cle="ai-view">AI view</Terme> is a number with a{" "}
            <Terme cle="confidence">confidence</Terme>; the optimiser turns
            those into a portfolio, and it is the only step that can.
          </li>
          <li>
            It never states its own confidence. Consistency is measured from the
            spread of repeated answers — and the project's own analysis shows
            that this measure tracks how <em>timid</em> a view is, not how right
            it turns out to be.
          </li>
          <li>
            It never places an order. There is no code path from this
            application to a broker or an exchange account.
          </li>
        </ul>
      </section>

      <div className="mt-12 flex flex-wrap items-center gap-x-9 gap-y-4">
        <Link
          href="/ai"
          className="font-mono text-[12.5px] uppercase tracking-[0.2em] text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          Watch the chain run live →
        </Link>
        <Link
          href="/research"
          className="font-mono text-[12px] uppercase tracking-[0.18em] text-neutral-400 transition-colors hover:text-neutral-200 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          The full research
        </Link>
      </div>
    </main>
  );
}
