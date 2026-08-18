"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import { Node3D, Space3D, helice } from "@/components/scroll/space-3d";
import type { BacktestResults, RobustnessReport } from "@/lib/types";
import { borne } from "@/lib/utils";

/**
 * Le résultat le plus important du projet, et le plus inconfortable.
 *
 * L'écart entre la stratégie IA et « acheter du Bitcoin et ne rien faire »
 * n'est pas distinguable du hasard. Le dire avec « P = 50,6 % » ne se retient
 * pas ; le MONTRER se retient.
 *
 * **Ce que la scène affiche, et d'où ça vient — le point qui décide de tout.**
 *
 * `robustness_analysis.json` ne conserve AUCUN tirage brut du bootstrap,
 * seulement des statistiques. Dessiner un nuage de 10 000 points obligerait
 * donc à fabriquer de la donnée, ce que le projet s'interdit. En revanche le
 * **jackknife se recalcule exactement** depuis les rendements réellement
 * publiés : la contribution de chaque période est
 * `log(1+r_IA) − log(1+r_BTC)`, et leur somme est l'écart cumulé.
 *
 * Chaque nœud de l'hélice est donc une période réelle, sa taille est sa
 * contribution réelle, et sa couleur répond à une question calculée et non
 * décorative : **est-ce que retirer cette seule période inverse la
 * conclusion ?**
 *
 * ⚠️ Les rendements de `period_details` sont **nets de frais**. Le jackknife
 * calculé ici est donc le duel NET (5 périodes sur 31 inversent le signe).
 * Le chiffre brut du rapport — 12 sur 31 — vient d'un autre duel et n'est pas
 * recalculable depuis ce fichier. Les deux sont affichés, chacun étiqueté :
 * les mélanger serait exactement la faute que le projet traque depuis le
 * début.
 */

type Periode = {
  index: number;
  date: string;
  contribution: number;
  /** Vrai si retirer CETTE période à elle seule inverse le signe du total. */
  inverse: boolean;
};

/** Recalcule les contributions du jackknife depuis les rendements publiés. */
function contributions(backtest: BacktestResults): {
  periodes: Periode[];
  total: number;
  nInversent: number;
  plusInfluente: Periode | null;
  sansLaPlusInfluente: number;
} {
  const brutes = backtest.period_details.map((p, i) => ({
    index: i,
    date: p.rebalance_date,
    contribution:
      Math.log(1 + p.returns.ia) - Math.log(1 + p.returns.btc_hold),
  }));
  const total = brutes.reduce((s, p) => s + p.contribution, 0);

  const periodes: Periode[] = brutes.map((p) => ({
    ...p,
    // Le test du jackknife, en une ligne : le signe du total change-t-il
    // quand on retire cette période ?
    inverse: total - p.contribution > 0 !== total > 0,
  }));

  const plusInfluente = periodes.reduce<Periode | null>(
    (best, p) => (!best || Math.abs(p.contribution) > Math.abs(best.contribution) ? p : best),
    null,
  );

  return {
    periodes,
    total,
    nInversent: periodes.filter((p) => p.inverse).length,
    plusInfluente,
    sansLaPlusInfluente: plusInfluente ? total - plusInfluente.contribution : total,
  };
}

// `borne` vit dans `@/lib/utils` : la règle qu'elle applique a déjà coûté
// une page figée sans message, elle ne doit exister qu'à un seul endroit.

export function BootstrapScene({
  progress,
  backtest,
  robustesse,
}: {
  progress: MotionValue<number>;
  backtest: BacktestResults;
  robustesse: RobustnessReport | null;
}) {
  const { periodes, total, nInversent, plusInfluente, sansLaPlusInfluente } =
    contributions(backtest);

  // Profondeur volontairement courte (420 px, pas 900) : au-delà, la
  // perspective écrase les périodes lointaines en un amas illisible au
  // centre — constaté au rendu. L'axe du temps reste lisible, il est
  // simplement moins fuyant.
  const points = helice(periodes.length, 268, 420, 1.15);
  const ampleur = Math.max(...periodes.map((p) => Math.abs(p.contribution)), 1e-6);

  // ⚠️ **Un TROU de chorégraphie, mesuré au navigateur le 2026-08-11.** Le
  // titre s'éteignait à 0,20 et la légende n'arrivait qu'à 0,40 : entre les
  // deux, l'écran ne portait que quelques nœuds de l'hélice en train
  // d'apparaître — cinq points sur du noir, capture à l'appui. Le défilement
  // naturel le traverse vite ; un lien profond y DÉPOSE (l'arrivée est calée à
  // 25 % de la scène), et le visiteur qui demande « Bootstrap » reçoit un
  // écran vide.
  //
  // Les deux fenêtres se recouvrent désormais : le titre tient jusqu'à ce que
  // la légende soit lisible. Aucun chiffre ne bouge, et le rythme des 31
  // nœuds — qui EST l'argument de la scène — n'est pas touché.
  const titreOpacite = useTransform(progress, [0, 0.05, 0.26, 0.34], [0, 1, 1, 0]);
  const objetOpacite = useTransform(progress, [0.14, 0.26, 0.72, 0.82], [0, 1, 1, 0]);
  const verdictOpacite = useTransform(progress, [0.74, 0.84, 0.97, 1], [0, 1, 1, 0]);
  const legendeOpacite = useTransform(progress, [0.22, 0.32, 0.7, 0.78], [0, 1, 1, 0]);

  const duelBrut = robustesse?.duels?.["ia_brut vs btc_hold_brut"];
  const jackBrut = robustesse?.jackknife?.["ia_brut vs btc_hold_brut"];

  return (
    <div className="relative flex h-full w-full items-center justify-center px-6">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">The most uncomfortable result</p>
        <h2 className="display-xl mt-8 max-w-[15ch] text-white">
          31 periods.
          <br />
          <span className="text-neutral-500">Remove one of them,</span>
          <br />
          <span className="text-quant-amber">the conclusion flips.</span>
        </h2>
      </motion.div>

      {/* L'objet : chaque période est un nœud, le temps s'enfonce en
          profondeur. La forme en hélice évite que les périodes lointaines se
          cachent derrière les proches, ce qu'un simple alignement ferait. */}
      <motion.div style={{ opacity: objetOpacite }}>
        <Space3D
          progress={progress}
          balayageY={40}
          inclinaison={[18, 6]}
          profondeur={2100}
          className="h-[440px] w-[820px] max-w-full"
        >
          {periodes.map((p, i) => (
            <NoeudPeriode
              key={p.date}
              progress={progress}
              periode={p}
              point={points[i]}
              rang={i}
              total={periodes.length}
              ampleur={ampleur}
            />
          ))}
        </Space3D>
      </motion.div>

      <motion.div
        style={{ opacity: legendeOpacite }}
        className="absolute bottom-10 flex max-w-3xl flex-col items-center gap-3 px-6 text-center"
      >
        <div className="flex flex-wrap items-center justify-center gap-x-10 gap-y-3 font-mono text-[11.5px]">
          <span className="flex items-center gap-2.5 text-quant-amber">
            <span className="h-[6px] w-[6px] rounded-full bg-current" />
            removing this period flips the sign
          </span>
          <span className="flex items-center gap-2.5 text-white/40">
            <span className="h-[6px] w-[6px] rounded-full bg-current" />
            period with no effect on the conclusion
          </span>
          <span className="text-neutral-600">size = |contribution|</span>
        </div>
        <p className="text-[13px] leading-relaxed text-neutral-400">
          Every node is a real period, and its size is its real contribution.
          The duel shown here is{" "}
          <strong className="text-neutral-200">net of fees</strong> — that is
          what the published returns contain.
        </p>
      </motion.div>

      {/* Le verdict arrive APRÈS l'objet : on montre d'abord, on conclut
          ensuite. L'ordre inverse ferait lire les chiffres comme une
          justification de l'image. */}
      <motion.div
        style={{ opacity: verdictOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <div className="grid w-full max-w-[1080px] grid-cols-1 gap-x-12 gap-y-10 sm:grid-cols-3">
          <Carte
            valeur={`${nInversent} / ${periodes.length}`}
            libelle="periods that flip the sign on their own"
            note="net of fees · recomputed here from the published returns"
            accent
          />
          <Carte
            valeur={
              duelBrut ? `${(duelBrut.probabilite_a_bat_b * 100).toFixed(1)}%` : "—"
            }
            libelle="probability the AI beats BTC on gross return"
            note={`bootstrap, ${robustesse?.n_tirages_bootstrap?.toLocaleString("en-US") ?? "—"} draws`}
          />
          <Carte
            valeur={
              jackBrut ? `${jackBrut.n_periodes_qui_inversent_le_signe} / ${jackBrut.n_periodes}` : "—"
            }
            libelle="same flips, on gross return"
            note="published figure · not recomputable from the net returns"
          />
        </div>

        <p className="mesure-large mt-14 text-[19px] leading-[1.55] text-white/60">
          The cumulative gap is{" "}
          <strong className="text-neutral-100">
            {(total >= 0 ? "+" : "−") + Math.abs(total).toFixed(3)}
          </strong>{" "}
          in log-return.{" "}
          {plusInfluente && (
            <>
              Removing the single period of{" "}
              <strong className="text-amber-300">{plusInfluente.date}</strong>{" "}
              would take it to{" "}
              <strong className="text-neutral-100">
                {(sansLaPlusInfluente >= 0 ? "+" : "−") +
                  Math.abs(sansLaPlusInfluente).toFixed(3)}
              </strong>
              .{" "}
            </>
          )}
          It is the residue of a few large periods that offset each other —
          fragile in both directions.
        </p>
        <p className="mesure-large mt-7 text-[14.5px] leading-[1.6] text-white/40">
          So the defensible wording is:{" "}
          <em className="text-neutral-300">
            &ldquo;on the historical path tested, the AI strategy produces the
            highest gross return of the nine&rdquo;
          </em>
          . Not &ldquo;the AI strategy is better&rdquo; — the sample cannot
          settle that.
        </p>
      </motion.div>
    </div>
  );
}

function NoeudPeriode({
  progress,
  periode,
  point,
  rang,
  total,
  ampleur,
}: {
  progress: MotionValue<number>;
  periode: Periode;
  point: { x: number; y: number; z: number };
  rang: number;
  total: number;
  ampleur: number;
}) {
  // Les périodes s'allument dans l'ordre chronologique : la chronologie est
  // l'axe de profondeur, et la voir se remplir dit que ce sont bien 31
  // périodes successives, pas un nuage abstrait.
  const debut = 0.2 + (rang / total) * 0.32;
  const echelle = useTransform(progress, [debut, borne(debut + 0.06)], [0, 1]);

  const taille = 9 + (Math.abs(periode.contribution) / ampleur) * 34;
  const couleur = periode.inverse ? "#fbbf24" : "#64748b";
  const positif = periode.contribution >= 0;

  return (
    <Node3D x={point.x} y={point.y} z={point.z}>
      <motion.div
        style={{ scale: echelle }}
        className="rounded-full"
        title={`${periode.date} · ${periode.contribution >= 0 ? "+" : "−"}${Math.abs(periode.contribution).toFixed(3)}`}
      >
        <div
          className="rounded-full"
          style={{
            width: taille,
            height: taille,
            marginLeft: -taille / 2,
            marginTop: -taille / 2,
            // Plein quand la période aide l'IA, creux quand elle lui coûte :
            // le signe se lit sans légende supplémentaire.
            background: positif ? couleur : "transparent",
            border: `2px solid ${couleur}`,
            boxShadow: periode.inverse ? `0 0 18px ${couleur}66` : "none",
          }}
        />
      </motion.div>
    </Node3D>
  );
}

function Carte({
  valeur,
  libelle,
  note,
  accent = false,
}: {
  valeur: string;
  libelle: string;
  note: string;
  accent?: boolean;
}) {
  return (
    <div
      className="filet pt-5 text-left"
    >
      <div
        className={`font-mono text-[54px] font-medium leading-none tracking-[-0.045em] tabular-nums ${
          accent ? "text-quant-amber" : "text-white"
        }`}
      >
        {valeur}
      </div>
      <div className="mt-1 text-[12px] leading-snug text-neutral-300">{libelle}</div>
      <div className="mt-1.5 text-[10.5px] leading-snug text-neutral-600">{note}</div>
    </div>
  );
}
