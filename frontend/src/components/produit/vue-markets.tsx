"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { AssetIcon } from "@/components/ui/asset-icon";
import { fetchHistory, fetchRecitData, fetchToday, valeurOuNull } from "@/lib/api";
import { Tooltip, Terme } from "@/components/ui";
import {
  EnAttente,
  EnEchec,
  EnTetePage,
  formatCap,
  FraicheurCompacte,
  LienAction,
  signalEnClair,
} from "@/components/produit/commun";
import {
  cn,
  formatDateLongue,
  formatPercent,
  formatPercentPlain,
  formatPrice,
  tickerColor,
  tickerLabel,
} from "@/lib/utils";
import type {
  AgentsReport,
  HistoryData,
  Ressource,
  TodayState,
} from "@/lib/types";

/**
 * Markets — les cinq actifs, et le détail de celui qu'on regarde.
 *
 * **Chaque chiffre a une source nommée, et rien d'autre n'est affiché.** Le
 * backend ne calcule NI variation 24 h NI intraday : ces cartes n'en montrent
 * donc pas — une carte « +2,1 % 24h » serait une donnée inventée, la faute
 * que ce projet s'interdit partout. Les mouvements sont à 30 jours (l'horizon
 * du modèle) et sur la fenêtre d'estimation ; la courbe vient de
 * `/api/history`, la SEULE série de prix que le système calcule.
 *
 * Le « détail d'actif » est un panneau sur la même page, pas une route : cinq
 * actifs ne justifient pas cinq URL, et la comparaison — cliquer de l'un à
 * l'autre — est précisément l'usage attendu.
 */

const TICKERS_ORDONNES = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"];

export function VueMarkets() {
  const [today, setToday] = useState<Ressource<TodayState> | null>(null);
  const [histoire, setHistoire] = useState<Ressource<HistoryData> | null>(null);
  const [agents, setAgents] = useState<Ressource<AgentsReport> | null>(null);
  const [choisi, setChoisi] = useState("BTC-USD");

  useEffect(() => {
    let cancelled = false;
    void fetchRecitData().then((d) => {
      if (!cancelled) setAgents(d.agents);
    });
    // `today` PUIS `history` : les deux routes partagent l'instantané de
    // marché côté serveur. Lancées ensemble, chacune raterait le cache et
    // paierait son propre aller-retour vers Binance et Kraken — le même
    // enchaînement que le récit applique à `/api/risk`.
    void fetchToday().then((t) => {
      if (cancelled) return;
      setToday(t);
      void fetchHistory().then((h) => {
        if (!cancelled) setHistoire(h);
      });
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const marche = today ? valeurOuNull(today) : null;
  const serie = histoire ? valeurOuNull(histoire) : null;
  const rapport = agents ? valeurOuNull(agents) : null;

  const tickers = marche
    ? TICKERS_ORDONNES.filter((t) => t in marche.marche)
    : TICKERS_ORDONNES;

  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[1280px] px-5 pb-10 pt-28 sm:px-6">
        <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          <EnTetePage
            surtitre="Markets"
            titre="Five assets, measured — nothing invented."
            intro="Movements are shown over the model's 30-day horizon and its estimation window. This backend computes no 24 h figure, so none is shown."
          />
          {marche && <FraicheurCompacte today={marche} />}
        </div>

        {today === null && (
          <EnAttente quoi="Recalculating today's market — Binance · Kraken · CoinGecko" />
        )}
        {today !== null && !marche && <EnEchec ressource={today} />}

        {marche && (
          <>
            {/* ─────────────── Le tableau, chaque ligne cliquable ─────────────── */}
            <div className="mt-12">
              {/* Chaque en-tête porte sa DÉFINITION au survol/focus. Le
                  problème réglé : « 6 m window » et « volatility 30 d » sont
                  des raccourcis d'initié — un lecteur non quantitatif lisait
                  une colonne de chiffres sans savoir ce qu'elle mesure. */}
              <div className="filet hidden grid-cols-[1.4fr_1fr_1fr_1fr_1fr_1fr] gap-2 py-2.5 font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-500 md:grid">
                <span>Asset</span>
                <span className="text-right">Price</span>
                <span className="text-right">
                  <Tooltip texte="Price change over the model's 30-day horizon — the same window the agents express their views over.">
                    30 d
                  </Tooltip>
                </span>
                <span className="text-right">
                  {/* Pas de nombre en dur : la légende du graphique lit le
                      compte servi par l'API, et « 181 » ici divergerait du
                      « 180 d lookback » du backtest au premier changement. */}
                  <Tooltip texte="Price change across the full estimation window — about six months of daily closes, the history the model reads to estimate volatility and correlations.">
                    6 m window
                  </Tooltip>
                </span>
                <span className="text-right">
                  <Tooltip texte="Total value of all coins in circulation. Black-Litterman uses these to derive the market's own implied expectations.">
                    Market cap
                  </Tooltip>
                </span>
                <span className="text-right">
                  {/* « Ledoit-Wolf » nu dans un tooltip destiné aux débutants
                      était une porte qui ouvre sur une porte — glosé, le nom
                      propre reste pour qui veut le chercher. */}
                  <Tooltip texte="How much the price swings, measured over 30 days with a statistical stabiliser for short samples (Ledoit-Wolf). Higher means a wider range of plausible outcomes.">
                    Volatility 30 d
                  </Tooltip>
                </span>
              </div>
              {tickers.map((ticker, i) => {
                const actif = marche.marche[ticker];
                const selectionne = ticker === choisi;
                return (
                  <motion.button
                    key={ticker}
                    type="button"
                    aria-pressed={selectionne}
                    onClick={() => setChoisi(ticker)}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4, delay: i * 0.05, ease: "easeOut" }}
                    className={cn(
                      "filet grid w-full grid-cols-[1.4fr_1fr_1fr] items-center gap-2 py-4 text-left",
                      "transition-colors duration-150 md:grid-cols-[1.4fr_1fr_1fr_1fr_1fr_1fr]",
                      "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                      selectionne ? "bg-white/[0.03]" : "hover:bg-white/[0.02]",
                    )}
                  >
                    <span className="flex items-center gap-3">
                      <AssetIcon ticker={ticker} size={26} />
                      <span
                        className={cn(
                          "text-[15.5px] font-medium tracking-[-0.01em]",
                          selectionne ? "text-white" : "text-neutral-200",
                        )}
                      >
                        {tickerLabel(ticker)}
                      </span>
                      {selectionne && (
                        <span
                          aria-hidden="true"
                          className="h-1 w-1 rounded-full"
                          style={{ background: tickerColor(ticker) }}
                        />
                      )}
                    </span>
                    <span className="text-right font-mono text-[14px] tabular-nums text-neutral-200">
                      {formatPrice(actif.prix)}
                      <span className="text-neutral-600"> $</span>
                    </span>
                    <span
                      className="text-right font-mono text-[14px] tabular-nums"
                      style={{
                        color: actif.variation_horizon >= 0 ? "#30d158" : "#ff453a",
                      }}
                    >
                      {formatPercent(actif.variation_horizon, 1)}
                    </span>
                    <span
                      className="hidden text-right font-mono text-[14px] tabular-nums md:block"
                      style={{
                        color: actif.variation_fenetre >= 0 ? "#30d158" : "#ff453a",
                      }}
                    >
                      {formatPercent(actif.variation_fenetre, 1)}
                    </span>
                    <span className="hidden text-right font-mono text-[14px] tabular-nums text-neutral-400 md:block">
                      {formatCap(actif.market_cap)}
                      <span className="text-neutral-600"> $</span>
                    </span>
                    <span className="hidden text-right font-mono text-[14px] tabular-nums text-neutral-400 md:block">
                      {formatPercentPlain(actif.volatilite_horizon, 1)}
                    </span>
                  </motion.button>
                );
              })}
            </div>

            {/* ─────────────────────── Le détail ─────────────────────── */}
            <DetailActif
              key={choisi}
              ticker={choisi}
              marche={marche}
              serie={serie}
              histoireEnCours={histoire === null}
              rapport={rapport}
            />
          </>
        )}
      </main>
    </>
  );
}

/* ═══════════════════════════ Détail d'un actif ═══════════════════════════ */

function DetailActif({
  ticker,
  marche,
  serie,
  histoireEnCours,
  rapport,
}: {
  ticker: string;
  marche: TodayState;
  serie: HistoryData | null;
  histoireEnCours: boolean;
  rapport: AgentsReport | null;
}) {
  const actif = marche.marche[ticker];
  const agent = rapport?.agents_actifs.find((a) => a.ticker === ticker) ?? null;
  const consolidee = rapport?.vues_consolidees?.[ticker] ?? null;
  const diag = marche.posterior?.bl_diagnostics?.per_asset?.[ticker] ?? null;
  const poidsMarche = marche.poids_equilibre[ticker] ?? 0;
  const poidsModele = marche.posterior?.allocation?.[ticker] ?? null;

  return (
    <motion.section
      aria-label={`${tickerLabel(ticker)} details`}
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: "easeOut" }}
      className="mt-14"
    >
      <div className="flex flex-wrap items-baseline gap-x-5 gap-y-2">
        <span className="flex items-center gap-3">
          <AssetIcon ticker={ticker} size={34} />
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-white">
            {tickerLabel(ticker)}
          </h2>
        </span>
        <span className="font-mono text-[24px] tabular-nums text-neutral-100">
          {formatPrice(actif.prix)}
          <span className="text-neutral-600"> $</span>
        </span>
        <span
          className="font-mono text-[15px] tabular-nums"
          style={{ color: actif.variation_horizon >= 0 ? "#30d158" : "#ff453a" }}
        >
          {`${formatPercent(actif.variation_horizon, 1)} / 30 d`}
        </span>
      </div>

      {/* ── La courbe : la fenêtre d'estimation, la seule série réelle ── */}
      <div className="mt-8">
        {histoireEnCours && <EnAttente quoi="Loading the estimation window" />}
        {serie && serie.prix[ticker] && (
          <>
            <GraphiquePrix
              dates={serie.dates}
              valeurs={serie.prix[ticker]}
              couleur={tickerColor(ticker)}
            />
            <p className="mt-3 text-[11.5px] leading-relaxed text-neutral-600">
              {`Estimation window · ${serie.fenetre.jours} daily closes · ${serie.fenetre.debut} → ${serie.fenetre.fin}. This is the exact window the model estimates volatility and `}
              <Terme cle="correlation">correlations</Terme>
              {" from — the only price series this system computes."}
            </p>
          </>
        )}
        {!histoireEnCours && !serie && (
          <p className="filet pt-4 text-[12.5px] text-neutral-500">
            Price history unavailable — the figures above remain valid.
          </p>
        )}
      </div>

      {/* ── Les grandeurs, chacune avec sa définition courte ── */}
      <div className="mt-10 grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
        <Mesure libelle="Market cap" valeur={`${formatCap(actif.market_cap)} $`} />
        <Mesure
          libelle="Market weight"
          valeur={formatPercentPlain(poidsMarche, 1)}
          note="share of the five-asset universe by capitalisation"
        />
        <Mesure
          libelle={<Terme cle="volatility">Volatility · 30 d</Terme>}
          valeur={formatPercentPlain(actif.volatilite_horizon, 1)}
          note="estimated on the window above, Ledoit-Wolf shrinkage"
        />
        <Mesure
          libelle="Model portfolio weight"
          valeur={poidsModele !== null ? formatPercentPlain(poidsModele, 1) : "—"}
          note={
            poidsModele !== null
              ? "with the stored views (posterior)"
              : "no posterior available today"
          }
        />
      </div>

      {/* ── Ce que le modèle en pense — chiffres mesurés, pas de prose ── */}
      <div className="mt-12 grid gap-10 lg:grid-cols-2">
        <div className="filet pt-5">
          <h3 className="surtitre text-neutral-600">Model view</h3>
          {agent ? (
            <>
              <div className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-2">
                <span className="font-mono text-[30px] tabular-nums tracking-[-0.02em] text-neutral-50">
                  {formatPercent(agent.vue_moyenne_pct / 100, 2)}
                </span>
                <span
                  className="font-mono text-[11px] uppercase tracking-[0.16em]"
                  style={{
                    color:
                      agent.signal_majoritaire === "haussier"
                        ? "#30d158"
                        : agent.signal_majoritaire === "baissier"
                          ? "#ff453a"
                          : "#86868b",
                  }}
                >
                  {signalEnClair(agent.signal_majoritaire)}
                </span>
              </div>
              <p className="mt-3 text-[13px] leading-relaxed text-neutral-500">
                {/* Trois littéraux, espaces À L'INTÉRIEUR des gabarits : la
                    découpe JSX ne peut pas avaler d'espace au reformatage. */}
                {`Mean of ${agent.n_echantillons_reussis} answers from ${agent.modele} to the same question, over ${rapport?.horizon_jours ?? 30} days. Dispersion ${agent.dispersion_pct.toFixed(2)} pts → `}
                <Terme cle="confidence">consistency</Terme>
                {` ${agent.confiance.toFixed(2)}.`}
              </p>
              {consolidee && (
                <p className="mt-2 text-[12px] leading-relaxed text-neutral-600">
                  {`After arbitration the injected view is ${formatPercent(consolidee.vue_pct / 100, 2)} at confidence ${consolidee.confiance.toFixed(2)} — the arbiter can attenuate a specialist, never amplify it, and never raise a confidence.`}
                </p>
              )}
            </>
          ) : (
            <p className="mt-4 text-[13px] text-neutral-500">
              No stored view for this asset.
            </p>
          )}
        </div>

        <div className="filet pt-5">
          <h3 className="surtitre text-neutral-600">How it moves the portfolio</h3>
          {diag && poidsModele !== null ? (
            <>
              <p className="mt-4 font-mono text-[20px] tabular-nums text-neutral-100">
                {`${formatPercentPlain(poidsMarche, 1)} → ${formatPercentPlain(poidsModele, 1)}`}
              </p>
              <p className="mt-3 text-[13px] leading-relaxed text-neutral-500">
                {`Market weight versus the model portfolio, holding the stored views. Black-Litterman shifts this asset's `}
                <Terme cle="expected-return">expected return</Terme>
                {` by ${formatPercent(diag.shift, 2)} against the equilibrium — the view moves the whole portfolio through the `}
                <Terme cle="covariance" />
                {", never one asset in isolation."}
              </p>
            </>
          ) : (
            <p className="mt-4 text-[13px] leading-relaxed text-neutral-500">
              The posterior could not be computed on today's market, so no
              portfolio effect is shown — showing one would mean inventing it.
            </p>
          )}
          <LienAction href="/portfolio" className="mt-5">
            Build a portfolio with this →
          </LienAction>
        </div>
      </div>
    </motion.section>
  );
}

function Mesure({
  libelle,
  valeur,
  note,
}: {
  // Un nœud et non une chaîne : c'est ce qui permet à l'étiquette de porter
  // un `Terme` sans qu'on ait à écrire une seconde version du composant.
  libelle: React.ReactNode;
  valeur: string;
  note?: string;
}) {
  return (
    <div className="filet pt-4">
      <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
        {libelle}
      </p>
      <p className="mt-2 font-mono text-[20px] tabular-nums text-neutral-100">{valeur}</p>
      {note && <p className="mt-1 text-[11px] leading-snug text-neutral-600">{note}</p>}
    </div>
  );
}

/* ═══════════════════════════ La courbe de prix ═══════════════════════════ */

/**
 * Un tracé SVG maison — aucune bibliothèque de graphiques.
 *
 * La règle de `components/ui` s'applique aux courbes aussi : une bibliothèque
 * apporterait ses axes, ses grilles et ses infobulles, et l'écran cesserait
 * d'avoir une seule écriture. Ici : la ligne, le min, le max, les deux dates.
 *
 * Les trous de cotation (`null`) CASSENT le tracé au lieu d'être interpolés :
 * relier deux points autour d'un trou dessinerait un prix qui n'a pas existé.
 */
function GraphiquePrix({
  dates,
  valeurs,
  couleur,
}: {
  dates: string[];
  valeurs: (number | null)[];
  couleur: string;
}) {
  const L = 720;
  const H = 200;
  const MARGE = 6;
  // Le curseur : un INDICE de la série, jamais une interpolation — entre deux
  // cotations il n'existe aucun prix, et en dessiner un serait en inventer.
  const [survol, setSurvol] = useState<number | null>(null);
  /**
   * Le ZOOM par glissement — même geste et mêmes bornes que le backtest.
   *
   * ⚠️ Deux graphiques du même produit qui ne répondent pas au même geste,
   * c'est le lecteur qui apprend deux outils au lieu d'un. Les indices sont
   * ceux de la SÉRIE (jamais des pixels), et `glisse` — la sélection en
   * cours — reste distinct de `zoom` : les confondre redessinerait la courbe
   * pendant qu'on choisit la plage, donc déplacerait la cible sous le
   * curseur qui la vise.
   */
  const [zoom, setZoom] = useState<{ a: number; b: number } | null>(null);
  const [glisse, setGlisse] = useState<{ a: number; b: number } | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);

  // La tranche RÉELLEMENT tracée. Les trous de cotation (`null`) la traversent
  // intacts : découper ne doit pas reboucher un trou.
  const i0 = zoom ? Math.max(0, Math.min(zoom.a, valeurs.length - 2)) : 0;
  const i1 = zoom ? Math.min(valeurs.length - 1, Math.max(zoom.b, i0 + 1)) : valeurs.length - 1;
  const vues = valeurs.slice(i0, i1 + 1);
  const datesVues = dates.slice(i0, i1 + 1);

  const { segments, min, max } = useMemo(() => {
    const valeurs = vues;
    const presents = valeurs.filter((v): v is number => v !== null);
    const mn = Math.min(...presents);
    const mx = Math.max(...presents);
    const portee = mx - mn || 1;
    const n = Math.max(valeurs.length - 1, 1);

    const segs: string[] = [];
    let courant: string[] = [];
    valeurs.forEach((v, i) => {
      if (v === null) {
        if (courant.length > 1) segs.push(courant.join(" "));
        courant = [];
        return;
      }
      const x = (i / n) * L;
      const y = MARGE + (1 - (v - mn) / portee) * (H - 2 * MARGE);
      courant.push(`${x.toFixed(1)},${y.toFixed(1)}`);
    });
    if (courant.length > 1) segs.push(courant.join(" "));
    return { segments: segs, min: mn, max: mx };
  }, [vues]);

  // ⚠️ JAMAIS `return null` sur une tranche sans segments : le bouton
  // « Reset zoom » disparaîtrait AVEC la figure, et le seul moyen de
  // récupérer serait de changer d'actif. Le garde du zoom compte des
  // INDICES, pas des cotations présentes — or `/api/history` émet de vrais
  // `null` sur les trous, donc une plage zoomée peut n'avoir aucune paire
  // de cotations adjacentes. C'est la classe « le geste le plus naturel
  // détruit l'écran », réintroduite par l'état vide.
  const boutonReset = zoom ? (
    <button
      type="button"
      onClick={() => { setZoom(null); setSurvol(null); }}
      className="border-b border-quant-cyan pb-0.5 uppercase tracking-[0.14em] text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
    >
      {`Reset zoom · ${vues.length} of ${valeurs.length}`}
    </button>
  ) : null;

  if (segments.length === 0) {
    return (
      <figure>
        {/* Pas de high/low ici : sans cotation, `min`/`max` valent ±Infinity. */}
        <div className="flex min-h-[200px] items-center justify-center gap-4 font-mono text-[10px] uppercase tracking-[0.14em] text-neutral-600">
          <span>no adjacent quotes in this range — gap in the source</span>
          {boutonReset}
        </div>
      </figure>
    );
  }

  const n = Math.max(vues.length - 1, 1);
  // ⚠️ Le curseur est BORNÉ par DÉRIVATION : zoomer raccourcit la série, et un
  // indice de survol resté sur l'ancienne plage lit `undefined`. C'est le
  // défaut qui a fait basculer la page du backtest sur son écran d'erreur.
  const curseur = survol === null ? null : Math.min(survol, n);
  const indiceSous = (clientX: number): number | null => {
    const boite = svgRef.current?.getBoundingClientRect();
    if (!boite || boite.width === 0) return null;
    const part = (clientX - boite.left) / boite.width;
    return Math.max(0, Math.min(n, Math.round(part * n)));
  };
  const surPointeur = (e: React.PointerEvent<SVGSVGElement>) => {
    const i = indiceSous(e.clientX);
    if (i === null) return;
    setSurvol(i);
    setGlisse((g) => (g ? { a: g.a, b: i } : g));
  };
  const debutGlisse = (e: React.PointerEvent<SVGSVGElement>) => {
    const i = indiceSous(e.clientX);
    if (i === null) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setGlisse({ a: i, b: i });
  };
  const finGlisse = () => {
    if (!glisse) return;
    const a = Math.min(glisse.a, glisse.b);
    const b = Math.max(glisse.a, glisse.b);
    // Moins de trois cotations retenues, c'est un clic : zoomer y ferait
    // disparaître le tracé, et le lecteur conclurait à une panne.
    if (b - a >= 3) setZoom({ a: i0 + a, b: i0 + b });
    setGlisse(null);
  };
  const x = (i: number) => (i / n) * L;
  const yDe = (v: number) => MARGE + (1 - (v - min) / (max - min || 1)) * (H - 2 * MARGE);
  const prixSurvole = curseur === null ? null : vues[curseur];
  // La variation depuis le DÉBUT de la fenêtre AFFICHÉE — la première cotation
  // présente, pas un « il y a 24 h » que le backend ne calcule pas.
  const premier = vues.find((v): v is number => v !== null) ?? null;

  return (
    <figure>
      <div className="flex items-baseline justify-between gap-3 font-mono text-[10px] tabular-nums text-neutral-600">
        <span>{`high ${formatPrice(max)} $`}</span>
        {/* « Reset zoom » n'apparaît QUE zoomé : un retour toujours visible
            sur un graphique jamais zoomé se lit comme une commande cassée.
            UNE seule implémentation du bouton — l'état vide ci-dessus rend
            LE MÊME, c'est ce qui garantit qu'aucun état ne le perd. */}
        {boutonReset}
        <span>{`low ${formatPrice(min)} $`}</span>
      </div>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${L} ${H}`}
        className="mt-2 h-auto w-full cursor-crosshair touch-pan-y"
        role="img"
        aria-label={`Price in US dollars, from ${datesVues[0]} to ${datesVues[datesVues.length - 1]}`}
        onPointerMove={surPointeur}
        onPointerDown={debutGlisse}
        onPointerUp={finGlisse}
        onPointerCancel={() => setGlisse(null)}
        onPointerLeave={() => { setSurvol(null); setGlisse(null); }}
      >
        {/* Deux filets de repère, pas une grille : le min et le max. */}
        <line x1="0" y1={MARGE} x2={L} y2={MARGE} stroke="rgba(255,255,255,0.07)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1="0" y1={H - MARGE} x2={L} y2={H - MARGE} stroke="rgba(255,255,255,0.07)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        {/* La plage en cours de sélection, DERRIÈRE le tracé. */}
        {glisse && glisse.a !== glisse.b && (
          <rect
            x={Math.min(x(glisse.a), x(glisse.b))}
            y={0}
            width={Math.abs(x(glisse.b) - x(glisse.a))}
            height={H}
            className="fill-quant-cyan/15 stroke-quant-cyan/50"
            strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
        )}
        {curseur !== null && (
          <line
            x1={x(curseur)} y1="0" x2={x(curseur)} y2={H}
            stroke="rgba(255,255,255,0.3)" strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
        )}
        {segments.map((points, i) => (
          <polyline
            key={i}
            points={points}
            fill="none"
            stroke={couleur}
            strokeWidth="1.6"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {/* Le trait HORIZONTAL : sans lui on lit une date, jamais un prix.
            Il ne se dessine que sur une cotation RÉELLE — dans un trou, il
            n'y a pas de prix à pointer. */}
        {curseur !== null && prixSurvole !== null && (
          <>
            <line
              x1="0" y1={yDe(prixSurvole)} x2={L} y2={yDe(prixSurvole)}
              stroke="rgba(255,255,255,0.18)" strokeWidth="1"
              strokeDasharray="2 4" vectorEffect="non-scaling-stroke"
            />
            <circle cx={x(curseur)} cy={yDe(prixSurvole)} r="3.5" fill={couleur} />
          </>
        )}
      </svg>
      <figcaption className="mt-1.5 flex min-h-[18px] items-baseline justify-between gap-4 font-mono text-[10px] tabular-nums text-neutral-600">
        {curseur !== null && prixSurvole !== null ? (
          <>
            <span className="text-neutral-300">{formatDateLongue(datesVues[curseur])}</span>
            <span className="text-neutral-100">{`${formatPrice(prixSurvole)} $`}</span>
            {premier !== null && premier !== 0 && (
              <span style={{ color: prixSurvole >= premier ? "#30d158" : "#ff453a" }}>
                {/* Le libellé SUIT l'état : zoomé, `premier` est la première
                    cotation de la PLAGE affichée, pas de la fenêtre — « over
                    the window » désignerait alors la fenêtre d'estimation
                    définie juste au-dessus, que le chiffre ne mesure plus.
                    Même grammaire que le backtest, qui annonce son rebasage. */}
                {`${formatPercent(prixSurvole / premier - 1, 1)} ${zoom ? "over this range" : "over the window"}`}
              </span>
            )}
          </>
        ) : curseur !== null ? (
          <span className="text-neutral-500">
            {`${formatDateLongue(datesVues[curseur])} — no quote (gap in the source)`}
          </span>
        ) : (
          <>
            <span>{datesVues[0]}</span>
            <span>{datesVues[datesVues.length - 1]}</span>
          </>
        )}
      </figcaption>
    </figure>
  );
}
