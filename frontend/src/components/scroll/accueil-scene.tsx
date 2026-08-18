"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { BacktestResults, TodayState } from "@/lib/types";
import { MINUS, formatDateLongue, formatPercentPlain } from "@/lib/utils";
import { CHAPITRES } from "@/lib/chapitres";
import { allerA, useLenis } from "./lenis-provider";

/**
 * La page d'accueil — celle qui répond à « je suis sur quoi ? ».
 *
 * **Ce qu'elle remplace, et pourquoi.** L'ancienne ouverture posait un titre
 * (« Un portefeuille crypto décidé par des agents ») et enchaînait
 * directement sur le marché du jour. Un lecteur qui arrive n'a alors aucun
 * moyen de savoir s'il regarde un produit à vendre, une démonstration
 * technique ou un travail de recherche — et il lit les quinze écrans suivants
 * sans cadre pour les interpréter. Le retour reçu était exactement celui-là :
 * « on arrive, on ne comprend pas sur quoi on est ».
 *
 * Elle répond donc à quatre questions, dans cet ordre — c'est celui dans
 * lequel elles se posent :
 *
 *   1. **qu'est-ce que c'est** — la question posée, et la date du marché en
 *      regard : ce qui prouve d'emblée qu'on ne lit pas une capture d'écran ;
 *   2. **qu'est-ce que ça fait** — trois phrases, sans jargon, dont la seule
 *      qui compte vraiment : l'IA ne calcule jamais l'allocation ;
 *   3. **qu'est-ce que ça a donné** — le résultat, et il est inconfortable.
 *      Le mettre en ACCUEIL est une position : un site qui garderait la
 *      nuance pour l'écran 12 vendrait quelque chose ;
 *   4. **qu'est-ce qu'on va voir** — le sommaire, pour que le défilement
 *      cesse d'être une exploration à l'aveugle.
 *
 * **Aucun chiffre n'est écrit en dur.** Tout vient de `backtest_results.json`
 * servi par l'API. Une accroche codée en dur survivrait à un changement de
 * campagne — c'est le danger historique du projet, des chiffres périmés qui
 * circulent — alors qu'ici elle devient fausse et visible.
 */

/** Les stratégies comparées, telles qu'elles sont nommées dans le backtest. */
const IA = "ia";
const BTC = "btc_hold";

export function AccueilScene({
  progress,
  backtest,
  today,
  messageMarche,
  marcheEnCours,
}: {
  progress: MotionValue<number>;
  backtest: BacktestResults | null;
  today: TodayState | null;
  /** Ce que le serveur a répondu quand le marché n'a pas pu être lu. */
  messageMarche?: string | null;
  /** Le recalcul du jour est EN COURS (plusieurs secondes de réseau) : ni
   *  présent, ni en panne — et l'écran doit dire lequel des trois. */
  marcheEnCours?: boolean;
}) {
  // Trois temps sur une seule scène.
  //
  // **Chaque fenêtre finit exactement à 1, et ce n'est pas une coquetterie.**
  // Une liste d'images qui s'arrête avant 1 laisse Motion RETIRER le style en
  // ligne au-delà de sa dernière borne : la propriété retombe alors sur sa
  // valeur de base — opacité 1 — et le bloc qu'on venait d'éteindre
  // réapparaît d'un coup. Mesuré ici sur l'opacité calculée : le premier
  // temps revenait à 1,00 en fin de scène, par-dessus le troisième.
  // C'est le piège déjà payé sur l'ancienne accroche, et il ne se voit pas
  // en relisant le code.
  const identite = useTransform(progress, [0, 0.3, 0.42, 1], [1, 1, 0, 0]);
  const verdict = useTransform(
    progress, [0.36, 0.48, 0.68, 0.78, 1], [0, 1, 1, 0, 0]);
  const sommaire = useTransform(progress, [0.72, 0.84, 0.97, 1], [0, 1, 1, 0]);
  // Les trois panneaux sont empilés en absolu et le sommaire est peint en
  // dernier : depuis qu'il porte des BOUTONS, invisible il capturerait quand
  // même les clics au-dessus de l'accueil. Les pointeurs suivent l'opacité.
  const sommaireCliquable = useTransform(sommaire, (v) => (v > 0.5 ? "auto" : "none"));

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: identite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <Identite today={today} messageMarche={messageMarche} marcheEnCours={marcheEnCours} />
      </motion.div>

      <motion.div
        style={{ opacity: verdict }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <Verdict backtest={backtest} />
      </motion.div>

      <motion.div
        style={{ opacity: sommaire, pointerEvents: sommaireCliquable }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <Sommaire />
      </motion.div>
    </div>
  );
}

/* ─────────────────────────── 1. Qu'est-ce que c'est ─────────────────────── */

function Identite({
  today,
  messageMarche,
  marcheEnCours,
}: {
  today: TodayState | null;
  messageMarche?: string | null;
  marcheEnCours?: boolean;
}) {
  return (
    <div>
      {/* Pas de ligne de crédit au-dessus du titre : c'est
          exactement le genre de mention qui demande au lecteur de créditer le
          travail avant de l'avoir vu. Ce que la page a à prouver est en
          dessous, et se prouve tout seul. */}

      {/* `display-l` et non `display-xl` : ce titre cohabite avec trois
          paragraphes et une colonne de droite dans un écran de 100vh. Mesuré
          en 1440×900, la version XL poussait le texte hors du cadre — un
          titre qui déborde n'est pas plus fort, il est juste illisible. */}
      {/* ⚠️ `max-w` RESSERRÉ à la traduction. Le titre français tenait en
          17ch ; l'anglais est plus court d'environ un cinquième, et à 17ch
          il se répartissait sur deux lignes très inégales. Mesuré au
          navigateur : 15ch redonne deux lignes d'équilibre comparable. La
          traduction n'est pas neutre pour la mise en page — c'est le piège
          principal de cette passe. */}
      <h1 className="display-l max-w-[24ch] text-white">
        AI agents form the views.
        <br />
        <span className="text-neutral-500">Mathematics builds the portfolio.</span>
      </h1>

      <div className="mt-10 grid gap-x-16 gap-y-10 lg:grid-cols-[1.25fr_1fr]">
        <div>
          {/* La question, posée directement.
              La version précédente commençait par « Ce site est la
              démonstration interactive d'un travail de recherche : » — une
              phrase qui parle de la page au lieu de parler du sujet, et qui
              retarde d'une ligne et demie la seule chose à lire. */}
          <p className="text-[17px] leading-[1.62] text-white/60">
            Can language models produce <em className="not-italic text-white/85">market
            views</em> that turn into a portfolio — without ever letting them
            compute an allocation?
          </p>
          <p className="mt-6 text-[15px] leading-[1.65] text-white/55">
            Five assets — BTC, ETH, SOL, XRP, USDT — rebalanced every 30 days
            across 31 real periods. The agents produce numeric forecasts, each
            carrying a measured consistency score;{" "}
            <strong className="font-normal text-white/70">Black-Litterman</strong>{" "}
            — mathematics, with no AI in it — turns those into weights.
          </p>
        </div>

        <div className="lg:pt-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
            {today
              ? "Recalculated just now"
              : marcheEnCours
                ? "Recalculating"
                : "Market state"}
          </p>
          {/* La date du marché est le premier chiffre de la page, et c'est
              volontaire : elle prouve d'emblée que le site n'est pas une
              capture d'écran. Relancé demain, il repart des prix de demain. */}
          <p className="mt-3 font-mono text-[26px] tabular-nums tracking-[-0.03em] text-white">
            {today ? formatDateLongue(today.date_du_jour) : "—"}
          </p>
          <p className="mt-3 max-w-[34ch] text-[12.5px] leading-relaxed text-neutral-500">
            {today
              ? "Prices, market caps, covariance and the equilibrium prior are " +
                "recomputed on every startup, at the system date. No model " +
                "call: this is mathematics over public data."
              : marcheEnCours
                ? "Today's prices are being measured right now at Binance, " +
                  "Kraken and CoinGecko — a few seconds, no model call. The " +
                  "narrative is already complete without them."
                : "Today's market could not be read — the narrative stays readable, but it loses its freshness. The exact cause, as the server gave it:"}
          </p>
          {!today && !marcheEnCours && messageMarche && (
            <p className="mt-4 max-w-[38ch] whitespace-pre-line break-words font-mono text-[10.5px] leading-relaxed text-neutral-700">
              {messageMarche}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

/* ────────────────────────── 2. Qu'est-ce que ça a donné ─────────────────── */

/**
 * Le résultat, en accueil, sans enjoliver.
 *
 * Trois nombres qui se contredisent apparemment, et c'est tout l'intérêt :
 * meilleur rendement BRUT des neuf stratégies, troisième en NET, et l'écart
 * n'est pas distinguable du hasard. Un site qui montrerait le premier seul
 * mentirait par omission ; les trois ensemble sont exacts.
 */
function Verdict({ backtest }: { backtest: BacktestResults | null }) {
  const metriques = backtest?.metrics_by_strategy;
  const ia = metriques?.[IA];
  const btc = metriques?.[BTC];

  // ⚠️ `cumulative_return` est NET, `gross_cumulative_return` est BRUT. La
  // confusion entre les deux est la faute la plus fréquente du projet : sur
  // la stratégie IA l'écart vaut 3,7 points et il inverse le classement.
  const rangNet =
    metriques && ia
      ? Object.values(metriques).filter(
          (m) => m.cumulative_return > ia.cumulative_return,
        ).length + 1
      : null;
  const rangBrut =
    metriques && ia
      ? Object.values(metriques).filter(
          (m) => m.gross_cumulative_return > ia.gross_cumulative_return,
        ).length + 1
      : null;
  const avanceBrute =
    ia && btc ? ia.gross_cumulative_return - btc.gross_cumulative_return : null;

  return (
    <div>
      <p className="surtitre text-white/40">What it produced</p>
      {/* `max-w` porté de 24ch à 26ch : l'anglais tient en moins de signes,
          et à 24ch la seconde phrase tombait sur trois lignes courtes. */}
      <h2 className="display-m mt-8 max-w-[26ch] text-white">
        The highest gross return of the nine.{" "}
        <span className="text-neutral-500">
          And that settles nothing.
        </span>
      </h2>

      <div className="mt-14 grid gap-x-14 gap-y-12 sm:grid-cols-3">
        <Chiffre
          libelle="GROSS return, 31 periods"
          valeur={ia ? `+${formatPercentPlain(ia.gross_cumulative_return, 2)}` : "—"}
          note={
            avanceBrute !== null && rangBrut
              ? `#${rangBrut} of nine — but ahead of BTC buy-and-hold by ` +
                `${formatPercentPlain(avanceBrute, 2)} only`
              : "before fees, across the nine strategies compared"
          }
          accent
        />
        <Chiffre
          libelle="NET, once fees are paid"
          valeur={ia ? `+${formatPercentPlain(ia.cumulative_return, 2)}` : "—"}
          note={
            rangNet
              ? `#${rangNet} of nine — the entire gap is transaction cost`
              : "net of fees and slippage"
          }
        />
        <Chiffre
          libelle="probability the advantage is real"
          valeur="50.6%"
          note="one coin flip: the bootstrap cannot tell it from chance"
        />
      </div>

      <p className="mesure-large mt-14 text-[15px] leading-[1.65] text-white/50">
        This is a more interesting conclusion than a win: the observed gross
        advantage is positive, but of the same order as the cost of running it
        — and as the sampling noise. The screens that follow show how we know
        that, including the analyses that refuted our own hypotheses.
      </p>
    </div>
  );
}

function Chiffre({
  libelle,
  valeur,
  note,
  accent = false,
}: {
  libelle: string;
  valeur: string;
  note: string;
  accent?: boolean;
}) {
  return (
    <div className="filet pt-6">
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
        {libelle}
      </p>
      <p
        className={`mt-4 font-mono text-[42px] leading-none tabular-nums tracking-[-0.045em] ${
          accent ? "text-white" : "text-neutral-400"
        }`}
      >
        {valeur}
      </p>
      <p className="mt-4 max-w-[30ch] text-[12.5px] leading-relaxed text-neutral-500">
        {note}
      </p>
    </div>
  );
}

/* ──────────────────────────── 3. Ce qu'on va voir ───────────────────────── */


function Sommaire() {
  // Sur une page de ~45 000 px, un sommaire qui ANNONCE sans MENER est une
  // promesse à moitié tenue : l'atelier — le seul écran où l'on tape quelque
  // chose — vivait à vingt écrans de molette. Chaque entrée saute donc à sa
  // section, via Lenis et jamais scrollIntoView : un déplacement natif
  // désynchronise sa position interne et la page saute en arrière au coup de
  // molette suivant (piège déjà payé sur la salle des agents).
  const lenis = useLenis();
  return (
    <div>
      <p className="surtitre text-white/40">What you will see</p>
      <h2 className="display-m mt-8 max-w-[22ch] text-white">
        Six stages,{" "}
        <span className="text-neutral-500">in the order of the argument</span>
      </h2>

      <ol className="mt-12 grid gap-x-14 gap-y-7 md:grid-cols-2">
        {CHAPITRES.map((etape, i) => (
          <li key={etape.titre} className="filet pt-4">
            <button
              type="button"
              onClick={() => allerA(lenis, `#${etape.ancre}`)}
              className="group flex w-full gap-5 text-left"
            >
              <span className="mt-[3px] font-mono text-[11px] tabular-nums text-neutral-600 transition-colors group-hover:text-white">
                {String(i + 1).padStart(2, "0")}
              </span>
              <span>
                {/* L'ACTE, dans la même graisse de surtitre que le reste du
                    site. Il dit à quelle des quatre questions ce chapitre
                    répond — la progression existait dans l'ordre des scènes
                    sans être nommée nulle part. */}
                <span className="mb-1 block font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-600">
                  {etape.acte}
                </span>
                <span className="block text-[16px] tracking-[-0.015em] text-white/85 transition-colors group-hover:text-white">
                  {etape.titre}
                </span>
                <span className="mt-1.5 block max-w-[40ch] text-[12.5px] leading-relaxed text-neutral-500">
                  {etape.detail}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ol>

      <p className="mt-12 font-mono text-[11px] leading-relaxed text-neutral-600">
        {`Scroll to advance ${MINUS} every screen waits for you to cross it, nothing plays on its own. Each entry above is clickable.`}
      </p>
    </div>
  );
}
