"use client";

import { useEffect, useState } from "react";
import { motion, useScroll, useSpring } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { ArriveeParAncre, LenisProvider } from "@/components/scroll/lenis-provider";
import { fetchAnalyses, fetchRecitData, fetchToday, messageDe, valeurOuNull } from "@/lib/api";
import { Recit } from "@/components/recit/recit";
import { BandeauDeFraicheur } from "@/components/scroll/today-scene";
import type { AnalysesData, DashboardData, Ressource, TodayState } from "@/lib/types";

/**
 * La recherche en scrollytelling — l'ancien écran d'accueil, DÉPLACÉ tel quel.
 *
 * Depuis la refonte produit (2026-08-10), `/` est une page produit courte et
 * le récit complet vit ici. Rien du récit n'a changé dans ce déplacement :
 * même chargement en deux temps, mêmes scènes, mêmes ancres — c'est ce qui
 * confine le risque de la refonte aux nouvelles pages.
 *
 * Chaque concept occupe un écran entier et reste fixe pendant qu'on le
 * traverse ; c'est le CONTENU qui évolue avec la position de défilement, pas
 * la page qui glisse sous les yeux. Aucune animation ne se joue « toute
 * seule » : toutes sont branchées sur `useScroll`, donc l'utilisateur
 * contrôle le rythme du récit.
 *
 * Le récit suit la logique du modèle, dans l'ordre :
 *   1. ce que le marché price déjà (prior d'équilibre) ;
 *   2. ce que les agents en pensent (les vues) ;
 *   3. comment Black-Litterman réconcilie les deux (les distributions) ;
 *   4. ce que ça donne en portefeuille (l'allocation) ;
 *   5. ce que ça a réellement rapporté (le backtest, sans enjoliver).
 */
export default function ScrollytellingPage() {
  // Le récit (trois fichiers JSON, millisecondes) et le marché du jour
  // (Binance + Kraken + CoinGecko, plusieurs secondes) sont DEUX états : les
  // joindre dans un même Promise.all faisait attendre toute la page pour la
  // seule ressource lente — revue P2-1. `today === null` = recalcul en cours,
  // distinct d'une Ressource en erreur : l'accueil le dit avec ces mots.
  const [socle, setSocle] = useState<Omit<DashboardData, "today"> | null>(null);
  const [today, setToday] = useState<Ressource<TodayState> | null>(null);
  const [analyses, setAnalyses] = useState<AnalysesData | null>(null);

  useEffect(() => {
    let cancelled = false;
    const remesurer = () =>
      // La page vient de grandir (une scène s'est montée). `useScroll` a mis
      // en cache la position de chaque scène : sans remesure, celles qui sont
      // désormais plus bas répondent aux mauvaises bornes de défilement.
      requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));

    void fetchRecitData().then((fresh) => {
      if (cancelled) return;
      setSocle(fresh);
      remesurer();
    });

    // `today` part EN MÊME TEMPS mais n'est attendu par personne : sa scène
    // apparaît quand il arrive. Les analyses s'enchaînent APRÈS lui, même
    // raison qu'avant : `/api/risk` recalcule sur l'instantané de marché que
    // `/api/today` met en cache — lancées ensemble, les deux routes manquent
    // le cache et paient chacune leur aller-retour réseau.
    void fetchToday().then((etat) => {
      if (cancelled) return;
      setToday(etat);
      remesurer();
      void fetchAnalyses().then((a) => {
        if (cancelled) return;
        setAnalyses(a);
        remesurer();
      });
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const data: DashboardData | null = socle ? { ...socle, today } : null;
  const report = data ? valeurOuNull(data.agents) : null;
  const diag = report?.bl_diagnostics ?? null;
  const todayValeur = today ? valeurOuNull(today) : null;

  if (!data) return <BootScreen />;
  // Le message vient du serveur quand il y en a un : `_COMMANDE_POUR` porte la
  // commande exacte à lancer, et la remplacer ici par une phrase générique
  // obligerait l'utilisateur à aller la chercher dans le dépôt.
  if (!report || !diag)
    return <SetupScreen hasReport={Boolean(report)} message={messageDe(data.agents)} />;

  return (
    <LenisProvider>
      <AmbientBackground />
      <ProgressRail />
      {/* `jalon` : les scènes d'analyses n'existent qu'après leur arrivée —
          un lien profond vers `#frais` ne désigne rien avant. */}
      <ArriveeParAncre jalon={analyses} />
      <BandeauDeFraicheur today={todayValeur} />
      <Recit data={data} analyses={analyses} report={report} diag={diag} />
    </LenisProvider>
  );
}

/* ───────────────────────── Éléments d'habillage ───────────────────────── */

/** Barre de progression du récit, épinglée en haut. */
function ProgressRail() {
  const { scrollYProgress } = useScroll();
  // Le ressort évite le tremblement du trait quand le défilement est saccadé
  // (molette crantée, trackpad nerveux).
  const scaleX = useSpring(scrollYProgress, { stiffness: 120, damping: 28, mass: 0.4 });

  return (
    <motion.div
      style={{ scaleX }}
      className="fixed inset-x-0 top-0 z-50 h-[2px] origin-left bg-gradient-to-r from-quant-cyan via-quant-cyan to-quant-violet"
    />
  );
}


function BootScreen() {
  return (
    <>
      <AmbientBackground />
      <div className="flex h-screen items-center justify-center">
        <motion.div
          animate={{ opacity: [0.25, 1, 0.25] }}
          transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }}
          className="font-mono text-[11px] uppercase tracking-[0.3em] text-neutral-500"
        >
          loading
        </motion.div>
      </div>
    </>
  );
}

/**
 * L'écran quand il manque de quoi raconter.
 *
 * `message` vient du serveur, et il est affiché tel quel quand il existe :
 * l'API sait distinguer « le fichier n'a pas encore été produit » de « je
 * suis injoignable », et cette distinction se perd si l'interface la
 * remplace par sa propre supposition.
 */
function SetupScreen({
  hasReport,
  message,
}: {
  hasReport: boolean;
  message: string | null;
}) {
  return (
    <>
      <AmbientBackground />
      <div className="flex h-screen flex-col items-center justify-center px-6 text-center">
        <h2 className="text-[22px] font-semibold text-neutral-200">
          {hasReport ? "Black-Litterman diagnostics missing" : "No agents data"}
        </h2>
        <p className="mt-3 max-w-md text-[14px] leading-relaxed text-neutral-500">
          {hasReport
            ? "The report exists but carries no prior / posterior diagnostics. They recompute without spending a single model call."
            : (message ??
              "No AI analysis has been produced yet. Run the agent chain from the live agents page, then reload.")}
        </p>
      </div>
    </>
  );
}

