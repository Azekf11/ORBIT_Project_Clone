"use client";

/**
 * La recherche globale — ⌘K / Ctrl+K, et un bouton pour les doigts.
 *
 * Elle cherche ce que le produit CONTIENT : les pages, les cinq actifs, les
 * neuf stratégies, le glossaire — et, connecté, les portefeuilles sauvegardés
 * (chargés par PostgREST avec le jeton de l'utilisateur : RLS arbitre, comme
 * partout). Rien n'est décoratif : chaque résultat mène quelque part.
 *
 * Le clavier est complet — ↑↓ choisit, Entrée ouvre, Échap ferme — et la
 * sélection SUIT le survol pour qu'il n'y ait jamais deux « résultats
 * actifs » en même temps. Sur `/research`, la palette ne se monte pas : le
 * récit garde son immersion, même règle que la navigation et l'assistant.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useRouter, usePathname } from "next/navigation";

import { useIdentifiant } from "@/components/compte/session";
import { chargerPortefeuilles } from "@/components/compte/historique";
import { INDEX_STATIQUE, chercher, type Resultat } from "@/lib/recherche";
import { cn } from "@/lib/utils";

export function PaletteRecherche() {
  const routeur = useRouter();
  const pathname = usePathname();
  const identifiant = useIdentifiant();
  const [ouverte, setOuverte] = useState(false);
  const [question, setQuestion] = useState("");
  const [selection, setSelection] = useState(0);
  const [sauvegardes, setSauvegardes] = useState<Resultat[]>([]);
  const champ = useRef<HTMLInputElement | null>(null);

  /** Le déclencheur qui avait le focus à l'ouverture — pour le lui rendre. */
  const declencheur = useRef<HTMLElement | null>(null);

  /**
   * ⌘K partout, et **Échap sur `window`**.
   *
   * ⚠️ Échap n'était traité que par le `onKeyDown` du CHAMP. Or les résultats
   * sont de vrais `<button>` : une tabulation dépose le focus dessus, et à
   * partir de là la touche que tout le monde essaie en premier ne répondait
   * plus. Mesuré au navigateur avec témoin — le MÊME événement `Escape`
   * ferme depuis le champ et ne fait rien depuis une option.
   *
   * Les trois autres panneaux du produit (`dock-assistant`, les infobulles,
   * les raccourcis) attachaient déjà Échap à `window` sous garde d'ouverture ;
   * la palette, seul dialogue plein écran, était l'exception — donc le seul
   * endroit sans issue fiable au clavier.
   */
  useEffect(() => {
    const surTouche = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOuverte((v) => !v);
      } else if (e.key === "Escape" && ouverte) {
        setOuverte(false);
      }
    };
    window.addEventListener("keydown", surTouche);
    return () => window.removeEventListener("keydown", surTouche);
  }, [ouverte]);

  /**
   * Le focus revient d'où il vient.
   *
   * Sans cela il retombe sur `<body>` : la tabulation suivante repart du
   * logo, et il faut retraverser toute la barre pour revenir où l'on était.
   * C'est ce qui distingue un dialogue d'une interruption.
   */
  useEffect(() => {
    if (ouverte) {
      declencheur.current = document.activeElement as HTMLElement | null;
      return;
    }
    const precedent = declencheur.current;
    declencheur.current = null;
    // Refocaliser à la FERMETURE seulement, et jamais si l'élément a quitté
    // le document — c'est le cas quand la fermeture vient d'une navigation.
    if (precedent && document.contains(precedent)) precedent.focus();
  }, [ouverte]);

  // Les portefeuilles de l'utilisateur, chargés à L'OUVERTURE — pas au
  // montage : la palette vit sur toutes les pages, et interroger la base à
  // chaque navigation pour un panneau fermé serait du trafic pour rien.
  useEffect(() => {
    if (!ouverte || !identifiant) {
      if (!identifiant) setSauvegardes([]);
      return;
    }
    let vivant = true;
    void chargerPortefeuilles()
      .then((liste) => {
        if (!vivant) return;
        setSauvegardes(
          (liste ?? []).map((p) => ({
            groupe: "Your portfolios" as const,
            titre: p.name,
            detail: `${p.portfolio_versions.length} version(s) — open your account history`,
            href: "/account",
            texte: "saved portfolio history",
          })),
        );
      })
      .catch(() => {
        // Une panne ici ne casse pas la recherche : il manque juste un groupe.
        if (vivant) setSauvegardes([]);
      });
    return () => {
      vivant = false;
    };
  }, [ouverte, identifiant]);

  useEffect(() => {
    if (ouverte) {
      champ.current?.focus();
      setQuestion("");
      setSelection(0);
    }
  }, [ouverte]);

  const resultats = useMemo(
    () => chercher([...INDEX_STATIQUE, ...sauvegardes], question),
    [question, sauvegardes],
  );

  // La sélection ne peut jamais pointer HORS de la liste — dérivée, pas
  // synchronisée : le même piège que le curseur du backtest, résolu pareil.
  const active = Math.min(selection, Math.max(0, resultats.length - 1));

  const ouvrir = useCallback(
    (r: Resultat) => {
      setOuverte(false);
      routeur.push(r.href);
    },
    [routeur],
  );

  if (pathname === "/research") return null;

  return (
    <>
      {/* Le déclencheur pour la souris et le doigt — la barre l'affiche. */}
      <button
        type="button"
        onClick={() => setOuverte(true)}
        aria-label="Search ORBIT (Cmd+K)"
        // ⚠️ `min-w-11` : sous `sm` le contenu se réduit au seul glyphe « ⌕ »,
        // soit une cible de 8 px de LARGE — la hauteur était au plancher, la
        // largeur ne l'était pas. Le geste principal de la recherche sur
        // téléphone demandait donc de viser au pixel près.
        className="flex min-h-11 min-w-11 items-center justify-center font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-500 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
      >
        <span className="hidden sm:inline">search</span>
        <span className="ml-1.5 hidden rounded border border-white/15 px-1.5 py-0.5 text-[9px] text-neutral-600 sm:inline">
          ⌘K
        </span>
        <span className="sm:hidden">⌕</span>
      </button>

      {ouverte && (
        <div
          className="fixed inset-0 z-[60] flex items-start justify-center bg-black/70 px-4 pt-[12vh] backdrop-blur-sm"
          onClick={() => setOuverte(false)}
        >
          <div
            role="dialog"
            // ⚠️ `aria-modal` manquait : mesuré, 15 éléments focalisables
            // restaient joignables DERRIÈRE le voile. Un lecteur d'écran
            // continuait donc d'explorer une page recouverte, sans rien pour
            // le lui dire.
            aria-modal="true"
            aria-label="Search"
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-[560px] border border-white/[0.12] bg-black/95 shadow-2xl backdrop-blur-xl sm:rounded-lg"
          >
            <input
              ref={champ}
              type="text"
              role="combobox"
              aria-expanded={resultats.length > 0}
              aria-controls="resultats-recherche"
              aria-activedescendant={
                resultats.length ? `resultat-${active}` : undefined
              }
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value);
                setSelection(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") setOuverte(false);
                else if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setSelection(Math.min(active + 1, resultats.length - 1));
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setSelection(Math.max(active - 1, 0));
                } else if (e.key === "Enter" && resultats[active]) {
                  ouvrir(resultats[active]);
                }
              }}
              placeholder="Search pages, assets, strategies, your portfolios…"
              className="filet-bas w-full bg-transparent px-5 py-4 text-[15px] text-white outline-none placeholder:text-neutral-600"
            />

            <div
              id="resultats-recherche"
              role="listbox"
              className="max-h-[50vh] overflow-y-auto px-2 py-2"
            >
              {question.trim() === "" ? (
                <p className="px-3 py-6 text-[12.5px] leading-relaxed text-neutral-600">
                  Type to search. Try an asset (“BTC”), a strategy (“risk
                  parity”), a word (“drawdown”), or a page.
                </p>
              ) : resultats.length === 0 ? (
                <p className="px-3 py-6 text-[12.5px] leading-relaxed text-neutral-500">
                  {`Nothing matches “${question.trim()}”. The search covers pages, assets, strategies, the glossary and your saved portfolios.`}
                </p>
              ) : (
                resultats.map((r, i) => (
                  <button
                    key={`${r.groupe}-${r.titre}`}
                    id={`resultat-${i}`}
                    role="option"
                    aria-selected={i === active}
                    type="button"
                    onClick={() => ouvrir(r)}
                    onMouseMove={() => setSelection(i)}
                    className={cn(
                      "flex w-full items-baseline justify-between gap-4 rounded px-3 py-2.5 text-left transition-colors",
                      i === active ? "bg-white/[0.07]" : "hover:bg-white/[0.04]",
                    )}
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-[13.5px] text-white">
                        {r.titre}
                      </span>
                      <span className="block truncate text-[11.5px] text-neutral-500">
                        {r.detail}
                      </span>
                    </span>
                    <span className="shrink-0 font-mono text-[9.5px] uppercase tracking-[0.14em] text-neutral-600">
                      {r.groupe}
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
