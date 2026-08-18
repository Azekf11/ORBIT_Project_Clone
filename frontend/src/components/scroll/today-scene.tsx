"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion, useTransform, type MotionValue } from "motion/react";
import { allerA, useLenis } from "./lenis-provider";
import { AssetIcon } from "@/components/ui/asset-icon";
import type { TodayState } from "@/lib/types";
import {
  MINUS,
  formatDateLongue,
  formatPercent,
  formatPercentPlain,
  formatPrice,
  tickerColor,
  tickerLabel,
} from "@/lib/utils";

/**
 * Le marché, à la date d'aujourd'hui.
 *
 * C'est la scène qui transforme une démonstration en outil. Avant elle, le
 * site affichait la date à laquelle la chaîne d'agents avait tourné — et
 * quatre jours plus tard, il montrait toujours le même prix du Bitcoin sans
 * que rien ne le signale.
 *
 * La mise en scène sert la lecture, pas l'inverse : le tableau est incliné en
 * perspective et les lignes remontent une à une pendant la traversée, de la
 * plus grosse capitalisation à la plus petite. L'ordre n'est pas décoratif —
 * il fait voir que le portefeuille d'équilibre EST la hiérarchie des
 * capitalisations, ce qui est précisément le point de départ de
 * Black-Litterman.
 */
export function TodayScene({
  progress,
  today,
}: {
  progress: MotionValue<number>;
  today: TodayState;
}) {
  const lignes = Object.entries(today.marche).sort(
    (a, b) => b[1].market_cap - a[1].market_cap,
  );

  // Le tableau se redresse pendant qu'on le traverse : très incliné à
  // l'arrivée, presque de face au milieu de la scène. C'est ce mouvement qui
  // donne la profondeur — une inclinaison fixe se lirait comme une image.
  const rotateX = useTransform(progress, [0, 0.45, 0.85], [26, 4, 0]);
  const scale = useTransform(progress, [0, 0.45], [0.88, 1]);
  const opacity = useTransform(progress, [0, 0.12, 0.86, 1], [0, 1, 1, 0]);
  const titreY = useTransform(progress, [0, 0.3], [30, 0]);
  const titreOpacite = useTransform(progress, [0, 0.1, 0.8, 0.95], [0, 1, 1, 0]);

  return (
    <div className="flex w-full flex-col items-center px-6">
      <motion.div
        style={{ opacity: titreOpacite, y: titreY }}
        className="flex flex-col items-center text-center"
      >
        <Horloges today={today} />
        {/* `max-w` de 13ch à 15ch : « The market, as it stands today » est
            plus court d'un tiers que le titre français, et à 13ch il tombait
            sur trois lignes dont une orpheline. Mesuré au navigateur. */}
        <h2 className="display-xl mt-10 max-w-[15ch] text-white">
          The market,{" "}
          <span className="text-white/40">as it stands today</span>
        </h2>
        <p className="mesure mt-8 text-[17px] leading-[1.6] text-white/50">
          {`Recomputed when the server starts, over a ${today.fenetre.jours}-day window ending on `}
          {formatDateLongue(today.derniere_cotation)}.{" "}
          <strong className="text-neutral-200">No model call</strong>: the
          equilibrium prior is mathematics over public prices.
        </p>
      </motion.div>

      <motion.div
        style={{ opacity, perspective: 1400 }}
        className="mt-14 w-full max-w-[1080px]"
      >
        <motion.div
          style={{ rotateX, scale, transformStyle: "preserve-3d" }}
        >
          {/* Aucun cadre autour du tableau. Ce qui tient les colonnes est
              leur alignement et un filet sous l'en-tête — un rectangle
              arrondi n'ajouterait rien qu'une boîte de plus. */}
          <div className="filet-bas grid grid-cols-[1.4fr_1fr_1fr_1.2fr] gap-2 px-1 pb-4 font-mono text-[10px] uppercase tracking-[0.18em] text-white/35">
            <span>Asset</span>
            <span className="text-right">Price</span>
            <span className="text-right">{today.horizon_jours} d</span>
            <span className="text-right">Equilibrium weight</span>
          </div>

          {lignes.map(([ticker, actif], i) => (
            <LigneMarche
              key={ticker}
              progress={progress}
              rang={i}
              total={lignes.length}
              ticker={ticker}
              prix={actif.prix}
              variation={actif.variation_horizon}
              poids={today.poids_equilibre[ticker] ?? 0}
            />
          ))}
        </motion.div>
      </motion.div>
    </div>
  );
}

/**
 * Une ligne du tableau. Composant séparé parce qu'elle appelle des hooks :
 * les appeler dans une boucle du parent violerait les règles de React dès
 * qu'un actif serait ajouté ou retiré côté Python.
 */
function LigneMarche({
  progress,
  rang,
  total,
  ticker,
  prix,
  variation,
  poids,
}: {
  progress: MotionValue<number>;
  rang: number;
  total: number;
  ticker: string;
  prix: number;
  variation: number;
  poids: number;
}) {
  // Chaque ligne a sa propre fenêtre d'apparition, décalée dans le temps de
  // défilement. Le décalage reste borné à 0,35 de la scène : au-delà, la
  // dernière ligne n'apparaîtrait qu'une fois la scène déjà en train de
  // sortir, et on ne la verrait jamais.
  const debut = 0.14 + (rang / Math.max(total, 1)) * 0.35;
  const opacity = useTransform(progress, [debut, debut + 0.12], [0, 1]);
  const x = useTransform(progress, [debut, debut + 0.14], [-28, 0]);
  const largeur = useTransform(
    progress,
    [debut + 0.06, debut + 0.3],
    ["0%", `${Math.max(poids * 100, 0.4)}%`],
  );

  const couleur = tickerColor(ticker);
  const positif = variation >= 0;

  return (
    <motion.div
      style={{ opacity, x }}
      className="filet relative grid grid-cols-[1.4fr_1fr_1fr_1.2fr] items-center gap-2 px-1 py-5"
    >
      {/* La barre de poids passe SOUS la ligne plutôt qu'à côté : elle donne
          l'ordre de grandeur sans voler une colonne au tableau. */}
      <motion.div
        style={{ width: largeur, background: `linear-gradient(90deg, ${couleur}22, transparent)` }}
        className="pointer-events-none absolute inset-y-0 left-0 rounded-lg"
      />

      <span className="relative flex items-center gap-3">
        <AssetIcon ticker={ticker} size={30} />
        <span className="text-[19px] font-medium tracking-[-0.02em] text-white">
          {tickerLabel(ticker)}
        </span>
      </span>

      <span className="relative text-right font-mono text-[17px] tabular-nums text-white/85">
        {formatPrice(prix)} <span className="text-white/25">$</span>
      </span>

      <span
        className="relative text-right font-mono text-[17px] tabular-nums"
        style={{ color: positif ? "#34d399" : "#f87171" }}
      >
        {formatPercent(variation, 1)}
      </span>

      <span className="relative flex items-center justify-end gap-2.5">
        <span className="h-1.5 w-16 overflow-hidden rounded-full bg-white/[0.07]">
          <motion.span
            style={{ width: largeur, background: couleur }}
            className="block h-full rounded-full"
          />
        </span>
        <span className="w-16 text-right font-mono text-[17px] tabular-nums text-white">
          {formatPercentPlain(poids, 1)}
        </span>
      </span>
    </motion.div>
  );
}

/**
 * Les trois horloges du projet, affichées ensemble parce que c'est
 * exactement leur confusion qui produit une erreur invisible.
 *
 * Un chiffre sans sa date n'est pas interprétable — c'est déjà la règle du
 * mémoire pour les campagnes v1 et v2. Ici c'est la même règle appliquée à
 * l'écran : le marché est d'aujourd'hui, les vues ont un âge, la recherche
 * est gelée.
 */
function Horloges({ today }: { today: TodayState }) {
  const vues = today.vues;
  const age = vues.age_jours ?? null;
  const perimees = Boolean(vues.hors_de_leur_horizon);

  return (
    <div className="flex flex-wrap items-center justify-center gap-x-9 gap-y-3">
      <Pastille
        libelle="Market"
        valeur={formatDateLongue(today.date_du_jour)}
        detail={
          today.cotation_du_jour_disponible
            ? "recomputed at startup"
            : `last quote ${formatDateLongue(today.derniere_cotation)}`
        }
        ton="vif"
      />
      <Pastille
        libelle="Views"
        valeur={
          vues.disponibles && vues.datees_du
            ? formatDateLongue(vues.datees_du)
            : "never produced"
        }
        detail={
          !vues.disponibles
            ? vues.commande
            : age === 0
              ? "produced today"
              : perimees
                ? `${age} d — past their horizon`
                : `${age} d`
        }
        ton={perimees ? "alerte" : "sourd"}
      />
      <Pastille
        libelle="Research"
        valeur="31 periods"
        detail="frozen on principle"
        ton="sourd"
      />
      {/* LA phrase qui manquait, au point exact de la confusion. Constaté
          par l'auteur lui-même : « les calculs sont à jour mais les vues ne
          le sont pas, je ne comprends pas ». Deux dates différentes côte à
          côte SANS la raison de leur écart se lisent comme un bug — alors
          que c'est une asymétrie de coût, et qu'elle est voulue. Si la
          personne qui a construit le projet ne le lit pas, un lecteur
          critique non plus. */}
      {vues.disponibles && age !== null && age > 0 && !perimees && (
        <p className="w-full text-center text-[11.5px] leading-relaxed text-neutral-600">
          {`Two dates, and that is intended: recomputing the market costs no model call, refreshing the views costs about ten. `}
          <BoutonVersLesAgents>{"Re-run them from the agent room"}</BoutonVersLesAgents>
          {"."}
        </p>
      )}
    </div>
  );
}

/**
 * Le lien qui transforme la question en action — via Lenis, jamais
 * `scrollIntoView` : un déplacement natif désynchronise sa position interne
 * et la page saute en arrière au coup de molette suivant.
 */
function BoutonVersLesAgents({ children }: { children: React.ReactNode }) {
  const lenis = useLenis();
  return (
    <button
      type="button"
      onClick={() => allerA(lenis, "#salle-des-agents")}
      className="underline decoration-neutral-700 underline-offset-2 transition-colors hover:text-neutral-300"
    >
      {children}
    </button>
  );
}

function Pastille({
  libelle,
  valeur,
  detail,
  ton,
}: {
  libelle: string;
  valeur: string;
  detail: string;
  ton: "vif" | "sourd" | "alerte";
}) {
  // Plus de capsule bordée : la teinte du texte suffit à distinguer les
  // trois horloges, et trois pastilles alignées formaient exactement le
  // motif de boîtes qu'on cherche à retirer partout ailleurs.
  const teintes = {
    vif: "text-white",
    sourd: "text-white/55",
    alerte: "text-quant-amber",
  }[ton];

  return (
    <div className={`flex items-baseline gap-2.5 ${teintes}`}>
      <span className="font-mono text-[9.5px] uppercase tracking-[0.18em] opacity-70">
        {libelle}
      </span>
      <span className="text-[12.5px] font-medium">{valeur}</span>
      <span className="text-[11px] opacity-60">· {detail}</span>
    </div>
  );
}

/**
 * Clé de session du bandeau. On y range LE MESSAGE congédié, pas un booléen.
 *
 * **Pourquoi le message et pas un simple `true`.** Le texte change avec l'âge
 * des vues : « elles restent dans leur fenêtre encore 28 j » devient, passé
 * l'horizon, « au-delà de l'horizon qu'elles annonçaient » — un avertissement
 * d'une autre nature. Un booléen ferait taire le second parce que l'
 * utilisateur a congédié le premier, et le projet refuse de masquer une
 * limite. En comparant le TEXTE, un message inchangé reste caché et un
 * message devenu grave réapparaît de lui-même.
 *
 * `sessionStorage` et non `localStorage` : le congé vaut pour la visite en
 * cours. Une session neuve remontre l'information une fois — c'est le bon
 * compromis entre « ne pas harceler » et « ne pas enterrer ».
 */
const CLE_BANDEAU = "bandeau-fraicheur:congedie";

/**
 * Bandeau de fraîcheur, épinglé en haut de page — congédiable.
 *
 * Il ne s'affiche que s'il a quelque chose à dire : un bandeau permanent
 * devient un élément de décor qu'on cesse de lire au bout de trois visites,
 * et c'est précisément l'avertissement qu'on ne veut pas voir ignoré.
 *
 * **Ce que cette version change, et ce qu'elle ne change surtout pas.** Le
 * TEXTE est celui du serveur, mot pour mot — il porte les deux dates et le
 * raisonnement des trois horloges, et le réécrire ici en produirait une
 * seconde version qui divergerait au premier ajustement côté API. Seule la
 * PRÉSENTATION bouge : le message occupait dix lignes en 390 px et couvrait
 * le haut du récit. Il est désormais replié sur deux lignes, dépliable d'un
 * geste, et congédiable par un « × » ; un « i » discret le rappelle.
 *
 * Le repli n'est proposé QUE si le texte déborde réellement (mesuré, pas
 * supposé) : un chevron qui ne déplie rien est un bouton menteur.
 */
export function BandeauDeFraicheur({ today }: { today: TodayState | null }) {
  const message = today?.avertissements?.[0] ?? null;
  const grave = Boolean(today?.vues?.hors_de_leur_horizon);

  // `null` = on ne sait pas encore ce que la session a retenu. On ne rend RIEN
  // dans cet état : lire `sessionStorage` pendant le rendu ferait diverger le
  // HTML du serveur de celui du client (erreur d'hydratation), et partir de
  // « visible » ferait clignoter le bandeau chez qui l'a congédié.
  const [congedie, setCongedie] = useState<boolean | null>(null);
  const [deplie, setDeplie] = useState(false);
  const [debordé, setDebordé] = useState(false);
  const texteRef = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!message) return;
    try {
      setCongedie(sessionStorage.getItem(CLE_BANDEAU) === message);
    } catch {
      // Navigation privée, stockage refusé : on montre le bandeau. Perdre le
      // congé est bénin ; perdre l'avertissement ne l'est pas.
      setCongedie(false);
    }
  }, [message]);

  // Le chevron n'apparaît que si le texte est VRAIMENT tronqué. Mesuré sur le
  // nœud replié, et re-mesuré au redimensionnement : deux lignes en 1440 px
  // n'en font plus dix en 390 px, et l'inverse est vrai aussi.
  useEffect(() => {
    const noeud = texteRef.current;
    if (!noeud || deplie) return;
    const mesurer = () =>
      setDebordé(noeud.scrollHeight > noeud.clientHeight + 1);
    mesurer();
    window.addEventListener("resize", mesurer);
    return () => window.removeEventListener("resize", mesurer);
  }, [deplie, message, congedie]);

  const congedier = useCallback(() => {
    setCongedie(true);
    try {
      if (message) sessionStorage.setItem(CLE_BANDEAU, message);
    } catch {
      // Le congé ne survivra pas au rechargement. Sans conséquence.
    }
  }, [message]);

  const rappeler = useCallback(() => {
    setCongedie(false);
    setDeplie(false);
    try {
      sessionStorage.removeItem(CLE_BANDEAU);
    } catch {
      /* idem */
    }
  }, []);

  if (!message || congedie === null) return null;

  // ── Congédié : il ne reste qu'un rappel, hors du chemin de lecture ──
  //
  // En haut à DROITE : les raccourcis flottants occupent le bas droit
  // (`raccourcis.tsx`), et la barre de progression ne fait que deux pixels.
  // Teinté d'ambre quand l'avertissement est grave — congédier une limite ne
  // doit pas la rendre invisible, seulement discrète.
  if (congedie) {
    return (
      <motion.button
        type="button"
        onClick={rappeler}
        initial={{ opacity: 0, scale: 0.9 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.25, ease: "easeOut" }}
        aria-label="Show the data freshness note"
        title="Data freshness"
        className={`fixed right-3 top-3 z-40 flex h-9 w-9 items-center justify-center rounded-full border backdrop-blur-xl transition-colors sm:right-4 sm:top-4 ${
          grave
            ? "border-amber-400/30 bg-amber-950/40 text-quant-amber hover:border-amber-400/60"
            : "border-white/12 bg-black/50 text-neutral-400 hover:border-white/30 hover:text-neutral-200"
        }`}
      >
        <span className="font-mono text-[12px] leading-none">i</span>
      </motion.button>
    );
  }

  // ── Visible ──
  //
  // `pointer-events-none` sur l'enveloppe pleine largeur, `auto` sur le
  // panneau : sans ça, une bande invisible traverse tout le haut de l'écran
  // et avale les clics sur ce qui passe dessous.
  return (
    <motion.div
      initial={{ y: -40, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ delay: 0.6, duration: 0.5, ease: "easeOut" }}
      className="pointer-events-none fixed inset-x-0 top-0 z-40 flex justify-center px-3 pt-3 sm:px-4"
    >
      <div
        role="status"
        className={`pointer-events-auto flex w-full max-w-[34rem] items-start gap-2 rounded-xl border py-1.5 pl-3 pr-1.5 backdrop-blur-xl sm:gap-2.5 sm:py-2 sm:pl-4 sm:pr-2 ${
          grave
            ? "border-amber-400/25 bg-amber-950/40"
            : "border-white/10 bg-black/50"
        }`}
      >
        <span
          className={`mt-[9px] h-1.5 w-1.5 shrink-0 rounded-full ${
            grave ? "bg-amber-400" : "bg-quant-cyan"
          }`}
        />

        {/* `min-w-0` : sans lui, un enfant flex refuse de rétrécir sous la
            largeur de son texte et pousse le panneau hors de l'écran — c'est
            la cause la plus fréquente de débordement horizontal en flexbox. */}
        <div className="min-w-0 flex-1 py-1">
          {/* ⚠ `block` et `line-clamp-2` se disputent la propriété `display`
              — la seconde pose `-webkit-box`, et la première l'écrasait :
              le texte s'affichait en entier, panneau à 153 px de haut en
              390 px. Mesuré au navigateur (`scrollHeight === clientHeight`,
              donc aucune troncature). Les deux classes sont donc exclusives. */}
          <span
            ref={texteRef}
            className={`text-[11.5px] leading-relaxed break-words text-neutral-300 sm:text-[12px] ${
              deplie ? "block" : "line-clamp-2"
            }`}
          >
            {message}
          </span>
          {(debordé || deplie) && (
            <button
              type="button"
              onClick={() => setDeplie((v) => !v)}
              className="mt-1 font-mono text-[9.5px] uppercase tracking-[0.18em] text-neutral-500 transition-colors hover:text-neutral-300"
            >
              {deplie ? "Less" : "More"}
            </button>
          )}
        </div>

        {/* Cible tactile de 44 px en mobile — la recommandation d'Apple et de
            Google — pour un glyphe de 15 px. Le bouton reste discret à l'œil
            et confortable au doigt ; en pointeur fin (`sm:`), 32 px suffisent
            et rendent le panneau plus compact. */}
        <button
          type="button"
          onClick={congedier}
          aria-label="Dismiss this note"
          className="-mr-0.5 flex h-11 w-11 shrink-0 touch-manipulation items-center justify-center rounded-lg text-neutral-500 transition-colors hover:bg-white/5 hover:text-neutral-200 sm:h-8 sm:w-8"
        >
          <span aria-hidden className="text-[15px] leading-none">×</span>
        </button>
      </div>
    </motion.div>
  );
}

/**
 * Le prix d'un actif, sans sa date, n'est qu'un nombre.
 *
 * `message` est la raison remontée par l'API — `strict_mode` fait lever à la
 * première source indisponible, et le nom de cette source est la seule chose
 * qui rend la panne réparable. Une phrase générique la perdrait, et on
 * repartirait chercher au hasard.
 */
export function EtatIndisponible({ message }: { message?: string | null }) {
  return (
    <div className="text-[13px] leading-relaxed text-neutral-500">
      <p>
        Today&apos;s market state could not be read {MINUS} the narrative stays
        readable, but it loses its freshness. The market service may be
        starting up; reloading in a few seconds usually resolves it.
      </p>
      {message && (
        <p className="mt-3 font-mono text-[11.5px] leading-relaxed text-neutral-600">
          {message}
        </p>
      )}
    </div>
  );
}
