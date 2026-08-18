"use client";

import { useMemo, useState } from "react";
import {
  motion,
  useMotionValueEvent,
  useTransform,
  type MotionValue,
} from "motion/react";
import type { BacktestResults, FeesReport } from "@/lib/types";
import { MINUS, formatNumber, formatPercent } from "@/lib/utils";
import { nomStrategie } from "@/lib/strategies";
import { traduireLibelle } from "@/lib/libelles-analyses";

/**
 * La sensibilité aux frais, mise en scène comme un curseur qu'on pousse.
 *
 * **Le résultat tient dans une largeur.** La fenêtre où la stratégie IA est
 * première mesure 0,8 point de base — sous le coût d'exécution de n'importe
 * quel acteur, institutionnel compris. Écrit en toutes lettres, ça reste une
 * abstraction ; dessiné À L'ÉCHELLE sur un axe qui va jusqu'au barème le plus
 * cher du jeu de repères, ça devient un trait qu'on distingue à peine du bord
 * gauche, et l'argument se passe de commentaire.
 *
 * L'axe est donc LINÉAIRE, délibérément. Une échelle logarithmique donnerait
 * à cette fenêtre une largeur confortable et détruirait exactement ce que la
 * scène doit montrer.
 *
 * Le corollaire compte davantage que le seuil lui-même : si 0,8 point de base
 * renverse le classement, c'est que l'avantage brut de l'IA sur BTC ne vaut
 * que +0,20 point sur 31 périodes. Les deux se lisent ensemble ou pas du tout.
 *
 * Tout vient de `/api/fees` — `grille` porte 201 paliers déjà calculés par
 * `fee_sensitivity.py`. Le front n'applique aucun modèle de coût : il choisit
 * un palier et met en forme.
 */

const COULEURS: Record<string, string> = {
  ia: "#3d9bff",
  ia_partial: "#1c5e9e",
  equal_weight: "#8e8e93",
  markowitz: "#ff9f0a",
  risk_parity: "#30d158",
  btc_hold: "#ffd60a",
  eth_hold: "#bf5af2",
  sixty_forty: "#636366",
  momentum: "#ff453a",
};

/** Le taux en pourcentage, avec la précision qu'exige un seuil à 0,008 %. */
function tauxEnPourcent(taux: number, digits = 3): string {
  return `${(taux * 100).toFixed(digits)}%`;
}

export function FraisScene({
  progress,
  rapport,
  backtest,
}: {
  progress: MotionValue<number>;
  rapport: FeesReport;
  backtest: BacktestResults | null;
}) {
  // `fee_sensitivity.py` balaie jusqu'à 2 % pour ne rien couper à l'analyse.
  // L'écran, lui, s'arrête au barème réel le plus cher du jeu de repères —
  // Coinbase particulier, 0,60 %. Au-delà il n'y a plus rien à apprendre :
  // l'IA est déjà cinquième bien avant, et étendre l'axe à 2 % écraserait les
  // quatre bascules et les cinq barèmes dans le premier tiers, illisibles.
  //
  // C'est une coupe, pas une déformation : l'échelle reste linéaire et la
  // borne retenue est une valeur du monde réel, pas un cadrage choisi pour
  // arranger le résultat.
  const { grille, tauxMax } = useMemo(() => {
    const complete = rapport.grille ?? rapport.paliers.map((p) => ({ ...p }));
    const plafond = Math.max(
      ...rapport.ancrages.map(([, t]) => t),
      ...rapport.bascules.map((b) => b.taux),
    );
    const utile = complete.filter((p) => p.taux <= plafond + 1e-12);
    return {
      grille: utile.length > 1 ? utile : complete,
      tauxMax: utile.length > 1 ? plafond : complete[complete.length - 1].taux,
    };
  }, [rapport]);
  const n = grille.length;

  // L'indice courant est un ENTIER dans l'état React : la valeur continue
  // ferait re-rendre neuf lignes à chaque pixel de défilement pour afficher
  // le même classement.
  const [k, setK] = useState(0);
  // **Le défilement avance en carré, pas linéairement.** Les quatre bascules
  // tiennent sous 0,32 %, soit la moitié gauche de l'axe : un curseur à
  // vitesse constante les traverserait toutes en un quart de la scène, puis
  // passerait les trois quarts restants dans une zone où plus rien ne bouge.
  //
  // C'est le RYTHME qui change, jamais l'échelle : l'axe dessiné plus bas
  // reste strictement linéaire, parce que c'est lui qui porte l'argument.
  // Étirer l'axe donnerait à la fenêtre « IA première » une largeur
  // confortable et détruirait exactement ce qu'il faut montrer.
  const continu = useTransform(progress, [0.2, 0.9], [0, 1]);
  useMotionValueEvent(continu, "change", (v) => {
    const t = Math.min(Math.max(v, 0), 1);
    const arrondi = Math.round(t * t * (n - 1));
    setK((p) => (p === arrondi ? p : arrondi));
  });

  const titreOpacite = useTransform(progress, [0, 0.03, 0.13, 0.19], [0, 1, 1, 0]);
  const sceneOpacite = useTransform(progress, [0.16, 0.22, 0.94, 1], [0, 1, 1, 0]);

  const palier = grille[k];
  const libelle = (cle: string) => nomStrategie(cle, backtest?.strategy_labels[cle]);

  const ordonne = palier
    ? [...Object.keys(palier.net)].sort((a, b) => palier.net[b] - palier.net[a])
    : [];
  const ampleur = palier
    ? Math.max(...Object.values(palier.net).map(Math.abs), 0.05)
    : 1;

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">Sensitivity to the fee schedule</p>
        <h2 className="display-xl mt-8 max-w-[18ch] text-white">
          The AI only ranks first
          <br />
          <span className="text-neutral-500">if trading is free</span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/55">
          {`${traduireLibelle(rapport.note_modele)} One slider, ${n} steps, and the ranking of the nine strategies recomposes at every one of them.`}
        </p>
      </motion.div>

      <motion.div
        style={{ opacity: sceneOpacite }}
        className="mx-auto flex w-full max-w-[1240px] flex-col px-6"
      >
        {/* En-tête : le taux courant en très grand à gauche, le rang de l'IA
            en très grand à droite. C'est le couple qui porte tout le
            résultat — le reste de l'écran ne fait que le justifier. */}
        <div className="flex items-end justify-between gap-8">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
              all-in cost, per trade
            </p>
            <p className="mt-3 font-mono text-[clamp(2.4rem,6vw,4.6rem)] font-medium leading-none tabular-nums tracking-[-0.05em] text-white">
              {palier ? tauxEnPourcent(palier.taux) : "—"}
            </p>
          </div>
          <div className="text-right">
            <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
              rank of the AI strategy
            </p>
            <p
              className={`mt-3 font-mono text-[clamp(2.4rem,6vw,4.6rem)] font-medium leading-none tabular-nums tracking-[-0.05em] ${
                palier?.rang_ia === 1 ? "text-quant-cyan" : "text-white"
              }`}
            >
              {palier ? `#${palier.rang_ia}` : "—"}
              <span className="text-neutral-700"> / 9</span>
            </p>
          </div>
        </div>

        <AxeDesFrais
          rapport={rapport}
          tauxCourant={palier?.taux ?? 0}
          tauxMax={tauxMax}
        />

        <div className="mt-10">
          {ordonne.map((cle, rang) => (
            <LigneStrategie
              key={cle}
              cle={cle}
              libelle={libelle(cle)}
              rang={rang}
              net={palier?.net[cle] ?? 0}
              ampleur={ampleur}
            />
          ))}
        </div>

        <p className="mesure-large mt-8 text-[13px] leading-relaxed text-neutral-500">
          {`From ${tauxEnPourcent(0.0005, 2)} to ${tauxEnPourcent(0.003, 2)} ${MINUS} which covers Binance taker, this project’s schedule and Kraken taker ${MINUS} the AI stays third without moving. So the published conclusion owes nothing to a luckily chosen fee schedule; it is the window where it ranks FIRST that does not exist.`}
        </p>
      </motion.div>
    </div>
  );
}

/**
 * L'axe des frais, à l'échelle, avec ses bascules et ses barèmes réels.
 *
 * Les bascules viennent de `bascules`, les barèmes de `ancrages` : ni les
 * unes ni les autres ne sont écrites dans ce fichier. Un seuil recalculé
 * après une recollecte se déplace donc tout seul sur cet axe.
 */
function AxeDesFrais({
  rapport,
  tauxCourant,
  tauxMax,
}: {
  rapport: FeesReport;
  tauxCourant: number;
  tauxMax: number;
}) {
  const pos = (t: number) => Math.min(Math.max(t / tauxMax, 0), 1) * 100;
  // Première bascule = borne droite de la fenêtre où l'IA est première.
  const premiere = rapport.bascules[0]?.taux ?? 0;

  // Les repères sont serrés à gauche PAR CONSTRUCTION — c'est le résultat.
  // Une étiquette par repère au même niveau serait donc illisible : elles se
  // recouvrent toutes les quatre. On les échelonne sur deux rangs, avec une
  // amorce verticale de longueur différente, et l'axe reste à l'échelle.
  const AXE = 78;

  // Une étiquette centrée sur un repère proche de 0 % déborde par la gauche.
  // Les repères de gauche sont justement les plus nombreux ici, donc le cas
  // n'a rien d'exceptionnel : on aligne sur le bord dès qu'on s'en approche.
  const ancrage = (p: number) =>
    p < 6
      ? { transform: "translateX(0)", textAlign: "left" as const }
      : p > 94
        ? { transform: "translateX(-100%)", textAlign: "right" as const }
        : { transform: "translateX(-50%)", textAlign: "center" as const };

  return (
    <div className="relative mt-12 h-[236px] w-full">
      {/* Les barèmes réels, AU-DESSUS de l'axe : ils situent le curseur dans
          le monde, pendant que les bascules disent ce qui s'y passe. */}
      {rapport.ancrages.map(([nom, taux], i) => {
        const haut = i % 2 === 0;
        const p = pos(taux);
        const { transform, textAlign } = ancrage(p);
        return (
          <div
            key={nom}
            className="absolute flex flex-col"
            style={{ left: `${p}%`, top: haut ? 0 : 26, transform }}
          >
            <span
              className="w-[104px] text-[10px] leading-tight text-neutral-600"
              style={{ textAlign }}
            >
              {traduireLibelle(nom)}
            </span>
            <span
              className="mt-1 w-[1px] bg-white/12"
              style={{
                height: haut ? AXE - 26 : AXE - 52,
                marginLeft: textAlign === "center" ? "50%" : textAlign === "right" ? "100%" : 0,
              }}
            />
          </div>
        );
      })}

      <div className="absolute inset-x-0 h-[2px] bg-white/[0.09]" style={{ top: AXE }} />

      {/* La fenêtre où l'IA est première, dessinée à l'échelle. Elle est
          quasi invisible, et c'est LE résultat — pas un défaut de rendu. */}
      <div
        className="absolute h-[10px] bg-quant-cyan"
        style={{ top: AXE - 4, left: 0, width: `${pos(premiere)}%` }}
      />

      {rapport.bascules.map((b, i) => {
        const haut = i % 2 === 0;
        const p = pos(b.taux);
        const { transform, textAlign } = ancrage(p);
        return (
          <div
            key={b.libelle}
            className="absolute flex flex-col"
            style={{ left: `${p}%`, top: AXE + 6, transform }}
          >
            <span
              className="w-[1px] bg-white/25"
              style={{
                height: haut ? 14 : 66,
                marginLeft: textAlign === "center" ? "50%" : textAlign === "right" ? "100%" : 0,
              }}
            />
            {/* Le taux est sur la MÊME ligne que rien d'autre, mais avant le
                libellé : c'est le nombre qu'on vient chercher, et le mettre
                après une étiquette de deux lignes le ferait tomber sur le
                rang du dessous. */}
            <span
              className="mt-1.5 w-[136px] font-mono text-[10.5px] tabular-nums text-neutral-300"
              style={{ textAlign }}
            >
              {tauxEnPourcent(b.taux)}
            </span>
            <span
              className="mt-0.5 w-[136px] text-[10px] leading-tight text-neutral-500"
              style={{ textAlign }}
            >
              {traduireLibelle(b.libelle)}
            </span>
          </div>
        );
      })}

      {/* Le curseur. `transition` sur `left` plutôt qu'une MotionValue : la
          position vient d'un indice entier, donc elle avance par sauts, et
          c'est l'interpolation CSS qui rend le glissement continu. */}
      <div
        className="absolute w-[2px] -translate-x-1/2 bg-white transition-[left] duration-150"
        style={{ top: AXE - 14, height: 30, left: `${pos(tauxCourant)}%` }}
      />

      <p
        className="absolute right-0 font-mono text-[10px] uppercase tracking-[0.16em] text-quant-cyan"
        style={{ top: AXE - 22 }}
      >
        {`blue band = AI ranked 1st ${MINUS} real width ${tauxEnPourcent(premiere)}`}
      </p>
    </div>
  );
}

function LigneStrategie({
  cle,
  libelle,
  rang,
  net,
  ampleur,
}: {
  cle: string;
  libelle: string;
  rang: number;
  net: number;
  ampleur: number;
}) {
  const couleur = COULEURS[cle] ?? "#8e8e93";
  const estIA = cle === "ia";
  const largeur = Math.min((Math.abs(net) / ampleur) * 100, 100);

  return (
    <motion.div
      layout
      transition={{ type: "spring", stiffness: 420, damping: 34 }}
      className="filet flex items-center gap-4 px-1 py-[9px]"
    >
      <span className="w-5 shrink-0 text-center font-mono text-[11px] tabular-nums text-neutral-600">
        {rang + 1}
      </span>
      <span
        className="h-2 w-2 shrink-0 rounded-full"
        style={{ background: couleur, opacity: estIA ? 1 : 0.6 }}
      />
      <span
        className={`w-[220px] shrink-0 truncate text-[15.5px] tracking-[-0.015em] ${
          estIA ? "font-medium text-white" : "text-white/50"
        }`}
      >
        {libelle}
      </span>

      <span className="relative h-[5px] flex-1 rounded-full bg-white/[0.05]">
        <span
          className="absolute top-0 h-full rounded-full transition-[width,left] duration-200"
          style={{
            background: couleur,
            width: `${largeur / 2}%`,
            left: net >= 0 ? "50%" : `${50 - largeur / 2}%`,
            opacity: estIA ? 1 : 0.5,
          }}
        />
        <span className="absolute left-1/2 top-[-3px] h-[11px] w-[1px] bg-white/12" />
      </span>

      <span
        className="w-[92px] shrink-0 text-right font-mono text-[16px] tabular-nums"
        style={{ color: net >= 0 ? "#d4d4d8" : "#ff453a" }}
      >
        {formatPercent(net, 1)}
      </span>
    </motion.div>
  );
}

/**
 * Le corollaire, en une phrase et un chiffre.
 *
 * Écran séparé et non note de bas de page : « meilleur rendement brut des
 * neuf » est exact, et sans cette précision la phrase laisse croire à une
 * supériorité robuste qui n'existe pas. Les deux doivent occuper la même
 * place à l'écran.
 */
export function MargeDerisoire({
  progress,
  backtest,
  rapport,
}: {
  progress: MotionValue<number>;
  backtest: BacktestResults;
  rapport: FeesReport;
}) {
  const opacity = useTransform(progress, [0, 0.14, 0.8, 0.95], [0, 1, 1, 0]);
  const y = useTransform(progress, [0, 0.9], [40, -40]);

  // **Deux duels, et les confondre est la faute la plus facile du projet.**
  //
  //  - le BRUT vient du palier à taux zéro de la grille de frais : c'est
  //    littéralement « le même backtest, sans coût de transaction » ;
  //  - le NET vient de `metrics_by_strategy`, qui porte les chiffres publiés,
  //    frais compris.
  //
  // `metrics_by_strategy` NE contient PAS les rendements bruts. Les étiqueter
  // « brut » — ce qu'une première version faisait — affichait donc le duel net
  // sous le nom du duel brut, avec un écart de trois points et demi dans le
  // mauvais sens juste sous un titre qui annonce un cinquième de point.
  const brut = rapport.grille?.find((p) => p.taux === 0) ?? rapport.paliers[0];
  const iaBrut = brut?.net.ia;
  const btcBrut = brut?.net.btc_hold;
  const iaNet = backtest.metrics_by_strategy.ia?.cumulative_return;
  const btcNet = backtest.metrics_by_strategy.btc_hold?.cumulative_return;

  return (
    <motion.div
      style={{ opacity, y }}
      className="flex w-full flex-col items-center px-6 text-center"
    >
      <p className="surtitre text-white/40">The corollary</p>
      <h2 className="display-xl mt-8 max-w-[19ch] text-white">
        That margin is worth
        <br />
        <span className="text-neutral-500">a fifth of a point</span>
      </h2>
      <p className="mesure mt-10 text-[17px] leading-[1.6] text-white/50">
        If eight tenths of a basis point overturn the ranking, then the gross
        return gap between the AI strategy and simply buying and holding Bitcoin
        is tiny. And once fees are paid, it changes sign.
      </p>

      <div className="filet-fondu mt-14 w-full max-w-[900px]">
        <div className="grid gap-x-8 gap-y-12 pt-12 sm:grid-cols-2">
          <Duel
            titre="GROSS — no fees"
            ia={iaBrut}
            btc={btcBrut}
            note="the zero-cost step of the fee grid"
            accent
          />
          <Duel
            titre="NET — published schedule"
            ia={iaNet}
            btc={btcNet}
            note="the dissertation figures, fees and slippage included"
          />
        </div>
      </div>
    </motion.div>
  );
}

/** Un duel IA / BTC : les deux rendements et leur écart, dans une seule unité. */
function Duel({
  titre,
  ia,
  btc,
  note,
  accent = false,
}: {
  titre: string;
  ia: number | undefined;
  btc: number | undefined;
  note: string;
  accent?: boolean;
}) {
  if (ia === undefined || btc === undefined) return null;
  const ecart = (ia - btc) * 100;
  const signe = ecart >= 0 ? "+" : MINUS;

  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
        {titre}
      </p>
      <p
        className={`mt-5 font-mono text-[clamp(2.6rem,6vw,4.4rem)] font-medium leading-none tabular-nums tracking-[-0.05em] ${
          accent ? "text-quant-cyan" : ecart >= 0 ? "text-white" : "text-quant-down"
        }`}
      >
        {signe}
        {`${formatNumber(Math.abs(ecart), 2)} pt`}
      </p>
      <div className="mt-7 flex items-baseline justify-center gap-6 font-mono text-[15px] tabular-nums text-neutral-400">
        <span>
          AI <span className="text-neutral-200">{formatPercent(ia, 2)}</span>
        </span>
        <span className="text-neutral-700">vs</span>
        <span>
          BTC <span className="text-neutral-200">{formatPercent(btc, 2)}</span>
        </span>
      </div>
      <p className="mt-3 text-[11.5px] text-neutral-600">{note}</p>
    </div>
  );
}

