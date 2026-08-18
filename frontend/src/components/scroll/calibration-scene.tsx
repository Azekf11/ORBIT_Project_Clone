"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { CalibrationBucket, CalibrationReport } from "@/lib/types";
import { MINUS, fenetreDeFondu, formatNumber, formatPercentPlain } from "@/lib/utils";

/**
 * La calibration de la confiance — un résultat NÉGATIF, mis en scène comme
 * tel.
 *
 * C'est la scène la plus importante à ne pas rater, parce que le chiffre le
 * plus flatteur du projet est aussi le plus trompeur : sur l'échantillon
 * complet, ρ = −0,565 ressemble à une calibration excellente. C'est USDT à
 * lui seul — vue ≈ 0, réalisé ≈ 0, confiance 0,979, erreur 0,30 pt.
 *
 * La mise en scène EST l'argument. Un seul chiffre reste au centre de
 * l'écran et se dégrade en trois temps pendant qu'on défile :
 *
 *   −0,565  sur tout l'échantillon         « ça a l'air excellent »
 *   −0,159  hors stablecoin                « c'était USDT »
 *   −0,046  à ampleur de vue neutralisée   « il ne reste rien »
 *
 * Personne ne peut lire cette séquence et repartir avec le premier nombre.
 * Un tableau de trois lignes, lui, laisserait le choix — et le lecteur
 * pressé retiendrait le plus gros.
 *
 * **Tous les nombres viennent de `/api/calibration`**, aucun n'est écrit dans
 * ce fichier : `confidence_calibration.py` les produit, le front les met en
 * forme. La seule chose codée en dur ici est l'ORDRE des trois étapes, parce
 * que c'est une décision de récit et non une donnée.
 */

type Etape = {
  rho: number;
  p: number;
  titre: string;
  legende: string;
  /** Vrai quand le nombre ne se distingue plus de zéro. */
  eteint: boolean;
};

function etapes(rapport: CalibrationReport): Etape[] {
  const partielle = rapport.information_residuelle
    ?.confiance_vs_erreur_hors_ampleur_vue as
    | { rho_partiel: number; p: number }
    | undefined;

  return [
    {
      rho: rapport.global.spearman_rho,
      p: rapport.global.pearson_p ?? rapport.global.spearman_p,
      titre: "Over all 155 observations",
      legende:
        "The more confident the model says it is, the less it errs. That is exactly what a calibrated confidence should look like — and it is the figure never to quote on its own.",
      eteint: false,
    },
    {
      rho: rapport.hors_stablecoin.spearman_rho,
      p: rapport.hors_stablecoin.spearman_p,
      titre: "Excluding the stablecoin",
      legende:
        "Dropping USDT divides the correlation by three and costs it significance. The stablecoin carries a near-zero view, a near-zero realised move, and the highest confidence in the corpus: on its own it manufactured most of the relationship.",
      eteint: false,
    },
    {
      rho: partielle?.rho_partiel ?? 0,
      p: partielle?.p ?? 1,
      titre: "With view magnitude partialled out",
      legende:
        "The decisive control. The formula 1/(1+5·dispersion) rewards tight answers, and a model that predicts “roughly nothing” is both tight and barely wrong when the market barely moves. Once view magnitude is partialled out, nothing is left: the confidence was measuring timidity, not reliability.",
      eteint: true,
    },
  ];
}

export function CalibrationScene({
  progress,
  rapport,
}: {
  progress: MotionValue<number>;
  rapport: CalibrationReport;
}) {
  const pas = etapes(rapport);

  // Le titre tient le premier dixième puis s'efface : il pose la question, le
  // chiffre y répond. Les laisser cohabiter ferait lire deux choses à la fois.
  const titreOpacite = useTransform(progress, [0, 0.03, 0.13, 0.18], [0, 1, 1, 0]);
  const acteOpacite = useTransform(progress, [0.16, 0.22, 0.72, 0.78], [0, 1, 1, 0]);
  const tranchesOpacite = useTransform(progress, [0.76, 0.83, 0.97, 1], [0, 1, 1, 0]);

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">Consistency put to the test</p>
        <h2 className="display-xl mt-8 max-w-[17ch] text-white">
          Confidence measures
          <br />
          <span className="text-neutral-500">timidity</span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/55">
          {`The model states a confidence for every view. Whether it predicts anything can be checked — ${rapport.n_observations} confidence / error pairs, over ${rapport.n_periodes} periods. Three successive controls, and the result dissolves.`}
        </p>
      </motion.div>

      <motion.div style={{ opacity: acteOpacite }} className="w-full px-6">
        <ChiffreQuiSeDegrade progress={progress} pas={pas} />
      </motion.div>

      <motion.div
        style={{ opacity: tranchesOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <Tranches
          buckets={rapport.buckets_hors_stablecoin}
          maeNaive={rapport.mae_naive_globale}
          mae={rapport.mae_globale}
        />
      </motion.div>
    </div>
  );
}

/**
 * Le ρ au centre de l'écran, qui perd sa valeur en trois temps.
 *
 * Chaque étape a sa fenêtre de défilement ; les trois sont superposées au même
 * endroit, donc c'est bien LE MÊME chiffre qu'on regarde se dégrader. Les
 * afficher côte à côte donnerait trois mesures indépendantes — le contraire
 * de ce qui se passe.
 */
function ChiffreQuiSeDegrade({
  progress,
  pas,
}: {
  progress: MotionValue<number>;
  pas: Etape[];
}) {
  return (
    <div className="relative mx-auto flex h-[74vh] w-full max-w-[1180px] flex-col justify-center">
      {/* La chaîne de contrôle, épinglée en haut : elle dit d'avance qu'il y
          aura trois étapes, donc personne ne s'arrête à la première. */}
      <div className="absolute inset-x-0 top-0 flex items-center gap-4">
        {pas.map((etape, i) => (
          <Jalon key={i} progress={progress} indice={i} total={pas.length} etape={etape} />
        ))}
      </div>

      {pas.map((etape, i) => (
        <ActeCalibration
          key={i}
          progress={progress}
          indice={i}
          total={pas.length}
          etape={etape}
        />
      ))}
    </div>
  );
}

/** Bornes de la fenêtre de défilement d'une étape, sur [0,18 ; 0,74]. */
function fenetre(indice: number, total: number) {
  const debut = 0.18 + (indice / total) * 0.56;
  const fin = 0.18 + ((indice + 1) / total) * 0.56;
  return { debut, fin };
}

function Jalon({
  progress,
  indice,
  total,
  etape,
}: {
  progress: MotionValue<number>;
  indice: number;
  total: number;
  etape: Etape;
}) {
  const { debut, fin } = fenetre(indice, total);
  const actif = useTransform(progress, [debut - 0.03, debut + 0.02, fin], [0.25, 1, 1]);
  const trait = useTransform(progress, [debut, fin], ["0%", "100%"]);

  return (
    <motion.div style={{ opacity: actif }} className="flex-1">
      <div className="h-[2px] w-full overflow-hidden bg-white/[0.08]">
        <motion.div
          style={{ width: trait }}
          className={etape.eteint ? "h-full bg-white/25" : "h-full bg-quant-cyan/70"}
        />
      </div>
      <p className="mt-3 font-mono text-[10px] uppercase tracking-[0.16em] text-white/40">
        {etape.titre}
      </p>
    </motion.div>
  );
}

function ActeCalibration({
  progress,
  indice,
  total,
  etape,
}: {
  progress: MotionValue<number>;
  indice: number;
  total: number;
  etape: Etape;
}) {
  const { debut, fin } = fenetre(indice, total);
  // Fondu croisé symétrique autour des bornes : sans le recouvrement, deux
  // étapes voisines laissent un trou noir au milieu de la scène.
  const marge = (fin - debut) * 0.16;

  // **Les trois étapes partagent EXACTEMENT la même forme d'interpolation**,
  // `[0, 1, 1, 0]`, et les cas particuliers — première étape déjà visible à
  // l'arrivée, dernière encore visible à la sortie — sont traités en
  // déplaçant les BORNES hors de [0,1], jamais en changeant la forme.
  //
  // Ce n'est pas une préférence de style. Une première version donnait
  // `[1, 1, 1, 0]` à la première étape et `[0, 1, 1, 1]` à la dernière : les
  // deux se sont révélées fausses à la mesure, pendant que l'étape du milieu
  // — la seule en `[0, 1, 1, 0]` — suivait exactement ses bornes. Relevé dans
  // le navigateur, opacité calculée, sur un balayage de 21 positions : à
  // 60 % de la scène, la première étape affichait encore 0,34 et remontait
  // ensuite jusqu'à 1, superposant son chiffre à celui de la troisième. Le
  // symptôme ressemble à un mauvais réglage esthétique, ce qui envoie
  // chercher au mauvais endroit.
  //
  // Le même balayage sert de contrôle : il doit montrer UNE seule étape à
  // opacité non nulle, sauf pendant les deux fondus croisés. Il n'y a pas de
  // test automatique pour ça — c'est du rendu de navigateur — donc la
  // vérification se refait à la main après toute retouche de ces bornes.
  // La première étape est déjà là à l'arrivée, la dernière tient jusqu'au
  // bout : on le règle en collant leur borne extérieure au bord de la scène
  // avec une marge quasi nulle, PAS en changeant la forme.
  const bordFranc = 0.0005;
  const bornes = fenetreDeFondu(
    indice === 0 ? 0 : debut,
    indice === total - 1 ? 1 : fin,
    indice === 0 ? bordFranc : marge,
    indice === total - 1 ? bordFranc : marge,
  );
  const opacity = useTransform(progress, bornes, [0, 1, 1, 0]);
  const y = useTransform(progress, bornes, [26, 0, 0, -26]);

  const significatif = etape.p < 0.05;

  return (
    <motion.div
      style={{ opacity, y }}
      className="absolute inset-x-0 flex flex-col items-center text-center"
    >
      <div
        className={`chiffre-xl ${etape.eteint ? "text-neutral-600" : "text-white"}`}
      >
        {/* Le signe est porté par `MINUS` (U+2212) et non par le trait
            d'union : à cette taille, la différence de chasse entre les deux
            se voit, et le vrai signe moins est le seul qui s'aligne sur la
            hauteur des chiffres. */}
        {etape.rho < 0 ? MINUS : "+"}
        {formatNumber(Math.abs(etape.rho), 3)}
      </div>

      <div className="mt-6 flex items-center gap-5 font-mono text-[12px] tabular-nums">
        <span className="text-white/35">Spearman ρ</span>
        <span className="h-3 w-[1px] bg-white/15" />
        <span className={significatif ? "text-quant-cyan" : "text-neutral-500"}>
          {`p = ${etape.p < 0.001 ? "< 0.001" : formatNumber(etape.p, 3)}`}
        </span>
        <span className="h-3 w-[1px] bg-white/15" />
        <span className={significatif ? "text-white/60" : "text-neutral-600"}>
          {significatif ? "significant" : "not significant"}
        </span>
      </div>

      <p className="mesure mt-10 text-[16.5px] leading-[1.62] text-white/50">
        {etape.legende}
      </p>
    </motion.div>
  );
}

/**
 * Les trois tranches de confiance, hors stablecoin.
 *
 * Le détail le plus gênant du projet est ici, et il ne se voit que dans ce
 * découpage : l'IA sert le PLUS là où elle se dit la MOINS sûre, et sa
 * tranche la plus confiante est la pire directionnellement.
 *
 * C'est bien la version HORS STABLECOIN qui est affichée. Avec USDT, les
 * tranches se rangent proprement et racontent l'inverse — c'est le même
 * artefact que le ρ groupé, une tranche plus haut.
 */
function Tranches({
  buckets,
  mae,
  maeNaive,
}: {
  buckets: CalibrationBucket[];
  mae: number;
  maeNaive: number;
}) {
  const noms = ["least confident", "middle", "most confident"];

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h3 className="display-m max-w-[22ch] text-white">
          It helps most{" "}
          <span className="text-neutral-500">where it says it is least sure</span>
        </h3>
        <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
          excluding the stablecoin · mean absolute error
        </p>
      </div>

      <div className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-3">
        {buckets.map((b, i) => (
          <div key={b.tranche} className="filet pt-5">
            <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
              {`band ${b.tranche} · ${noms[i] ?? ""}`}
            </p>
            <p className="mt-4 font-mono text-[13px] tabular-nums text-neutral-500">
              {`confidence ${formatNumber(b.confiance_min, 2)} – ${formatNumber(b.confiance_max, 2)} · n = ${b.n}`}
            </p>

            <div className="mt-7 flex items-end gap-3">
              <span
                className={`font-mono text-[52px] font-medium leading-none tabular-nums tracking-[-0.045em] ${
                  b.avantage_naive > 0.05 ? "text-white" : "text-neutral-500"
                }`}
              >
                +{formatNumber(b.avantage_naive * 100, 2)}
              </span>
              <span className="pb-1.5 text-[13px] text-neutral-500">
                pts gained
                <br />
                over the naive
              </span>
            </div>

            <dl className="mt-8 space-y-2.5 font-mono text-[12.5px] tabular-nums">
              <Ligne cle="AI error" valeur={`${formatNumber(b.mae * 100, 2)} pts`} />
              <Ligne
                cle="naive error"
                valeur={`${formatNumber(b.mae_naive * 100, 2)} pts`}
              />
              <Ligne
                cle="correct direction"
                valeur={formatPercentPlain(b.direction_correcte, 1)}
                alerte={b.direction_correcte < 0.5}
              />
            </dl>
          </div>
        ))}
      </div>

      <p className="mesure-large mt-12 text-[13.5px] leading-relaxed text-neutral-500">
        {`What is refuted is that the number produced is informative on this corpus ${MINUS} not that measuring dispersion is a bad method. Asking a language model for its own confidence remains worse. Over the whole sample, the AI’s error is ${formatNumber(mae * 100, 2)} pts against ${formatNumber(maeNaive * 100, 2)} pts for a naive extrapolation: the advantage exists, it is simply not predicted by the confidence.`}
      </p>
    </div>
  );
}

function Ligne({
  cle,
  valeur,
  alerte = false,
}: {
  cle: string;
  valeur: string;
  alerte?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-neutral-600">{cle}</dt>
      <dd className={alerte ? "text-quant-amber" : "text-neutral-300"}>{valeur}</dd>
    </div>
  );
}
