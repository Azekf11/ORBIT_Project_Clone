"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { AgentsReport, BacktestResults } from "@/lib/types";
import { formatPercent, tickerColor, tickerLabel } from "@/lib/utils";
import { StageEyebrow } from "./giant-stat";
import { nomStrategie } from "@/lib/strategies";

/**
 * Scène d'allocation : les barres poussent depuis la gauche au fil du
 * défilement, l'une après l'autre.
 *
 * Chaque barre a sa propre fenêtre de progression, décalée de 0,07. Le
 * décalage est ce qui transforme « cinq barres qui bougent » en « une
 * composition qui se construit » — sans lui, tout arrive en bloc et l'oeil
 * ne sait pas où se poser.
 */
export function AllocationScene({
  progress,
  report,
}: {
  progress: MotionValue<number>;
  report: AgentsReport;
}) {
  const entries = report.tickers
    .map((t) => ({ ticker: t, weight: report.allocation[t] ?? 0 }))
    .filter((e) => e.weight > 0.0005)
    .sort((a, b) => b.weight - a.weight);

  const sceneOpacity = useTransform(progress, [0, 0.06, 0.88, 1], [0, 1, 1, 0]);
  const sceneY = useTransform(progress, [0.88, 1], [0, -80]);

  return (
    <motion.div
      style={{ opacity: sceneOpacity, y: sceneY }}
      className="w-full max-w-3xl px-6"
    >
      <div className="flex flex-col items-center">
        <StageEyebrow progress={progress}>The allocation</StageEyebrow>
        <h2 className="mt-5 text-center text-[30px] font-semibold leading-tight tracking-[-0.03em] text-neutral-50 sm:text-[44px]">
          Here is what the model
          <br />
          <span className="text-quant-cyan">recommends holding.</span>
        </h2>
      </div>

      <div className="mt-14 space-y-7">
        {entries.map((entry, i) => (
          <AllocationBar
            key={entry.ticker}
            progress={progress}
            ticker={entry.ticker}
            weight={entry.weight}
            index={i}
          />
        ))}
      </div>
    </motion.div>
  );
}

function AllocationBar({
  progress,
  ticker,
  weight,
  index,
}: {
  progress: MotionValue<number>;
  ticker: string;
  weight: number;
  index: number;
}) {
  const start = 0.12 + index * 0.07;
  const width = useTransform(progress, [start, start + 0.3], ["0%", `${weight * 100}%`]);
  const opacity = useTransform(progress, [start, start + 0.1], [0, 1]);
  const color = tickerColor(ticker);

  return (
    <motion.div style={{ opacity }}>
      <div className="mb-2.5 flex items-baseline justify-between">
        <span className="font-mono text-[15px] tracking-wide text-neutral-300">
          {tickerLabel(ticker)}
        </span>
        <span className="tnum text-[26px] font-semibold tracking-[-0.02em]" style={{ color }}>
          {(weight * 100).toFixed(1)}%
        </span>
      </div>
      <div className="h-[6px] w-full overflow-hidden rounded-full bg-white/[0.07]">
        <motion.div
          className="h-full rounded-full"
          style={{
            width,
            background: `linear-gradient(90deg, ${color}66, ${color})`,
            boxShadow: `0 0 22px ${color}55`,
          }}
        />
      </div>
    </motion.div>
  );
}

/**
 * Scène finale : le résultat du backtest, sans enjoliver.
 *
 * Une page de présentation a toujours envie de finir sur une promesse. Ici
 * la donnée dit autre chose — la stratégie IA arrive quatrième — et la
 * montrer telle quelle vaut mieux qu'un chiffre choisi pour flatter. C'est
 * aussi ce qui distingue un outil de recherche d'une plaquette commerciale.
 */
export function VerdictScene({
  progress,
  results,
}: {
  progress: MotionValue<number>;
  results: BacktestResults;
}) {
  const ranked = Object.keys(results.strategy_labels)
    .map((key) => ({
      key,
      label: nomStrategie(key, results.strategy_labels[key]),
      metrics: results.metrics_by_strategy[key],
    }))
    .filter((r) => r.metrics)
    .sort((a, b) => b.metrics.cumulative_return - a.metrics.cumulative_return);

  const aiRank = ranked.findIndex((r) => r.key === "ia") + 1;

  const opacity = useTransform(progress, [0, 0.08, 0.9, 1], [0, 1, 1, 0]);
  const y = useTransform(progress, [0.9, 1], [0, -70]);

  return (
    <motion.div style={{ opacity, y }} className="w-full max-w-3xl px-6">
      <div className="flex flex-col items-center">
        <StageEyebrow progress={progress}>What the backtest says</StageEyebrow>
        <h2 className="mt-5 text-center text-[28px] font-semibold leading-tight tracking-[-0.03em] text-neutral-50 sm:text-[40px]">
          {`${results.n_periods_collected} rebalancings later,`}
          <br />
          <span className="text-neutral-500">
            {`the AI strategy ends up #${aiRank} of ${ranked.length}.`}
          </span>
        </h2>
      </div>

      <div className="mt-12 space-y-1">
        {ranked.map((row, i) => (
          <VerdictRow key={row.key} progress={progress} row={row} index={i} />
        ))}
      </div>

      <motion.p
        style={{ opacity: useTransform(progress, [0.6, 0.72], [0, 1]) }}
        className="mt-8 text-center text-[13px] leading-relaxed text-neutral-500"
      >
        {`Returns net of fees (${(0.001 * 100).toFixed(2)}% per trade and ${(0.0005 * 100).toFixed(2)}% slippage). Buying and holding Bitcoin, which requires no forecast at all, stays ahead — that is the most demanding comparison, and the one that counts.`}
      </motion.p>
    </motion.div>
  );
}

function VerdictRow({
  progress,
  row,
  index,
}: {
  progress: MotionValue<number>;
  row: { key: string; label: string; metrics: { cumulative_return: number; sharpe_ratio: number } };
  index: number;
}) {
  const start = 0.14 + index * 0.05;
  const opacity = useTransform(progress, [start, start + 0.1], [0, 1]);
  const x = useTransform(progress, [start, start + 0.14], [-24, 0]);
  const isAI = row.key === "ia";
  const value = row.metrics.cumulative_return;

  return (
    <motion.div
      style={{ opacity, x }}
      className={[
        "flex items-center justify-between border-b border-white/[0.07] py-3.5",
        isAI ? "border-quant-cyan/25" : "",
      ].join(" ")}
    >
      <div className="flex items-center gap-4">
        <span className="tnum w-6 font-mono text-[12px] text-neutral-600">
          {String(index + 1).padStart(2, "0")}
        </span>
        <span className={isAI ? "text-[15px] font-medium text-quant-cyan" : "text-[15px] text-neutral-300"}>
          {row.label}
        </span>
      </div>
      <div className="flex items-baseline gap-6">
        <span className="tnum hidden text-[12.5px] text-neutral-500 sm:inline">
          Sharpe {row.metrics.sharpe_ratio.toFixed(2)}
        </span>
        <span
          className={[
            "tnum w-[92px] text-right text-[17px] font-semibold tabular-nums",
            value < 0 ? "text-quant-down" : isAI ? "text-quant-cyan" : "text-neutral-100",
          ].join(" ")}
        >
          {formatPercent(value)}
        </span>
      </div>
    </motion.div>
  );
}
