"use client";

import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { AmbientBackground } from "@/components/ambient-background";
import { SalleDesAgents } from "@/components/agents/salle-des-agents";
import { fetchRecitData, valeurOuNull } from "@/lib/api";
import {
  EnAttente,
  EnEchec,
  EnTetePage,
  LienAction,
  signalEnClair,
} from "@/components/produit/commun";
import { formatPercent, tickerLabel } from "@/lib/utils";
import type { AgentsReport, Ressource } from "@/lib/types";

/**
 * AI — qui produit quoi, et surtout ce que l'IA ne peut PAS faire.
 *
 * L'idée que cette page doit rendre impossible à rater : **l'IA écrit des
 * vues chiffrées ; Black-Litterman — des mathématiques, aucune IA — écrit
 * les poids.** Un visiteur qui repart en croyant qu'un LLM choisit
 * l'allocation a tout compris de travers, et c'est l'écran qui aurait échoué.
 *
 * **Les garanties listées sont celles du CODE, pas du prompt.** Chacune
 * correspond à une borne réellement implémentée (`chief_agent`,
 * `ProviderPolicy`, `risk_guard`) et testée. La campagne d'ablation a mesuré
 * le code refuser 17 dépassements sur 155 couples — c'est ce qui distingue
 * une garantie d'une intention.
 *
 * La prose des agents (raisonnement, synthèse macro) n'est PAS affichée ici :
 * c'est une donnée historique en français, et la traduire fabriquerait une
 * citation. On montre les nombres, qui n'ont pas de langue.
 */

const GARANTIES = [
  {
    titre: "Attenuate, never amplify",
    texte:
      "The arbiter multiplies a specialist's view by λ ∈ [0,1]. It can shrink a view; it cannot amplify it, flip its sign, or exceed the specialist on its own asset. The code rejects the attempt — measured on the real campaign, it refused 17 of them.",
  },
  {
    titre: "Consistency is measured, not declared",
    texte:
      "Each agent answers the same question several times; consistency comes from the dispersion of those answers. The arbiter may lower a confidence, never raise it — certainty cannot be invented downstream.",
  },
  {
    titre: "Small views are untouchable",
    texte:
      "A specialist view under 0.5 pt cannot be modified by the arbiter. That is what keeps the stablecoin near zero by construction, without relying on a prompt to behave.",
  },
  {
    titre: "No knowledge of the future",
    texte:
      "In backtest, views must come from a model whose knowledge cutoff precedes the tested period. The rule lives in code — a violation raises an error, it does not depend on anyone remembering it.",
  },
] as const;

/**
 * Ce que l'IA fait, ce qu'elle ne fait PAS, et ce que font les mathématiques.
 *
 * **Trois colonnes, et c'est la colonne du milieu qui compte.** Un visiteur
 * qui arrive sur une page « AI » suppose que l'IA décide du portefeuille —
 * c'est le contresens que ce projet passe le plus de temps à défaire. Le dire
 * en positif seulement (« l'IA écrit des vues ») ne suffit pas : on lit ce qui
 * est écrit et on complète le reste tout seul. Il faut l'écrire en NÉGATIF, à
 * la même taille, à côté.
 *
 * ⚠️ Aucun chiffre ici, et c'est délibéré. Ce bloc décrit une ARCHITECTURE ;
 * lui faire porter une performance (« nos vues sont justes à x % ») serait à
 * la fois inventé et hors sujet — la justesse directionnelle mesurée par le
 * projet est de 47,1 %, elle est publiée sur le backtest et la recherche, pas
 * transformée en argument ici.
 */
const ROLES = [
  {
    cle: "fait",
    titre: "What the AI does",
    ton: "ia" as const,
    texte:
      "Reads market indicators and writes a structured view per asset: an expected move over 30 days, and how consistent its own repeated answers were.",
  },
  {
    cle: "pas",
    titre: "What the AI does NOT do",
    ton: "non" as const,
    texte:
      "It never chooses the portfolio. It cannot set a weight, place an order, override a risk bound, or raise its own confidence — those paths do not exist in the code.",
  },
  {
    cle: "maths",
    titre: "What the mathematics does",
    ton: "det" as const,
    texte:
      "Black-Litterman combines those views with the equilibrium already priced by the market, weighted by confidence. A deterministic guard then caps the result.",
  },
] as const;

function PartageDesRoles() {
  return (
    <section aria-labelledby="titre-roles" className="mt-14">
      <h2 id="titre-roles" className="surtitre text-neutral-600">
        Where the AI stops
      </h2>
      <div className="mt-5 grid gap-x-10 gap-y-8 md:grid-cols-3">
        {ROLES.map((r, i) => (
          <motion.div
            key={r.cle}
            initial={{ opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.45, delay: i * 0.05, ease: "easeOut" }}
            className="filet pt-5"
          >
            {/* La couleur porte la grammaire du site : violet = IA,
                blanc/gris = déterministe, rouge = ce qui est exclu. */}
            <span
              className={
                r.ton === "ia"
                  ? "font-mono text-[9.5px] uppercase tracking-[0.18em] text-quant-violet"
                  : r.ton === "non"
                    ? "font-mono text-[9.5px] uppercase tracking-[0.18em] text-quant-down"
                    : "font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-500"
              }
            >
              {r.ton === "ia" ? "AI" : r.ton === "non" ? "Excluded by design" : "Deterministic"}
            </span>
            <h3 className="mt-2.5 text-[16px] font-medium tracking-[-0.01em] text-neutral-100">
              {r.titre}
            </h3>
            <p className="mt-2.5 text-[13px] leading-relaxed text-neutral-400">
              {r.texte}
            </p>
          </motion.div>
        ))}
      </div>
      <p className="mt-5 text-[12.5px] leading-relaxed text-neutral-500">
        Nothing on this page requires a run: the split above is how the system
        is built, not what one execution happened to produce.{" "}
        <LienAction href="/ai-lab" className="text-quant-cyan">
          See the six steps in detail →
        </LienAction>
      </p>
    </section>
  );
}

function regimeEnClair(regime: string): string {
  const libelles: Record<string, string> = {
    "risk-on": "Risk-on",
    "risk-off": "Risk-off",
    neutre: "Neutral",
  };
  return libelles[regime] ?? regime;
}

export function VueAI() {
  const [agents, setAgents] = useState<Ressource<AgentsReport> | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchRecitData().then((d) => {
      if (!cancelled) setAgents(d.agents);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const rapport = agents ? valeurOuNull(agents) : null;

  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[1280px] px-5 pb-10 pt-28 sm:px-6">
        <EnTetePage
          surtitre="AI"
          titre="AI writes the views. It never touches the weights."
          intro="LLM agents produce numeric market views; Black-Litterman — mathematics, no AI in it — turns them into portfolio weights. The bounds below are enforced in code, not requested in a prompt."
        />

        {/* ───────── Le partage des rôles, en trois colonnes ─────────
            Le retour qui a fait écrire ce bloc : « pour une page appelée AI,
            "no run on record" est une mauvaise première impression ». Le
            reproche va plus loin qu'un écran vide — la page ne disait nulle
            part, en clair, où s'arrête l'IA. Ces trois colonnes tiennent SANS
            exécution : elles ne décrivent aucun résultat, seulement le partage
            des rôles, qui est vrai qu'une course ait eu lieu ou non. */}
        <PartageDesRoles />

        {/* ─────────────────── Les garanties du code ─────────────────── */}
        <section aria-labelledby="titre-garanties" className="mt-14">
          <h2 id="titre-garanties" className="surtitre text-neutral-600">
            What the code guarantees
          </h2>
          <div className="mt-5 grid gap-x-10 gap-y-8 sm:grid-cols-2">
            {GARANTIES.map((g, i) => (
              <motion.div
                key={g.titre}
                initial={{ opacity: 0, y: 12 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.45, delay: i * 0.05, ease: "easeOut" }}
                className="filet pt-5"
              >
                <h3 className="text-[16px] font-medium tracking-[-0.01em] text-neutral-100">
                  {g.titre}
                </h3>
                <p className="mt-2.5 text-[13px] leading-relaxed text-neutral-500">
                  {g.texte}
                </p>
              </motion.div>
            ))}
          </div>
        </section>

        {/* ─────────────────── La chaîne, avec ses chiffres ─────────────────── */}
        <section aria-labelledby="titre-chaine" className="mt-16">
          <h2 id="titre-chaine" className="surtitre text-neutral-600">
            The chain, on its latest run
          </h2>
          {agents === null && <EnAttente quoi="Loading the stored report" />}
          {agents !== null && !rapport && <EnEchec ressource={agents} />}
          {rapport && (
            <>
              <p className="mt-4 text-[13px] leading-relaxed text-neutral-500">
                {`Run of ${rapport.date_analyse} · ${rapport.n_appels_llm} model calls · views by ${rapport.fournisseurs?.modele_vues ?? "—"}, audits by ${rapport.fournisseurs?.modele_audit ?? "—"}.`}
              </p>

              <div className="mt-6 grid gap-x-8 gap-y-6 md:grid-cols-3">
                {/* Macro */}
                <div className="filet pt-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
                    01 · Macro agent
                  </p>
                  <p className="mt-2 text-[15px] font-medium text-neutral-100">
                    {rapport.macro ? regimeEnClair(rapport.macro.regime) : "—"}
                  </p>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-neutral-600">
                    Reads rates, flows and market breadth, and frames the
                    regime the specialists work in.
                  </p>
                </div>
                {/* Arbitre */}
                <div className="filet pt-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
                    03 · Arbiter
                  </p>
                  <p className="mt-2 text-[15px] font-medium text-neutral-100">
                    Shrinkage, bounded by code
                  </p>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-neutral-600">
                    Consolidates the five specialist views. Measured on the
                    full campaign, it attenuates (median λ 0.75) and never
                    amplifies — the code refuses anything else.
                  </p>
                </div>
                {/* Auditeurs */}
                <div className="filet pt-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
                    04 · Auditors
                  </p>
                  <p className="mt-2 text-[15px] font-medium text-neutral-100">
                    Deterministic verdict
                  </p>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-neutral-600">
                    Check weight sums, caps and view sizes. The verdict is
                    computed from the worst finding — a model cannot talk its
                    way past a critical one.
                  </p>
                </div>
              </div>

              {/* Les cinq spécialistes — les chiffres du dernier run. */}
              <p className="mt-10 font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-600">
                02 · Five asset specialists
              </p>
              <div className="mt-3 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-5">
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
                    <p className="mt-2 font-mono text-[20px] tabular-nums tracking-[-0.02em] text-neutral-100">
                      {formatPercent(a.vue_moyenne_pct / 100, 2)}
                    </p>
                    <p className="mt-1 text-[11px] leading-snug text-neutral-600">
                      {`${a.n_echantillons_reussis} samples · dispersion ${a.dispersion_pct.toFixed(2)} pts · consistency ${a.confiance.toFixed(2)}`}
                    </p>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-[11.5px] leading-relaxed text-neutral-600">
                Consistency measures the stability of repeated answers — this
                project tested whether it predicts the realised error, and the
                answer is no once view magnitude is accounted for (ρ = −0.046,
                p = 0.61). It is shown as an input of the model, not as a
                reliability score.
              </p>
              <LienAction href="/research" className="mt-5">
                How this was measured →
              </LienAction>
            </>
          )}
        </section>

        {/* ─────────────────── La démonstration en direct ─────────────────── */}
        <section aria-labelledby="titre-live" className="mt-20">
          <div className="filet pt-6">
            <h2 id="titre-live" className="surtitre text-neutral-600">
              Live demonstration — optional
            </h2>
            <p className="mesure mt-3 text-[13px] leading-relaxed text-neutral-500">
              The room below runs the real chain and shows each agent's actual
              state — an agent that fails on screen failed for real. It is an
              experimental demonstration: everything else on this site,
              including the portfolio builder, works without ever running it.
            </p>
          </div>
        </section>
        {/* Le rendu FLUX : le même journal que la salle du récit, dans la
            grammaire des écrans produit — voir la prop dans le composant. */}
        <SalleDesAgents />
      </main>
    </>
  );
}
