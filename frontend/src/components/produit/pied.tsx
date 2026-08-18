"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { PRODUIT } from "@/lib/identite";

/**
 * Le pied de page des écrans produit.
 *
 * Il porte les trois phrases qui doivent exister QUELQUE PART sans être
 * répétées sur chaque écran : le statut (un modèle de recherche, aucun ordre
 * exécuté), la règle des données (aucune valeur de repli), et le statut du
 * backtest (un chemin historique, pas une promesse). Chacune est vérifiable
 * dans le code — c'est ce qui les distingue d'un disclaimer décoratif.
 *
 * `/research` garde son propre pied (`MethodFooter` dans le récit) : deux
 * pieds de page superposés sur le même écran diraient surtout qu'on a
 * assemblé deux sites.
 */
export function PiedProduit() {
  const pathname = usePathname();
  if (pathname === "/research") return null;

  return (
    <footer className="relative mx-auto w-full max-w-[1280px] px-5 pb-14 pt-20 sm:px-6">
      <div className="filet pt-8">
        <div className="flex flex-col gap-8 md:flex-row md:items-start md:justify-between">
          <div className="max-w-xl">
            {/* Le seul endroit du site où le nom, ce qu'il fait et son
                moteur sont écrits ENSEMBLE. Le pied est la place juste : on
                y arrive après avoir vu, pas avant. */}
            <p className="font-mono text-[11px] uppercase tracking-[0.3em] text-neutral-300">
              {PRODUIT.nom}
            </p>
            <p className="mt-1.5 font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-600">
              {`${PRODUIT.descripteur} · ${PRODUIT.moteur}`}
            </p>
            <p className="mt-6 font-mono text-[10px] uppercase tracking-[0.24em] text-neutral-600">
              Research model — not financial advice
            </p>
            <p className="mt-3 text-[12.5px] leading-relaxed text-neutral-500">
              No order is ever executed: there is no code path to any broker.
              Backtest figures come from a frozen 31-period campaign on one
              historical path — past performance there is not evidence of
              future performance.
            </p>
            <p className="mt-3 text-[12px] leading-relaxed text-neutral-600">
              Real sources only: Binance, Kraken, Coinbase, CoinGecko, FRED.
              No simulated data — an unavailable source raises an exception,
              never a fallback value.
            </p>
          </div>

          <nav
            aria-label="Footer"
            className="flex flex-col gap-2.5 font-mono text-[11px] uppercase tracking-[0.18em]"
          >
            <Link href="/portfolio" className="text-neutral-500 transition-colors hover:text-neutral-200">
              Build portfolio
            </Link>
            <Link href="/backtest" className="text-neutral-500 transition-colors hover:text-neutral-200">
              Backtest evidence
            </Link>
            <Link href="/ai-lab" className="text-neutral-500 transition-colors hover:text-neutral-200">
              How the AI works
            </Link>
            <Link href="/ai" className="text-neutral-500 transition-colors hover:text-neutral-200">
              Live agent demo
            </Link>
            <Link href="/research" className="text-neutral-500 transition-colors hover:text-neutral-200">
              Full research
            </Link>
            <Link href="/legal" className="text-neutral-500 transition-colors hover:text-neutral-200">
              Legal &amp; privacy
            </Link>
          </nav>
        </div>
      </div>
    </footer>
  );
}
