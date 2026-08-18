"use client";

import { useMemo, useState } from "react";
import { motion, useMotionValueEvent, useTransform, type MotionValue } from "motion/react";
import type { BacktestResults } from "@/lib/types";
import { formatPercent } from "@/lib/utils";
import { nomStrategie } from "@/lib/strategies";

/**
 * Le classement des neuf stratégies, rejoué période par période.
 *
 * **Pourquoi ce tableau bouge, et pourquoi c'est ça l'argument.** Un tableau
 * de résultats final range neuf lignes par ordre décroissant et donne
 * l'impression d'un verdict. Le rejouer montre autre chose, et de plus
 * honnête : la tête change dix fois en trente et une périodes, six stratégies
 * différentes mènent à un moment, et la stratégie IA passe cinq périodes en
 * tête avant de finir troisième.
 *
 * C'est la même conclusion que le bootstrap — l'ordre d'arrivée doit
 * beaucoup au chemin parcouru — mais elle se voit ici sans une seule
 * statistique, ce qui la rend lisible par quelqu'un qui n'en fait pas.
 *
 * **Tout est recalculé depuis `period_details`**, par composition des
 * rendements période par période. Un test Python vérifie que la valeur
 * atteinte à la 31ᵉ période reproduit exactement `metrics_by_strategy` : le
 * tableau ne peut donc pas dériver des chiffres publiés sans que la suite
 * échoue. Ces rendements sont **nets de frais**, comme le classement publié.
 */

// Exportée depuis la refonte produit : la page Backtest trace les mêmes
// stratégies, et deux palettes pour les mêmes clés finiraient par diverger —
// la même courbe changerait de couleur d'un écran à l'autre.
export const COULEURS: Record<string, string> = {
  ia: "#3d9bff",
  ia_partial: "#0e7490",
  equal_weight: "#94a3b8",
  markowitz: "#f472b6",
  risk_parity: "#34d399",
  btc_hold: "#fbbf24",
  eth_hold: "#a78bfa",
  sixty_forty: "#64748b",
  momentum: "#f87171",
};

type Ligne = {
  cle: string;
  libelle: string;
  cumul: number;
  rang: number;
};

/** Classement à chaque période, par composition des rendements. */
function trajectoire(backtest: BacktestResults) {
  const cles = Object.keys(backtest.metrics_by_strategy);
  const cumuls = new Map(cles.map((c) => [c, 1]));
  const etapes: Ligne[][] = [];
  const rangsIA: number[] = [];
  const meneurs: string[] = [];

  for (const periode of backtest.period_details) {
    for (const cle of cles) {
      cumuls.set(cle, cumuls.get(cle)! * (1 + (periode.returns[cle] ?? 0)));
    }
    const ordonne = [...cles].sort((a, b) => cumuls.get(b)! - cumuls.get(a)!);
    etapes.push(
      ordonne.map((cle, rang) => ({
        cle,
        libelle: nomStrategie(cle, backtest.strategy_labels[cle]),
        cumul: cumuls.get(cle)! - 1,
        rang,
      })),
    );
    rangsIA.push(ordonne.indexOf("ia") + 1);
    meneurs.push(ordonne[0]);
  }

  const changementsDeTete = meneurs.filter((m, i) => i > 0 && m !== meneurs[i - 1]).length;

  return {
    etapes,
    changementsDeTete,
    meneursDistincts: new Set(meneurs).size,
    periodesEnTete: rangsIA.filter((r) => r === 1).length,
    rangFinal: rangsIA[rangsIA.length - 1],
  };
}

export function ClassementScene({
  progress,
  backtest,
}: {
  progress: MotionValue<number>;
  backtest: BacktestResults;
}) {
  const t = useMemo(() => trajectoire(backtest), [backtest]);
  const n = t.etapes.length;

  // La période courante suit le défilement. On garde un ENTIER dans l'état
  // React plutôt que la valeur continue : sans ça, le composant se
  // re-rendrait à chaque pixel de défilement pour afficher le même tableau.
  const [k, setK] = useState(0);
  const continu = useTransform(progress, [0.14, 0.86], [0, n - 1]);
  useMotionValueEvent(continu, "change", (v) => {
    const arrondi = Math.max(0, Math.min(n - 1, Math.round(v)));
    setK((precedent) => (precedent === arrondi ? precedent : arrondi));
  });

  const titreOpacite = useTransform(progress, [0, 0.04, 0.14], [0, 1, 0]);
  const tableauOpacite = useTransform(progress, [0.1, 0.16, 0.88, 0.96], [0, 1, 1, 0]);

  const lignes = t.etapes[k] ?? [];
  const periode = backtest.period_details[k];
  const ampleur = Math.max(...lignes.map((l) => Math.abs(l.cumul)), 0.05);

  return (
    <div className="relative flex h-full w-full items-center justify-center px-6">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">The 31 periods</p>
        {/* 14ch → 16ch : « The ranking never holds still » est plus court,
            et à 14ch la première ligne se réduisait à deux mots. */}
        <h2 className="display-xl mt-8 max-w-[16ch] text-white">
          The ranking never
          <br />
          <span className="text-neutral-500">holds still</span>
        </h2>
      </motion.div>

      <motion.div style={{ opacity: tableauOpacite }} className="w-full max-w-[1080px]">
        <div className="flex items-baseline justify-between gap-4 pb-3">
          <div className="font-mono text-[12px] tabular-nums text-neutral-400">
            period <span className="text-neutral-100">{k + 1}</span>
            <span className="text-neutral-600"> / {n}</span>
            {periode && (
              <span className="ml-3 text-neutral-500">{periode.rebalance_date}</span>
            )}
          </div>
          <div className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
            cumulative, net of fees
          </div>
        </div>

        {/* Barre de progression du rejeu : elle dit où on en est dans la
            campagne sans obliger à lire le compteur. */}
        <div className="mb-4 h-[2px] w-full overflow-hidden rounded-full bg-white/[0.07]">
          <div
            className="h-full bg-quant-cyan/70 transition-[width] duration-200"
            style={{ width: `${((k + 1) / n) * 100}%` }}
          />
        </div>

        <div className="relative">
          {lignes.map((ligne) => (
            <LigneClassement key={ligne.cle} ligne={ligne} ampleur={ampleur} />
          ))}
        </div>

        <div className="mt-12 grid grid-cols-2 gap-x-8 gap-y-8 sm:grid-cols-4">
          <Chiffre valeur={t.changementsDeTete} libelle="lead changes" />
          <Chiffre valeur={t.meneursDistincts} libelle="strategies that led" />
          <Chiffre valeur={t.periodesEnTete} libelle="periods with the AI in front" accent />
          <Chiffre valeur={`#${t.rangFinal}`} libelle="final rank of the AI" />
        </div>

        <p className="mt-5 text-[12.5px] leading-relaxed text-neutral-500">
          Everything is recomposed from the period-by-period returns — a test
          checks that the 31st value reproduces the published ranking exactly.
          Six different strategies led at some point: the finishing order owes a
          lot to the particular path taken.
        </p>
      </motion.div>
    </div>
  );
}

/**
 * Une ligne du classement.
 *
 * `layout` fait glisser la ligne vers sa nouvelle place au lieu de la faire
 * sauter : c'est ce mouvement qui rend le changement de rang perceptible.
 * Sans lui, le tableau se réécrirait d'un coup et on ne verrait rien passer.
 */
function LigneClassement({ ligne, ampleur }: { ligne: Ligne; ampleur: number }) {
  const couleur = COULEURS[ligne.cle] ?? "#94a3b8";
  const estIA = ligne.cle === "ia";
  const largeur = Math.min((Math.abs(ligne.cumul) / ampleur) * 100, 100);

  return (
    <motion.div
      layout
      transition={{ type: "spring", stiffness: 420, damping: 34 }}
      className="filet relative flex items-center gap-4 px-1 py-3.5"
    >
      <span className="w-5 shrink-0 text-center font-mono text-[11px] tabular-nums text-neutral-600">
        {ligne.rang + 1}
      </span>
      <span
        className="h-2.5 w-2.5 shrink-0 rounded-full"
        style={{ background: couleur }}
      />
      <span
        className={`w-[230px] shrink-0 truncate text-[17px] tracking-[-0.015em] ${
          estIA ? "font-medium text-white" : "text-white/55"
        }`}
      >
        {ligne.libelle}
      </span>

      {/* La barre part du centre : positif à droite, négatif à gauche. Une
          barre toujours à droite ferait lire une perte de 36 % comme un
          résultat, ce qu'elle n'est pas. */}
      <span className="relative h-[6px] flex-1 rounded-full bg-white/[0.05]">
        <span
          className="absolute top-0 h-full rounded-full transition-[width,left] duration-300"
          style={{
            background: couleur,
            width: `${largeur / 2}%`,
            left: ligne.cumul >= 0 ? "50%" : `${50 - largeur / 2}%`,
            opacity: estIA ? 1 : 0.55,
          }}
        />
        <span className="absolute left-1/2 top-[-3px] h-[12px] w-[1px] bg-white/15" />
      </span>

      <span
        className="w-[96px] shrink-0 text-right font-mono text-[18px] tabular-nums"
        style={{ color: ligne.cumul >= 0 ? "#d4d4d8" : "#f87171" }}
      >
        {formatPercent(ligne.cumul, 1)}
      </span>
    </motion.div>
  );
}

function Chiffre({
  valeur,
  libelle,
  accent = false,
}: {
  valeur: number | string;
  libelle: string;
  accent?: boolean;
}) {
  return (
    <div
      className="filet pt-4"
    >
      <div
        className={`font-mono text-[42px] font-medium tabular-nums leading-none tracking-[-0.04em] ${
          accent ? "text-white" : "text-white/70"
        }`}
      >
        {valeur}
      </div>
      <div className="mt-0.5 text-[11px] leading-snug text-neutral-500">{libelle}</div>
    </div>
  );
}
