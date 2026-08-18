"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { motion } from "motion/react";
import { cn } from "@/lib/utils";
import { GLOSSAIRE, IMPORTANCE, type CleGlossaire } from "@/lib/glossaire";

/**
 * ============================================================================
 * LES PRIMITIVES D'INTERFACE DU PROJET
 * ============================================================================
 *
 * **Pourquoi ce fichier existe, et ce qu'il empêche.**
 *
 * Le site a maintenant une identité visuelle : vrai noir, pas de boîte,
 * typographie dominante, couleur réservée à la donnée. C'est fragile. Importer
 * une bibliothèque de composants — n'importe laquelle — apporterait avec elle
 * ses propres rayons de bordure, ses ombres, ses transitions et ses gris. Deux
 * bibliothèques, et l'utilisateur voit un assemblage : c'est exactement le
 * défaut que la refonte de direction visuelle avait supprimé.
 *
 * La règle qu'on se donne : **une bibliothèque externe est de la matière
 * première, jamais un design system.** On lui prend une mécanique
 * d'interaction — comment un curseur suit le doigt, comment une infobulle se
 * place — et on la réécrit avec les jetons d'ici. L'utilisateur ne doit
 * jamais pouvoir deviner que deux composants viennent de deux sources.
 *
 * ## Les jetons, et pourquoi ce ne sont pas ceux d'ailleurs
 *
 * | Jeton | Valeur | Pourquoi |
 * |---|---|---|
 * | rayon | **0** partout, sauf pastilles rondes | « pas de boîte » : ce qui sépare est un filet ou du vide |
 * | séparation | filet d'1 px à `rgb(255 255 255 / .09)` | un cadre enferme, un filet distingue |
 * | encre | `#f5f5f7` / `#86868b` / `#48484a` | trois niveaux, pas dix |
 * | accent | `--color-quant-cyan` | UN seul, et jamais sur une surface pleine |
 * | chiffres | `font-mono` + `tabular-nums` | des colonnes de chiffres doivent s'aligner |
 * | mouvement | 140–220 ms, `ease-out` | assez pour être vu, pas assez pour être attendu |
 *
 * Aucun composant ici ne porte de fond coloré plein : sur du vrai noir, un
 * bouton bleu plein attire l'œil plus fort que le chiffre à 42 px qu'il est
 * censé accompagner.
 *
 * ## Accessibilité — le minimum non négociable
 *
 * Chaque contrôle est atteignable au clavier, porte un rôle correct et un
 * `aria-label` quand son libellé visible ne suffit pas. Ce n'est pas de la
 * conformité pour la conformité : un curseur qu'on ne peut pas déplacer aux
 * flèches est inutilisable pour régler une valeur au point près, et c'est
 * précisément ce qu'on demande ici.
 */

/* ─────────────────────────────── Bouton ─────────────────────────────── */

/**
 * Trois tons, et aucun n'a de fond plein.
 *
 * `principal` porte l'accent en TEXTE avec une flèche : sur du noir, c'est
 * suffisant pour être l'action évidente, et ça ne concurrence pas les
 * chiffres. `discret` est un lien d'action. `danger` sert aux actions qu'on
 * regrette — il n'y en a aucune dans ce projet, qui n'exécute rien, mais le
 * ton existe pour que personne n'improvise un rouge ailleurs.
 */
export function Button({
  children,
  onClick,
  disabled = false,
  ton = "principal",
  type = "button",
  className,
  "aria-label": ariaLabel,
}: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  ton?: "principal" | "discret" | "danger";
  type?: "button" | "submit";
  className?: string;
  "aria-label"?: string;
}) {
  const tons = {
    principal: "text-quant-cyan hover:opacity-70",
    discret: "text-neutral-500 hover:text-neutral-300",
    danger: "text-quant-down hover:opacity-70",
  };

  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      aria-label={ariaLabel}
      className={cn(
        "font-mono text-[12px] uppercase tracking-[0.2em] transition-[opacity,color]",
        "duration-150 ease-out focus-visible:outline-none focus-visible:ring-1",
        "focus-visible:ring-quant-cyan/60 focus-visible:ring-offset-2 focus-visible:ring-offset-black",
        "disabled:cursor-not-allowed disabled:opacity-35",
        tons[ton],
        className,
      )}
    >
      {children}
    </button>
  );
}

/* ──────────────────────────── Saisie de montant ─────────────────────────── */

/**
 * Un montant se compose en GRAND, comme un chiffre-vedette — pas dans un
 * champ encadré qui le ferait ressembler à un formulaire administratif.
 *
 * ⚠️ **La règle a changé avec la langue du site, et l'ignorer aurait produit
 * un montant faux en silence.** La version précédente appliquait les
 * conventions françaises — `.replace(",", ".")`, donc virgule décimale. Sur
 * une page anglaise, un visiteur qui tape `5,000` veut cinq mille ; cette
 * règle lui aurait calculé une répartition de **5 €**, sans erreur nulle
 * part, sur le seul écran du projet qui sort un montant en euros.
 *
 * La règle anglaise retenue, et ce qu'elle REFUSE plutôt que de deviner :
 *
 *   - les espaces (insécables et fines comprises) sont retirés — ils ne sont
 *     jamais qu'un séparateur de milliers ;
 *   - `1,234` et `1,234,567.89` : virgules en séparateur de MILLIERS, forme
 *     anglaise standard, acceptées et nettoyées ;
 *   - toute autre virgule — `2500,50`, `1,23` — rend `null`. C'est une saisie
 *     française sur une page anglaise, donc ambiguë : 2 500,50 ou 250 050 ?
 *     Le champ se marque invalide et le bouton se désactive. **Refuser
 *     visiblement vaut mieux que trancher à la place de l'utilisateur**, et
 *     c'est la même position que `strict_mode` côté Python.
 *
 * `analyserMontant` est exporté : le composant qui reçoit la valeur doit
 * pouvoir la relire avec exactement la même règle.
 */
export function analyserMontant(saisie: string): number | null {
  const sansEspaces = saisie.replace(/[\s  ]/g, "");
  if (sansEspaces === "") return null;
  // Groupes anglais bien formés : on les retire. La forme est vérifiée en
  // ENTIER — `1,23` ne doit pas passer pour `123`.
  const nettoye = /^\d{1,3}(,\d{3})+(\.\d+)?$/.test(sansEspaces)
    ? sansEspaces.replace(/,/g, "")
    : sansEspaces;
  if (nettoye.includes(",")) return null;
  const valeur = Number(nettoye);
  return Number.isFinite(valeur) ? valeur : null;
}


export function NumberInput({
  value,
  onChange,
  onSubmit,
  libelle,
  suffixe,
  placeholder,
  invalide = false,
  erreur = null,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit?: () => void;
  libelle: string;
  suffixe?: string;
  placeholder?: string;
  invalide?: boolean;
  /**
   * CE QUI ne va pas, en toutes lettres.
   *
   * `invalide` colore le champ ; il n'explique pas. Une bordure rouge sans
   * phrase laisse chercher la faute, et sur le seul écran du projet qui sort
   * un montant en euros c'est le pire endroit pour deviner. La place du
   * message est RÉSERVÉE (`min-h`) même vide : sans ça, le formulaire saute
   * d'une ligne à chaque frappe qui bascule la validité.
   */
  erreur?: string | null;
}) {
  const id = useId();
  const idErreur = `${id}-erreur`;
  return (
    <div className="filet pt-5">
      <label
        htmlFor={id}
        className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600"
      >
        {libelle}
      </label>
      <div className="mt-3 flex items-baseline gap-3">
        <input
          id={id}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            // `onSubmit` absent = envoi refusé pour cette saisie. La touche
            // Entrée et le bouton doivent se comporter PAREIL : deux chemins
            // d'envoi qui divergent sur la même valeur, c'est le mauvais
            // contrat qu'on corrige ici.
            if (e.key === "Enter" && onSubmit) onSubmit();
          }}
          inputMode="decimal"
          placeholder={placeholder}
          aria-invalid={invalide}
          aria-describedby={erreur ? idErreur : undefined}
          className={cn(
            "w-full min-w-0 border-0 bg-transparent p-0 font-mono text-[34px] tabular-nums",
            "tracking-[-0.03em] outline-none placeholder:text-neutral-700",
            "focus-visible:outline-none",
            invalide ? "text-quant-down" : "text-white",
          )}
        />
        {suffixe && (
          <span className="shrink-0 font-mono text-[20px] text-neutral-600">{suffixe}</span>
        )}
      </div>
      <p
        id={idErreur}
        role="alert"
        className="mt-2 min-h-[15px] text-[11.5px] leading-none text-quant-down"
      >
        {erreur ?? ""}
      </p>
    </div>
  );
}

/* ────────────────────────────── Curseur ─────────────────────────────── */

/**
 * Un curseur en filet, pas en rail arrondi.
 *
 * L'implémentation s'appuie sur un `<input type="range">` natif rendu
 * invisible mais toujours présent : c'est lui qui apporte le clavier, le
 * tactile et la sémantique ARIA, gratuitement et correctement. On ne dessine
 * que la piste et la poignée. Réécrire ce comportement à la main — écouteurs
 * de pointeur, calcul de position, gestion des flèches — est le piège
 * classique : ça marche à la souris et ça devient inutilisable au clavier.
 */
export function Slider({
  value,
  onChange,
  min = 0,
  max = 100,
  step = 1,
  libelle,
  extremites,
  valeurAffichee,
}: {
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
  libelle: string;
  /** Les deux bouts de l'échelle, en toutes lettres. */
  extremites?: [string, string];
  valeurAffichee?: string;
}) {
  const id = useId();
  const part = max === min ? 0 : (value - min) / (max - min);

  return (
    <div className="filet pt-5">
      <div className="flex items-baseline justify-between gap-4">
        <label
          htmlFor={id}
          className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600"
        >
          {libelle}
        </label>
        {valeurAffichee && (
          <span className="font-mono text-[13px] tabular-nums text-white">
            {valeurAffichee}
          </span>
        )}
      </div>

      <div className="relative mt-6 h-4">
        {/* Piste. Un filet, pas une gouttière : la partie parcourue est
            simplement plus claire. */}
        <div className="absolute inset-x-0 top-1/2 h-[1px] -translate-y-1/2 bg-white/12" />
        <div
          className="absolute left-0 top-1/2 h-[1px] -translate-y-1/2 bg-quant-cyan/70"
          style={{ width: `${part * 100}%` }}
        />
        {/* Poignée. Le seul rond du système : une poignée carrée ne se
            distingue pas d'une graduation. */}
        <div
          className="pointer-events-none absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white transition-[left] duration-75"
          style={{ left: `${part * 100}%` }}
        />
        <input
          id={id}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
        />
      </div>

      {extremites && (
        <div className="mt-2 flex justify-between text-[11px] text-neutral-600">
          <span>{extremites[0]}</span>
          <span>{extremites[1]}</span>
        </div>
      )}
    </div>
  );
}

/* ─────────────────────────── Contrôle segmenté ──────────────────────────── */

/**
 * Le choix parmi trois ou quatre options, toutes visibles.
 *
 * Préféré à une liste déroulante partout où les options tiennent : un menu
 * qui se déplie cache le choix jusqu'au clic, alors que la comparaison est
 * précisément ce qu'on demande à l'utilisateur — « prudent, modéré ou
 * offensif ? » ne se répond pas sans voir les trois.
 *
 * Le clavier suit la convention ARIA des onglets : flèches pour changer,
 * `Home`/`End` pour les extrémités. Un groupe de boutons sans ça oblige à
 * tabuler à travers chaque option.
 */
export function SegmentedControl<T extends string | number>({
  value,
  onChange,
  options,
  libelle,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { valeur: T; libelle: string; detail?: string }[];
  libelle: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  const auClavier = useCallback(
    (e: React.KeyboardEvent, index: number) => {
      const dernier = options.length - 1;
      let cible: number | null = null;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") cible = index === dernier ? 0 : index + 1;
      if (e.key === "ArrowLeft" || e.key === "ArrowUp") cible = index === 0 ? dernier : index - 1;
      if (e.key === "Home") cible = 0;
      if (e.key === "End") cible = dernier;
      if (cible === null) return;
      e.preventDefault();
      onChange(options[cible].valeur);
      refs.current[cible]?.focus();
    },
    [onChange, options],
  );

  return (
    <div className="filet pt-5">
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
        {libelle}
      </p>
      <div role="radiogroup" aria-label={libelle} className="mt-4 flex flex-wrap gap-x-8 gap-y-3">
        {options.map((o, i) => {
          const actif = o.valeur === value;
          return (
            <button
              key={String(o.valeur)}
              ref={(el) => {
                refs.current[i] = el;
              }}
              type="button"
              role="radio"
              aria-checked={actif}
              tabIndex={actif ? 0 : -1}
              onClick={() => onChange(o.valeur)}
              onKeyDown={(e) => auClavier(e, i)}
              className={cn(
                "group text-left transition-colors duration-150 ease-out",
                "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                "focus-visible:ring-offset-4 focus-visible:ring-offset-black",
                actif ? "text-white" : "text-neutral-600 hover:text-neutral-400",
              )}
            >
              <span className="block text-[16px] tracking-[-0.015em]">{o.libelle}</span>
              {o.detail && (
                <span className="mt-0.5 block text-[11px] leading-snug text-neutral-600">
                  {o.detail}
                </span>
              )}
              {/* Le soulignement porte l'état sélectionné. Un fond plein
                  ferait une boîte, ce que la direction visuelle exclut. */}
              <span
                aria-hidden="true"
                className={cn(
                  "mt-2 block h-[1px] origin-left transition-transform duration-200 ease-out",
                  actif ? "scale-x-100 bg-quant-cyan" : "scale-x-0 bg-white/20",
                )}
              />
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* ────────────────────────────── Infobulle ───────────────────────────────── */

/**
 * Explique un terme sans quitter la page.
 *
 * Le projet emploie « Sharpe », « VaR », « turnover », « consistance » — des
 * mots dont la définition décide de la lecture du chiffre voisin. Les
 * renvoyer à un glossaire en bas de page revient à ne pas les expliquer.
 *
 * Ouverture au survol ET au focus, fermeture à `Échap` : une infobulle qui ne
 * s'ouvre qu'au survol est invisible au clavier et sur mobile.
 */
export function Tooltip({
  children,
  texte,
  pourquoi,
}: {
  children: ReactNode;
  texte: string;
  /**
   * « Why does it matter? » — une seconde phrase, et elle reste optionnelle.
   *
   * Elle ne dit pas ce que le mot VEUT DIRE (c'est `texte`) mais pourquoi le
   * lecteur devrait s'en soucier sur CET écran. Séparée visuellement, sinon
   * les deux se lisent comme un paragraphe et la définition se perd dedans.
   */
  pourquoi?: string;
}) {
  const [ouvert, setOuvert] = useState(false);
  /**
   * ⚠️ **Épinglé au clic, ou seulement survolé** — et sans cette distinction
   * le clic FERMAIT l'infobulle.
   *
   * Le chemin : survoler ouvre, donc au moment où le clic arrive elle est
   * déjà ouverte, et une bascule la referme. Sur un pointeur, on ne le
   * remarque pas — on relâche et le survol la rouvre. **Au doigt, il n'y a
   * rien pour la rouvrir** : le navigateur émet `mouseenter` puis `click` sur
   * un même tap, l'infobulle s'ouvre et se referme dans la même frame, et le
   * mot reste inexplicable pour exactement les visiteurs qui n'ont pas de
   * survol. Trouvé par le parcours, jamais visible à la relecture.
   *
   * Une `ref` et non un état : elle ne décide d'aucun rendu, elle qualifie
   * l'INTENTION du dernier geste. En faire un état ajouterait un rendu à
   * chaque survol pour rien.
   */
  const epingle = useRef(false);
  const id = useId();

  useEffect(() => {
    if (!ouvert) return;
    const auClavier = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      epingle.current = false;
      setOuvert(false);
    };
    window.addEventListener("keydown", auClavier);
    return () => window.removeEventListener("keydown", auClavier);
  }, [ouvert]);

  return (
    <span className="relative inline-block">
      <button
        type="button"
        aria-describedby={ouvert ? id : undefined}
        aria-label={`Definition: ${texte}`}
        onMouseEnter={() => setOuvert(true)}
        // Le survol ne referme que ce qu'il a ouvert : partir du mot après
        // l'avoir épinglé au clic reviendrait à annuler le clic.
        onMouseLeave={() => { if (!epingle.current) setOuvert(false); }}
        onFocus={() => setOuvert(true)}
        onBlur={() => { epingle.current = false; setOuvert(false); }}
        onClick={() => {
          epingle.current = !epingle.current;
          setOuvert(epingle.current);
        }}
        // `border-white/45` et non 25 : les pointillés à 25 % ne se
        // remarquaient que si on les cherchait — une définition que personne
        // ne découvre n'explique rien. 45 % reste un filet, pas un accent.
        className="cursor-help border-b border-dotted border-white/45 text-left focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
      >
        {children}
        {/* Le marqueur ⓘ, et il est nécessaire : mesuré au parcours
            utilisateur, les pointillés seuls ne se remarquent pas — un mot
            explicable qu'on ne sait pas explicable n'est pas expliqué. En
            `quant-cyan` parce que c'est la couleur de ce qui RÉPOND au clic,
            et à 0,85 em pour rester une annotation, pas un bouton. */}
        <span aria-hidden className="ml-[0.25em] align-baseline text-[0.85em] text-quant-cyan/70">
          ⓘ
        </span>
      </button>
      {ouvert && (
        <span
          id={id}
          role="tooltip"
          // Le seul endroit du système où un fond opaque est justifié : une
          // infobulle se superpose à du texte, et sans fond elle serait
          // illisible. Fond NOIR et filet, pas de verre dépoli.
          className="absolute bottom-full left-0 z-50 mb-2 block w-[min(34ch,80vw)] border border-white/12 bg-black px-3 py-2.5 text-[12px] leading-relaxed font-normal normal-case tracking-normal text-neutral-300 shadow-[0_8px_30px_rgba(0,0,0,0.8)]"
        >
          {texte}
          {pourquoi && (
            <span className="mt-2.5 block border-t border-white/10 pt-2 text-neutral-400">
              <span className="mr-1.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-neutral-500">
                Why it matters
              </span>
              {pourquoi}
            </span>
          )}
        </span>
      )}
    </span>
  );
}

/* ──────────────────────────────── Pastille ──────────────────────────────── */

/**
 * Une étiquette d'état, en un mot. Contour seulement — un fond plein en ferait
 * un bouton, et l'utilisateur essaierait de cliquer.
 */
export function Badge({
  children,
  ton = "neutre",
}: {
  children: ReactNode;
  ton?: "neutre" | "accent" | "alerte" | "erreur";
}) {
  const tons = {
    neutre: "border-white/15 text-neutral-400",
    accent: "border-quant-cyan/40 text-quant-cyan",
    alerte: "border-quant-amber/40 text-quant-amber",
    erreur: "border-quant-down/40 text-quant-down",
  };
  return (
    <span
      className={cn(
        "inline-block border px-2 py-[3px] font-mono text-[10px] uppercase tracking-[0.16em]",
        tons[ton],
      )}
    >
      {children}
    </span>
  );
}

/* ──────────────────────────────── Jauge ──────────────────────────────── */

/**
 * Une jauge d'avancement, avec un état INDÉTERMINÉ.
 *
 * **Adaptée d'un composant fourni, pas recopiée.** Ce qui a été gardé de
 * l'original est ce qui vaut d'être gardé : la structure d'accessibilité —
 * `role="progressbar"`, `aria-valuetext`, et une région `aria-live` qui
 * annonce la fin sans harceler à chaque pour cent —, et surtout la distinction
 * entre « je ne sais pas encore où j'en suis » et « j'en suis à 40 % ». Sur une
 * chaîne qui met deux à trois minutes, cette distinction est toute
 * l'information : une barre à zéro qui ne bouge pas se lit « c'est planté ».
 *
 * Ce qui a été refait, c'est l'habillage, et pas par goût : l'original pose une
 * piste de 8 px à ombre interne, des coins arrondis et une couleur propre
 * (`#4568FF`). Le projet s'interdit la boîte — ce qui sépare est un filet d'un
 * pixel — et sa seule couleur d'accent vient des jetons. Une piste de 2 px sur
 * du vrai noir, dans le bleu du thème.
 */
export function Jauge({
  valeur,
  total,
  libelle,
  enAttente = "running",
  termine = "done",
  className,
}: {
  /** `null` = indéterminé : la chaîne démarre, on ne sait pas encore. */
  valeur: number | null;
  total: number;
  libelle: string;
  enAttente?: string;
  termine?: string;
  className?: string;
}) {
  const id = useId();
  const indetermine = valeur === null || total <= 0;
  const fraction = indetermine ? 0 : Math.min(1, Math.max(0, valeur! / total));
  const fini = !indetermine && fraction >= 1;

  return (
    <div className={cn("w-full", className)}>
      <div className="flex items-baseline justify-between gap-4">
        <span id={id} className="font-mono text-[11.5px] text-white/50">
          {libelle}
        </span>
        {/* /55 et non /40 : ce compteur se LIT (« 12 / 12 ») — 3,66:1 mesuré
            au canvas, sous le seuil AA de 4,5 ; à 55 % il rend 6,27:1. */}
        <span className="font-mono text-[11.5px] tabular-nums text-white/55">
          {indetermine ? enAttente : `${valeur} / ${total}`}
        </span>
      </div>

      <div
        role="progressbar"
        aria-labelledby={id}
        aria-valuemin={0}
        aria-valuemax={total}
        {...(indetermine
          ? {}
          : {
              "aria-valuenow": valeur!,
              "aria-valuetext": `${valeur} of ${total}`,
            })}
        className="relative mt-2.5 h-[2px] w-full overflow-hidden bg-white/10"
      >
        {indetermine ? (
          // La navette ne prétend pas mesurer un avancement : elle dit
          // seulement que quelque chose tourne. C'est exactement ce qu'on sait
          // entre le clic et la première réponse du journal.
          <motion.span
            aria-hidden
            className="absolute inset-y-0 left-0 block w-1/3 bg-quant-cyan"
            initial={{ x: "-100%" }}
            animate={{ x: "300%" }}
            transition={{ duration: 1.4, ease: "easeInOut", repeat: Infinity }}
          />
        ) : (
          <motion.span
            aria-hidden
            className="absolute inset-0 block origin-left bg-quant-cyan"
            initial={false}
            animate={{ scaleX: fraction }}
            transition={{ type: "spring", stiffness: 210, damping: 34, mass: 0.9 }}
          />
        )}
      </div>

      {/* Annoncé une seule fois, à la fin. Une région vivante qui parlerait à
          chaque pour cent rendrait la page inutilisable au lecteur d'écran. */}
      <span aria-live="polite" className="sr-only">
        {fini ? termine : ""}
      </span>
    </div>
  );
}

/* ───────────────────────── Le glossaire du projet ───────────────────────── */

/**
 * Les définitions, écrites UNE fois.
 *
 * Elles sont ici et pas dans chaque composant pour une raison précise : une
 * définition recopiée à trois endroits finit par diverger, et deux écrans
 * expliquent alors le même mot différemment. Sur un site dont l'argument est
 * la rigueur, c'est le pire endroit où se contredire.
 */
export const DEFINITIONS = {
  var: "Extreme loss: over 100 periods, we expect to do worse than this figure in 5 of them. Measured here on rolling windows, never scaled by the square root of time — that approximation errs in both directions on fat-tailed returns.",
  cvar: "Average loss across the worst 5% of cases. Always more severe than the VaR, because it looks at WHAT LIES beyond the threshold instead of the threshold itself.",
  sharpe: "Excess return per unit of volatility. It rewards steadiness as much as performance: two strategies with the same return are separated by how agitated they are.",
  turnover: "Share of the portfolio traded at each rebalancing. Here the sum of absolute weight changes, WITHOUT dividing by two — moving 30% from one asset to another counts as 60%.",
  consistance:
    "Stability of N model answers to the SAME question. It is not a reliability: this project measured that once view magnitude is partialled out, it no longer predicts the error (ρ = −0.046, p = 0.61).",
  prior:
    "Equilibrium return already contained in prices, derived from market capitalisations. It is the starting point that the agents’ views shift — never replace.",
  gardeFou:
    "Deterministic bounds applied AFTER the optimiser. Nothing in the system can bypass them, not even extreme views; every correction is logged with its reason.",
  fenetreEstimation:
    "The days of HISTORY used to estimate volatility and correlations — 180 days, an audited parameter of this project. Not to be confused with the holding horizon: the horizon says how far ahead we project, the window says what we estimate from. Stretching it with the horizon would silently change an audited parameter.",
} as const;

/* ─────────────────────────── Un mot expliqué ────────────────────────────── */

/**
 * Un terme du vocabulaire, avec sa phrase d'explication au survol.
 *
 * `Tooltip` prend un texte libre : c'est ce qu'il faut pour commenter une
 * grandeur affichée à un endroit précis. `Terme` prend une CLÉ du glossaire —
 * la différence est qu'il ne peut pas dire autre chose qu'ailleurs. Un mot
 * expliqué deux fois différemment sur le même site est une contradiction que
 * le lecteur remarque avant nous.
 *
 * L'affichage reste le même partout : le mot, souligné en pointillés, et rien
 * de plus au repos. Une page couverte de petits « ? » se lit comme un manuel.
 */
/**
 * Les mots EMPRUNTÉS aux deux autres tables.
 *
 * `Sharpe`, `prior`, `turnover`, `VaR` et les neuf stratégies sont déjà
 * définis — dans `DEFINITIONS` juste au-dessus, et dans `lib/strategies.ts`.
 * Le retour du 2026-08-11 demandait qu'ils soient explicables au même
 * marqueur que le reste du vocabulaire ; les RECOPIER dans `GLOSSAIRE` aurait
 * créé la seconde version divergente que la disjonction des tables existe
 * pour empêcher.
 *
 * Donc `Terme` va les chercher là où ils vivent. Une seule phrase par mot sur
 * tout le site, quelle que soit la table qui la porte — et un mot ajouté dans
 * `DEFINITIONS` demain n'a rien à recopier ici pour être explicable.
 *
 * ⚠️ `definitionStrategie` rend `null` sur une clé inconnue : le `??` n'est
 * pas de la politesse, c'est ce qui empêche une infobulle vide de s'ouvrir si
 * la clé d'une stratégie changeait côté Python.
 */
const EMPRUNTS = {
  sharpe: DEFINITIONS.sharpe,
  turnover: DEFINITIONS.turnover,
  prior: DEFINITIONS.prior,
} as const;

export type CleTerme = CleGlossaire | keyof typeof EMPRUNTS;

function estDuGlossaire(cle: CleTerme): cle is CleGlossaire {
  return cle in GLOSSAIRE;
}

export function Terme({
  cle,
  children,
}: {
  cle: CleTerme;
  children?: ReactNode;
}) {
  if (estDuGlossaire(cle)) {
    return (
      <Tooltip texte={GLOSSAIRE[cle]} pourquoi={IMPORTANCE[cle]}>
        {children ?? cle}
      </Tooltip>
    );
  }
  return <Tooltip texte={EMPRUNTS[cle]}>{children ?? cle}</Tooltip>;
}
