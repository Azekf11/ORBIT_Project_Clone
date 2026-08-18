"use client";

import { motion } from "motion/react";
import { tickerColor } from "@/lib/utils";
import { cn } from "@/lib/utils";
import type { AgentEnDirect } from "./types";

/**
 * La chaîne en direct, rendue en FLUX abstrait — l'autre visage de la salle.
 *
 * **Pourquoi deux rendus pour un même journal.** La scène en volume
 * (`scene-agents.tsx`) montre la TOPOLOGIE : qui parle à qui, où l'on en est
 * dans le graphe. Elle vit dans le récit, où l'on regarde la chaîne
 * travailler. Ce composant répond à l'autre question — ce que chaque étage
 * PRODUIT — en liste ordonnée, dans la grammaire des écrans produit : filets,
 * monospace, étiquette AI/déterministe, la même que `/ai-lab`. C'est voulu :
 * l'explication et le direct doivent se répondre.
 *
 * **La règle de la salle s'applique à l'identique : rien ne s'affiche qui ne
 * soit lu dans le journal.** Les états viennent de `agents_run_progress.json`,
 * les vues chiffrées sont `vue_pct`/`dispersion_pct` réellement produites, un
 * échec montre le message d'erreur réel. Aucune donnée n'est inventée pour
 * faire vivant — c'est précisément ce que ce module remplace : une animation
 * qui tournerait toute seule serait une illusion.
 *
 * **Ce composant ne POSSÈDE aucune donnée.** Le sondage, le contrat de démo,
 * le bouton de lancement restent dans `salle-des-agents.tsx` — deux copies de
 * la couche de données divergeraient, et c'est le mode de panne que le dépôt
 * traque partout. Ici : des props, un rendu, rien d'autre.
 */

/** Les six étages de la chaîne — les MÊMES regroupements que `/ai-lab`, qui
 *  suivent l'ordre d'arêtes de `agents/graph.py`. `roles` fait le lien avec
 *  les identifiants du journal (`run_agents.py` les déclare). */
const ETAGES: {
  cle: string;
  titre: string;
  nature: "AI" | "Deterministic";
  roles: readonly string[];
  /** Ce que l'étage PRODUIT, dit en une phrase quand il a rendu. */
  produit: string;
}[] = [
  {
    cle: "donnees",
    titre: "Data collection",
    nature: "Deterministic",
    roles: ["donnees"],
    produit: "Real prices, capitalisations and rates — no model call.",
  },
  {
    cle: "macro",
    titre: "Macro agent",
    nature: "AI",
    roles: ["macro"],
    produit: "One shared macro context, so all five specialists see the same world.",
  },
  {
    cle: "specialistes",
    titre: "Asset agents",
    nature: "AI",
    roles: ["specialiste"],
    produit: "One numeric 30-day view per asset, with its measured consistency.",
  },
  {
    cle: "arbitre",
    titre: "Chief agent",
    nature: "AI",
    roles: ["arbitre"],
    produit: "The five views consolidated — it may attenuate, never amplify.",
  },
  {
    cle: "maths",
    titre: "Black-Litterman",
    nature: "Deterministic",
    roles: ["maths"],
    produit: "Portfolio weights, from the views and the market equilibrium.",
  },
  {
    cle: "auditeurs",
    titre: "Reviewers",
    nature: "Deterministic",
    roles: ["auditeur"],
    produit: "Three independent checks on data, arithmetic and results.",
  },
];

type EtatEtage = "en_attente" | "en_cours" | "termine" | "echec" | "non_atteint";

/**
 * L'état d'un étage se déduit de SES agents — jamais d'une horloge.
 *
 * ⚠️ **`en_cours` prime sur `echec`, et l'ordre a été trouvé par le parcours
 * simulé, pas par la relecture.** Un spécialiste tombé pendant que deux
 * autres travaillent encore marquait tout l'étage « failed » — un verdict
 * prononcé avant la fin de l'audience. L'étage n'est en échec que quand plus
 * rien n'y tourne ; l'agent tombé, lui, porte déjà son message en rouge.
 */
function etatDeLEtage(agents: AgentEnDirect[]): EtatEtage {
  if (agents.length === 0) return "non_atteint";
  if (agents.some((a) => a.etat === "en_cours")) return "en_cours";
  if (agents.some((a) => a.etat === "echec")) return "echec";
  if (agents.every((a) => a.etat === "termine")) return "termine";
  if (agents.every((a) => a.etat === "non_atteint")) return "non_atteint";
  return "en_attente";
}

const LIBELLE_ETAT: Record<EtatEtage, string> = {
  en_attente: "waiting",
  en_cours: "working",
  termine: "delivered",
  echec: "failed",
  non_atteint: "not reached",
};

/** La vue d'un spécialiste, format court : « BTC +2.1% ±0.4 ». */
function vueCourte(a: AgentEnDirect): string | null {
  if (a.vue_pct === null) return null;
  const signe = a.vue_pct >= 0 ? "+" : "−";
  const vue = `${signe}${Math.abs(a.vue_pct).toFixed(1)}%`;
  return a.dispersion_pct !== null
    ? `${vue} ±${Math.abs(a.dispersion_pct).toFixed(2)}`
    : vue;
}

/**
 * `apercu` : le rendu AVANT toute exécution.
 *
 * Sans lui, `/ai` vierge affichait « No run on record » et trois lignes — un
 * écran d'accueil maigre pour l'onglet « Live demo », et surtout un écran qui
 * n'explique RIEN à qui hésite à dépenser un lancement. L'aperçu montre les
 * six étages avec leur phrase, à l'état « ready » : le visiteur sait ce que
 * le bouton va déclencher AVANT de le presser. Aucune donnée n'est simulée —
 * il n'y a ni statut ni valeur, seulement la structure, qui est celle de
 * `agents/graph.py`.
 */
export function FluxDeLaChaine({
  agents,
  apercu = false,
}: {
  agents: AgentEnDirect[];
  apercu?: boolean;
}) {
  const parRole = (roles: readonly string[]) =>
    agents.filter((a) => roles.includes(a.role));

  return (
    <div className="filet mt-6 pt-6">
      <ol>
        {ETAGES.map((e, i) => {
          const siens = parRole(e.roles);
          const etat = etatDeLEtage(siens);
          const actif = etat === "en_cours";
          const pret = apercu && etat === "non_atteint";
          return (
            <li key={e.cle} className="grid grid-cols-[auto_1fr] gap-x-5 sm:gap-x-7">
              {/* Le nœud et son lien vers l'étage suivant. */}
              <div className="flex flex-col items-center">
                <div
                  className={cn(
                    "flex h-9 w-9 shrink-0 items-center justify-center border font-mono text-[10px] tabular-nums transition-colors",
                    etat === "termine" && "border-quant-cyan/50 text-quant-cyan",
                    etat === "en_cours" && "border-quant-cyan text-quant-cyan",
                    etat === "echec" && "border-quant-down/60 text-quant-down",
                    (etat === "en_attente" || etat === "non_atteint") &&
                      (pret ? "border-white/30 text-neutral-300" : "border-white/15 text-neutral-600"),
                  )}
                >
                  {etat === "termine" ? "✓" : etat === "echec" ? "✕" : `0${i + 1}`}
                </div>
                {i < ETAGES.length - 1 && (
                  <div className="relative my-1 w-[1px] flex-1 bg-white/10">
                    {/* Le flux ne circule que quand l'étage TRAVAILLE — la
                        même règle que les paquets de la salle : aucun paquet
                        ne part d'un agent qui n'a rien produit. */}
                    {actif && (
                      <motion.span
                        aria-hidden
                        className="absolute left-1/2 h-5 w-[1px] -translate-x-1/2 bg-gradient-to-b from-transparent via-quant-cyan to-transparent"
                        animate={{ top: ["-8%", "104%"] }}
                        transition={{ duration: 1.4, repeat: Infinity, ease: "linear" }}
                      />
                    )}
                  </div>
                )}
              </div>

              <div className={cn("pb-7", i === ETAGES.length - 1 && "pb-2")}>
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <h3
                    className={cn(
                      "text-[15px] font-medium tracking-[-0.005em]",
                      etat === "non_atteint" && !pret ? "text-neutral-600" : "text-neutral-100",
                    )}
                  >
                    {e.titre}
                  </h3>
                  <span
                    className={cn(
                      "border px-1.5 py-0.5 font-mono text-[8.5px] uppercase tracking-[0.14em]",
                      e.nature === "AI"
                        ? "border-quant-cyan/40 text-quant-cyan"
                        : "border-white/20 text-neutral-400",
                    )}
                  >
                    {e.nature}
                  </span>
                  <span
                    className={cn(
                      "font-mono text-[10px] uppercase tracking-[0.14em]",
                      etat === "en_cours" && "text-quant-cyan",
                      etat === "termine" && "text-neutral-400",
                      etat === "echec" && "text-quant-down",
                      (etat === "en_attente" || etat === "non_atteint") && "text-neutral-600",
                    )}
                  >
                    {actif && (
                      <motion.span
                        aria-hidden
                        className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-quant-cyan align-middle"
                        animate={{ opacity: [0.3, 1, 0.3] }}
                        transition={{ duration: 1.2, repeat: Infinity }}
                      />
                    )}
                    {pret ? "ready" : LIBELLE_ETAT[etat]}
                  </span>
                </div>

                {/* Ce que l'étage a PRODUIT — la phrase générique quand il a
                    rendu, le détail réel du journal quand il existe. Un étage
                    fini qui ne dirait que « completed » n'apprendrait rien. */}
                {(etat === "termine" || pret) && (
                  <p className="mt-1.5 text-[12.5px] leading-relaxed text-neutral-500">
                    {e.produit}
                  </p>
                )}

                {/* Les agents de l'étage, avec leur sortie RÉELLE. */}
                {siens.length > 1 || e.cle === "specialistes" ? (
                  <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1.5">
                    {siens.map((a) => {
                      const vue = vueCourte(a);
                      return (
                        <span
                          key={a.nom}
                          className="flex items-center gap-1.5 font-mono text-[10.5px] tabular-nums"
                        >
                          <span
                            aria-hidden
                            className={cn(
                              "h-1.5 w-1.5 rounded-full",
                              a.etat === "en_cours" && "animate-pulse",
                            )}
                            style={{
                              background:
                                a.etat === "echec"
                                  ? "#ff453a"
                                  : a.etat === "termine"
                                    ? a.role === "specialiste"
                                      ? tickerColor(a.nom)
                                      : "#30d158"
                                    : "rgba(255,255,255,0.25)",
                            }}
                          />
                          <span
                            className={
                              a.etat === "non_atteint" ? "text-neutral-700" : "text-neutral-400"
                            }
                          >
                            {a.libelle}
                          </span>
                          {vue && a.etat === "termine" && (
                            <span className="text-neutral-200">{vue}</span>
                          )}
                          {a.etat === "echec" && (
                            <span className="text-quant-down/80">
                              {(a.message ?? "failed").slice(0, 40)}
                            </span>
                          )}
                        </span>
                      );
                    })}
                  </div>
                ) : (
                  siens[0] &&
                  (siens[0].etat === "echec" ? (
                    <p className="mt-1.5 font-mono text-[11px] text-quant-down/80">
                      {(siens[0].message ?? "failed").slice(0, 90)}
                    </p>
                  ) : siens[0].detail && siens[0].etat !== "non_atteint" ? (
                    <p className="mt-1.5 font-mono text-[11px] text-neutral-500">
                      {siens[0].detail.slice(0, 90)}
                    </p>
                  ) : null)
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
