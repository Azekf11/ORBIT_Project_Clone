"use client";

import { useState } from "react";
import Link from "next/link";
import { motion } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { SalleDesAgents } from "@/components/agents/salle-des-agents";
import { PRODUIT } from "@/lib/identite";
import { Terme } from "@/components/ui";
import { cn } from "@/lib/utils";

/**
 * L'accueil PRODUIT — court, statique, et il mène quelque part.
 *
 * **Ce qu'il remplace.** L'accueil était le récit de recherche entier :
 * ~46 000 px de scrollytelling avant d'atteindre le premier écran où l'on
 * AGIT. Magnifique, et illisible pour un visiteur normal — le retour reçu
 * était unanime : « on ne comprend pas ce qu'on peut FAIRE ». Le récit vit
 * désormais sur `/research`, intact ; cet écran-ci répond en trois écrans
 * aux cinq questions d'un premier contact : qu'est-ce que c'est, avec
 * quelles données, quel est le rôle de l'IA, celui des mathématiques, et où
 * cliquer pour s'en servir.
 *
 * **Aucun appel réseau, et c'est un choix.** L'API met plusieurs secondes à
 * recalculer le marché (un seul worker en déploiement) : une page d'entrée
 * qui l'attend accueille par un squelette. Tout ce qui est affiché ici vient
 * des résultats GELÉS du projet — 31 périodes, neuf stratégies — étiquetés
 * comme tels ; le marché du jour vit sur Overview et Markets, qui savent
 * attendre.
 *
 * Les chiffres cités suivent la règle du dépôt : jamais le brut sans le net,
 * jamais l'avance sans son ordre de grandeur face au bruit.
 */

/** Apparition à l'entrée dans le cadre — la même grammaire douce que le pied
 *  du récit, aucune mécanique de scène collante ici. */
function Apparition({
  children,
  delai = 0,
  className,
}: {
  children: React.ReactNode;
  delai?: number;
  className?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.25 }}
      transition={{ duration: 0.55, ease: "easeOut", delay: delai }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

const ETAPES = [
  {
    numero: "01",
    titre: "Market data",
    texte:
      "Real prices from Binance and Kraken, capitalisations from CoinGecko. An unavailable source raises an exception — never a fallback value.",
  },
  {
    numero: "02",
    titre: "AI market views",
    texte:
      "LLM agents answer the same question several times; the consistency of a view is measured from the dispersion of those answers, never self-declared.",
  },
  {
    numero: "03",
    titre: "Mathematical allocation",
    texte:
      "Black-Litterman blends the market's equilibrium with the views and produces the weights. The mathematics allocates — the AI never does.",
  },
  {
    numero: "04",
    titre: "Deterministic risk bounds",
    texte:
      "A risk guard applies hard caps after the optimiser. Nothing in the system can bypass it, and every correction is logged with its reason.",
  },
] as const;

const ENTREES = [
  {
    href: "/dashboard",
    titre: "Overview",
    texte: "Today's market, the model's current views and their age, and the portfolio it would hold now.",
  },
  {
    href: "/portfolio",
    titre: "Build a portfolio",
    texte: "A capital amount and a risk profile go in; a dated euro allocation comes out, with its guard-rail log.",
  },
  {
    href: "/backtest",
    titre: "Test the strategy",
    texte: "31 historical periods, nine strategies, and a ranking shown without embellishment — fees included.",
  },
] as const;

/**
 * La chaîne en une ligne, chaque étape dépliable d'un clic.
 *
 * **Une phrase par étape, jamais un paragraphe** : ce bloc existe pour les dix
 * premières secondes, où personne ne lit. Le pavé complet est sur `/ai-lab`,
 * et le lien y mène — la profondeur est à un clic, pas dans le chemin.
 *
 * Les cinq étapes sont le regroupement de `/ai-lab`, lui-même l'ordre d'arêtes
 * de `agents/graph.py` : deux d'entre elles sont déterministes, et l'étiquette
 * le dit — c'est le principe n°4 du projet, lisible sans lire.
 */
const ETAPES_CHAINE = [
  { cle: "data", titre: "Market data", nature: "Deterministic",
    phrase: "Real prices and capitalisations from Binance, Kraken and CoinGecko. If a source is down, the run stops — it never invents a value." },
  { cle: "views", titre: "AI views", nature: "AI",
    phrase: "One agent per asset answers the same question several times; the spread between its answers becomes the confidence in its view." },
  { cle: "risk", titre: "Risk model", nature: "Deterministic",
    phrase: "How much each asset swings, and how they move together, estimated from 180 days of history." },
  { cle: "bl", titre: "Black-Litterman", nature: "Deterministic",
    phrase: "Blends what the market already implies with the AI's views, weighted by their confidence. This is the step that decides the weights." },
  { cle: "portfolio", titre: "Portfolio", nature: "Deterministic",
    phrase: "What you leave with: a share of your capital per asset. Hard risk caps are applied last — no view, however extreme, can push one asset past your profile's limit." },
] as const;

function SchemaDeLaChaine() {
  const [ouvert, setOuvert] = useState<string | null>(null);
  const actif = ETAPES_CHAINE.find((e) => e.cle === ouvert);
  return (
    <div className="mt-9">
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-2">
        {ETAPES_CHAINE.map((e, i) => (
          <span key={e.cle} className="flex items-center gap-1.5">
            {i > 0 && (
              <span aria-hidden className="font-mono text-[11px] text-neutral-700">
                →
              </span>
            )}
            <button
              type="button"
              aria-expanded={ouvert === e.cle}
              onClick={() => setOuvert(ouvert === e.cle ? null : e.cle)}
              className={cn(
                "border-b pb-0.5 font-mono text-[11px] uppercase tracking-[0.14em] transition-colors",
                "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                ouvert === e.cle
                  ? "border-quant-cyan text-white"
                  : "border-transparent text-neutral-400 hover:border-white/25 hover:text-neutral-100",
              )}
            >
              {e.titre}
            </button>
          </span>
        ))}
      </div>
      {/* Hauteur réservée : sans elle, déplier une étape pousse les trois
          appels à l'action vers le bas et le pouce rate sa cible. */}
      <div className="mesure mt-3 min-h-[58px] text-[13.5px] leading-relaxed">
        {actif ? (
          <p className="text-neutral-400">
            <span
              className={cn(
                "mr-2 border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em]",
                actif.nature === "AI"
                  ? "border-quant-cyan/40 text-quant-cyan"
                  : "border-white/20 text-neutral-400",
              )}
            >
              {actif.nature}
            </span>
            {actif.phrase}
          </p>
        ) : (
          <p className="text-neutral-600">
            Click any step to see what it does. Only one of the five is AI.
          </p>
        )}
      </div>
    </div>
  );
}

export default function AccueilProduit() {
  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[1280px] px-5 sm:px-6">
        {/* ─────────────────────────── Le héros ─────────────────────────── */}
        <section className="flex min-h-[88vh] flex-col justify-center pb-16 pt-32">
          {/* Le bloc d'identité. Trois lignes qui répondent, dans l'ordre, à
              « qui es-tu », « pour quoi faire », « sur quoi tourne-tu » — et
              la troisième existe pour que personne ne confonde le PRODUIT
              avec le MODÈLE qu'il emploie. Voir `lib/identite.ts`. */}
          <Apparition>
            <p className="font-mono text-[15px] font-medium uppercase tracking-[0.42em] text-neutral-50 sm:text-[17px]">
              {PRODUIT.nom}
            </p>
            <p className="surtitre mt-3 text-neutral-500">
              {`${PRODUIT.descripteur} · BTC ETH SOL XRP USDT`}
            </p>
          </Apparition>
          <Apparition delai={0.08}>
            <h1 className="display-xl mt-6 max-w-[15ch] text-balance text-neutral-50">
              AI writes the views. Mathematics builds the portfolio.
            </h1>
          </Apparition>
          <Apparition delai={0.16}>
            {/* Ce que le produit fait POUR le visiteur, à la deuxième personne
                et sans un mot de jargon. Mesuré au parcours utilisateur : le
                premier écran disait ce que le SYSTÈME fait, jamais ce que
                l'utilisateur y gagne ni ce qu'il décide. */}
            <p className="mesure mt-7 text-[17px] leading-relaxed text-neutral-300 sm:text-[18px]">
              ORBIT builds a crypto portfolio for you. <strong className="font-medium text-neutral-100">You choose how much risk you want.</strong>{" "}
              AI analyses the market and writes investment views;{" "}
              <Terme cle="black-litterman">Black-Litterman</Terme>
              {" turns those views into an allocation."}
            </p>
            {/* « What comes out ? » — la quatrième question d'un premier
                contact, et la seule à laquelle l'accueil ne répondait pas. Il
                disait ce que le système FAIT sans jamais nommer ce qu'on
                REPART avec. Aucun chiffre ici : la sortie est décrite par sa
                NATURE (une part par actif, datée, tracée), pas par une
                performance qu'on ne connaît pas avant de l'avoir calculée. */}
            <p className="mesure mt-4 text-[14.5px] leading-relaxed text-neutral-400">
              <span className="font-mono text-[10.5px] uppercase tracking-[0.18em] text-neutral-500">
                What you get
              </span>
              <br />
              {"An "}
              <Terme cle="allocation">allocation</Terme>
              {" across BTC, ETH, SOL, XRP and USDT, in euros — dated, with the reason logged for every risk correction the model made."}
            </p>
            <p className="mesure mt-3 text-[13.5px] leading-relaxed text-neutral-500">
              Every number here is measured — negative results included. No
              order is ever executed.
            </p>
            <p className="mt-5 font-mono text-[10.5px] uppercase tracking-[0.22em] text-neutral-600">
              {PRODUIT.moteur}
            </p>
            {/* Le mécanisme en quatre verbes — la version d'une seconde de la
                section « How it works » juste en dessous, mêmes étapes, même
                ordre. Les flèches sont décoratives, `aria-hidden`. */}
            <p className="mt-4 font-mono text-[11px] uppercase tracking-[0.2em] text-neutral-500">
              Observe <span aria-hidden className="text-neutral-700">→</span> Interpret{" "}
              <span aria-hidden className="text-neutral-700">→</span> Optimize{" "}
              <span aria-hidden className="text-neutral-700">→</span> Allocate
            </p>
          </Apparition>
          <Apparition delai={0.2}>
            <SchemaDeLaChaine />
          </Apparition>
          <Apparition delai={0.24}>
            <div className="mt-10 flex flex-wrap items-center gap-x-9 gap-y-4">
              <Link
                href="/portfolio"
                className="font-mono text-[13px] uppercase tracking-[0.2em] text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
              >
                Build my portfolio →
              </Link>
              <Link
                href="/markets"
                className="font-mono text-[12px] uppercase tracking-[0.18em] text-neutral-400 transition-colors hover:text-neutral-200 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
              >
                See today's market
              </Link>
              <Link
                href="/research"
                className="font-mono text-[12px] uppercase tracking-[0.18em] text-neutral-400 transition-colors hover:text-neutral-200 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
              >
                Read the research
              </Link>
            </div>
          </Apparition>
        </section>

        {/* ───────────────── La démo d'agents, HAUTE sur la page ───────────
            Elle vivait sur `/ai`, où un visiteur n'allait pas forcément : la
            démonstration la plus parlante du produit était donc celle qu'on
            voyait le moins. Elle est ici juste après la proposition de valeur
            et avant les sections d'explication — on comprend, on VOIT les
            agents, puis on construit un portefeuille.

            ⚠️ Le sondage du journal reste borné : trois lectures vides
            arrêtent le minuteur (`salle-des-agents`). Sans cette borne, poser
            la salle sur l'accueil rouvrirait la fuite de ~2 760 requêtes par
            heure et par onglet mesurée au gel. */}
        <section aria-labelledby="titre-agents" className="filet py-20">
          <h2 id="titre-agents" className="sr-only">
            The AI agents at work
          </h2>
          <SalleDesAgents />
        </section>

        {/* ────────────────────── La chaîne, en quatre pas ─────────────────
            La version STATIQUE de la scène pipeline du récit : mêmes étapes,
            même vocabulaire, sans la mécanique de défilement — ici on veut
            comprendre en dix secondes, pas traverser un chapitre. */}
        <section aria-labelledby="titre-chaine" className="filet py-20">
          <Apparition>
            <p className="surtitre text-neutral-600">How it works</p>
            <h2 id="titre-chaine" className="display-m mt-4 max-w-[24ch] text-neutral-100">
              Four steps, and only one of them is AI.
            </h2>
          </Apparition>
          <div className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
            {ETAPES.map((e, i) => (
              <Apparition key={e.numero} delai={i * 0.06}>
                <div className="filet pt-5">
                  <p className="font-mono text-[11px] tracking-[0.2em] text-quant-cyan">
                    {e.numero}
                  </p>
                  <h3 className="mt-3 text-[17px] font-medium tracking-[-0.01em] text-neutral-100">
                    {e.titre}
                  </h3>
                  <p className="mt-2.5 text-[13px] leading-relaxed text-neutral-500">
                    {e.texte}
                  </p>
                </div>
              </Apparition>
            ))}
          </div>
        </section>

        {/* ───────────────────── Ce que ça a donné, sans fard ───────────────
            Les chiffres GELÉS de la campagne publiée, avec la règle du dépôt :
            jamais le brut sans le net, jamais l'avance sans le bruit. */}
        <section aria-labelledby="titre-preuve" className="filet py-20">
          <Apparition>
            <p className="surtitre text-neutral-600">Tested, not promised</p>
            <h2 id="titre-preuve" className="display-m mt-4 max-w-[26ch] text-neutral-100">
              31 periods, nine strategies, and an honest ranking.
            </h2>
          </Apparition>
          <div className="mt-12 grid gap-x-10 gap-y-10 md:grid-cols-3">
            <Apparition>
              <div className="filet pt-5">
                <p className="font-mono text-[34px] tabular-nums tracking-[-0.03em] text-neutral-50">
                  +36.06%
                </p>
                <p className="mt-2 text-[13px] leading-relaxed text-neutral-500">
                  Best <strong className="text-neutral-300">gross</strong> return
                  of the nine strategies on the tested path — ahead of Bitcoin
                  buy-and-hold by only +0.20 pt, a gap statistically
                  indistinguishable from zero.
                </p>
              </div>
            </Apparition>
            <Apparition delai={0.06}>
              <div className="filet pt-5">
                <p className="font-mono text-[34px] tabular-nums tracking-[-0.03em] text-neutral-50">
                  3rd <span className="text-[17px] text-neutral-500">net of fees</span>
                </p>
                <p className="mt-2 text-[13px] leading-relaxed text-neutral-500">
                  Once transaction costs are paid, the AI strategy falls to
                  third. The whole gap is trading cost — and the site shows it
                  rather than hiding it.
                </p>
              </div>
            </Apparition>
            <Apparition delai={0.12}>
              <div className="filet pt-5">
                <p className="font-mono text-[34px] tabular-nums tracking-[-0.03em] text-neutral-50">
                  2 <span className="text-[17px] text-neutral-500">refuted hypotheses</span>
                </p>
                <p className="mt-2 text-[13px] leading-relaxed text-neutral-500">
                  Confidence calibration and turnover reduction were both put
                  to the test and refuted. Negative results are published with
                  the same care as the ranking.
                </p>
              </div>
            </Apparition>
          </div>
          <Apparition delai={0.18}>
            {/* La fraîcheur, nommée là où les chiffres sont cités. Ces
                trois-là viennent d'un jeu de recherche GELÉ — les confondre
                avec le marché du jour est la seule façon de mentir sans
                écrire un chiffre faux, et le site le dit partout ailleurs. */}
            <p className="mt-8 font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-500">
              Frozen research dataset · 2024 → 2026 · not live market data
            </p>
            <Link
              href="/research"
              className="mt-5 inline-block font-mono text-[12px] uppercase tracking-[0.18em] text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
            >
              Read the full evidence →
            </Link>
          </Apparition>
        </section>

        {/* ─────────────────────── Les trois entrées ─────────────────────── */}
        <section aria-labelledby="titre-entrees" className="filet py-20">
          <Apparition>
            <p className="surtitre text-neutral-600">Start here</p>
            <h2 id="titre-entrees" className="display-m mt-4 text-neutral-100">
              Explore the platform.
            </h2>
          </Apparition>
          <div className="mt-12 grid gap-x-10 gap-y-8 md:grid-cols-3">
            {ENTREES.map((e, i) => (
              <Apparition key={e.href} delai={i * 0.06}>
                <Link
                  href={e.href}
                  className="group block h-full focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
                >
                  <div className="filet h-full pt-5">
                    <h3 className="flex items-baseline justify-between text-[18px] font-medium tracking-[-0.01em] text-neutral-100">
                      {e.titre}
                      <span
                        aria-hidden="true"
                        className="font-mono text-[13px] text-quant-cyan opacity-0 transition-opacity duration-150 group-hover:opacity-100"
                      >
                        →
                      </span>
                    </h3>
                    <p className="mt-2.5 text-[13px] leading-relaxed text-neutral-500">
                      {e.texte}
                    </p>
                  </div>
                </Link>
              </Apparition>
            ))}
          </div>
        </section>
      </main>
    </>
  );
}
