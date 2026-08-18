"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { BacktestResults, Regime, RobustnessReport } from "@/lib/types";
import { MINUS, formatPercent } from "@/lib/utils";
import { nomStrategie } from "@/lib/strategies";

/**
 * Les régimes de marché — la seule piste du projet qui survit au bootstrap.
 *
 * Tout le reste du dossier dit la même chose : l'écart observé n'est pas
 * distinguable du hasard. Ici, il reste quelque chose. La stratégie IA se
 * classe nettement mieux en marché LATÉRAL, et c'est cohérent avec le reste :
 * elle ne prédit pas la direction (47,1 % de justesse directionnelle), donc
 * elle ne capte pas les tendances — elle répartit un peu mieux quand il n'y
 * en a pas.
 *
 * **Le seuil de ±10 % a été choisi sur ces données**, donc la scène affiche
 * d'abord les trois régimes, puis immédiatement le balayage du seuil. Montrer
 * le premier sans le second serait présenter un découpage qui s'est bien
 * passé comme s'il était un résultat.
 *
 * Avec 7 à 16 périodes par régime, c'est une piste solide, pas un résultat
 * publiable en l'état — et la scène le dit.
 */

const ORDRE = ["haussier", "lateral", "baissier"] as const;

// Les CLÉS restent celles que `robustness_analysis.py` écrit dans son JSON —
// « haussier », « lateral », « baissier ». Un nom de champ est un format, pas
// une phrase : les traduire côté Python casserait la lecture d'un fichier gelé
// pour un gain d'affichage nul. Seuls les LIBELLÉS sont en anglais.
const TITRES: Record<string, string> = {
  haussier: "Bull",
  lateral: "Sideways",
  baissier: "Bear",
};

const CRITERES: Record<string, string> = {
  haussier: "BTC gains more than 10% over the period",
  lateral: "BTC moves by less than 10%",
  baissier: "BTC loses more than 10%",
};

export function RegimesScene({
  progress,
  robustesse,
  backtest,
}: {
  progress: MotionValue<number>;
  robustesse: RobustnessReport;
  backtest: BacktestResults | null;
}) {
  const regimes = robustesse.regimes ?? {};
  const seuils = robustesse.sensibilite_seuil_regime?.par_seuil ?? {};

  const titreOpacite = useTransform(progress, [0, 0.04, 0.14, 0.2], [0, 1, 1, 0]);
  const colonnesOpacite = useTransform(progress, [0.17, 0.24, 0.6, 0.68], [0, 1, 1, 0]);
  const seuilOpacite = useTransform(progress, [0.64, 0.72, 0.94, 1], [0, 1, 1, 0]);

  const total = Object.values(regimes).reduce((s, r) => s + r.n_periodes, 0) || 1;

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">The one lead that survives</p>
        <h2 className="display-xl mt-8 max-w-[17ch] text-white">
          It allocates better
          <br />
          <span className="text-neutral-500">when nothing happens</span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/55">
          {`Splitting the ${robustesse.n_periodes} periods by market regime brings out the only gap the bootstrap does not erase. Consistent with the rest of the file: without the ability to forecast direction you cannot ride a trend ${MINUS} you can still allocate a little better in its absence.`}
        </p>
      </motion.div>

      <motion.div
        style={{ opacity: colonnesOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1240px] px-6"
      >
        {/* Une bande de proportion en haut : elle dit d'un coup d'œil que le
            latéral pèse la moitié de l'échantillon, donc que le « bon »
            régime de l'IA est aussi le plus fréquent — et que les deux
            autres reposent sur 7 et 8 périodes. */}
        <div className="flex h-[3px] w-full overflow-hidden">
          {ORDRE.map((cle) => {
            const r = regimes[cle];
            if (!r) return null;
            return (
              <span
                key={cle}
                style={{ width: `${(r.n_periodes / total) * 100}%` }}
                className={cle === "lateral" ? "bg-quant-cyan" : "bg-white/15"}
              />
            );
          })}
        </div>

        <div className="mt-12 grid gap-x-12 gap-y-14 sm:grid-cols-3">
          {ORDRE.map((cle) => {
            const r = regimes[cle];
            if (!r) return null;
            return (
              <ColonneRegime
                key={cle}
                cle={cle}
                regime={r}
                libelle={(k: string) => nomStrategie(k, backtest?.strategy_labels[k])}
              />
            );
          })}
        </div>
      </motion.div>

      <motion.div
        style={{ opacity: seuilOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1080px] px-6"
      >
        <BalayageDuSeuil seuils={seuils} />
      </motion.div>
    </div>
  );
}

function ColonneRegime({
  cle,
  regime,
  libelle,
}: {
  cle: string;
  regime: Regime;
  libelle: (k: string) => string;
}) {
  const favorable = regime.rang_ia <= 3;
  const ia = regime.rendement_moyen_par_periode.ia ?? 0;
  const meneur = regime.classement[0];

  return (
    <div className="filet pt-6">
      <div className="flex items-baseline justify-between">
        <h3 className="display-m text-white">{TITRES[cle] ?? cle}</h3>
        <span className="font-mono text-[12px] tabular-nums text-neutral-600">
          {`${regime.n_periodes} periods`}
        </span>
      </div>
      <p className="mt-2 text-[12px] leading-snug text-neutral-600">{CRITERES[cle]}</p>

      <div className="mt-10 flex items-end gap-4">
        <span
          className={`font-mono text-[clamp(3.2rem,7vw,5.4rem)] font-medium leading-[0.85] tabular-nums tracking-[-0.05em] ${
            favorable ? "text-quant-cyan" : "text-neutral-600"
          }`}
        >
          {`#${regime.rang_ia}`}
        </span>
        <span className="pb-2 text-[12.5px] leading-tight text-neutral-500">
          rank of the AI
          <br />
          out of nine
        </span>
      </div>

      <dl className="mt-9 space-y-3 font-mono text-[12.5px] tabular-nums">
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-neutral-600">AI, per period</dt>
          <dd style={{ color: ia >= 0 ? "#d4d4d8" : "#ff453a" }}>
            {formatPercent(ia, 2)}
          </dd>
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-neutral-600">in front</dt>
          <dd className="max-w-[150px] truncate text-right text-neutral-400">
            {libelle(meneur)}
          </dd>
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-neutral-600">AI dispersion</dt>
          <dd className="text-neutral-400">
            {`± ${((regime.ecart_type.ia ?? 0) * 100).toFixed(1)} pts`}
          </dd>
        </div>
      </dl>
    </div>
  );
}

/**
 * Le balayage du seuil, de 5 % à 20 %.
 *
 * C'est le contrôle qui transforme un découpage en piste : le seuil ayant été
 * choisi après avoir vu les données, il fallait vérifier qu'aucune valeur
 * voisine n'inverse la lecture. Le rang de l'IA en latéral reste 2ᵉ–3ᵉ sur
 * toute la plage, et 4ᵉ–7ᵉ en directionnel.
 *
 * Les colonnes portent aussi le NOMBRE de périodes, et c'est indispensable :
 * à seuil 20 %, le régime haussier ne contient plus que deux périodes, donc
 * son rang ne veut plus rien dire. Un tableau de rangs seuls le cacherait.
 */
function BalayageDuSeuil({
  seuils,
}: {
  seuils: Record<string, Record<string, { rang_ia: number; n_periodes: number }>>;
}) {
  const cles = Object.keys(seuils).sort((a, b) => Number(a) - Number(b));
  if (cles.length === 0) return null;

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h3 className="display-m max-w-[20ch] text-white">
          The threshold was chosen{" "}
          <span className="text-neutral-500">after seeing the data</span>
        </h3>
        <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
          rank of the AI · (number of periods)
        </p>
      </div>

      <div className="mt-12">
        <div
          className="filet-bas grid gap-2 pb-3 font-mono text-[10px] uppercase tracking-[0.16em] text-white/35"
          style={{ gridTemplateColumns: `140px repeat(${cles.length}, 1fr)` }}
        >
          <span>Threshold</span>
          {cles.map((s) => (
            <span key={s} className="text-right">
              {`±${(Number(s) * 100).toFixed(1)}%`}
            </span>
          ))}
        </div>

        {ORDRE.map((regime) => (
          <div
            key={regime}
            className="filet grid items-center gap-2 py-4"
            style={{ gridTemplateColumns: `140px repeat(${cles.length}, 1fr)` }}
          >
            <span
              className={`text-[15px] tracking-[-0.015em] ${
                regime === "lateral" ? "font-medium text-white" : "text-white/55"
              }`}
            >
              {TITRES[regime]}
            </span>
            {cles.map((s) => {
              const cellule = seuils[s]?.[regime];
              if (!cellule) return <span key={s} className="text-right text-neutral-700">—</span>;
              const bon = cellule.rang_ia <= 3;
              const maigre = cellule.n_periodes < 5;
              return (
                <span key={s} className="text-right font-mono tabular-nums">
                  <span
                    className={`text-[18px] ${
                      bon ? "text-quant-cyan" : "text-neutral-500"
                    }`}
                  >
                    {cellule.rang_ia}
                  </span>
                  <span
                    className={`ml-1.5 text-[11px] ${
                      maigre ? "text-quant-amber" : "text-neutral-700"
                    }`}
                  >
                    ({cellule.n_periodes})
                  </span>
                </span>
              );
            })}
          </div>
        ))}
      </div>

      <p className="mesure-large mt-10 text-[13.5px] leading-relaxed text-neutral-500">
        {`The AI’s rank in sideways markets holds across the whole range. Amber figures flag a regime cut down to fewer than five periods: at those thresholds the rank still exists but no longer means anything. With 7 to 16 periods per regime this remains a lead ${MINUS} not a publishable result as it stands.`}
      </p>
    </div>
  );
}
