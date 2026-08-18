"use client";

import { useMemo } from "react";
import { motion, useTransform, type MotionValue } from "motion/react";
import type { BLDiagnostics } from "@/lib/types";
import { formatPercent, tickerLabel, MINUS } from "@/lib/utils";
import { StageEyebrow } from "./giant-stat";

/**
 * Scène Black-Litterman : les deux distributions se DESSINENT au fil du
 * défilement, au lieu d'apparaître.
 *
 * La technique tient en une propriété SVG : `pathLength`. Framer Motion sait
 * l'animer de 0 à 1, ce qui révèle le tracé progressivement, comme si une
 * plume le parcourait. On la branche directement sur la progression de la
 * scène — le trait suit donc le doigt de l'utilisateur, il n'est pas joué en
 * différé.
 *
 * L'ordre de révélation raconte l'histoire du modèle :
 *   1. le prior du marché se dessine (l'état de départ) ;
 *   2. la vue de l'IA se pose (un repère vertical) ;
 *   3. le posterior se dessine à son tour, décalé — on VOIT le déplacement.
 */

const W = 1000;
const H = 420;
const PAD = { top: 40, right: 60, bottom: 60, left: 60 };

function normalPdf(x: number, mean: number, sigma: number): number {
  if (sigma <= 0) return 0;
  const z = (x - mean) / sigma;
  return Math.exp(-0.5 * z * z) / (sigma * Math.sqrt(2 * Math.PI));
}

export function BlackLittermanScene({
  progress,
  diag,
  ticker,
}: {
  progress: MotionValue<number>;
  diag: BLDiagnostics;
  ticker: string;
}) {
  const asset = diag.per_asset[ticker];

  const geometry = useMemo(() => {
    if (!asset) return null;
    const sigmaPrior = asset.volatility;
    const sigmaPost = asset.posterior_volatility ?? asset.volatility;
    const sigma = Math.max(sigmaPrior, sigmaPost);

    const lo = Math.min(asset.prior, asset.posterior) - 3.1 * sigma;
    const hi = Math.max(asset.prior, asset.posterior) + 3.1 * sigma;

    const X = (v: number) => PAD.left + ((v - lo) / (hi - lo)) * (W - PAD.left - PAD.right);
    const peak = Math.max(
      normalPdf(asset.prior, asset.prior, sigmaPrior),
      normalPdf(asset.posterior, asset.posterior, sigmaPost),
    );
    const Y = (d: number) => PAD.top + (1 - d / peak) * (H - PAD.top - PAD.bottom);

    const build = (mean: number, s: number) => {
      const pts: string[] = [];
      for (let i = 0; i <= 120; i++) {
        const x = lo + ((hi - lo) * i) / 120;
        pts.push(`${X(x).toFixed(1)},${Y(normalPdf(x, mean, s)).toFixed(1)}`);
      }
      return `M${pts.join(" L")}`;
    };

    return {
      priorPath: build(asset.prior, sigmaPrior),
      posteriorPath: build(asset.posterior, sigmaPost),
      priorX: X(asset.prior),
      viewX: X(asset.view),
      posteriorX: X(asset.posterior),
      baseline: Y(0),
      lo,
      hi,
      X,
    };
  }, [asset]);

  // ── Fenêtres de révélation, échelonnées pour raconter dans l'ordre ──
  const priorDraw = useTransform(progress, [0.08, 0.34], [0, 1]);
  const priorOpacity = useTransform(progress, [0.06, 0.14], [0, 1]);

  const viewOpacity = useTransform(progress, [0.34, 0.44], [0, 1]);
  const viewHeight = useTransform(progress, [0.34, 0.46], [0, 1]);

  const posteriorDraw = useTransform(progress, [0.48, 0.76], [0, 1]);
  const posteriorOpacity = useTransform(progress, [0.46, 0.54], [0, 1]);

  const shiftOpacity = useTransform(progress, [0.72, 0.8, 0.92, 0.98], [0, 1, 1, 0]);
  const sceneOpacity = useTransform(progress, [0, 0.05, 0.92, 1], [0, 1, 1, 0]);
  const sceneScale = useTransform(progress, [0, 1], [0.97, 1.03]);

  // Les remplissages n'apparaissent qu'une fois leur tracé presque terminé :
  // une aire pleine sous une courbe encore à moitié dessinée trahirait
  // immédiatement que le trait n'est qu'un masque.
  //
  // Ces deux valeurs DOIVENT être déclarées ici, avant le retour anticipé
  // ci-dessous. Placées dans le JSX, elles n'étaient évaluées que lorsque
  // les données existaient : le nombre de hooks changeait d'un rendu à
  // l'autre, ce que React interdit — et ce qui aurait planté à l'arrivée
  // des données.
  const priorFillOpacity = useTransform(priorDraw, [0.7, 1], [0, 1]);
  const posteriorFillOpacity = useTransform(posteriorDraw, [0.7, 1], [0, 1]);

  if (!geometry || !asset) return null;

  return (
    <motion.div
      style={{ opacity: sceneOpacity, scale: sceneScale }}
      className="flex w-full max-w-6xl flex-col items-center px-6"
    >
      <StageEyebrow progress={progress}>The model</StageEyebrow>

      <h2 className="mt-5 max-w-3xl text-center text-[30px] font-semibold leading-tight tracking-[-0.03em] text-neutral-50 sm:text-[44px]">
        The market has an opinion.
        <br />
        <span className="text-neutral-500">The AI has another one.</span>
        <br />
        <span className="text-quant-cyan">Black-Litterman settles it.</span>
      </h2>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="mt-8 w-full"
        role="img"
        aria-label={`Prior and posterior distributions for ${tickerLabel(ticker)}`}
      >
        <defs>
          <linearGradient id="priorFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#94a3b8" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#94a3b8" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="postFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#3d9bff" stopOpacity="0.30" />
            <stop offset="60%" stopColor="#3d9bff" stopOpacity="0.08" />
            <stop offset="100%" stopColor="#3d9bff" stopOpacity="0" />
          </linearGradient>
        </defs>

        {/* Ligne de base */}
        <line
          x1={PAD.left} x2={W - PAD.right}
          y1={geometry.baseline} y2={geometry.baseline}
          stroke="rgba(255,255,255,0.14)" strokeWidth="1"
        />

        {/* ── 1. Prior : l'équilibre du marché ── */}
        <motion.path
          d={`${geometry.priorPath} L${W - PAD.right},${geometry.baseline} L${PAD.left},${geometry.baseline} Z`}
          fill="url(#priorFill)"
          style={{ opacity: priorFillOpacity }}
        />
        <motion.path
          d={geometry.priorPath}
          fill="none"
          stroke="#94a3b8"
          strokeWidth="2"
          strokeLinecap="round"
          style={{ pathLength: priorDraw, opacity: priorOpacity }}
        />

        {/* ── 2. Vue de l'IA : un repère, pas une distribution ── */}
        <motion.line
          x1={geometry.viewX} x2={geometry.viewX}
          y1={geometry.baseline}
          y2={PAD.top + 10}
          stroke="#fbbf24"
          strokeWidth="1.5"
          strokeDasharray="5 5"
          style={{ opacity: viewOpacity, pathLength: viewHeight }}
        />
        <motion.text
          x={geometry.viewX} y={PAD.top}
          textAnchor="middle"
          className="fill-quant-amber font-mono"
          fontSize="13"
          style={{ opacity: viewOpacity }}
        >
          AI view {formatPercent(asset.view, 1)}
        </motion.text>

        {/* ── 3. Posterior : la synthèse ── */}
        <motion.path
          d={`${geometry.posteriorPath} L${W - PAD.right},${geometry.baseline} L${PAD.left},${geometry.baseline} Z`}
          fill="url(#postFill)"
          style={{ opacity: posteriorFillOpacity }}
        />
        <motion.path
          d={geometry.posteriorPath}
          fill="none"
          stroke="#3d9bff"
          strokeWidth="2.6"
          strokeLinecap="round"
          style={{ pathLength: posteriorDraw, opacity: posteriorOpacity }}
        />

        {/* ── 4. Le déplacement, une fois les deux tracés visibles ── */}
        <motion.g style={{ opacity: shiftOpacity }}>
          <line
            x1={geometry.priorX} x2={geometry.posteriorX}
            y1={geometry.baseline + 26} y2={geometry.baseline + 26}
            stroke="#3d9bff" strokeWidth="1.5"
          />
          <circle cx={geometry.priorX} cy={geometry.baseline + 26} r="3.5" fill="#94a3b8" />
          <circle cx={geometry.posteriorX} cy={geometry.baseline + 26} r="4.5" fill="#3d9bff" />
          <text
            x={(geometry.priorX + geometry.posteriorX) / 2}
            y={geometry.baseline + 48}
            textAnchor="middle"
            className="fill-quant-cyan font-mono"
            fontSize="13"
          >
            {asset.shift >= 0 ? "+" : MINUS}
            {Math.abs(asset.shift * 100).toFixed(2)} pts of shift
          </text>
        </motion.g>
      </svg>

      {/* Légende, révélée avec le posterior */}
      <motion.div
        style={{ opacity: posteriorOpacity }}
        className="mt-6 flex flex-wrap items-center justify-center gap-x-8 gap-y-3 text-[13px]"
      >
        <Legend color="#94a3b8" label="Prior — market equilibrium" value={formatPercent(asset.prior, 2)} />
        <Legend color="#fbbf24" label="AI view" value={formatPercent(asset.view, 2)} />
        <Legend color="#3d9bff" label="Posterior" value={formatPercent(asset.posterior, 2)} />
      </motion.div>

      <motion.p
        style={{ opacity: shiftOpacity }}
        className="mt-5 max-w-xl text-center text-[13px] leading-relaxed text-neutral-500"
      >
        {`The posterior does not follow the view blindly: it moves closer the higher the confidence (${asset.confidence.toFixed(2)}) and the more the covariance allows. All of these quantities live on the same ${diag.horizon_days ?? 30}-day horizon.`}
      </motion.p>
    </motion.div>
  );
}

function Legend({ color, label, value }: { color: string; label: string; value: string }) {
  return (
    <span className="flex items-center gap-2.5">
      <span className="h-[3px] w-7 rounded-full" style={{ background: color }} />
      <span className="text-neutral-400">{label}</span>
      <span className="tnum font-medium text-neutral-200">{value}</span>
    </span>
  );
}
