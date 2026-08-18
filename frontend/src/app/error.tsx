"use client";

import { useEffect } from "react";

/**
 * Le filet de dernier recours du site.
 *
 * **Pourquoi ce fichier existe, et ce qu'il ne doit PAS devenir.**
 *
 * Sans lui, une seule exception dans un composant client remplace la PAGE
 * ENTIÈRE par l'écran générique de Next — fond blanc, « This page couldn't
 * load », aucune trace de ce qu'on regardait. C'est arrivé pour de vrai :
 * l'atelier de recommandation lisait `risque.pertes_de_queue["95"]` sur un
 * rapport de risque légitimement dégradé, et tout le récit disparaissait avec
 * lui — le backtest, les scènes, la salle des agents, quinze écrans qui
 * n'avaient rien à voir.
 *
 * Ce composant n'est pas une excuse pour laisser passer des bugs : la vraie
 * correction est toujours la garde à l'endroit du défaut, et c'est ce qui a
 * été fait. Il est là pour la classe de pannes qu'on n'a pas prévue, et il
 * doit rester **honnête** :
 *
 *  - il montre le message réel, pas une phrase rassurante. Un « oups, une
 *    erreur est survenue » sur un site dont l'argument est la rigueur serait
 *    contradictoire avec tout le reste ;
 *  - il propose de réessayer, parce que la moitié des pannes ici sont une
 *    API arrêtée ou un réseau coupé, pas un bug ;
 *  - il garde la charte du site. Un écran d'erreur en fond blanc au milieu
 *    d'un site en vrai noir donne l'impression que la page a été remplacée
 *    par autre chose — ce qui est précisément le sentiment à éviter.
 */
export default function ErreurGlobale({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // La console reste la source de vérité pour le développeur : le message
    // à l'écran est volontairement court, la trace complète est ici.
    console.error("[site] exception non rattrapée :", error);
  }, [error]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-black px-6">
      <div className="w-full max-w-xl">
        <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-neutral-600">
          Part of this site failed
        </p>
        <h1 className="mt-6 text-[28px] leading-[1.15] tracking-[-0.03em] text-white">
          The narrative could not render all the way through.
        </h1>
        <p className="mt-6 text-[14px] leading-relaxed text-neutral-400">
          This is a defect of the site, not of the results. The data is exactly
          what it was — nothing has been computed wrongly.
        </p>
        <p className="mt-6 whitespace-pre-line break-words font-mono text-[11.5px] leading-relaxed text-quant-down/80">
          {error.message || "Error with no message."}
          {error.digest ? `\n(digest ${error.digest})` : ""}
        </p>
        <div className="mt-9 flex gap-8">
          <button
            type="button"
            onClick={reset}
            className="font-mono text-[12px] uppercase tracking-[0.2em] text-quant-cyan transition-opacity hover:opacity-70"
          >
            → try again
          </button>
          <a
            href="/"
            className="font-mono text-[12px] uppercase tracking-[0.2em] text-neutral-600 transition-colors hover:text-neutral-400"
          >
            reload the page
          </a>
        </div>
        <p className="mt-12 text-[12px] leading-relaxed text-neutral-600">
          If this keeps happening, the analysis service may be starting up.
          Reloading in a few seconds usually resolves it.
        </p>
      </div>
    </div>
  );
}
