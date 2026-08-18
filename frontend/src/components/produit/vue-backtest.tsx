"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { COULEURS } from "@/components/scroll/classement-scene";
import { fetchRecitData, valeurOuNull } from "@/lib/api";
import { definitionStrategie, nomStrategie } from "@/lib/strategies";
import { Terme, Tooltip, type CleTerme } from "@/components/ui";
import {
  EnAttente,
  EnEchec,
  EnTetePage,
  LienAction,
} from "@/components/produit/commun";
import {
  cn,
  formatDateLongue,
  formatMoisCourt,
  formatNumber,
  formatPercent,
  formatPercentPlain,
} from "@/lib/utils";
import type { BacktestResults, Ressource } from "@/lib/types";

/**
 * Backtest — la campagne publiée, rejouée à l'écran sans être recalculée.
 *
 * **Ce que cette page a le droit de faire, et rien de plus.** Les 31 périodes
 * sont GELÉES (`backtest_results.json`, comparé octet par octet par la
 * suite) : tout ici est de l'AFFICHAGE de ce fichier. Les courbes cumulent
 * les rendements NETS par période — la seule série par période que le fichier
 * stocke ; les bruts n'existent qu'en cumulé, dans le tableau.
 *
 * ## La passe de lisibilité du 2026-08-10
 *
 * Le retour était précis : « on voit des courbes mais on ne sait pas ce que
 * lisent les axes, ni si 1,0 veut dire quelque chose, ni si les frais sont
 * dedans ». Le graphique était joli et illisible. Ce qui a été ajouté ne
 * change AUCUN chiffre :
 *
 *  - **les deux axes portent leur sens et leur unité.** L'ordonnée est un
 *    MULTIPLE du capital de départ (1,0 = capital intact), pas des euros :
 *    le backtest compose des rendements, il ne simule aucun montant. Écrire
 *    « 10 000 € » aurait été une donnée inventée ;
 *  - **le survol** rend la période, sa date de rebalancement, la valeur du
 *    portefeuille et le rendement cumulé À CE POINT — tous recalculés depuis
 *    `period_details`, aucun inventé ;
 *  - **chaque stratégie porte sa définition** en une phrase, écrite depuis
 *    `benchmarks.py` (voir `lib/strategies.ts`) ;
 *  - **la fraîcheur est nommée** : ce fichier est un jeu de recherche GELÉ,
 *    daté, pas une donnée de marché du jour.
 *
 * **Le basculement Net / Brut change le TRI, jamais les colonnes.** La règle
 * du dépôt est « jamais le brut sans le net » : un mode qui masquerait le net
 * ferait précisément ce que la règle interdit. Les deux colonnes restent
 * visibles ; le basculement fait ce qui est réellement intéressant — regarder
 * le classement s'inverser quand on cesse de payer les frais.
 */
export function VueBacktest() {
  const [backtest, setBacktest] = useState<Ressource<BacktestResults> | null>(null);
  const [tri, setTri] = useState<Tri>("net");
  const [choisie, setChoisie] = useState("ia");
  const [mode, setMode] = useState<Mode>("wealth");

  useEffect(() => {
    let cancelled = false;
    void fetchRecitData().then((d) => {
      if (!cancelled) setBacktest(d.backtest);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const donnees = backtest ? valeurOuNull(backtest) : null;

  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[1280px] px-5 pb-10 pt-28 sm:px-6">
        <EnTetePage
          surtitre="Backtest"
          titre="How did the strategy perform historically?"
          intro="31 historical evaluation periods, 2024 → 2026, nine strategies replayed on the same price path — shown without embellishment, fees included. Past performance on one historical path is not evidence of future performance."
        />

        {backtest === null && <EnAttente quoi="Loading the frozen campaign" />}
        {backtest !== null && !donnees && <EnEchec ressource={backtest} />}

        {donnees && (
          <>
            <Methodologie donnees={donnees} />
            <CourbesDeRichesse
              donnees={donnees}
              choisie={choisie}
              onChoisir={setChoisie}
              mode={mode}
              onMode={setMode}
            />
            <TableauClassement
              donnees={donnees}
              tri={tri}
              onTri={setTri}
              choisie={choisie}
              onChoisir={setChoisie}
            />
            <CeQueCaVautVraiment />
          </>
        )}
      </main>
    </>
  );
}

/* ═══════════════════════ Les trois lectures ═══════════════════════ */

/**
 * Une même campagne, trois questions — et TROIS courbes réellement
 * différentes, pas trois titres sur le même dessin.
 *
 * Les trois se dérivent de la SEULE série que le fichier gelé stocke par
 * période (`period_details[].returns`, nette de frais). Aucune n'ajoute de
 * donnée : ce sont trois projections de la même comptabilité.
 *
 *  - **wealth** : la richesse composée, en multiple du capital de départ.
 *    Répond à « combien vaudrait mon argent ? » ;
 *  - **returns** : le rendement de CHAQUE période de 30 jours, pris seul.
 *    Répond à « quand ai-je gagné, quand ai-je perdu ? » — la seule des trois
 *    qui ne lisse pas le temps, donc la seule où l'on voit que les gros
 *    mouvements sont concentrés sur quelques périodes. ⚠️ Surtout PAS le
 *    cumulé : `richesse − 1` est une translation de la courbe de richesse et,
 *    normalisée sur son propre min/max, rend un tracé identique au pixel —
 *    le bouton n'aurait alors changé qu'une étiquette d'axe ;
 *  - **drawdown** : la distance au plus haut ATTEINT jusque-là. Répond à la
 *    question que les deux autres cachent — « combien aurais-je perdu au
 *    pire moment ? ». Toujours ≤ 0, et c'est ce qui la rend lisible : le
 *    zéro en haut est le sommet, on ne regarde que la profondeur des trous.
 */
type Mode = "wealth" | "returns" | "drawdown";

/**
 * Les trois tris du classement — chacun lit une métrique RÉELLEMENT stockée.
 *
 * « Overall » (un score combiné) n'existe pas : le backend n'en calcule
 * aucun, et en fabriquer un ici — pondérer rendement et risque à notre goût —
 * serait précisément la donnée inventée que ce fichier s'interdit. Trois
 * lectures réelles valent mieux qu'une synthèse fausse.
 */
type Tri = "net" | "brut" | "dd";

/**
 * Les neuf stratégies, et les quatre montrées d'emblée.
 *
 * Neuf courbes tracées ensemble ne se suivent pas — c'est le reproche le plus
 * juste qu'on ait fait à cet écran. Les quatre par défaut ne sont pas les plus
 * flatteuses : ce sont celles qui composent le DUEL publié — la stratégie IA,
 * les deux repères qu'elle doit battre (BTC achat-conservation, risk parity)
 * et l'équipondéré, le repère naïf. Les cinq autres restent à un clic, et le
 * lien « show all nine » les ramène toutes d'un coup.
 */
const TOUTES = [
  "ia", "equal_weight", "markowitz", "risk_parity", "btc_hold",
  "eth_hold", "sixty_forty", "momentum", "ia_partial",
] as const;
const PAR_DEFAUT: readonly string[] = ["ia", "btc_hold", "risk_parity", "equal_weight"];

/**
 * Les fenêtres temporelles, et pourquoi il n'y a NI 1M NI 3M.
 *
 * Une période de ce backtest dure 30 jours : « 1M » n'afficherait qu'un point,
 * « 3M » trois. Les proposer ferait croire à un zoom là où il n'y a qu'un
 * échantillon trop court pour dessiner quoi que ce soit. Les durées offertes
 * sont celles que les données PERMETTENT — et « ALL » reste le défaut, parce
 * que la campagne entière est l'objet publié.
 */
type Fenetre = "1y" | "2y" | "all";
const FENETRES: { cle: Fenetre; libelle: string; periodes: number | null }[] = [
  { cle: "1y", libelle: "1Y", periodes: 12 },
  { cle: "2y", libelle: "2Y", periodes: 24 },
  { cle: "all", libelle: "ALL", periodes: null },
];

const MODES: {
  cle: Mode;
  libelle: string;
  axe: string;
  question: string;
  /** L'unité de l'ordonnée, écrite au-dessus du tracé. Un axe dont on doit
   *  deviner l'unité n'est pas un axe, c'est une décoration. */
  unite: string;
}[] = [
  {
    cle: "wealth",
    libelle: "Wealth",
    axe: "value of a portfolio that started at 1.00",
    question: "What would my money be worth?",
    unite: "Portfolio multiple (× starting capital)",
  },
  {
    cle: "returns",
    libelle: "Returns",
    axe: "return of each 30-day period, in %",
    question: "Which periods made money, and which lost it?",
    unite: "Return of one 30-day period (%)",
  },
  {
    cle: "drawdown",
    libelle: "Drawdown",
    axe: "distance below the highest value reached so far, in %",
    question: "How much would I have been down at the worst moment?",
    unite: "Distance below the previous peak (%)",
  },
];

/* ═══════════════════ Ce que « 31 périodes » veut dire ═══════════════════ */

/**
 * Les trois nombres que personne ne comprend sans qu'on les explique, et la
 * confusion qu'ils causaient : 31, 180 et 30.
 *
 * ⚠️ Le piège de rédaction évité ici : les 180 jours ne sont PAS la durée du
 * backtest ni une prévision — c'est la fenêtre d'ESTIMATION, l'historique que
 * le modèle regarde à chaque date pour estimer volatilités et corrélations.
 * Le confondre avec l'horizon est exactement le défaut n°1 déjà corrigé dans
 * le moteur du projet ; le répéter à l'écran le ferait revivre.
 */
function Methodologie({ donnees }: { donnees: BacktestResults }) {
  const debut = donnees.period_details[0]?.rebalance_date;
  const fin = donnees.period_details[donnees.period_details.length - 1]?.next_date;
  return (
    <section aria-labelledby="titre-methode" className="mt-12">
      <h2 id="titre-methode" className="surtitre text-neutral-500">
        How the test works
      </h2>
      <div className="mt-4 grid gap-x-10 gap-y-6 sm:grid-cols-3">
        <Chiffre
          valeur={String(donnees.n_periods_collected)}
          libelle="evaluation periods"
          detail={`Rebalancing dates from ${debut} to ${fin}, with no gap. At each one the model is re-estimated and a new portfolio is formed.`}
        />
        <Chiffre
          valeur="180 d"
          libelle="lookback window"
          detail="The history the model reads at each date to estimate volatilities and correlations. It is what the model learns FROM — never a forecast."
        />
        <Chiffre
          valeur={`${Math.round(donnees.avg_period_days)} d`}
          libelle="forecast horizon"
          detail="How far ahead each portfolio is held and then measured. The views the agents produce are expressed over this same horizon."
        />
      </div>
      <details className="filet mt-6 pt-4">
        <summary className="cursor-pointer text-[13px] text-neutral-300 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60">
          Why 31 periods, and not more?
        </summary>
        <p className="mt-3 max-w-3xl text-[13px] leading-relaxed text-neutral-400">
          31 is everything the data allows without a hole: the campaign runs
          from January 2024 to July 2026, and each period needs both a
          180-day history before it and a full horizon after it. It is also
          the honest limit of what can be concluded — the project measured
          what a 31-period sample can detect, and none of the 36 pairwise
          duels between the nine strategies is decidable at this size. That
          analysis is on the research page.
        </p>
      </details>
      <p className="mt-4 font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-500">
        {`Frozen research dataset · generated ${donnees.generated_at.slice(0, 10)} · not live market data`}
      </p>
    </section>
  );
}

function Chiffre({
  valeur,
  libelle,
  detail,
}: {
  valeur: string;
  libelle: string;
  detail: string;
}) {
  return (
    <div className="filet pt-4">
      <p className="font-mono text-[26px] tabular-nums tracking-[-0.02em] text-neutral-50">
        {valeur}
      </p>
      <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-500">
        {libelle}
      </p>
      <p className="mt-2 text-[12.5px] leading-relaxed text-neutral-400">{detail}</p>
    </div>
  );
}

/* ═══════════════════════ Les courbes de richesse ═══════════════════════ */

function CourbesDeRichesse({
  donnees,
  choisie,
  onChoisir,
  mode,
  onMode,
}: {
  donnees: BacktestResults;
  choisie: string;
  onChoisir: (s: string) => void;
  mode: Mode;
  onMode: (m: Mode) => void;
}) {
  const L = 720;
  const H = 260;
  const MARGE = 10;
  const [survol, setSurvol] = useState<number | null>(null);
  const [affichees, setAffichees] = useState<Set<string>>(new Set(PAR_DEFAUT));
  const [fenetre, setFenetre] = useState<Fenetre>("all");
  /**
   * Le zoom, en indices ABSOLUS de période — jamais en pixels ni en fraction.
   *
   * Deux états et pas un seul : `glisse` est la sélection EN COURS (elle suit
   * le doigt et n'engage à rien), `zoom` est celle qui a été relâchée. Les
   * confondre ferait redessiner le graphique pendant qu'on choisit la plage,
   * donc déplacerait la cible sous le curseur qui la vise.
   *
   * En indices absolus parce qu'ils survivent au changement de MODE : on
   * regarde la même tranche de temps en richesse puis en drawdown, ce qui est
   * exactement l'usage. Le changement de FENÊTRE, lui, l'efface — une plage
   * choisie dans les 24 derniers mois n'a aucun sens dans les 12 derniers.
   */
  const [zoom, setZoom] = useState<{ a: number; b: number } | null>(null);
  const [glisse, setGlisse] = useState<{ a: number; b: number } | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);

  /**
   * Montre ou masque une courbe — en refusant de tout éteindre.
   *
   * Un graphique vide n'apprend rien et ressemble à une panne : la dernière
   * courbe visible ne s'enlève pas. Et masquer celle qui est EN AVANT
   * déplacerait la fiche du dessous sur une stratégie qu'on ne voit plus, donc
   * la mise en avant suit.
   */
  // ⚠ L'état suivant se calcule ICI, hors de la fonction de mise à jour.
  // Appeler `onChoisir` — un `setState` du PARENT — depuis l'intérieur d'un
  // `setAffichees(precedent => …)` déclenche « Cannot update a component while
  // rendering a different component » : React peut rejouer cette fonction
  // pendant un rendu, et elle doit donc rester pure. Trouvé par le parcours
  // Playwright, qui compte les erreurs de console ; l'écran, lui, marchait.
  const basculer = (s: string) => {
    const suivant = new Set(affichees);
    if (suivant.has(s)) {
      // La dernière courbe ne s'enlève pas : un graphique vide n'apprend rien
      // et ressemble à une panne.
      if (suivant.size === 1) return;
      suivant.delete(s);
      // Masquer celle qui est en avant laisserait la fiche du dessous sur une
      // stratégie qu'on ne voit plus.
      if (s === choisie) onChoisir([...suivant][0]);
    } else {
      suivant.add(s);
      onChoisir(s);
    }
    setAffichees(suivant);
  };

  const { richesses, drawdowns, courbes, minR, maxR, i0 } = useMemo(() => {
    const strategies = Object.keys(donnees.metrics_by_strategy);
    // Richesse cumulée depuis les rendements NETS par période — la même
    // comptabilité que `classement-scene`, sur le même fichier gelé.
    const rich: Record<string, number[]> = {};
    const dd: Record<string, number[]> = {};
    for (const s of strategies) {
      let richesse = 1;
      let sommet = 1;
      rich[s] = [1];
      dd[s] = [0];
      for (const p of donnees.period_details) {
        richesse *= 1 + (p.returns[s] ?? 0);
        // Le sommet est celui ATTEINT jusqu'ici — d'où un drawdown toujours
        // ≤ 0, et jamais recalculé depuis la fin de la campagne : mesurer la
        // chute par rapport au maximum FINAL donnerait une courbe qu'aucun
        // investisseur n'a vécue.
        sommet = Math.max(sommet, richesse);
        rich[s].push(richesse);
        dd[s].push(richesse / sommet - 1);
      }
    }
    // ⚠️ **« Returns » est le rendement DE CHAQUE PÉRIODE, pas le cumulé.**
    // La première version affichait `richesse − 1`, c'est-à-dire une simple
    // translation de la courbe de richesse : normalisée sur son propre
    // min/max, elle rend un tracé RIGOUREUSEMENT IDENTIQUE — seule la
    // graduation changeait. Le bouton avait donc l'air de faire quelque
    // chose et ne changeait qu'une étiquette, ce que ce projet appelle un
    // contrôle décoratif.
    //
    // Trouvé par le parcours Playwright, qui compare l'EMPREINTE des tracés
    // d'un mode à l'autre — pas par la relecture, où les deux formules ont
    // l'air différentes. Le rendement par période est une autre lecture du
    // MÊME fichier gelé : il montre où l'argent a été gagné et perdu, ce que
    // les deux autres courbes lissent par construction.
    const parPeriode: Record<string, number[]> = {};
    for (const s of strategies) {
      // Le premier point est l'origine — aucune période ne s'est encore
      // écoulée. Il garde les trois courbes sur le même axe de temps.
      parPeriode[s] = [0, ...donnees.period_details.map((p) => p.returns[s] ?? 0)];
    }
    const selon: Record<Mode, Record<string, number[]>> = {
      wealth: rich,
      returns: parPeriode,
      drawdown: dd,
    };
    const pleines = selon[mode];

    // ── La PLAGE affichée : un seul intervalle, quelle qu'en soit l'origine.
    // Les tableaux ci-dessus ont N+1 points (l'origine, puis une valeur par
    // période) ; `N` est donc leur DERNIER indice, pas leur longueur.
    const N = donnees.period_details.length;
    const garde = FENETRES.find((f) => f.cle === fenetre)?.periodes ?? null;
    const debutFenetre = garde !== null && garde < N ? N - garde : 0;
    // Le zoom est BORNÉ par la fenêtre plutôt que de la remplacer : une plage
    // héritée d'un état antérieur ne peut donc jamais tracer hors de ce que
    // les boutons annoncent.
    const a = zoom ? Math.max(debutFenetre, Math.min(zoom.a, N - 1)) : debutFenetre;
    const b = zoom ? Math.min(N, Math.max(zoom.b, a + 1)) : N;

    const choisies = Object.fromEntries(
      strategies.map((st) => {
        const tranche = pleines[st].slice(a, b + 1);
        // ⚠️ En richesse SEULEMENT, la tranche est renormalisée sur son premier
        // point : sans ça « 1.00 = capital de départ » désignerait un capital
        // qui n'est plus au départ de ce qu'on regarde. Le rendement par
        // période et le drawdown, eux, sont déjà relatifs — les toucher
        // inventerait un sommet que le portefeuille n'a jamais atteint.
        return [st, mode === "wealth" && a > 0 ? tranche.map((v) => v / tranche[0]) : tranche];
      }),
    );
    // L'échelle suit ce qui est MONTRÉ. La garder sur les neuf écraserait les
    // quatre visibles contre l'axe dès qu'une stratégie extrême est masquée —
    // masquer une courbe servirait alors à rien.
    const tout = strategies.filter((s) => affichees.has(s)).flatMap((s) => choisies[s]);
    return {
      richesses: rich,
      drawdowns: dd,
      courbes: choisies,
      minR: Math.min(...tout),
      maxR: Math.max(...tout),
      i0: a,
    };
  }, [donnees, mode, affichees, fenetre, zoom]);

  const portee = maxR - minR || 1;
  // La longueur RÉELLEMENT tracée, fenêtre comprise : `period_details.length`
  // en dur ferait viser le survol et l'abscisse à côté dès qu'on tronque.
  const n = Math.max(courbes[choisie].length - 1, 1);
  const x = (i: number) => (i / Math.max(n, 1)) * L;
  const y = (v: number) => MARGE + (1 - (v - minR) / portee) * (H - 2 * MARGE);
  const chemin = (serie: number[]) =>
    serie.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");

  // Le repère : « capital intact » vaut 1 en richesse, 0 en rendement cumulé
  // comme en drawdown. Au-dessus on a gagné, au-dessous on a perdu — c'est la
  // seule ligne qui rende l'ordonnée lisible d'un coup d'œil.
  const yUn = y(mode === "wealth" ? 1 : 0);
  const format = (v: number) =>
    mode === "wealth" ? `\u00d7${v.toFixed(2)}` : formatPercent(v, 1);

  /**
   * ⚠️ Le curseur est BORNÉ par dérivation, jamais par un `setState`.
   *
   * Le défaut, trouvé au navigateur et pas à la relecture : zoomer fait passer
   * la plage de 31 points à 15, mais `survol` gardait l'indice de l'ANCIENNE
   * plage — la lecture appelait alors `.toFixed` sur `undefined`, l'exception
   * remontait au rendu, et **la page entière** basculait sur `error.tsx`. Le
   * geste le plus naturel du graphique cassait donc l'écran.
   *
   * Vider `survol` en même temps qu'on zoome corrigerait CE chemin-là ; ça
   * dépendrait de l'ordre de deux `setState` et le rouvrirait au premier
   * chemin qui change `n` sans y penser. Une valeur DÉRIVÉE ne peut pas être
   * en retard sur la plage : elle est recalculée avec elle.
   */
  const curseur = survol === null ? null : Math.min(survol, n);

  /** La date de rebalancement du point LOCAL `k` — le point 0 est l'origine
   *  de la plage, aucune période ne s'y est encore écoulée. */
  const dateDe = (k: number) =>
    donnees.period_details[i0 + k - 1]?.rebalance_date ?? "";

  /** L'indice LOCAL sous le pointeur, ou `null` si la boîte n'est pas encore
   *  mesurable (premier rendu, ou conteneur masqué). */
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
    // Forme de mise à jour : elle doit rester PURE, React pouvant la rejouer.
    setGlisse((g) => (g ? { a: g.a, b: i } : g));
  };

  /**
   * Le glissement horizontal SÉLECTIONNE une plage — le geste TradingView.
   *
   * `setPointerCapture` n'est pas un détail : sans lui, sortir du graphique en
   * cours de sélection interrompt le geste au milieu, et l'utilisateur croit
   * que le zoom « ne marche pas » alors qu'il vise trop haut ou trop bas.
   */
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
    // ⚠️ Moins de DEUX périodes retenues, c'est un clic — pas un glissement.
    // Sans ce plancher, effleurer le graphique zoomerait sur un seul point et
    // le tracé disparaîtrait : l'utilisateur conclurait à une panne, et il
    // n'aurait aucun moyen de savoir qu'il vient de zoomer.
    if (b - a >= 2) setZoom({ a: i0 + a, b: i0 + b });
    setGlisse(null);
  };

  return (
    <section aria-labelledby="titre-courbes" className="mt-16">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="titre-courbes" className="surtitre text-neutral-500">
          {`${MODES.find((m) => m.cle === mode)!.libelle}, net of fees`}
        </h2>
        <p className="font-mono text-[10px] tabular-nums uppercase tracking-[0.16em] text-neutral-500">
          {`${n} periods · ${dateDe(1)} → ${donnees.period_details[i0 + n - 1]?.next_date ?? ""}`}
        </p>
      </div>

      {/* Les trois lectures. Elles changent RÉELLEMENT la courbe : le
          drawdown n'est pas la richesse retournée, c'est la distance au
          sommet atteint — la seule des trois qui montre ce qu'on aurait
          vécu au pire moment. */}
      <div
        role="radiogroup"
        aria-label="Chart mode"
        className="mt-4 flex flex-wrap items-center gap-4 font-mono text-[10.5px] uppercase tracking-[0.16em]"
      >
        {MODES.map((m) => (
          <button
            key={m.cle}
            type="button"
            role="radio"
            aria-checked={mode === m.cle}
            onClick={() => onMode(m.cle)}
            className={cn(
              "border-b pb-0.5 transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
              mode === m.cle
                ? "border-quant-cyan text-white"
                : "border-transparent text-neutral-500 hover:text-neutral-300",
            )}
          >
            {m.libelle}
          </button>
        ))}
      </div>

      <div
        role="radiogroup"
        aria-label="Time window"
        className="mt-3 flex items-center gap-3 font-mono text-[10px] uppercase tracking-[0.16em]"
      >
        <span className="text-neutral-600">Window</span>
        {FENETRES.map((f) => (
          <button
            key={f.cle}
            type="button"
            role="radio"
            aria-checked={fenetre === f.cle}
            // Le zoom meurt avec la fenêtre : une plage choisie dans les 24
            // derniers mois ne désigne rien dans les 12 derniers.
            onClick={() => { setFenetre(f.cle); setZoom(null); setSurvol(null); }}
            className={cn(
              "border-b pb-0.5 transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
              fenetre === f.cle
                ? "border-quant-cyan text-white"
                : "border-transparent text-neutral-500 hover:text-neutral-300",
            )}
          >
            {f.libelle}
          </button>
        ))}
        {/* « Reset zoom » n'apparaît QUE zoomé, et c'est délibéré : un bouton
            de retour toujours visible sur un graphique jamais zoomé se lit
            comme une commande cassée. Il porte la plage qu'il va quitter —
            sans elle, on ne sait pas ce qu'on est en train de regarder. */}
        {zoom && (
          <button
            type="button"
            onClick={() => { setZoom(null); setSurvol(null); }}
            className="border-b border-quant-cyan pb-0.5 text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
          >
            {`Reset zoom · ${n} of ${donnees.period_details.length}`}
          </button>
        )}
        {/* La condition est `i0 > 0`, exactement celle du rebasement dans le
            calcul : « rebased » affiché sur une plage qui commence au vrai
            départ annoncerait une transformation qui n'a pas eu lieu. */}
        {i0 > 0 && mode === "wealth" && (
          <span className="normal-case tracking-normal text-neutral-600">
            {"— rebased to 1.00 at the start of this range"}
          </span>
        )}
      </div>

      {/* Le sens des axes, écrit — la moitié du problème de lisibilité — et
          il SUIT le mode : une légende restée sur l'autre lecture serait
          pire que pas de légende. */}
      <p className="mt-3 max-w-2xl text-[12.5px] leading-relaxed text-neutral-400">
        <strong className="text-neutral-200">
          {MODES.find((m) => m.cle === mode)!.question}
        </strong>{" "}
        {`Vertical: ${MODES.find((m) => m.cle === mode)!.axe}. `}
        {`Horizontal: the ${n} rebalancing dates, in order. `}
        {mode === "wealth" &&
          "1.00 means the portfolio is at its starting value; 1.20 means +20%. Fees and slippage are already deducted."}
        {mode === "returns" &&
          "Each point is one 30-day period on its own — above the zero line the period made money, below it lost. Fees and slippage are already deducted."}
        {mode === "drawdown" &&
          "Zero means the portfolio is at a new high; the deeper the trough, the worse it felt to hold. Fees and slippage are already deducted."}
      </p>

      <p className="mt-2 max-w-2xl text-[12.5px] leading-relaxed text-neutral-500">
        <span className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-400">
          How to read
        </span>
        {"  "}
        {mode === "wealth"
          ? "1.00 = the portfolio at its starting value. 1.08 means it is 8 % above where it began."
          : mode === "returns"
            ? "Each point is one 30-day period taken alone. Above the zero line the period made money, below it lost."
            : "0 = the portfolio is at a new high. −20 % means it is a fifth below its best previous value."}
        {"  Drag across the chart to zoom into a range."}
      </p>

      {/* L'unité de l'ordonnée, nommée au-dessus du tracé. Un axe gradué dont
          on doit deviner l'unité n'est pas un axe : « 1.08 » ne veut rien dire
          tant qu'on ne sait pas si ce sont des euros, des points ou un
          multiple — et ici c'est un multiple, le backtest ne simulant aucun
          montant. */}
      <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-500">
        {`↕ ${MODES.find((m) => m.cle === mode)!.unite}`}
      </p>

      {/* ⚠️ Ce conteneur `relative` porte le SVG et SES SEULS repères. Les
          graduations et l'étiquette du capital sont placées en POURCENTAGE de
          sa hauteur : y ajouter la boîte de lecture (92 px réservés) les
          étirait d'autant, et « 1.00 = initial capital » se retrouvait dessinée
          par-dessus la lecture, la graduation du minimum sous le graphique.
          Trouvé à la capture, pas à la relecture. */}
      <div className="relative mt-2">
        {/* Les graduations de l'ordonnée, hors SVG pour rester nettes à
            toute largeur (le viewBox étire le texte SVG sur mobile). */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-y-0 left-0 flex w-full flex-col justify-between font-mono text-[10px] tabular-nums text-neutral-500"
        >
          <span>{format(maxR)}</span>
          {/* La graduation du MILIEU : avec deux repères seulement, lire une
              valeur au tiers de la hauteur demandait une règle mentale. */}
          <span className="text-neutral-600">{format((maxR + minR) / 2)}</span>
          <span>{format(minR)}</span>
        </div>

        {/* L'étiquette du repère : « 1.00 = initial capital » est la clé de
            lecture de tout le graphique — sans elle, un lecteur normal ne
            sait pas pourquoi les courbes partent de 1. En HTML et pas en
            <text> SVG : le viewBox étirerait le texte sur mobile. */}
        <span
          aria-hidden
          style={{ top: `${(yUn / H) * 100}%` }}
          className="pointer-events-none absolute right-0 -translate-y-full pb-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-neutral-500"
        >
          {mode === "wealth" ? "1.00 = initial capital" : mode === "returns" ? "0 = flat period" : "0 = at a new high"}
        </span>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${L} ${H}`}
          // `touch-pan-y` : le doigt qui descend fait défiler la PAGE, le
          // doigt qui traverse sélectionne une plage. Passer à `touch-none`
          // pour « mieux » capter le glissement enfermerait le lecteur mobile
          // dans un graphique qu'il ne pourrait plus dépasser.
          className="h-auto w-full cursor-crosshair touch-pan-y"
          role="img"
          aria-label={`${MODES.find((m) => m.cle === mode)!.unite} for the displayed strategies across ${n} evaluation periods`}
          onPointerMove={surPointeur}
          onPointerDown={debutGlisse}
          onPointerUp={finGlisse}
          onPointerCancel={() => setGlisse(null)}
          onPointerLeave={() => { setSurvol(null); setGlisse(null); }}
        >
          {/* La ligne du capital intact. */}
          <line
            x1="0" y1={yUn} x2={L} y2={yUn}
            stroke="rgba(255,255,255,0.18)" strokeWidth="1"
            strokeDasharray="3 4" vectorEffect="non-scaling-stroke"
          />
          {/* La plage en cours de sélection — DERRIÈRE les courbes : un voile
              posé dessus les décolorerait au moment précis où l'on cherche à
              les lire pour choisir où s'arrêter. */}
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
          {Object.entries(courbes).map(([s, serie]) => {
            if (!affichees.has(s)) return null;
            const active = s === choisie;
            return (
              <polyline
                key={s}
                points={chemin(serie)}
                fill="none"
                stroke={COULEURS[s] ?? "#94a3b8"}
                strokeWidth={active ? 2.2 : 1.1}
                strokeOpacity={active ? 1 : 0.26}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            );
          })}
          {mode === "drawdown" &&
            (() => {
              const serie = courbes[choisie];
              const iMin = serie.indexOf(Math.min(...serie));
              return (
                <circle
                  cx={x(iMin)} cy={y(serie[iMin])} r="3"
                  fill="none" stroke="#ff453a" strokeWidth="1.5"
                />
              );
            })()}
          {curseur !== null && (
            <>
              {/* Le trait HORIZONTAL passe par la stratégie en avant : c'est
                  lui qui permet de LIRE une valeur sur l'ordonnée, là où le
                  vertical ne donne que la date. */}
              <line
                x1="0" y1={y(courbes[choisie][curseur])} x2={L} y2={y(courbes[choisie][curseur])}
                stroke="rgba(255,255,255,0.18)" strokeWidth="1"
                strokeDasharray="2 4" vectorEffect="non-scaling-stroke"
              />
              <line
                x1={x(curseur)} y1="0" x2={x(curseur)} y2={H}
                stroke="rgba(255,255,255,0.35)" strokeWidth="1"
                vectorEffect="non-scaling-stroke"
              />
              <circle
                cx={x(curseur)} cy={y(courbes[choisie][curseur])} r="3.5"
                fill={COULEURS[choisie] ?? "#94a3b8"}
              />
            </>
          )}
        </svg>
      </div>

      {/* ── La LECTURE du curseur : toutes les courbes visibles, à la même
            période — le principe TradingView, pas son habillage. Uniquement
            des valeurs qui EXISTENT : `courbes[s][survol]` est la série que
            le graphique trace, rien n'est extrapolé, jamais un euro.

            La boîte est TOUJOURS rendue, hauteur réservée : une infobulle qui
            apparaît SOUS le graphique déplaçait l'axe et la légende à chaque
            survol — et une infobulle flottante cacherait les courbes. */}
        <div
          role="status"
          aria-live="off"
          className="mt-2 min-h-[92px] border border-white/12 bg-black/95 px-3 py-2 font-mono text-[11px] tabular-nums"
        >
          {curseur === null ? (
            <p className="py-1 text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
              hover to read every curve · drag across to zoom
            </p>
          ) : (
            <>
              <p className="flex items-baseline justify-between gap-4 pb-1.5 text-neutral-300">
                <span>
                  {/* Le point 0 d'une plage zoomée est l'ORIGINE de la plage,
                      pas une période : « Period i0 » l'appariait à la date de
                      rebalancement de la période i0+1 — la même grammaire
                      portait deux sémantiques de date selon l'état du zoom.
                      La date, elle, a toujours été la bonne pour le point
                      tracé ; c'est le libellé qui mentait. */}
                  {curseur === 0 && i0 === 0
                    ? "Start of the campaign"
                    : curseur === 0
                      ? `Range start · ${formatDateLongue(dateDe(1))}`
                      : `Period ${i0 + curseur} · ${formatDateLongue(dateDe(curseur))}`}
                </span>
                {/* Le drawdown de la stratégie en avant, quel que soit le
                    mode : la grandeur que les deux autres lectures cachent.
                    ⚠️ Il se lit dans le tableau COMPLET (`i0 + survol`) et non
                    dans la tranche affichée — la chute au sommet atteint
                    depuis le DÉBUT de la campagne ne se recalcule pas sur une
                    fenêtre, sinon zoomer effacerait des creux réellement
                    vécus. Le décalage manquait quand une fenêtre était
                    active : la ligne citait le drawdown d'une autre date. */}
                <span className="text-neutral-500">
                  {`${nomStrategie(choisie, donnees.strategy_labels[choisie])} drawdown ${formatPercent(drawdowns[choisie][i0 + curseur], 1)}`}
                </span>
              </p>
              <div className="grid grid-cols-2 gap-x-6 gap-y-0.5 sm:grid-cols-3">
                {Object.keys(courbes)
                  .filter((s) => affichees.has(s))
                  .sort((a, b) => courbes[b][curseur] - courbes[a][curseur])
                  .map((s) => (
                    <span
                      key={s}
                      className={cn(
                        "flex items-baseline justify-between gap-3",
                        s === choisie ? "text-neutral-50" : "text-neutral-400",
                      )}
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span
                          aria-hidden
                          className="h-[2px] w-3 shrink-0"
                          style={{ background: COULEURS[s] ?? "#94a3b8" }}
                        />
                        <span className="truncate text-[10.5px] uppercase tracking-[0.08em]">
                          {nomStrategie(s, donnees.strategy_labels[s])}
                        </span>
                      </span>
                      <span>
                        {mode === "wealth"
                          ? `\u00d7${courbes[s][curseur].toFixed(3)}`
                          : formatPercent(courbes[s][curseur], 2)}
                      </span>
                    </span>
                  ))}
              </div>
            </>
          )}
      </div>

      {mode === "drawdown" && donnees.metrics_by_strategy[choisie] && (
        <p className="mt-2 font-mono text-[11px] tabular-nums text-neutral-400">
          {`Maximum drawdown of ${nomStrategie(choisie, donnees.strategy_labels[choisie])}: `}
          <span className="text-quant-down">
            {formatPercent(donnees.metrics_by_strategy[choisie].max_drawdown, 1)}
          </span>
          {" — the deepest point of this curve, published in the frozen campaign."}
        </p>
      )}

      {/* L'abscisse : cinq graduations de dates RÉELLES, réparties sur les
          indices de période — jamais interpolées entre deux dates. */}
      <div aria-hidden className="mt-1.5 flex justify-between font-mono text-[10px] text-neutral-500">
        {[1, Math.round(n / 4), Math.round(n / 2), Math.round((3 * n) / 4), n].map(
          (i, k) => (
            <span key={k} className={k > 0 && k < 4 ? "hidden sm:inline" : undefined}>
              {formatMoisCourt(dateDe(Math.max(i, 1)))}
            </span>
          ),
        )}
      </div>
      <p aria-hidden className="mt-1 font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
        ↔ Rebalancing date
      </p>

      {/* ── La légende, et elle fait DEUX choses distinctes ────────────────
          Neuf courbes sur un écran, c'est un plat de spaghettis : on voit
          qu'il se passe quelque chose sans pouvoir suivre quoi que ce soit.
          D'où deux commandes par ligne, et pas une seule qui ferait les deux
          — un clic dont l'effet dépend de l'état de ce qu'on clique est un
          clic qu'on n'ose plus faire :

            [carré]  → montre / masque la courbe
            le NOM   → met en avant, et remplit la fiche du dessous

          Le défaut par lecture est de QUATRE stratégies : l'IA, les deux
          repères qu'elle doit battre, et l'équipondéré. C'est le duel que le
          projet publie ; les cinq autres sont à un clic. */}
      <div className="mt-6 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="mr-2 font-mono text-[9.5px] uppercase tracking-[0.2em] text-neutral-600">
          curves
        </span>
        {Object.keys(donnees.metrics_by_strategy).map((s) => {
          const montree = affichees.has(s);
          const nom = nomStrategie(s, donnees.strategy_labels[s]);
          return (
            <span key={s} className="flex items-center gap-1.5 pr-3">
              <button
                type="button"
                aria-pressed={montree}
                aria-label={montree ? `Hide ${nom}` : `Show ${nom}`}
                onClick={() => basculer(s)}
                className="flex h-7 w-7 items-center justify-center focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
              >
                <span
                  aria-hidden="true"
                  className="h-[9px] w-[9px] border transition-colors"
                  style={{
                    borderColor: COULEURS[s] ?? "#94a3b8",
                    background: montree ? (COULEURS[s] ?? "#94a3b8") : "transparent",
                  }}
                />
              </button>
              <button
                type="button"
                aria-pressed={s === choisie}
                onClick={() => onChoisir(s)}
                className={cn(
                  "font-mono text-[10.5px] uppercase tracking-[0.12em] transition-colors",
                  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                  s === choisie
                    ? "text-neutral-100"
                    : montree
                      ? "text-neutral-500 hover:text-neutral-300"
                      : "text-neutral-700 hover:text-neutral-400",
                )}
              >
                {nom}
              </button>
            </span>
          );
        })}
        <button
          type="button"
          onClick={() =>
            setAffichees(
              affichees.size === TOUTES.length
                ? new Set(PAR_DEFAUT)
                : new Set(TOUTES),
            )
          }
          className="ml-1 font-mono text-[9.5px] uppercase tracking-[0.16em] text-neutral-500 underline-offset-4 transition-colors hover:text-neutral-200 hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
        >
          {affichees.size === TOUTES.length ? "show the key four" : "show all nine"}
        </button>
      </div>

      <StrategieChoisie donnees={donnees} cle={choisie} />
    </section>
  );
}

/**
 * La stratégie sélectionnée, expliquée et chiffrée — toutes les métriques
 * viennent de `metrics_by_strategy`, aucune n'est recalculée ni inventée.
 * Le rendement ANNUALISÉ n'apparaît pas : le fichier ne le stocke pas, et le
 * dériver ici demanderait une convention de composition que le projet n'a
 * pas fixée pour cette grandeur.
 */
function StrategieChoisie({
  donnees,
  cle,
}: {
  donnees: BacktestResults;
  cle: string;
}) {
  const m = donnees.metrics_by_strategy[cle];
  if (!m) return null;
  const definition = definitionStrategie(cle);
  return (
    <div className="filet mt-8 pt-5">
      <h3 className="text-[17px] font-medium tracking-[-0.01em] text-neutral-100">
        {nomStrategie(cle, donnees.strategy_labels[cle])}
      </h3>
      {definition && (
        <p className="mesure mt-2 text-[13px] leading-relaxed text-neutral-400">
          {definition}
        </p>
      )}
      <div className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 lg:grid-cols-5">
        <Metrique
          libelle="Net return"
          valeur={formatPercent(m.cumulative_return, 2)}
          infobulle="Cumulative return over the whole campaign, after trading fees and slippage."
        />
        <Metrique
          libelle="Gross return"
          valeur={formatPercent(m.gross_cumulative_return, 2)}
          infobulle="The same return before any trading cost is deducted."
        />
        {/* ⚠️ Ces trois-là passent par `terme` et non par `infobulle` : leur
            phrase existait déjà ailleurs, et « Sharpe » en portait une
            TROISIÈME version écrite ici à la main. Trois définitions du même
            mot sur un site dont l'argument est la rigueur, c'est le pire
            endroit où se contredire. */}
        <Metrique
          libelle="Sharpe"
          valeur={formatNumber(m.sharpe_ratio, 2)}
          terme="sharpe"
        />
        <Metrique
          libelle="Max drawdown"
          valeur={formatPercent(m.max_drawdown, 1)}
          terme="drawdown"
        />
        <Metrique
          libelle="Volatility"
          valeur={formatPercentPlain(m.annualized_volatility, 1)}
          terme="volatility"
        />
      </div>
    </div>
  );
}

/**
 * Une métrique et son explication — depuis une TABLE partagée quand le mot en
 * a une, en texte libre seulement quand il n'en a pas.
 *
 * Les deux voies existent parce que les deux cas existent : « Sharpe » est un
 * mot du vocabulaire, défini une fois pour tout le site ; « Net return »
 * commente CETTE colonne-ci et n'a de sens nulle part ailleurs. Ce qui est
 * interdit, c'est la troisième voie — recopier à la main une phrase que
 * `DEFINITIONS` ou `GLOSSAIRE` porte déjà.
 */
function Metrique({
  libelle,
  valeur,
  infobulle,
  terme,
}: {
  libelle: string;
  valeur: string;
  infobulle?: string;
  terme?: CleTerme;
}) {
  return (
    <div>
      <p className="font-mono text-[9.5px] uppercase tracking-[0.16em] text-neutral-500">
        {terme ? (
          <Terme cle={terme}>{libelle}</Terme>
        ) : (
          <Tooltip texte={infobulle ?? ""}>{libelle}</Tooltip>
        )}
      </p>
      <p className="mt-1.5 font-mono text-[19px] tabular-nums text-neutral-100">
        {valeur}
      </p>
    </div>
  );
}

/* ═══════════════════════ Le classement ═══════════════════════ */

function TableauClassement({
  donnees,
  tri,
  onTri,
  choisie,
  onChoisir,
}: {
  donnees: BacktestResults;
  tri: Tri;
  onTri: (t: Tri) => void;
  choisie: string;
  onChoisir: (s: string) => void;
}) {
  const lignes = useMemo(() => {
    return Object.entries(donnees.metrics_by_strategy)
      .map(([cle, m]) => ({ cle, ...m }))
      .sort((a, b) => {
        if (tri === "net") return b.cumulative_return - a.cumulative_return;
        if (tri === "brut")
          return b.gross_cumulative_return - a.gross_cumulative_return;
        // `max_drawdown` est NÉGATIF (−0,437 = −43,7 %) : l'ordre décroissant
        // met la perte la plus faible en tête — « best risk ».
        return b.max_drawdown - a.max_drawdown;
      });
  }, [donnees, tri]);

  return (
    <section aria-labelledby="titre-classement" className="mt-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 id="titre-classement" className="surtitre text-neutral-500">
          Ranking
        </h2>
        <div
          role="radiogroup"
          aria-label="Rank by"
          className="flex items-center gap-4 font-mono text-[10.5px] uppercase tracking-[0.16em]"
        >
          <span className="text-neutral-500">Rank by</span>
          {(["net", "brut", "dd"] as const).map((t) => (
            <button
              key={t}
              type="button"
              role="radio"
              aria-checked={tri === t}
              onClick={() => onTri(t)}
              className={cn(
                "border-b pb-0.5 transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                tri === t
                  ? "border-quant-cyan text-white"
                  : "border-transparent text-neutral-500 hover:text-neutral-300",
              )}
            >
              {t === "net" ? "Net of fees" : t === "brut" ? "Gross" : "Lowest drawdown"}
            </button>
          ))}
        </div>
      </div>

      {/* Ce que le mode courant SIGNIFIE — et il change avec lui. Un libellé
          resté sur l'autre mode serait pire que pas de libellé du tout. */}
      <p className="mt-2 text-[12.5px] leading-relaxed text-neutral-400">
        {tri === "net"
          ? "Ranked by return after trading fees and slippage — what the strategy would actually have returned."
          : tri === "brut"
            ? "Ranked before any trading cost — what the allocation produced on paper, ignoring the price of getting there."
            : "Ranked by smallest worst fall from a previous high — the strategies that were easiest to hold through, whatever they returned."}
      </p>

      <div className="mt-4 overflow-x-auto">
        <div className="min-w-[760px]">
          <div className="filet grid grid-cols-[0.35fr_1.7fr_0.8fr_0.8fr_0.6fr_0.8fr_0.8fr_0.8fr] gap-2 py-2.5 font-mono text-[9.5px] uppercase tracking-[0.16em] text-neutral-500">
            <span>#</span>
            <span>Strategy</span>
            <span className="text-right">Net</span>
            <span className="text-right">Gross</span>
            <span className="text-right">
              <Terme cle="sharpe">Sharpe</Terme>
            </span>
            <span className="text-right">
              <Terme cle="drawdown">Max DD</Terme>
            </span>
            <span className="text-right">
              <Terme cle="volatility">Volatility</Terme>
            </span>
            <span className="text-right">
              <Terme cle="turnover">Turnover</Terme>
            </span>
          </div>
          {lignes.map((l, i) => {
            const active = l.cle === choisie;
            const ia = l.cle === "ia" || l.cle === "ia_partial";
            return (
              <motion.button
                key={l.cle}
                type="button"
                aria-pressed={active}
                onClick={() => onChoisir(l.cle)}
                layout
                transition={{ duration: 0.35, ease: "easeOut" }}
                className={cn(
                  "filet grid w-full grid-cols-[0.35fr_1.7fr_0.8fr_0.8fr_0.6fr_0.8fr_0.8fr_0.8fr] items-center gap-2 py-3.5 text-left",
                  "transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                  active ? "bg-white/[0.03]" : "hover:bg-white/[0.02]",
                )}
              >
                <span className="font-mono text-[13px] tabular-nums text-neutral-500">
                  {i + 1}
                </span>
                <span className="flex items-center gap-2.5">
                  <span
                    aria-hidden="true"
                    className="h-[2px] w-4 shrink-0"
                    style={{ background: COULEURS[l.cle] ?? "#94a3b8" }}
                  />
                  <span
                    className={cn(
                      "text-[13.5px] tracking-[-0.005em]",
                      ia ? "text-quant-cyan" : "text-neutral-200",
                    )}
                  >
                    {nomStrategie(l.cle, donnees.strategy_labels[l.cle])}
                  </span>
                </span>
                <span
                  className={cn(
                    "text-right font-mono text-[13px] tabular-nums",
                    tri === "net" ? "text-neutral-100" : "text-neutral-400",
                  )}
                >
                  {formatPercent(l.cumulative_return, 2)}
                </span>
                <span
                  className={cn(
                    "text-right font-mono text-[13px] tabular-nums",
                    tri === "brut" ? "text-neutral-100" : "text-neutral-400",
                  )}
                >
                  {formatPercent(l.gross_cumulative_return, 2)}
                </span>
                <span className="text-right font-mono text-[13px] tabular-nums text-neutral-400">
                  {formatNumber(l.sharpe_ratio, 2)}
                </span>
                <span className="text-right font-mono text-[13px] tabular-nums text-neutral-400">
                  {formatPercent(l.max_drawdown, 1)}
                </span>
                <span className="text-right font-mono text-[13px] tabular-nums text-neutral-400">
                  {formatPercentPlain(l.annualized_volatility, 1)}
                </span>
                <span className="text-right font-mono text-[13px] tabular-nums text-neutral-400">
                  {formatPercentPlain(l.avg_turnover, 1)}
                </span>
              </motion.button>
            );
          })}
        </div>
      </div>
      <p className="mt-3 text-[12px] leading-relaxed text-neutral-500">
        Fees: 0.10% per trade + 0.05% slippage. Sharpe at a zero risk-free
        rate — it flatters every strategy by the same amount, so the ranking
        holds but the level is not a real-rate Sharpe. Turnover counts the sum
        of absolute weight changes, without dividing by two.
      </p>
    </section>
  );
}

/* ═══════════════════ Ce que ce classement vaut ═══════════════════ */

/**
 * Les limites CHIFFRÉES, à côté du tableau qu'elles bornent — pas dans une
 * page lointaine. Chacune est un résultat du projet, pas une précaution
 * vague ; les retirer ferait dire au classement plus qu'il ne démontre.
 */
function CeQueCaVautVraiment() {
  return (
    <section aria-labelledby="titre-limites" className="mt-16">
      <h2 id="titre-limites" className="surtitre text-neutral-500">
        What this ranking does and does not show
      </h2>
      <div className="mt-5 grid gap-x-10 gap-y-6 md:grid-cols-2">
        <p className="filet pt-4 text-[13px] leading-relaxed text-neutral-400">
          <strong className="text-neutral-200">
            The AI strategy&apos;s gross lead is only +0.20 pt
          </strong>{" "}
          over BTC buy-and-hold, and resampling the periods thousands of times
          (a bootstrap) cannot distinguish it from zero — removing one period
          in twelve flips the sign. Net of fees it is third.
        </p>
        <p className="filet pt-4 text-[13px] leading-relaxed text-neutral-400">
          <strong className="text-neutral-200">
            An all-in fee of 0.008% flips the top spot
          </strong>{" "}
          — below anyone&apos;s real trading cost. From 0.05% to 0.29% the AI
          strategy stays third, unmoved: the published conclusion owes nothing
          to a lucky fee schedule.
        </p>
        <p className="filet pt-4 text-[13px] leading-relaxed text-neutral-400">
          <strong className="text-neutral-200">
            Directional accuracy is 47.1%
          </strong>{" "}
          — coin-flip territory. Whatever the gross edge is, it does not come
          from predicting direction; the only pattern that survives scrutiny
          is a better rank in sideways markets.
        </p>
        <p className="filet pt-4 text-[13px] leading-relaxed text-neutral-400">
          <strong className="text-neutral-200">One price path only.</strong>{" "}
          These 31 periods happened once, in one market. A different sample
          would give different numbers — which is why the research page spends
          more time trying to break this result than presenting it.
        </p>
      </div>
      <div className="mt-8 flex flex-wrap gap-x-9 gap-y-3">
        <LienAction href="/research">
          The full evidence — bootstrap, fees, regimes →
        </LienAction>
        <LienAction href="/portfolio" className="text-neutral-300">
          Build a portfolio →
        </LienAction>
      </div>
    </section>
  );
}
