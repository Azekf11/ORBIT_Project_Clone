"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { PowerReport } from "@/lib/types";
import { MINUS, formatNumber } from "@/lib/utils";
import { nomStrategie } from "@/lib/strategies";

/**
 * La puissance du plan — la moitié qui manquait au bootstrap.
 *
 * Le bootstrap dit que l'écart IA / BTC n'est pas distinguable du hasard. Il
 * ne dit pas **si le dispositif aurait pu voir quoi que ce soit**. C'est la
 * différence entre deux phrases qui se ressemblent et qui n'ont pas le même
 * statut :
 *
 *   « aucun effet n'a été trouvé »                → prétend décrire le monde
 *   « le plan ne pouvait pas détecter cet effet » → décrit le plan
 *
 * Seule la seconde est défendable, et il faut la puissance pour l'écrire.
 *
 * **Ce que la scène montre, et pourquoi c'est ce graphique-là.** Chaque duel
 * est une ligne : un point à l'écart observé, un trait au seuil de détection.
 * Tous les points tombent avant leur trait — les 36, sans exception, y compris
 * le duel dont l'écart cumulé saute aux yeux. Un tableau de p-valeurs dirait
 * la même chose et ne se retiendrait pas ; ici on voit d'un coup que la
 * question n'est pas « lequel gagne » mais « cet échantillon peut-il
 * répondre ».
 *
 * L'axe est LINÉAIRE et commun à tous les duels : c'est la comparaison des
 * échelles entre duels qui porte l'argument, donc normaliser chaque ligne sur
 * son propre maximum détruirait exactement ce qu'on veut montrer.
 */

export function PuissanceScene({
  progress,
  rapport,
}: {
  progress: MotionValue<number>;
  rapport: PowerReport;
}) {
  const titreOpacite = useTransform(progress, [0, 0.04, 0.14, 0.2], [0, 1, 1, 0]);
  const grapheOpacite = useTransform(progress, [0.17, 0.24, 0.62, 0.7], [0, 1, 1, 0]);
  const requisOpacite = useTransform(progress, [0.66, 0.74, 0.94, 1], [0, 1, 1, 0]);

  const bilan = rapport.duels_decidables;
  const publie = rapport.duel_publie;

  // Trié par seuil croissant : les duels les plus « mesurables » en haut. Ça
  // met côte à côte les duels à vues partagées — ceux de l'ablation à venir —
  // et laisse les duels entre expositions différentes, bien plus bruyants,
  // s'étaler vers le bas.
  const lignes = Object.entries(rapport.duels)
    .map(([cle, d]) => ({
      cle,
      observe: Math.abs(d.ecart_observe_log_par_periode),
      seuil: d.effet_minimal_detectable_corrige,
    }))
    .sort((a, b) => a.seuil - b.seuil);

  const echelle = Math.max(...lignes.map((l) => l.seuil), 0.01);
  const libelle = (cle: string) =>
    cle
      .split(" vs ")
      .map((c) => nomStrategie(c, rapport.strategy_labels[c]))
      .join("  /  ");

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">The power of the design</p>
        <h2 className="display-xl mt-8 max-w-[20ch] text-white">
          It would have taken a gap
          <br />
          <span className="text-neutral-500">
            {`${formatNumber(publie.rapport_mde_sur_observe, 0)}× larger`}
          </span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/55">
          {`The bootstrap said the gap cannot be told apart from chance. What was left to establish is whether this design could tell anything apart at all. Over ${rapport.n_periodes} periods, the smallest detectable gap between the AI and buying and holding Bitcoin is `}
          <strong className="text-neutral-200">
            {`${formatNumber(publie.effet_minimal_detectable_corrige * 100, 2)}% per period`}
          </strong>
          {`. The observed gap is ${formatNumber(Math.abs(publie.ecart_observe_log_par_periode) * 100, 3)}%.`}
        </p>
      </motion.div>

      <motion.div
        style={{ opacity: grapheOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1240px] px-6"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-4">
          <h3 className="display-m max-w-[18ch] text-white">
            {`Not one of the ${bilan.n_duels_examines} duels `}
            <span className="text-neutral-500">can be settled</span>
          </h3>
          <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
            observed gap · detection threshold · per period
          </p>
        </div>

        {/* Deux colonnes, et l'ÉCHELLE RESTE COMMUNE aux deux. Trente-six
            lignes empilées débordent de l'écran ; les répartir en deux
            colonnes tient dans la hauteur et occupe la largeur. Ce qui serait
            faux, en revanche, serait de normaliser chaque colonne sur son
            propre maximum : la comparaison des seuils entre duels est
            précisément ce que le graphique doit montrer. */}
        <div className="mt-8 grid gap-x-12 lg:grid-cols-2">
          {[lignes.slice(0, Math.ceil(lignes.length / 2)),
            lignes.slice(Math.ceil(lignes.length / 2))].map((colonne, i) => (
            <div key={i}>
              <Legende />
              {colonne.map((l) => (
                <LigneDuel
                  key={l.cle}
                  libelle={libelle(l.cle)}
                  observe={l.observe}
                  seuil={l.seuil}
                  echelle={echelle}
                  vedette={
                    l.cle === publie.cle || l.cle === rapport.duel_proxy_ablation.cle
                  }
                />
              ))}
            </div>
          ))}
        </div>

        <p className="mesure-large mt-8 text-[13px] leading-relaxed text-neutral-500">
          {`The dot never passes the tick ${MINUS} not even on `}
          {libelle(bilan.ecart_le_plus_large.cle)}
          {`, whose cumulative gap is nonetheless obvious to the eye (${formatNumber(Math.abs(bilan.ecart_le_plus_large.ecart_observe_par_periode) * 100, 2)}% observed against ${formatNumber(bilan.ecart_le_plus_large.effet_minimal_detectable_corrige * 100, 2)}% required). This is not a flaw in the computation: it is the arithmetic of ${rapport.n_periodes} periods on this market. Any sentence of the form “strategy X beats strategy Y” is out of reach for this sample.`}
        </p>
      </motion.div>

      <motion.div
        style={{ opacity: requisOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1080px] px-6"
      >
        <CombienDePeriodes rapport={rapport} />
      </motion.div>
    </div>
  );
}

function Legende() {
  return (
    <div className="filet-bas flex items-center gap-8 pb-3">
      <span className="flex items-center gap-2.5">
        <span className="h-2 w-2 rounded-full bg-quant-cyan" />
        <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-white/40">
          observed gap
        </span>
      </span>
      <span className="flex items-center gap-2.5">
        <span className="h-3 w-[2px] bg-white/45" />
        <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-white/40">
          detection threshold
        </span>
      </span>
    </div>
  );
}

/**
 * Une ligne de duel : un point, un trait, et la distance entre les deux.
 *
 * Les lignes sont fines et nombreuses (36) : c'est voulu. La densité fait
 * l'argument — trente-six fois le même verdict se lit plus vite que trente-six
 * chiffres.
 */
function LigneDuel({
  libelle,
  observe,
  seuil,
  echelle,
  vedette,
}: {
  libelle: string;
  observe: number;
  seuil: number;
  echelle: number;
  vedette: boolean;
}) {
  const pos = (v: number) => `${Math.min(v / echelle, 1) * 100}%`;

  return (
    <div className="filet flex items-center gap-3 py-[5px]">
      <span
        className={`w-[188px] shrink-0 truncate text-[11.5px] tracking-[-0.01em] ${
          vedette ? "font-medium text-white" : "text-white/40"
        }`}
      >
        {libelle}
      </span>

      <span className="relative h-[12px] flex-1">
        {/* Le segment entre l'observé et le seuil : c'est LUI le message —
            la distance qu'il aurait fallu franchir. */}
        <span
          className="absolute top-1/2 h-[1px] -translate-y-1/2 bg-white/10"
          style={{ left: pos(observe), width: `${((seuil - observe) / echelle) * 100}%` }}
        />
        <span
          className="absolute top-1/2 h-[7px] w-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full"
          style={{
            left: pos(observe),
            background: vedette ? "#3d9bff" : "rgba(61,155,255,0.45)",
          }}
        />
        <span
          className="absolute top-1/2 h-[12px] w-[2px] -translate-x-1/2 -translate-y-1/2"
          style={{ left: pos(seuil), background: vedette ? "#f5f5f7" : "rgba(255,255,255,0.32)" }}
        />
      </span>

      <span
        className={`w-[62px] shrink-0 text-right font-mono text-[11.5px] tabular-nums ${
          vedette ? "text-white" : "text-neutral-600"
        }`}
      >
        {`${formatNumber(seuil * 100, 2)}%`}
      </span>
    </div>
  );
}

/**
 * Ce qu'il faudrait de périodes — et la décision que ça a permis de prendre
 * AVANT de dépenser du quota.
 */
function CombienDePeriodes({ rapport }: { rapport: PowerReport }) {
  const proxy = rapport.duel_proxy_ablation;
  const verdict = rapport.verdict_ablation;
  const lignes = Object.entries(proxy.periodes_requises).sort(
    (a, b) => Number(a[0]) - Number(b[0]),
  );

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h3 className="display-m max-w-[15ch] text-white">
          How many periods{" "}
          <span className="text-neutral-500">it would have taken</span>
        </h3>
        <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
          shared-views duel · proxy
        </p>
      </div>

      <div className="mt-12">
        <div className="filet-bas grid grid-cols-[1.3fr_1fr_1fr_1.4fr] gap-3 pb-3 font-mono text-[10px] uppercase tracking-[0.16em] text-white/35">
          <span>Effect to detect</span>
          <span className="text-right">≈ per year</span>
          <span className="text-right">Periods required</span>
          <span className="text-right">{`We have ${rapport.n_periodes}`}</span>
        </div>
        {lignes.map(([effet, besoin]) => {
          const parPeriode = Number(effet);
          const requis = besoin.corrige ?? 0;
          const atteignable = requis <= rapport.n_periodes;
          return (
            <div
              key={effet}
              className="filet grid grid-cols-[1.3fr_1fr_1fr_1.4fr] items-baseline gap-3 py-4"
            >
              <span className="font-mono text-[16px] tabular-nums text-white/85">
                {`${formatNumber(parPeriode * 100, 1)}%`}
              </span>
              <span className="text-right font-mono text-[15px] tabular-nums text-neutral-500">
                {`+${formatNumber(((1 + parPeriode) ** (365.25 / 30) - 1) * 100, 1)}%`}
              </span>
              <span
                className={`text-right font-mono text-[19px] tabular-nums ${
                  atteignable ? "text-quant-cyan" : "text-neutral-500"
                }`}
              >
                {requis}
              </span>
              <span className="text-right text-[12px] text-neutral-600">
                {atteignable ? "detectable" : "out of reach"}
              </span>
            </div>
          );
        })}
      </div>

      {verdict && (
        <div className="mt-12">
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
            the decision this made possible before collecting anything
          </p>
          {/* ⚠️ `verdict.lecture` est une phrase FRANÇAISE produite par
              `power_analysis.py`. Elle n'est pas affichée telle quelle : la
              traduire côté Python réécrirait un JSON de recherche pour une
              raison d'affichage, et un dictionnaire de chaînes exactes se
              périmerait au premier chiffre qui bouge. La phrase est donc
              RECONSTRUITE ici depuis les champs numériques du même verdict —
              mêmes données, même sens, aucune valeur recopiée. */}
          <p className="mesure-large mt-4 text-[15px] leading-relaxed text-white/70">
            {verdict.peut_trancher
              ? `The ablation can settle an architecture effect above ${formatNumber(verdict.mde_attendu_par_periode * 100, 2)}% per period. Below that it will return “indistinguishable” whatever the truth is.`
              : `The ablation cannot settle an architecture effect at this sample size: its detection threshold, ${formatNumber(verdict.mde_attendu_par_periode * 100, 2)}% per period, sits above the level the pre-registration committed to.`}
          </p>
          <p className="mesure-large mt-4 text-[13px] leading-relaxed text-neutral-500">
            {`The ${formatNumber(verdict.seuil_engage * 100, 0)}% threshold was committed `}
            <strong className="text-neutral-300">in writing</strong>
            {` in the pre-registration, before the computation ran. A limit set after seeing the result limits nothing.`}
          </p>
        </div>
      )}
    </div>
  );
}
