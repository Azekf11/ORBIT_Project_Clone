"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { cn, formatPercentPlain, tickerColor, tickerLabel } from "@/lib/utils";
import { messageDe } from "@/lib/api";
import { Tooltip } from "@/components/ui";
import { OrbitLoader } from "@/components/ui/orbit-loader";
import type { Ressource, TodayState } from "@/lib/types";

/**
 * Les briques partagées des écrans produit — et rien que ce qui est partagé.
 *
 * La règle de `components/ui/index.tsx` s'applique ici aussi : pas de boîte,
 * un filet ou du vide, la couleur réservée à la donnée. Ces composants
 * n'existent que parce que trois pages au moins les emploient ; un composant
 * à un seul appelant vit chez son appelant.
 */

/* ───────────────────────── En-tête de page ───────────────────────── */

export function EnTetePage({
  surtitre,
  titre,
  intro,
}: {
  surtitre: string;
  titre: string;
  intro?: string;
}) {
  return (
    <motion.header
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, ease: "easeOut" }}
    >
      <p className="surtitre text-neutral-600">{surtitre}</p>
      <h1 className="display-m mt-4 text-balance text-neutral-50">{titre}</h1>
      {intro && (
        <p className="mesure mt-4 text-[14.5px] leading-relaxed text-neutral-500">
          {intro}
        </p>
      )}
    </motion.header>
  );
}

/* ───────────────────── États d'attente et d'échec ───────────────────── */

/** L'attente est une INFORMATION : la route interroge Binance, Kraken et
 *  CoinGecko, plusieurs secondes. La nommer évite qu'elle passe pour une
 *  panne — le même choix que « Recalculating » sur l'accueil du récit. */
export function EnAttente({ quoi }: { quoi: string }) {
  // Le camion (`OrbitLoader`) est LE loader du produit : toutes les vues qui
  // attendent passent par ici, donc changer le dessin du chargement se fait
  // à UN endroit — celui-ci n'en décide pas, il consomme.
  return (
    <div className="filet py-6">
      <OrbitLoader size="sm" texte={quoi} />
    </div>
  );
}

/** L'échec AFFICHE la cause que le serveur a donnée — jamais une supposition.
 *  C'est la leçon de l'audit du 2026-08-05 : l'écran accusait « l'API n'a pas
 *  répondu » pendant qu'elle répondait un 500 qui nommait sa cause. */
export function EnEchec<T>({ ressource }: { ressource: Ressource<T> }) {
  return (
    <div className="filet py-8">
      <p className="font-mono text-[10px] uppercase tracking-[0.24em] text-quant-down/80">
        Data unavailable
      </p>
      <p className="mt-2 max-w-xl text-[13px] leading-relaxed text-neutral-500">
        {messageDe(ressource) ?? "The server did not explain why."}
      </p>
    </div>
  );
}

/* ───────────────────── La fraîcheur, en une ligne ───────────────────── */

/**
 * Les deux horloges, format compact : « Market · today — Views · N d old ».
 *
 * C'est la version pastille du bandeau congédiable du récit — mêmes données,
 * même distinction. Un écran produit qui montre un prix sans dire de QUAND il
 * date confond les deux horloges, la seule façon de mentir sans écrire un
 * chiffre faux.
 *
 * ⚠️ **On ne dit pas « mis à jour il y a 8 minutes », et c'est délibéré.** Ce
 * serait la formulation attendue, et elle serait FAUSSE : l'instantané de
 * marché est mis en cache par DATE — la première visite du jour le recalcule,
 * les suivantes lisent le même. Une minuterie donnerait une précision que le
 * système n'a pas. Les deux infobulles disent donc la CADENCE réelle et son
 * coût, ce qui est à la fois vrai et plus utile : elles expliquent pourquoi
 * les deux horloges ne peuvent pas battre au même rythme.
 */
export function FraicheurCompacte({ today }: { today: TodayState }) {
  const vues = today.vues;
  const horsHorizon = Boolean(vues.hors_de_leur_horizon);
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 font-mono text-[10.5px] uppercase tracking-[0.16em]">
      <span className="text-neutral-500">
        <Tooltip texte="Prices, capitalisations and the equilibrium they imply are recomputed on the first visit of each day, then cached for that date. It costs no model call, which is why it can refresh daily.">
          Market
        </Tooltip>
        {" · "}
        <span className="text-neutral-300">{today.date_du_jour}</span>
      </span>
      {vues.disponibles ? (
        <span className={horsHorizon ? "text-quant-amber" : "text-neutral-500"}>
          <Tooltip texte="The agent views are frozen until the chain is run again. One run costs about twenty model calls, and the provider's free tier serves roughly four runs a day — so they are refreshed deliberately, never on page load.">
            Views
          </Tooltip>
          {" · "}
          <span className={horsHorizon ? "text-quant-amber" : "text-neutral-300"}>
            {vues.age_jours === 0 ? "today" : `${vues.age_jours} d old`}
          </span>
          {horsHorizon && " — beyond their stated horizon"}
        </span>
      ) : (
        <span className="text-quant-amber">Views · none stored</span>
      )}
    </div>
  );
}

/* ───────────────────── L'allocation en barre ───────────────────── */

/**
 * Une répartition en barre empilée + légende. Les couleurs sont celles des
 * actifs — la SEULE couleur autorisée par la direction visuelle, parce
 * qu'elle code une donnée.
 */
export function BarreAllocation({
  poids,
  libelle,
}: {
  poids: Record<string, number>;
  libelle?: string;
}) {
  const entrees = Object.entries(poids)
    .filter(([, p]) => p > 0.0005)
    .sort((a, b) => b[1] - a[1]);
  return (
    <div>
      {libelle && (
        <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
          {libelle}
        </p>
      )}
      <div
        className={cn("flex h-[6px] w-full overflow-hidden", libelle && "mt-3")}
        aria-hidden="true"
      >
        {entrees.map(([t, p]) => (
          <div
            key={t}
            style={{ width: `${p * 100}%`, background: tickerColor(t) }}
            className="h-full"
          />
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5">
        {entrees.map(([t, p]) => (
          <span key={t} className="flex items-center gap-2 font-mono text-[11.5px] tabular-nums">
            <span
              aria-hidden="true"
              className="h-2 w-2 rounded-full"
              style={{ background: tickerColor(t) }}
            />
            <span className="text-neutral-400">{tickerLabel(t)}</span>
            <span className="text-neutral-200">{formatPercentPlain(p, 1)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

/* ───────────────────── Divers partagés ───────────────────── */

/** `signal_majoritaire` est une CLÉ (le code compare `== "haussier"`) ; la
 *  traduction n'existe qu'à l'affichage — même partage que `regimes-scene`. */
export function signalEnClair(signal: string): string {
  const libelles: Record<string, string> = {
    haussier: "Bullish",
    baissier: "Bearish",
    neutre: "Neutral",
    modere: "Moderate",
  };
  return libelles[signal] ?? signal;
}

/** Capitalisation compacte — 2.1T, 180B. Le dollar est posé par l'appelant. */
export function formatCap(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "—";
  if (value >= 1e12) return `${(value / 1e12).toFixed(2)}T`;
  if (value >= 1e9) return `${(value / 1e9).toFixed(0)}B`;
  if (value >= 1e6) return `${(value / 1e6).toFixed(0)}M`;
  return value.toFixed(0);
}

/** Le lien d'action des fins de section — même grammaire que la nav. */
export function LienAction({
  href,
  children,
  className,
}: {
  href: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Link
      href={href}
      className={cn(
        "inline-block font-mono text-[12px] uppercase tracking-[0.18em] text-quant-cyan",
        "transition-opacity hover:opacity-70 focus-visible:outline-none",
        "focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
        className,
      )}
    >
      {children}
    </Link>
  );
}
