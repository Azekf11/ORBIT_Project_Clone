"use client";

import { motion, useTransform, type MotionValue } from "motion/react";
import type { RiskResponse } from "@/lib/types";
import { MINUS, formatNumber, formatPercent, formatPercentPlain, tickerLabel } from "@/lib/utils";

/**
 * Le risque — et l'erreur de mesure que le projet a failli publier.
 *
 * **La racine du temps casse sur une queue épaisse.** Mettre une VaR
 * quotidienne à l'échelle de 30 jours en √30 donnait une VaR 99 % de −93 %,
 * chiffre sans aucun sens pour un portefeuille au comptant sans levier. La
 * scène montre donc les DEUX mesures côte à côte, à la même échelle, parce
 * que c'est leur écart qui chiffre l'erreur — afficher la bonne toute seule
 * effacerait le résultat.
 *
 * La deuxième moitié montre le garde-fou : des bornes déterministes appliquées
 * APRÈS l'optimiseur, que rien dans le système ne peut contourner, pas même
 * des vues extrêmes qui feraient sortir à Black-Litterman un portefeuille à
 * 90 % sur un actif. Chaque correction porte sa raison : un poids doit
 * toujours être attribuable au modèle ou au garde-fou, jamais indéterminé.
 *
 * Les noms de champs lus ici (`journal`, `raison`, `modifie`,
 * `contrainte_non_resoluble`) sont ceux que `risk_guard.enforce` produit
 * réellement. Une clé plausible mais fausse ne casserait aucune compilation :
 * elle afficherait « aucune correction » alors que le garde-fou a corrigé.
 * `test_api.py` les confronte à ce que Python renvoie.
 */

export function RisqueScene({
  progress,
  risque,
}: {
  progress: MotionValue<number>;
  risque: RiskResponse;
}) {
  const titreOpacite = useTransform(progress, [0, 0.04, 0.14, 0.2], [0, 1, 1, 0]);
  const varOpacite = useTransform(progress, [0.17, 0.24, 0.55, 0.63], [0, 1, 1, 0]);
  const gardeOpacite = useTransform(progress, [0.6, 0.68, 0.94, 1], [0, 1, 1, 0]);

  const rapport = risque.risque;
  const niveaux = Object.keys(rapport.pertes_de_queue).sort(
    (a, b) => Number(a) - Number(b),
  );

  return (
    <div className="relative flex h-full w-full items-center justify-center">
      <motion.div
        style={{ opacity: titreOpacite }}
        className="absolute inset-x-0 flex flex-col items-center px-6 text-center"
      >
        <p className="surtitre text-white/40">Risk, and how it is measured</p>
        <h2 className="display-xl mt-8 max-w-[17ch] text-white">
          The square root of time
          <br />
          <span className="text-neutral-500">breaks on a fat tail</span>
        </h2>
        <p className="mesure mt-9 text-[17px] leading-[1.6] text-white/55">
          {`Scaling an extreme daily loss to ${rapport.horizon_jours} days by √${rapport.horizon_jours} assumes independent days. In crypto they are not: volatility clusters. The error runs in `}
          <strong className="text-neutral-200">both directions</strong>
          {`, and only the rolling-window measurement shows it.`}
        </p>
      </motion.div>

      <motion.div
        style={{ opacity: varOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-4">
          <h3 className="display-m text-white">
            Two ways to measure{" "}
            <span className="text-neutral-500">the same loss</span>
          </h3>
          <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
            {`allocation evaluated · ${rapport.fenetre.jours}-day window · ${rapport.fenetre.debut} → ${rapport.fenetre.fin}`}
          </p>
        </div>

        <div className="mt-14 grid gap-x-14 gap-y-14 sm:grid-cols-2">
          {niveaux.map((niveau) => (
            <DuelDeVaR
              key={niveau}
              niveau={niveau}
              perte={rapport.pertes_de_queue[niveau]}
              horizon={rapport.horizon_jours}
            />
          ))}
        </div>

        {rapport.avertissements.length > 0 && (
          <div className="mt-16">
            <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
              what the report says against itself
            </p>
            <ul className="mt-5 space-y-3">
              {rapport.avertissements.map((a, i) => (
                <li
                  key={i}
                  className="filet flex gap-4 pt-3 text-[13.5px] leading-relaxed text-neutral-400"
                >
                  <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-quant-amber" />
                  <span>{a}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </motion.div>

      <motion.div
        style={{ opacity: gardeOpacite }}
        className="absolute inset-x-0 mx-auto w-full max-w-[1180px] px-6"
      >
        <GardeFou risque={risque} />
      </motion.div>
    </div>
  );
}

/**
 * Une VaR, mesurée des deux façons, à la MÊME échelle.
 *
 * Les deux barres partagent leur dénominateur : c'est la seule mise en page
 * qui rend l'écart lisible sans commentaire. Deux barres normalisées chacune
 * sur sa propre valeur les feraient paraître égales.
 */
function DuelDeVaR({
  niveau,
  perte,
  horizon,
}: {
  niveau: string;
  perte: { var_horizon_racine_t: number; var_horizon_empirique: number | null };
  horizon: number;
}) {
  const racine = Math.abs(perte.var_horizon_racine_t);
  const empirique =
    perte.var_horizon_empirique === null ? null : Math.abs(perte.var_horizon_empirique);
  const echelle = Math.max(racine, empirique ?? 0, 0.01);
  // Une perte au comptant sans levier ne peut pas dépasser 100 %. Au-delà, ce
  // n'est plus une VaR pessimiste, c'est un chiffre hors du domaine.
  const aberrante = racine > 1;

  return (
    <div className="filet pt-6">
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
        {`extreme loss at ${niveau}% · ${horizon} days`}
      </p>

      <div className="mt-9 space-y-8">
        <Barre
          libelle={`scaled by √${horizon}`}
          valeur={perte.var_horizon_racine_t}
          part={racine / echelle}
          ton={aberrante ? "aberrant" : "sourd"}
          note={
            aberrante
              ? "beyond 100%: outside the domain of a spot portfolio"
              : "assumes independent days"
          }
        />
        <Barre
          libelle="measured on rolling windows"
          valeur={perte.var_horizon_empirique}
          part={(empirique ?? 0) / echelle}
          ton="vif"
          note="no independence assumption — this is the one we quote"
        />
      </div>
    </div>
  );
}

function Barre({
  libelle,
  valeur,
  part,
  ton,
  note,
}: {
  libelle: string;
  valeur: number | null;
  part: number;
  ton: "vif" | "sourd" | "aberrant";
  note: string;
}) {
  const couleur = { vif: "#3d9bff", sourd: "#48484a", aberrant: "#ff453a" }[ton];
  const encre = { vif: "text-white", sourd: "text-neutral-500", aberrant: "text-quant-down" }[
    ton
  ];

  return (
    <div>
      <div className="flex items-baseline justify-between gap-4">
        <span className="text-[13px] text-neutral-400">{libelle}</span>
        <span className={`font-mono text-[30px] tabular-nums tracking-[-0.03em] ${encre}`}>
          {valeur === null ? "—" : formatPercent(valeur, 1)}
        </span>
      </div>
      <div className="mt-3 h-[6px] w-full overflow-hidden rounded-full bg-white/[0.05]">
        <div
          className="h-full rounded-full"
          style={{
            width: `${Math.min(Math.max(part, 0), 1) * 100}%`,
            background: couleur,
          }}
        />
      </div>
      <p className="mt-2.5 text-[11.5px] leading-snug text-neutral-600">{note}</p>
    </div>
  );
}

/**
 * Le garde-fou : ce que le modèle a proposé, et ce qui a été appliqué.
 *
 * Le tableau n'affiche `avant → après` que sur les lignes réellement
 * changées. Sur les autres, la colonne répéterait le même nombre et noierait
 * la seule qui compte — c'est le même choix que dans l'atelier, et il
 * porte une position du projet plutôt qu'une préférence de mise en page.
 */
function GardeFou({ risque }: { risque: RiskResponse }) {
  const garde = risque.garde_fou;
  const avant = garde.poids_avant;
  const apres = garde.poids_apres;
  const conc = risque.risque.concentration;

  const lignes = Object.keys(apres)
    .map((t) => ({
      ticker: t,
      avant: avant[t] ?? 0,
      apres: apres[t],
      change: Math.abs((apres[t] ?? 0) - (avant[t] ?? 0)) > 1e-6,
    }))
    .sort((a, b) => b.apres - a.apres);

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h3 className="display-m max-w-[24ch] text-white">
          The risk guard runs{" "}
          <span className="text-neutral-500">after the optimiser</span>
        </h3>
        <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
          {`“${garde.profil}” profile`}
        </p>
      </div>

      <div className="mt-12 grid gap-x-14 gap-y-10 lg:grid-cols-[1.1fr_1fr]">
        <div>
          <div className="filet-bas grid grid-cols-[1.2fr_1fr_1fr] gap-3 pb-3 font-mono text-[10px] uppercase tracking-[0.16em] text-white/35">
            <span>Asset</span>
            <span className="text-right">Model</span>
            <span className="text-right">Applied</span>
          </div>
          {lignes.map((l) => (
            <div
              key={l.ticker}
              className="filet grid grid-cols-[1.2fr_1fr_1fr] items-baseline gap-3 py-3.5"
            >
              <span className="text-[16px] tracking-[-0.015em] text-white/85">
                {tickerLabel(l.ticker)}
              </span>
              <span className="text-right font-mono text-[15px] tabular-nums text-neutral-600">
                {l.change ? formatPercentPlain(l.avant, 1) : ""}
              </span>
              <span
                className={`text-right font-mono text-[15px] tabular-nums ${
                  l.change ? "text-quant-cyan" : "text-white/70"
                }`}
              >
                {formatPercentPlain(l.apres, 1)}
              </span>
            </div>
          ))}

          <div className="mt-7 flex flex-wrap gap-x-10 gap-y-3 font-mono text-[12px] tabular-nums text-neutral-500">
            <span>
              effective number of assets{" "}
              <span className="text-neutral-200">
                {formatNumber(conc.nombre_effectif_actifs, 2)}
              </span>
            </span>
            <span>
              heaviest line{" "}
              <span className="text-neutral-200">
                {formatPercentPlain(conc.poids_max, 1)}
              </span>{" "}
              ({tickerLabel(conc.actif_principal)})
            </span>
            <span>
              safe haven{" "}
              <span className="text-neutral-200">
                {formatPercentPlain(conc.part_stablecoins, 1)}
              </span>
            </span>
          </div>
        </div>

        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
            log of corrections
          </p>
          {garde.journal.length === 0 ? (
            <p className="mt-5 text-[13.5px] leading-relaxed text-neutral-500">
              {`No correction ${MINUS} the allocation the model proposed already fitted inside the bounds of the “${garde.profil}” profile. The risk guard did run: it is its silence that is informative, not its absence.`}
            </p>
          ) : (
            <ul className="mt-5 space-y-4">
              {garde.journal.map((entree, i) => (
                <li key={i} className="filet pt-3.5">
                  <p className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-quant-cyan/80">
                    {String(entree.action ?? "correction")}
                  </p>
                  <p className="mt-2 text-[13px] leading-relaxed text-neutral-400">
                    {entree.raison}
                  </p>
                </li>
              ))}
            </ul>
          )}

          {garde.contrainte_non_resoluble && (
            <p className="mt-7 text-[13px] leading-relaxed text-quant-amber">
              One constraint of the profile could not be satisfied. It is
              declared rather than hidden: a risk guard that fails silently
              would be worse than no risk guard at all.
            </p>
          )}

          <p className="mt-8 text-[12.5px] leading-relaxed text-neutral-600">
            {garde.modifie
              ? "The weights shown on this page are the post-correction ones."
              : "Nothing was modified on this allocation."}{" "}
            A weight must always be attributable to the model or to the risk
            guard, never undetermined.
          </p>
        </div>
      </div>
    </div>
  );
}

/**
 * Ce qui s'affiche quand `/api/risk` ne répond pas.
 *
 * Cette route est la seule des trois analyses qui CALCULE : elle a besoin
 * d'un historique de prix, donc du réseau, et d'un rapport d'agents. L'écran
 * doit dire laquelle des deux manque — c'est le message du serveur qui le
 * sait, pas le client.
 */
export function RisqueIndisponible({
  progress,
  message,
}: {
  progress: MotionValue<number>;
  message: string | null;
}) {
  const opacity = useTransform(progress, [0, 0.15, 0.8, 1], [0, 1, 1, 0]);

  return (
    <motion.div
      style={{ opacity }}
      className="flex w-full flex-col items-center px-6 text-center"
    >
      <p className="surtitre text-white/40">Risk, and how it is measured</p>
      <h2 className="display-l mt-8 max-w-[20ch] text-white">
        The risk report{" "}
        <span className="text-neutral-500">could not be computed</span>
      </h2>
      <p className="mesure mt-9 text-[16px] leading-[1.6] text-white/55">
        Unlike the other analyses, this one reads no file: it recomputes VaR,
        correlations and stress over a price history. So it needs the network
        and an agents report.
      </p>
      {message && (
        <p className="mesure mt-6 font-mono text-[12px] leading-relaxed text-neutral-600">
          {message}
        </p>
      )}
    </motion.div>
  );
}
