"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import {
  Database,
  Users,
  Gauge,
  Sigma,
  ShieldCheck,
  PieChart,
  type LucideIcon,
} from "lucide-react";
import { borne } from "@/lib/utils";

/**
 * « Comment ça marche », de bout en bout.
 *
 * C'est la scène qui manquait le plus à quelqu'un qui découvre le projet. Le
 * reste du récit montre des RÉSULTATS ; celle-ci montre la mécanique, et
 * surtout l'endroit exact où l'IA s'arrête.
 *
 * Chaque étape porte trois choses, et la troisième est celle qui compte :
 *   - ce qu'elle fait ;
 *   - pourquoi elle existe ;
 *   - la CONTRAINTE qu'elle respecte, c'est-à-dire ce que le système
 *     s'interdit à cet endroit précis.
 *
 * Sans cette troisième ligne, un schéma de pipeline se lit comme une
 * plaquette commerciale : des boîtes reliées par des flèches, aucune manière
 * de savoir ce qui empêche le modèle de faire n'importe quoi.
 *
 * **Mise en scène : une étape à la fois.** Les six cartes empilées ensemble
 * dépassaient la hauteur de l'écran collé, et les deux dernières étaient
 * coupées — constaté en vérifiant le rendu. Une étape par temps de
 * défilement, avec un rail qui montre où on en est, se lit mieux ET tient
 * dans l'écran quelle que soit la longueur des textes.
 */

type Etape = {
  cle: string;
  titre: string;
  quoi: string;
  pourquoi: string;
  contrainte: string;
  icone: LucideIcon;
  teinte: string;
  /** Vrai quand l'étape relève du modèle de langage. Deux sur six. */
  ia?: boolean;
};

const ETAPES: Etape[] = [
  {
    cle: "donnees",
    titre: "The data",
    quoi: "180 days of prices, five assets, five real sources.",
    pourquoi:
      "Binance for most of them, Kraken for USDT which has no direct pair there, " +
      "a cross-validated Coinbase archive beyond ~700 days, CoinGecko for market " +
      "caps, FRED for the macro context.",
    contrainte:
      "No simulated data. An unavailable source raises an exception — never an invented fallback value.",
    icone: Database,
    teinte: "#94a3b8",
  },
  {
    cle: "agents",
    titre: "The agents",
    quoi: "One macro, five asset specialists, one arbiter, three auditors.",
    pourquoi:
      "Each specialist answers its own question about its own asset, and is asked " +
      "the identical question several times. The arbiter reads the five answers and " +
      "may attenuate them; the auditors check afterwards.",
    contrainte:
      "The arbiter is bounded by code: view = λ × specialist view, λ ∈ [0,1]. It can attenuate, never flip a sign nor raise a confidence.",
    icone: Users,
    teinte: "#8b5cf6",
    ia: true,
  },
  {
    cle: "consistance",
    titre: "Consistency",
    quoi: "1 / (1 + 5 × dispersion) over the repeated answers.",
    pourquoi:
      "Asking a model for its confidence amounts to asking it to grade itself. " +
      "So we measure the spread between its own answers to the same question: " +
      "tight, it is consistent; scattered, it is not.",
    contrainte:
      "It measures answer stability, not view reliability. Tested on 155 pairs: once view magnitude is partialled out, ρ = −0.046 (p = 0.61). A negative result, published as is.",
    icone: Gauge,
    teinte: "#fbbf24",
    ia: true,
  },
  {
    cle: "bl",
    titre: "Black-Litterman",
    quoi: "Π = δ · Σ · w_market, then Idzorek for the prior ↔ view trade-off.",
    pourquoi:
      "The prior is the equilibrium return that market caps already imply. The view " +
      "moves it further the higher the confidence and the more the covariance allows. " +
      "Everything is scaled to the horizon of the views, never annualised.",
    contrainte:
      "This is where the AI stops. It produces numeric opinions; mathematics produces the weights. No language model takes part in this block.",
    icone: Sigma,
    teinte: "#3d9bff",
  },
  {
    cle: "garde-fou",
    titre: "The risk guard",
    quoi: "Deterministic profile bounds, applied AFTER the optimiser.",
    pourquoi:
      "Per-asset cap, minimum and maximum safe-haven share, volatility and worst-case " +
      "scenario loss. The order is fixed and documented: cap first, de-risk second — " +
      "the reverse would cost return for nothing.",
    contrainte:
      "Nothing can bypass it, not even extreme views that would push 90% into one asset. Every correction is logged with its reason.",
    icone: ShieldCheck,
    teinte: "#34d399",
  },
  {
    cle: "poids",
    titre: "The allocation",
    quoi: "Weights, their log, and the assumptions behind them.",
    pourquoi:
      "Translated into amounts that sum exactly right, together with the risk report, " +
      "the date of the market used, and the age of the views it rests on.",
    contrainte:
      "A weight is always attributable to the model or to the risk guard, never undetermined. And no order is ever placed: the project is connected to no exchange, by design.",
    icone: PieChart,
    teinte: "#f472b6",
  },
];

/**
 * Borne une position de progression à [0,1].
 *
 * Nécessaire, pas défensif : la fenêtre de la dernière étape déborde
 * naturellement au-delà de 1, et Motion refuse alors d'animer —
 * « Offsets must be null or in the range [0,1] ». L'erreur casse toute la
 * page, y compris le défilement, parce que Lenis ne s'initialise plus.
 * Constaté en vérifiant le rendu.
 */
// `borne` vit dans `@/lib/utils` : la règle qu'elle applique a déjà coûté
// une page figée sans message, elle ne doit exister qu'à un seul endroit.

/** Part de la scène allouée à chaque étape, marges d'entrée et de sortie ôtées. */
const DEBUT = 0.08;
const FIN = 0.94;
const PART = (FIN - DEBUT) / ETAPES.length;

export function PipelineScene({ progress }: { progress: MotionValue<number> }) {
  const titreOpacite = useTransform(progress, [0, 0.04, 0.1], [0, 1, 0]);

  return (
    <div className="relative flex h-full w-full items-center justify-center px-6">
      {/* Le titre ne tient que le temps de l'entrée : il annonce la scène,
          puis laisse la place aux étapes elles-mêmes. */}
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">End to end</p>
        <h2 className="display-xl mt-8 max-w-[17ch] text-white">
          Six stages, two where{" "}
          <span className="text-quant-violet">the AI speaks</span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/50">
          Every stage carries the constraint it obeys. That is what separates an
          architecture diagram from a brochure.
        </p>
      </motion.div>

      <div className="flex w-full max-w-[1180px] items-center gap-14">
        <Rail progress={progress} />

        <div className="relative min-h-[420px] flex-1" style={{ perspective: 1500 }}>
          {ETAPES.map((etape, i) => (
            <EtapeCarte key={etape.cle} progress={progress} etape={etape} rang={i} />
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * Le rail des six étapes, toujours visible.
 *
 * Il fait deux choses qu'une carte seule ne peut pas faire : il montre le
 * CHEMIN (on sait combien il en reste), et il rend visible d'un coup d'œil
 * que le violet — le modèle de langage — n'occupe que deux crans sur six, et
 * pas ceux où les poids sont calculés.
 */
function Rail({ progress }: { progress: MotionValue<number> }) {
  return (
    <div className="hidden w-[232px] shrink-0 flex-col gap-0 lg:flex">
      {ETAPES.map((etape, i) => (
        <CranDuRail key={etape.cle} progress={progress} etape={etape} rang={i} />
      ))}
    </div>
  );
}

function CranDuRail({
  progress,
  etape,
  rang,
}: {
  progress: MotionValue<number>;
  etape: Etape;
  rang: number;
}) {
  const debut = DEBUT + rang * PART;
  const opacity = useTransform(
    progress,
    [borne(debut - PART * 0.5), debut, borne(debut + PART), borne(debut + PART * 1.6)],
    [0.28, 1, 1, 0.28],
  );
  const largeurTrait = useTransform(
    progress,
    [borne(debut - PART * 0.3), borne(debut + PART * 0.4)],
    ["0%", "100%"],
  );

  return (
    <motion.div style={{ opacity }} className="filet flex items-center gap-3 py-3">
      <div className="relative h-[1px] w-8 overflow-hidden bg-white/12">
        <motion.div
          style={{ width: largeurTrait, background: etape.teinte }}
          className="h-full"
        />
      </div>
      <span className="font-mono text-[10px] tabular-nums text-white/30">
        {String(rang + 1).padStart(2, "0")}
      </span>
      <span
        className="truncate text-[13.5px]"
        style={{ color: etape.ia ? "#bf5af2" : "rgba(255,255,255,0.82)" }}
      >
        {etape.titre}
      </span>
    </motion.div>
  );
}

function EtapeCarte({
  progress,
  etape,
  rang,
}: {
  progress: MotionValue<number>;
  etape: Etape;
  rang: number;
}) {
  const debut = DEBUT + rang * PART;
  const fin = debut + PART;

  // **Fondu croisé symétrique autour de la frontière entre deux étapes.**
  //
  // Deux réglages ont été essayés et rejetés en regardant le rendu, et
  // l'ordre compte : un recouvrement large rendait DEUX cartes lisibles au
  // même endroit, textes croisés ; une succession stricte a créé l'inverse,
  // une zone morte où aucune carte n'était visible. Le croisement est donc
  // centré sur la frontière — quand N est à moitié sortie, N+1 est à moitié
  // entrée — et le flou fait lire celle qui part comme un arrière-plan plutôt
  // que comme un texte concurrent.
  // 8 % : assez pour que le passage soit fluide, assez court pour que le
  // plateau lisible occupe l'essentiel du temps de défilement.
  const c = PART * 0.08;
  const bornes = [
    borne(debut - c), borne(debut + c), borne(fin - c), borne(fin + c),
  ];

  const opacity = useTransform(progress, bornes, [0, 1, 1, 0]);
  const y = useTransform(progress, bornes, [40, 0, 0, -40]);
  const flou = useTransform(progress, bornes, [7, 0, 0, 7]);
  const filter = useTransform(flou, (v) => `blur(${v}px)`);
  // La rotation alterne : chaque étape arrive d'un côté différent, ce qui
  // rend le passage perceptible même quand deux cartes se ressemblent.
  const rotateY = useTransform(
    progress, [borne(debut - c), borne(debut + c)],
    [rang % 2 === 0 ? -16 : 16, 0],
  );

  const Icone = etape.icone;

  return (
    <motion.div
      style={{ opacity, y, rotateY, filter, transformStyle: "preserve-3d" }}
      className="absolute inset-x-0 top-1/2 -translate-y-1/2"
    >
      {/* Aucun conteneur. L'étape occupe la largeur qu'on lui donne, et ce
          qui la tient est son propre alignement — pas un rectangle autour.
          Le filet du haut sépare sans enfermer. */}
      <div className="filet pt-8">
        <div className="flex items-start gap-6 sm:gap-9">
          <div
            className="mt-2 shrink-0"
            style={{ color: etape.teinte }}
          >
            <Icone size={34} strokeWidth={1.25} />
          </div>

          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline gap-x-4 gap-y-2">
              <span className="font-mono text-[12px] tabular-nums text-white/35">
                {String(rang + 1).padStart(2, "0")} / {ETAPES.length}
              </span>
              <h3 className="display-m text-white">
                {etape.titre}
              </h3>
            {/* Le marqueur le plus important de la scène : il rend visible
                d'un coup d'œil que l'IA occupe deux étapes sur six, et
                qu'elle n'est présente ni au moment où les poids sont
                calculés, ni au moment où le risque est borné. */}
              {/* Le marqueur n'est plus une pastille : deux points et un mot,
                  posés sur la ligne de base du titre. Une pastille de plus
                  aurait rajouté une boîte là où on vient d'en retirer une. */}
              <span
                className="surtitre flex items-center gap-2"
                style={{ color: etape.ia ? "#bf5af2" : "rgba(255,255,255,0.38)" }}
              >
                <span
                  className="h-[5px] w-[5px] rounded-full"
                  style={{ background: "currentColor" }}
                />
                {etape.ia ? "language model" : "deterministic"}
              </span>
            </div>

            <p className="mesure mt-5 text-[19px] leading-[1.45] text-white sm:text-[22px]">
              {etape.quoi}
            </p>
            <p className="mesure mt-4 text-[15px] leading-[1.6] text-white/55">
              {etape.pourquoi}
            </p>

            <div className="mesure mt-8 flex gap-4">
              <span
                className="mt-[7px] h-[1px] w-8 shrink-0"
                style={{ background: etape.teinte }}
              />
              <p className="text-[14.5px] leading-[1.55] text-white/80">
                <span
                  className="surtitre mr-2"
                  style={{ color: etape.teinte }}
                >
                  Constraint
                </span>
                {etape.contrainte}
              </p>
            </div>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
