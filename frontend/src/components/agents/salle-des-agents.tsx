"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { messageApiMuette } from "@/lib/api";
import { MondeDesAgents } from "./monde-des-agents";
import { SceneAgents } from "./scene-agents";
import type { AgentEnDirect } from "./types";
import { FluxDeLaChaine } from "./flux-de-la-chaine";
import { useLenis } from "@/components/scroll/lenis-provider";
import { Jauge } from "@/components/ui";

/**
 * La salle où les agents travaillent, en direct.
 *
 * **Ce que cet écran promet, et pourquoi il doit tenir sa promesse.** Montrer
 * des personnages s'agiter pendant qu'un calcul tourne est facile ; le faire
 * en lisant l'état RÉEL de chaque agent l'est moins. Une animation qui
 * tournerait toute seule serait une illusion — jolie, et parfaitement
 * mensongère sur ce que le système fait.
 *
 * Ici, chaque nœud correspond à un agent déclaré dans
 * `agents_run_progress.json`, et son apparence vient de son état réel : en
 * attente, au travail, a rendu sa copie, ou est tombé. Un agent qui échoue
 * porte une croix et SON message — c'est un événement qui arrive vraiment,
 * quota Groq ou format refusé, et le cacher rendrait la démonstration fausse
 * aux moments les plus intéressants.
 *
 * L'interrogation s'arrête d'elle-même quand la chaîne se termine : un
 * minuteur laissé tourner sur un onglet oublié interrogerait le serveur
 * pendant des heures pour rien.
 */

type Journal = {
  demarre_le: number;
  termine_le: number | null;
  mode: string;
  etat: "en_cours" | "terminee" | "echouee";
  agents: AgentEnDirect[];
  erreurs: string[];
};

/** Le contrat de la démo publique, servi par `GET /api/agents/demo`. Les
 *  nombres viennent du serveur : « 2 lancements par jour » écrit en dur ici
 *  divergerait au premier réglage de variable côté déploiement. */
type ContratDemo = {
  actif: boolean;
  lancements_par_adresse: number;
  fenetre_secondes: number;
  attente_entre_lancements_secondes: number;
  /** Le budget TOUTES adresses confondues — la borne que la rotation
   *  d'adresses ne contourne pas. Affiché pour qu'une pause de la démo se
   *  lise comme un budget épuisé, pas comme une panne. */
  lancements_globaux_par_fenetre: number;
};

const PERIODE_MS = 1200;

// L'arrêt du sondage : N lectures vides d'affilée coupent le minuteur. Au
// montage, trois suffisent — sans course au journal, il n'y a rien à
// regarder. Après un LANCEMENT accepté, le seuil est large (~30 s) : le
// journal peut mettre plusieurs secondes à s'armer sur une instance qui
// sort de veille, et s'arrêter trop tôt figerait une course réelle.
/**
 * L'équipe à l'état d'attente, pour l'écran d'AVANT-course.
 *
 * ⚠️ Les `nom` et `role` sont ceux que `backend/agents/run_agents.py` déclare,
 * et `test_produit_web` le vérifie contre la source Python. Un rôle inventé
 * ici dessinerait un personnage qui n'apparaît dans aucune course réelle —
 * l'écran aurait l'air complet et l'effectif serait faux.
 *
 * Tous en `en_attente` : c'est leur état VRAI tant que rien n'a été lancé.
 */
const EQUIPE_AU_REPOS: AgentEnDirect[] = [
  { nom: "collecte", role: "donnees", libelle: "Data" },
  { nom: "macro", role: "macro", libelle: "Macro" },
  { nom: "BTC-USD", role: "specialiste", libelle: "BTC" },
  { nom: "ETH-USD", role: "specialiste", libelle: "ETH" },
  { nom: "SOL-USD", role: "specialiste", libelle: "SOL" },
  { nom: "XRP-USD", role: "specialiste", libelle: "XRP" },
  { nom: "USDT-USD", role: "specialiste", libelle: "USDT" },
  { nom: "mere", role: "arbitre", libelle: "Arbiter" },
  { nom: "optimiseur", role: "maths", libelle: "Black-Litterman" },
  { nom: "auditeur_donnees", role: "auditeur", libelle: "Data audit" },
  { nom: "auditeur_calculs", role: "auditeur", libelle: "Math audit" },
  { nom: "analyste_resultats", role: "auditeur", libelle: "Backtest read" },
].map((a) => ({
  ...a,
  etat: "en_attente" as const,
  debut: null, fin: null, detail: null, echantillons: null,
  vue_pct: null, dispersion_pct: null, message: null,
}));

const VIDES_AVANT_ARRET = 3;
const VIDES_APRES_LANCEMENT = 25;

/**
 * `rendu` choisit le VISAGE, jamais les données.
 *
 *  - `"monde"` (DÉFAUT) : la salle en **pixel art**. Chaque agent est un
 *    personnage à son poste ; il se met au travail, rend sa copie, ou
 *    s'affaisse quand il tombe. C'est le visage distinctif d'ORBIT, et il est
 *    redevenu le défaut sur décision de l'auteur : le rendu abstrait qui
 *    l'avait remplacé se lisait comme des blocs et des flèches, ce que tout
 *    dashboard produit déjà ;
 *  - `"flux"` : le pipeline en liste, dans la grammaire de `/ai-lab` — les
 *    six étages, leur nature AI/déterministe et la sortie de chacun. Utile
 *    quand on veut LIRE la chaîne plutôt que la regarder ;
 *  - `"scene"` : la projection en volume, conservée pour le récit de
 *    recherche où la topologie du graphe est le sujet.
 *
 * Un composant, trois rendus, UNE couche de données : sondage, contrat de
 * démo, lancement et remboursement d'erreur sont identiques quel que soit le
 * visage. Trois composants séparés auraient recopié cette couche, et des
 * copies divergent — c'est le mode de panne que le dépôt traque partout.
 */
export function SalleDesAgents(
  { rendu = "monde" }: { rendu?: "monde" | "scene" | "flux" },
) {
  const [journal, setJournal] = useState<Journal | null>(null);
  /**
   * ⚠️ **L'écran AFFIRMAIT « aucune course » avant d'avoir lu quoi que ce
   * soit.** `journal === null` disait à la fois « pas encore lu » et « rien à
   * lire » — deux choses différentes, et la première dure longtemps : le
   * palier gratuit met de 23 s à 54 s à se réveiller (mesuré). Pendant tout
   * ce temps, le produit niait une course qui pouvait très bien tourner.
   *
   * Trois états, donc, et le troisième n'est pas décoratif : une API
   * injoignable n'est pas « aucune course », et le dire serait faux.
   */
  const [lecture, setLecture] = useState<"pas_encore" | "aucune" | "injoignable">(
    "pas_encore",
  );
  const [erreur, setErreur] = useState<string | null>(null);
  const [lancement, setLancement] = useState(false);
  const [demo, setDemo] = useState<ContratDemo | null>(null);
  const minuteur = useRef<ReturnType<typeof setInterval> | null>(null);
  const sceneRef = useRef<HTMLDivElement>(null);
  const lenis = useLenis();

  /**
   * Amène la scène à l'écran.
   *
   * **Le défaut que ça corrige était mesuré, pas supposé** : dans la version
   * en pixel art, la salle faisait 1040 px et jusqu'à 206 px tombaient sous la
   * ligne de flottaison sur un 1280 × 720 — on cliquait « Lancer la chaîne »,
   * la chaîne partait, et les agents travaillaient hors champ. La scène 3D est
   * bien plus courte (430 px), donc la marge est plus confortable ; mais le
   * bouton reste au-dessus de l'en-tête, de la ligne d'état et de la jauge, et
   * sur un portable la scène commence encore sous le pli. Le geste reste donc
   * nécessaire — il est simplement moins spectaculaire.
   *
   * Le déplacement passe par Lenis quand il est actif. Un `scrollIntoView`
   * natif bougerait la page sans que Lenis le sache : au premier coup de
   * molette suivant, il rattraperait sa cible d'avant et la page sauterait en
   * arrière. Sans Lenis — mouvement réduit — le natif est exactement ce qu'il
   * faut, et `smooth` y est délibérément évité.
   */
  const montrerLaScene = useCallback(() => {
    const cible = sceneRef.current;
    if (!cible) return;
    // Un peu d'air au-dessus : coller la scène au bord haut de l'écran donne
    // l'impression d'un contenu coupé, ce qui est le symptôme qu'on répare.
    if (lenis) lenis.scrollTo(cible, { offset: -72, duration: 0.9 });
    else cible.scrollIntoView({ block: "center", behavior: "auto" });
  }, [lenis]);

  /**
   * Lit le journal, et RÉPOND si elle en a trouvé un.
   *
   * Le booléen n'est pas cosmétique : c'est lui qui permet d'arrêter le
   * sondage quand il n'y a rien à regarder — voir le minuteur plus bas.
   */
  const lire = useCallback(async (): Promise<boolean> => {
    try {
      const rep = await fetch("/backend/agents/progress", { cache: "no-store" });
      // Le serveur a RÉPONDU : « aucune course » est désormais un fait, plus
      // une supposition d'avant-lecture.
      if (!rep.ok) { setLecture("aucune"); return false; }
      const data = (await rep.json()) as Journal & { error?: string };
      if (data.error) { setLecture("aucune"); return false; }
      setJournal(data);
      setLecture("aucune");
      return true;
    } catch {
      // Le serveur peut être arrêté pendant qu'on regarde. Garder le dernier
      // état connu vaut mieux qu'effacer l'écran — mais on ne prétend pas
      // pour autant qu'aucune course n'existe.
      setLecture((etat) => (etat === "pas_encore" ? "injoignable" : etat));
      return false;
    }
  }, []);

  // Le contrat de la démo, lu UNE fois au montage. En son absence — vieille
  // API, serveur local sans la route — l'écran garde exactement son visage
  // d'avant : la démo est un ajout, jamais une condition.
  useEffect(() => {
    let vivant = true;
    (async () => {
      try {
        const rep = await fetch("/backend/agents/demo", { cache: "no-store" });
        if (!rep.ok) return;
        const data = (await rep.json()) as ContratDemo & { error?: string };
        if (vivant && !data.error && data.actif) setDemo(data);
      } catch {
        // Pas de contrat lisible = pas de bandeau de démo. Rien à réparer.
      }
    })();
    return () => {
      vivant = false;
    };
  }, []);

  /**
   * ⚠️ **Le sondage ne s'arrêtait QUE sur une course finie.** Sans aucune
   * course au journal, `/agents/progress` répond 404, `journal` reste
   * `null`, et la condition d'arrêt plus bas — qui exige un `journal` —
   * n'était jamais atteinte. **Mesuré : ~2 760 requêtes/heure par onglet
   * ouvert**, indéfiniment, sur `/ai` comme sur `/research`. Sur le palier
   * gratuit de l'hébergeur, quelques onglets oubliés suffisent.
   *
   * D'où l'arrêt après N lectures vides d'affilée — et il n'existe qu'UNE
   * implémentation du minuteur, réutilisée par le montage ET par le clic
   * « lancer ». La première version en avait deux : celle du clic n'avait
   * pas la condition d'arrêt, donc un POST accepté dont le journal ne
   * s'armait jamais rouvrait la fuite que ce compteur existe pour fermer.
   */
  const armerLeMinuteur = useCallback(
    (seuil: number) => {
      if (minuteur.current) return;
      let vides = 0;
      // ⚠️ Le minuteur ne rend PLUS la section à chaque battement. Il portait
      // un compteur d'images qui animait les personnages en pixel art ; la
      // scène 3D n'en a pas besoin — elle ne bouge que sur les données ou sur
      // le pointeur. Le garder ferait re-rendre tout le bloc toutes les
      // 1,2 s pendant trois minutes, pour rien.
      minuteur.current = setInterval(() => {
        void lire().then((trouve) => {
          vides = trouve ? 0 : vides + 1;
          if (vides >= seuil && minuteur.current) {
            clearInterval(minuteur.current);
            minuteur.current = null;
          }
        });
      }, PERIODE_MS);
    },
    [lire],
  );

  useEffect(() => {
    let vivant = true;
    // La première lecture passe par un `setTimeout(0)` plutôt que par le
    // corps de l'effet : y appeler `setState` synchronement déclenche une
    // cascade de rendus au montage, et la règle qui l'interdit a raison.
    const premier = setTimeout(() => {
      if (!vivant) return;
      void lire();
    }, 0);
    armerLeMinuteur(VIDES_AVANT_ARRET);
    return () => {
      vivant = false;
      clearTimeout(premier);
      if (minuteur.current) {
        clearInterval(minuteur.current);
        minuteur.current = null;
      }
    };
  }, [lire, armerLeMinuteur]);

  // Arrêt de l'interrogation dès que la chaîne est finie : un onglet oublié
  // ne doit pas questionner le serveur pendant des heures.
  useEffect(() => {
    if (journal && journal.etat !== "en_cours" && minuteur.current) {
      clearInterval(minuteur.current);
      minuteur.current = null;
    }
  }, [journal]);

  const lancer = useCallback(async () => {
    setErreur(null);
    setLancement(true);
    try {
      const rep = await fetch("/backend/agents/run", { method: "POST" });
      let data: { error?: string };
      try {
        data = (await rep.json()) as { error?: string };
      } catch {
        // Un corps non-JSON ne vient jamais de l'API — toutes ses réponses,
        // 429 et 500 compris, portent l'enveloppe JSON. C'est la page
        // d'erreur de Next quand la réécriture n'a trouvé personne : nommer
        // la cause, pas le symptôme (la version nue affichait
        // « SyntaxError: Unexpected token » à l'écran).
        throw new Error(messageApiMuette());
      }
      if (!rep.ok) throw new Error(data.error ?? `HTTP ${rep.status}`);
      // On relance l'interrogation : la précédente s'était peut-être arrêtée
      // à la fin de l'exécution précédente. Seuil LARGE : sur une instance
      // gratuite qui sort de veille, le journal peut mettre plusieurs
      // secondes à s'armer après le 200 — s'arrêter à 3 lectures vides
      // figerait un écran dont la course démarre réellement. Le plafond
      // borne seulement le cas pathologique où il ne s'arme jamais.
      armerLeMinuteur(VIDES_APRES_LANCEMENT);
      await lire();
      // La scène n'existe peut-être pas encore dans le DOM au moment du clic
      // (aucune exécution enregistrée) : on attend l'image suivante, sinon la
      // référence est nulle et le déplacement ne se fait pas.
      requestAnimationFrame(montrerLaScene);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setLancement(false);
    }
  }, [lire, montrerLaScene, armerLeMinuteur]);

  const enCours = journal?.etat === "en_cours";
  const agents = journal?.agents ?? [];
  const rendus = agents.filter((a) => a.etat === "termine").length;
  const tombes = agents.filter((a) => a.etat === "echec").length;
  // Les agents que la course n'a jamais atteints ne comptent pas dans le
  // dénominateur : « 0/13 rendus » sur une course morte à la collecte
  // suggérait douze agents qui auraient dû rendre, alors qu'un seul avait été
  // sollicité. Le dénominateur honnête est le nombre d'agents ATTEINTS.
  const atteints = agents.filter((a) => a.etat !== "non_atteint").length;
  const jamaisAtteints = agents.length - atteints;

  // L'ÂGE du journal, et il manquait — c'est le même défaut que les trois
  // horloges du reste du site, revenu sur cet écran. Une exécution vieille
  // d'une heure s'affichait exactement comme une exécution en cours : des
  // personnages immobiles, aucune date, et l'écran passait pour une vue en
  // direct cassée. C'est très précisément le retour reçu.
  const fin = journal?.termine_le ?? journal?.demarre_le ?? null;
  const ageMinutes =
    fin === null ? null : Math.max(0, Math.round((Date.now() / 1000 - fin) / 60));

  return (
    // `py-20` et non `py-28` : hérité de la salle en pixel art, qui était le
    // seul bloc du site plus haut qu'un écran de portable. La scène 3D tient
    // largement mieux, mais 64 px repris sur les marges restent 64 px de
    // scène visible en plus sur un 1280 × 720.
    <section id="salle-des-agents" className="mx-auto w-full max-w-[1180px] px-6 py-20">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          {/* /55 et non /40 : 11 px sur noir, 3,66:1 mesuré au canvas — sous
              le seuil AA de 4,5. À 55 % le même gris rend 6,27:1. */}
          <p className="surtitre text-white/55">Live</p>
          <h2 className="display-l mt-6 text-white">
            The agents at work
          </h2>
          <p className="mesure mt-6 text-[16px] leading-[1.6] text-white/50">
            {rendu === "monde"
              ? "Each character below is an agent that really exists. It walks to its station, works, and hands its result over — and its posture comes from the run journal, not from an animation loop. The one that fails slumps, and it failed for real."
              : rendu === "scene"
              ? "Every node is an agent that really exists, placed where it sits in the graph — depth is its stage in the chain. Its state comes from the run journal, not from an animation loop: the one that fails is marked failed, and it failed for real."
              : "Every stage below is wired to the real run journal: statuses, views and failures are read from the server. Nothing here is animated for show — a stage that fails, fails for real."}
          </p>
        </div>

        <div className="flex flex-col items-end gap-2">
          <button
            onClick={lancer}
            disabled={lancement || enCours}
            className="rounded-full border border-white/25 px-6 py-3 text-[14px] font-medium text-white transition-colors hover:border-white/60 hover:bg-white/[0.06] disabled:cursor-not-allowed disabled:opacity-40"
          >
            {lancement
              ? "Starting…"
              : enCours
                ? "Chain running…"
                : demo
                  ? "Run the live demo"
                  : "Run the chain"}
          </button>
          {/* Le coût est annoncé AVANT le clic. Un bouton qui consomme du
              quota sans le dire est un piège, même quand le quota est le
              sien. En démo publique, les BORNES viennent du serveur — les
              écrire en dur ici les ferait mentir au premier réglage. */}
          <p className="max-w-[300px] text-right text-[11px] leading-snug text-neutral-500">
            {demo
              ? `Public demo — real model calls, one run at a time, up to ` +
                `${demo.lancements_par_adresse} runs per visitor per ` +
                `${Math.max(1, Math.round(demo.fenetre_secondes / 3600))} h ` +
                `(${demo.lancements_globaux_par_fenetre} across all ` +
                `visitors). A run takes 2 to 3 minutes.`
              : "~10 model calls · 2 to 3 minutes"}
          </p>
        </div>
      </div>

      {erreur && (
        <p className="mt-6 rounded-lg border border-amber-400/25 bg-amber-950/30 px-4 py-3 text-[12.5px] text-amber-200">
          {erreur}
        </p>
      )}

      {!journal ? (
        <div className="mt-8">
          {/* AVANT toute exécution, l'écran explique ce que le bouton va
              déclencher au lieu d'être vide : les six étages, à l'état
              « ready ». Aucune donnée simulée — la structure seulement. */}
          <p className="font-mono text-[10.5px] uppercase tracking-[0.2em] text-neutral-500">
            {rendu === "monde"
              ? "The team, at their stations — waiting for a run"
              : "What a run does — six stages, in order"}
          </p>
          {/* ⚠️ AVANT toute exécution l'écran montrait un paragraphe et rien
              d'autre : le visiteur ne voyait donc jamais ce que le produit
              fait, alors que c'est sa démonstration la plus parlante. Il voit
              maintenant l'équipe à son poste, en posture d'ATTENTE.

              Aucune donnée simulée : les personnages portent l'état
              `en_attente`, qui est exactement leur état réel — la course n'a
              pas commencé. Les faire travailler ici serait montrer un travail
              qui n'a pas eu lieu, ce que ce dépôt s'interdit partout. */}
          {rendu === "monde" ? (
            <MondeDesAgents agents={EQUIPE_AU_REPOS} />
          ) : rendu === "flux" ? (
            <FluxDeLaChaine agents={[]} apercu />
          ) : null}
          <p className="mt-6 text-[13px] leading-relaxed text-neutral-500">
            {lecture === "pas_encore"
              ? "Checking whether a run is in progress…"
              : lecture === "injoignable"
              ? "We could not reach the analysis service just now. It sleeps after a quiet spell and takes a moment to wake up — this will refresh on its own."
              : "No run recorded yet. Start an analysis above to watch the agents work — you will see each one collect, reason and hand over in real time."}
          </p>
        </div>
      ) : (
        <>
          <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-2 font-mono text-[11.5px] text-neutral-400">
            <span className={enCours ? "text-quant-cyan" : "text-neutral-300"}>
              {enCours ? "● running" : journal.etat === "terminee" ? "✓ finished" : "✕ failed"}
            </span>
            <span>
              {`${rendus}/${atteints} delivered`}
            </span>
            {tombes > 0 && <span className="text-quant-down">{`${tombes} failed`}</span>}
            {jamaisAtteints > 0 && (
              <span className="text-neutral-600">
                {`${jamaisAtteints} never reached`}
              </span>
            )}
            <span className="text-neutral-600">{`${journal.mode} mode`}</span>
            {/* L'âge, et il est décisif sur cet écran : sans lui, une course
                d'il y a une heure et une course en train de tourner ont
                exactement la même apparence. */}
            {!enCours && ageMinutes !== null && (
              <span className="text-neutral-600">
                {ageMinutes < 1
                  ? "just now"
                  : ageMinutes < 60
                    ? `${ageMinutes} min ago`
                    : `${Math.round(ageMinutes / 60)} h ago`}
              </span>
            )}
          </div>

          {/* Une course terminée n'est PAS une vue en direct, et l'écran doit
              le dire de lui-même — sinon des personnages immobiles passent
              pour une animation cassée. */}
          {!enCours && (
            <p className="mt-4 text-[12.5px] leading-relaxed text-neutral-500">
              {journal.etat === "echouee"
                ? "This run stopped along the way — the faded characters were never called at all. "
                : "This is the LAST recorded run, not a live view. "}
              Start the chain above to watch it work.
            </p>
          )}
          {/* ⚠️ `?.` et non `.` : le journal vient de NOTRE backend, qui pose
              toujours `erreurs: []` — mais la salle applique déjà cette règle
              sur la posture des personnages (« une version antérieure du
              journal ne doit pas faire planter la page »), et pas ici. Un
              champ absent faisait tomber `/ai` ENTIÈRE sur l'écran d'erreur,
              pour une liste vide. Le déploiement rend le cas atteignable : sur
              Render, un redéploiement remplace le journal du conteneur. */}
          {(journal.erreurs?.length ?? 0) > 0 && (
            <ul className="mt-4 space-y-1.5">
              {journal.erreurs.map((e, i) => (
                <li
                  key={i}
                  className="font-mono text-[11px] leading-relaxed text-quant-down/80"
                >
                  {e}
                </li>
              ))}
            </ul>
          )}

          {/* La jauge, et elle n'est pas décorative : la chaîne met deux à
              trois minutes, et pendant ce temps la seule question est « où
              ça en est ». Avant, il fallait compter les personnages à
              l'écran — donc les voir tous, ce qui est précisément ce que la
              hauteur de la salle empêche sur un portable. Une ligne suffit
              maintenant, et elle est lisible avant même le monde. */}
          <Jauge
            className="mt-7 max-w-[520px]"
            valeur={atteints > 0 ? rendus : null}
            total={atteints > 0 ? atteints : agents.length}
            libelle={enCours ? "Agents that delivered" : "Last run"}
            enAttente="starting…"
            termine="Chain finished."
          />

          <div ref={sceneRef} className="mt-6 scroll-mt-20">
            {rendu === "monde" ? (
              <MondeDesAgents agents={agents} />
            ) : rendu === "scene" ? (
              <SceneAgents agents={agents} />
            ) : (
              <FluxDeLaChaine agents={agents} />
            )}
          </div>

          {/* Un rappel discret quand la course tourne et que la scène est
              hors champ : la salle est plus haute que l'écran d'un portable,
              et le déplacement automatique ne joue qu'au clic — pas si la
              chaîne a été lancée en ligne de commande. */}
          {enCours && (
            <button
              onClick={montrerLaScene}
              className="mt-4 font-mono text-[11px] text-white/35 underline-offset-4 transition-colors hover:text-white/70 hover:underline"
            >
              bring the agents back on screen
            </button>
          )}
        </>
      )}
    </section>
  );
}
