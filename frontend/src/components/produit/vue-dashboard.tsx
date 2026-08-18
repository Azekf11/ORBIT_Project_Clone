"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { AssetIcon } from "@/components/ui/asset-icon";
import { fetchRecitData, fetchToday, valeurOuNull } from "@/lib/api";
import { Tooltip, Terme } from "@/components/ui";
import {
  BarreAllocation,
  EnAttente,
  EnEchec,
  EnTetePage,
  formatCap,
  FraicheurCompacte,
  LienAction,
  signalEnClair,
} from "@/components/produit/commun";
import {
  formatPercent,
  formatPercentPlain,
  formatPrice,
  tickerLabel,
} from "@/lib/utils";
import type {
  AgentsReport,
  Ressource,
  TodayState,
} from "@/lib/types";

/**
 * Overview — l'état du système en un écran : le marché du jour, ce que le
 * modèle en pense, et le portefeuille qu'il tiendrait.
 *
 * **Rien n'est calculé ici.** Le marché vient de `/api/today` (recalculé côté
 * serveur, en cache pour la journée), les vues du rapport d'agents stocké, le
 * posterior du MÊME optimiseur que partout ailleurs. Un chiffre recalculé en
 * JavaScript serait une approximation qui contredirait les chiffres publiés.
 *
 * Les deux horloges sont affichées en permanence (`FraicheurCompacte`) : un
 * prix sans sa date et des vues sans leur âge sont la seule façon de mentir
 * sans écrire un chiffre faux.
 */
export function VueDashboard() {
  const [today, setToday] = useState<Ressource<TodayState> | null>(null);
  const [agents, setAgents] = useState<Ressource<AgentsReport> | null>(null);

  useEffect(() => {
    let cancelled = false;
    // Les deux chargements sont indépendants : le rapport d'agents est un
    // fichier (millisecondes), le marché un recalcul (secondes). Chacun
    // remplit sa section quand il arrive — aucune n'attend l'autre.
    void fetchRecitData().then((d) => {
      if (!cancelled) setAgents(d.agents);
    });
    void fetchToday().then((t) => {
      if (!cancelled) setToday(t);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const marche = today ? valeurOuNull(today) : null;
  const rapport = agents ? valeurOuNull(agents) : null;

  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[1280px] px-5 pb-10 pt-28 sm:px-6">
        <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          <EnTetePage
            surtitre="Overview"
            titre="Today's market, and what the model makes of it."
          />
          {marche && <FraicheurCompacte today={marche} />}
        </div>

        {/* ────────────────────── Le marché du jour ────────────────────── */}
        <section aria-labelledby="titre-marche" className="mt-14">
          <h2 id="titre-marche" className="surtitre text-neutral-600">
            Market snapshot
          </h2>
          {today === null && (
            <EnAttente quoi="Recalculating today's market — Binance · Kraken · CoinGecko" />
          )}
          {today !== null && !marche && <EnEchec ressource={today} />}
          {marche && (
            <div className="mt-4">
              {/* L'en-tête de colonnes n'existe qu'à partir de sm : sur un
                  écran étroit, chaque ligne porte ses propres étiquettes. */}
              <div className="filet hidden grid-cols-[1.5fr_1fr_1fr_1fr_1fr] gap-2 py-2.5 font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-500 sm:grid">
                <span>Asset</span>
                <span className="text-right">Price</span>
                <span className="text-right">
                  <Tooltip texte="Price change over the model's 30-day horizon — the same window the agents express their views over.">
                    30 d
                  </Tooltip>
                </span>
                <span className="text-right">
                  {/* Pas `Terme cle="prior"` : la colonne affiche un poids de
                      capitalisation, et le prior est un RENDEMENT d'équilibre —
                      servir sa définition ici expliquerait une autre grandeur. */}
                  <Tooltip texte="Share of the five-asset universe by market capitalisation — the neutral starting point the model's views then shift.">
                    Market weight
                  </Tooltip>
                </span>
                <span className="text-right">
                  <Terme cle="volatility">Volatility 30 d</Terme>
                </span>
              </div>
              {Object.entries(marche.marche)
                .sort((a, b) => b[1].market_cap - a[1].market_cap)
                .map(([ticker, actif], i) => (
                  <motion.div
                    key={ticker}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4, delay: i * 0.05, ease: "easeOut" }}
                    className="filet grid grid-cols-[1.5fr_1fr_1fr] items-center gap-2 py-4 sm:grid-cols-[1.5fr_1fr_1fr_1fr_1fr]"
                  >
                    <span className="flex items-center gap-3">
                      <AssetIcon ticker={ticker} size={26} />
                      <span className="text-[15.5px] font-medium tracking-[-0.01em] text-neutral-100">
                        {tickerLabel(ticker)}
                      </span>
                    </span>
                    <span className="text-right font-mono text-[14px] tabular-nums text-neutral-200">
                      {formatPrice(actif.prix)}
                      <span className="text-neutral-600"> $</span>
                    </span>
                    <span
                      className="text-right font-mono text-[14px] tabular-nums"
                      style={{
                        color:
                          actif.variation_horizon >= 0 ? "#30d158" : "#ff453a",
                      }}
                    >
                      {formatPercent(actif.variation_horizon, 1)}
                    </span>
                    <span className="hidden text-right font-mono text-[14px] tabular-nums text-neutral-400 sm:block">
                      {formatPercentPlain(
                        marche.poids_equilibre[ticker] ?? 0,
                        1,
                      )}
                    </span>
                    <span className="hidden text-right font-mono text-[14px] tabular-nums text-neutral-400 sm:block">
                      {formatPercentPlain(actif.volatilite_horizon, 1)}
                    </span>
                  </motion.div>
                ))}
              <p className="mt-3 text-[11.5px] text-neutral-600">
                {`Movements are over the model's ${marche.horizon_jours}-day horizon — this backend computes no 24 h figure, so none is shown.`}
              </p>
            </div>
          )}
        </section>

        {/* ────────────────────── Les vues du modèle ────────────────────── */}
        <section aria-labelledby="titre-vues" className="mt-16">
          <div className="flex items-baseline justify-between gap-4">
            <h2 id="titre-vues" className="surtitre text-neutral-600">
              Latest model views
            </h2>
            <LienAction href="/ai" className="text-[10.5px]">
              How the agents work →
            </LienAction>
          </div>
          {agents === null && <EnAttente quoi="Loading the stored views" />}
          {agents !== null && !rapport && <EnEchec ressource={agents} />}
          {rapport && (
            <div className="mt-4 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-5">
              {rapport.agents_actifs.map((a) => (
                <div key={a.ticker} className="filet pt-4">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-neutral-400">
                      {tickerLabel(a.ticker)}
                    </span>
                    <span
                      className="font-mono text-[10px] uppercase tracking-[0.14em]"
                      style={{
                        color:
                          a.signal_majoritaire === "haussier"
                            ? "#30d158"
                            : a.signal_majoritaire === "baissier"
                              ? "#ff453a"
                              : "#86868b",
                      }}
                    >
                      {signalEnClair(a.signal_majoritaire)}
                    </span>
                  </div>
                  <p className="mt-2 font-mono text-[22px] tabular-nums tracking-[-0.02em] text-neutral-100">
                    {formatPercent(a.vue_moyenne_pct / 100, 2)}
                  </p>
                  <p className="mt-1 text-[11px] leading-snug text-neutral-600">
                    {`consistency ${a.confiance.toFixed(2)} · ${rapport.horizon_jours}-day view`}
                  </p>
                </div>
              ))}
            </div>
          )}
          {rapport && (
            <p className="mt-4 text-[11.5px] leading-relaxed text-neutral-600">
              {`Views dated ${rapport.date_analyse}. Consistency is measured from the dispersion of repeated answers — it is not a reliability score: once view magnitude is accounted for, it no longer predicts the realised error on this corpus.`}
            </p>
          )}
        </section>

        {/* ─────────────────── Le portefeuille du modèle ─────────────────── */}
        <section aria-labelledby="titre-allocation" className="mt-16">
          <h2 id="titre-allocation" className="surtitre text-neutral-600">
            What the model would hold today
          </h2>
          {today === null && <EnAttente quoi="Waiting for the market snapshot" />}
          {/* La même branche que la section Market snapshot : sans elle, une
              panne rendait un TITRE suivi de vide — et rien ne reliait ce
              vide à l'erreur affichée deux sections plus haut. */}
          {today !== null && !marche && <EnEchec ressource={today} />}
          {marche && (
            <div className="mt-6 grid gap-10 md:grid-cols-2">
              <div>
                <BarreAllocation
                  poids={marche.poids_equilibre}
                  libelle="Market equilibrium — no views"
                />
                <p className="mt-3 text-[11.5px] leading-relaxed text-neutral-500">
                  What the market itself implies, derived from capitalisations
                  alone. No forecast in it — this is the starting point the
                  views shift, never replace.
                </p>
              </div>
              {marche.posterior?.allocation ? (
                <div>
                  <BarreAllocation
                    poids={marche.posterior.allocation}
                    libelle="With the stored views (posterior)"
                  />
                  {typeof marche.posterior.part_du_chemin_vers_la_vue ===
                    "number" && (
                    <p className="mt-3 text-[11.5px] leading-relaxed text-neutral-600">
                      {"The "}<Terme cle="posterior" />{` travels ${formatPercentPlain(marche.posterior.part_du_chemin_vers_la_vue, 0)} of the way from the market equilibrium towards the views — at the confidence levels actually measured, the equilibrium barely weighs.`}
                    </p>
                  )}
                </div>
              ) : (
                <p className="filet pt-4 text-[12.5px] leading-relaxed text-neutral-500">
                  {marche.posterior?.erreur ??
                    "No posterior available: the stored views could not be replayed on today's market."}
                </p>
              )}
            </div>
          )}
          <div className="mt-10 flex flex-wrap gap-x-9 gap-y-3">
            <LienAction href="/portfolio">Build my portfolio →</LienAction>
            <LienAction href="/markets" className="text-neutral-400">
              Asset details →
            </LienAction>
          </div>
        </section>
      </main>
    </>
  );
}
