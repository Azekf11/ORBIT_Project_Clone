"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ABANDONNEE, demanderRecommandation } from "@/lib/api";
import { useDeclarerPortefeuilleAffiche } from "@/components/assistant/contexte-portefeuille";
import { BoutonSauvegarder } from "@/components/compte/sauvegarder";
import { useIdentifiant } from "@/components/compte/session";
import { chargerProfil } from "@/components/compte/preferences";
import { HORIZONS, PROFILS, libelleProfil } from "@/lib/profils";
import { preferencesVides, type Preferences } from "@/lib/supabase";
import { GLOSSAIRE } from "@/lib/glossaire";
import { OrbitLoader } from "@/components/ui/orbit-loader";
import {
  risqueEstDisponible,
  type BornesProfil,
  type ProfilsData,
  type Recommandation,
  type Ressource,
} from "@/lib/types";
import { MINUS, formatPercentPlain, tickerColor, tickerLabel } from "@/lib/utils";
import {
  Badge,
  Button,
  DEFINITIONS,
  NumberInput,
  SegmentedControl,
  Terme,
  Tooltip,
  analyserMontant,
} from "@/components/ui";

/**
 * L'atelier de recommandation : la couche produit du projet, en une page.
 *
 * Un capital, une tolérance au risque, un horizon — et en face, ce que le
 * système en fait : une répartition en euros, le verdict du garde-fou, le
 * risque mesuré, et les hypothèses que la recommandation transporte.
 *
 * **Ce n'est pas une scène de scrollytelling, et c'est délibéré** — comme la
 * salle des agents. On y REVIENT, on y tape un montant, on compare deux
 * profils : l'accrocher à une progression de défilement obligerait à tenir la
 * molette immobile pendant qu'on remplit un formulaire.
 *
 * Trois choix de rendu qui portent une position du projet, pas une préférence
 * d'interface :
 *
 *  - le tableau des poids n'affiche `avant → après` que sur les lignes que le
 *    garde-fou a réellement changées. Sur les autres, la colonne répéterait le
 *    même nombre et noierait la seule qui compte ;
 *  - la perte extrême citée est `var_horizon_empirique` — mesurée sur
 *    fenêtres glissantes — jamais la mise à l'échelle en √t, qui se trompe
 *    dans les deux sens sur une queue épaisse ;
 *  - l'âge des vues est affiché EN TÊTE, pas dans un repli. Quand il dépasse
 *    l'horizon annoncé, l'alerte prend la place de l'en-tête : une
 *    recommandation appuyée sur des vues périmées qui ne le dirait pas serait
 *    indiscernable d'une recommandation fraîche.
 */


/**
 * Préréglages de capital : le premier geste de l'écran devient UN clic.
 * Trois ordres de grandeur, pas une grille fine — le champ libre reste là
 * pour tout le reste, et c'est lui qui fait foi.
 */
const PREREGLAGES_CAPITAL = [1000, 5000, 20000];


/**
 * Les bornes chiffrées d'un profil, en une phrase.
 *
 * **Les nombres viennent de `GET /api/profiles`, jamais d'une constante
 * locale.** Ils vivent dans `risk_guard.PROFILS` côté Python ; les recopier
 * ici garantirait qu'un futur ajustement d'une borne fasse mentir cet écran
 * sans qu'aucune compilation ne bronche. C'est la réponse à la question
 * « modéré, ça se base sur quoi ? » — des contraintes chiffrées, appliquées
 * par un garde-fou déterministe APRÈS l'optimiseur.
 */
function decrireLesBornes(b: BornesProfil): string {
  const morceaux = [
    `≤ ${formatPercentPlain(b.poids_max_par_actif_risque, 0)} per risky asset`,
    `safe haven ${formatPercentPlain(b.part_stablecoin_min, 0)}–${formatPercentPlain(b.part_stablecoin_max, 0)}`,
    `volatility ≤ ${formatPercentPlain(b.volatilite_annualisee_max, 0)}`,
    `≥ ${b.nombre_effectif_actifs_min.toLocaleString("en-US")} effective assets`,
  ];
  if (b.perte_max_scenario != null) {
    morceaux.push(
      `scenario loss ≤ ${formatPercentPlain(b.perte_max_scenario, 0)}`,
    );
  }
  return morceaux.join(" · ");
}

export function AtelierRecommandation() {
  const [capital, setCapital] = useState("5000");
  const [profil, setProfil] = useState<string>("modere");
  const [horizon, setHorizon] = useState<number>(180);
  const [enCours, setEnCours] = useState(false);
  const [resultat, setResultat] = useState<Ressource<Recommandation> | null>(null);
  // Les bornes des profils, servies par l'API. `null` tant qu'elles ne sont
  // pas arrivées — l'atelier reste utilisable, il perd seulement la ligne qui
  // détaille le profil choisi. JAMAIS de valeurs de repli locales : des
  // bornes inventées sous un vrai sélecteur seraient pires que pas de ligne.
  const [bornes, setBornes] = useState<ProfilsData | null>(null);
  // La comparaison des trois profils — le garde-fou devient VISIBLE en diff.
  const [comparaison, setComparaison] = useState<
    { valeur: string; libelle: string; reco: Recommandation }[] | null
  >(null);
  const [comparaisonEnCours, setComparaisonEnCours] = useState(false);
  // La panne de la comparaison — SON canal, pas `resultat` : écraser le
  // résultat principal (toujours juste à l'écran) parce qu'une comparaison
  // annexe a échoué punirait le mauvais bloc.
  const [comparaisonErreur, setComparaisonErreur] = useState<string | null>(null);
  // Le numéro de la DERNIÈRE requête partie. Depuis que changer de profil
  // relance le calcul tout seul, deux réponses peuvent se croiser : sans ce
  // garde, la plus LENTE écraserait la plus récente et l'écran afficherait
  // la répartition d'un profil qu'on a déjà quitté — sans erreur nulle part.
  const requeteCourante = useRef(0);
  // La demande EN VOL, pour pouvoir l'abandonner. Le numéro de requête
  // ci-dessus empêche déjà une réponse périmée de peindre l'écran — mais il
  // ne l'empêche pas d'OCCUPER le serveur. En déploiement l'API tourne avec
  // un seul worker (`WEB_CONCURRENCY=1`, plan gratuit) : deux requêtes en vol
  // se sérialisent, et la troisième attend derrière deux calculs dont plus
  // personne ne veut. Mesuré sur le site : trois clics de préréglage = trois
  // requêtes, la deuxième à 749 ms contre 452 ms pour la première.
  const enVol = useRef<AbortController | null>(null);
  // Une première demande a-t-elle eu lieu ? Lue par l'effet de recalcul :
  // un état React capturé dans la fermeture serait figé à sa valeur du
  // montage, et l'effet croirait pour toujours qu'on n'a jamais demandé.
  const aDejaDemande = useRef(false);

  useEffect(() => {
    let annule = false;
    void fetch("/backend/profiles")
      .then((r) => (r.ok ? (r.json() as Promise<ProfilsData>) : null))
      .then((d) => {
        if (!annule && d?.profils) setBornes(d);
      })
      .catch(() => {
        // Serveur absent : l'envoi du formulaire produira son propre message.
      });
    return () => {
      annule = true;
    };
  }, []);

  // Les préférences de l'utilisateur CONNECTÉ, chargées une fois. Un visiteur
  // anonyme garde `null` et obtient exactement le comportement historique —
  // c'est ce que le backend prouve au flottant près.
  const identifiant = useIdentifiant();
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  /**
   * ⚠️ **L'état de la LECTURE, distinct des préférences elles-mêmes.**
   *
   * C'est le TROISIÈME chemin par lequel cet écran abandonnait les
   * préférences en silence, après la dépendance manquante de `demander` et
   * le message de refus 409 illisible. Celui-ci vient de la lecture : en cas
   * d'échec, `prefs` retombait à `null` — indistinguable d'« aucune
   * préférence » — la demande partait donc SANS les exclusions de
   * l'utilisateur, et l'écran présentait le résultat comme s'il les
   * respectait. Le commentaire du `catch` affirmait même que « l'écran le
   * dit plus bas » : aucune ligne ne le disait, `prefs` n'étant lu nulle
   * part ailleurs que dans les deux corps de requête.
   *
   * `null` ne peut pas porter trois significations — « sans objet »,
   * « pas encore », « pas pu ». Il en faut un état à part.
   */
  const [lecturePrefs, setLecturePrefs] =
    useState<"sans_objet" | "en_cours" | "ok" | "echec">("sans_objet");
  // Les DÉFAUTS du profil n'ont le droit de déplacer les sélecteurs qu'une
  // seule fois, et seulement tant que personne n'a rien demandé. Sans ce
  // garde, une réponse lente écraserait un profil que l'utilisateur vient de
  // choisir à la main — le produit le contredirait sous ses yeux.
  const defautsAppliques = useRef(false);
  useEffect(() => {
    if (!identifiant) { setPrefs(null); setLecturePrefs("sans_objet"); return; }
    let vivant = true;
    setLecturePrefs("en_cours");
    void chargerProfil(identifiant)
      .then((profil) => {
        if (!vivant) return;
        setPrefs(profil.contraintes);
        setLecturePrefs("ok");
        if (!defautsAppliques.current && !aDejaDemande.current) {
          defautsAppliques.current = true;
          setProfil(profil.profil_de_risque);
          setHorizon(profil.horizon_jours);
        }
      })
      // Une préférence qu'on n'a pas pu lire ne doit pas bloquer le calcul :
      // on repart sans — mais l'écran DOIT le dire, faute de quoi il présente
      // une allocation comme respectant des règles qu'elle n'a pas vues.
      .catch(() => {
        if (!vivant) return;
        setPrefs(null);
        setLecturePrefs("echec");
      });
    return () => { vivant = false; };
  }, [identifiant]);

  // ⚠️ Ce que l'assistant a le droit de voir : ce qui est À L'ÉCRAN, et rien
  // d'autre. Pas la dernière version sauvegardée — l'utilisateur pose sa
  // question sur les poids qu'il regarde, souvent avant de les enregistrer.
  // On envoie les poids du SERVEUR, jamais ceux qu'on aurait recomposés ici.
  const affiche = resultat?.etat === "presente" ? resultat.valeur : null;
  useDeclarerPortefeuilleAffiche(
    affiche
      ? {
          allocation: affiche.poids,
          market_date: affiche.hypotheses.marche_arrete_le ?? null,
          engine_version: affiche.hypotheses.engine_version ?? null,
        }
      : null,
  );

  const montant = analyserMontant(capital);
  const montantValide = montant !== null && montant > 0;

  const demander = useCallback(async () => {
    // `analyserMontant` est la MÊME règle que celle du champ de saisie :
    // deux analyses différentes du même texte finiraient par accepter à
    // l'écran ce que l'envoi refuse, ou l'inverse.
    const valeur = analyserMontant(capital);
    if (valeur === null || valeur <= 0) {
      setResultat({
        etat: "en_erreur",
        message: "Capital must be a strictly positive amount.",
      });
      return;
    }
    aDejaDemande.current = true;
    // On ABANDONNE la demande précédente avant d'en lancer une nouvelle :
    // elle est de toute façon périmée, et la laisser courir ferait attendre
    // celle-ci derrière elle sur l'unique worker.
    enVol.current?.abort();
    const controleur = new AbortController();
    enVol.current = controleur;
    const numero = ++requeteCourante.current;
    setEnCours(true);
    try {
      const reponse = await demanderRecommandation(
        {
          capital: valeur,
          profil_risque: profil,
          horizon_jours: horizon,
          ...(prefs && !preferencesVides(prefs) ? { contraintes: prefs } : {}),
        },
        controleur.signal,
      );
      // Une réponse périmée ne touche à RIEN — ni au résultat, ni au
      // spinner : une requête plus récente est déjà en vol et c'est elle
      // qui tient l'écran désormais. Un ABANDON non plus : il n'a pas de
      // résultat à montrer, et afficher une erreur parce qu'on a recliqué
      // serait un mensonge.
      if (reponse !== ABANDONNEE && numero === requeteCourante.current) {
        setResultat(reponse);
      }
    } finally {
      if (numero === requeteCourante.current) setEnCours(false);
    }
    // ⚠️ **`prefs` DOIT être ici, et son absence était un défaut de fond.**
    // Il est lu plus haut (`contraintes: prefs`). Omis du tableau, la
    // fermeture mémoïsée garde la valeur du rendu qui l'a créée — `null` au
    // montage, puisque le profil arrive plus tard. Or `useCallback` ne
    // recrée la fonction que si une dépendance change : pour un utilisateur
    // dont les défauts enregistrés valent déjà l'état initial (« modéré »,
    // 180 j), RIEN ne change, la fonction n'est jamais recréée, et sa
    // demande part SANS ses exclusions.
    //
    // Le portefeuille rendu est alors présenté exactement comme s'il les
    // avait respectées. C'est le reproche déjà reçu — « il continue à donner
    // le même portefeuille » — par un second chemin, silencieux celui-là.
    // Aucune requête supplémentaire n'en découle : le recalcul automatique
    // passe par `demanderRef` et ne dépend que du profil et de l'horizon.
  }, [capital, profil, horizon, prefs]);

  // Le recalcul AUTOMATIQUE au changement de profil ou d'horizon — après une
  // première demande seulement. Le défaut constaté : on cliquait
  // « recommander », puis on changeait de profil pour voir l'effet… et rien
  // ne bougeait sans re-cliquer, ce qui fait conclure que le sélecteur est
  // décoratif — la conclusion exacte que l'horizon inerte avait déjà value.
  //
  // Volontairement PAS sur le capital : recalculer pendant qu'on tape un
  // montant enverrait des requêtes sur des états intermédiaires (« 1 »,
  // « 10 », « 100 »). Entrée ou le bouton restent le geste pour un montant.
  const demanderRef = useRef(demander);
  useEffect(() => {
    demanderRef.current = demander;
  }, [demander]);
  useEffect(() => {
    if (!aDejaDemande.current) return;
    const minuterie = setTimeout(() => void demanderRef.current(), 350);
    return () => clearTimeout(minuterie);
  }, [profil, horizon]);

  // Un paramètre change → la comparaison affichée décrit un AUTRE réglage.
  // On l'efface plutôt que de la laisser mentir : trois colonnes calculées
  // sur un ancien capital sous un formulaire qui en affiche un autre, c'est
  // exactement le chiffre-sans-son-contexte que ce projet pourchasse.
  useEffect(() => {
    setComparaison(null);
  }, [capital, horizon, prefs]);

  // Un préréglage vient d'être cliqué : la demande part APRÈS le rendu, quand
  // `capital` porte la nouvelle valeur. Demander dans le onClick capturait
  // l'ANCIEN capital — l'état React n'est à jour qu'au rendu suivant, et
  // l'écran affichait la répartition du montant précédent sous le nouveau.
  //
  // ⚠ ANTI-REBOND, comme le chemin profil/horizon juste au-dessus — il
  // manquait ici, et c'est ce qui rendait l'atelier lent quand on explore.
  // Constaté par l'auteur puis MESURÉ sur le site : trois clics de préréglage
  // en 542 ms partaient en TROIS requêtes, qui se sérialisent sur l'unique
  // worker de l'API. Instantané de marché déjà chaud, ça passait inaperçu
  // (1,2 s au total) ; froid — premier appel du jour, ou instance réveillée —
  // chaque calcul part chercher Binance et Kraken, et le troisième résultat
  // arrive après deux allers-retours dont personne ne voulait.
  //
  // 350 ms : la même valeur que profil/horizon. Un utilisateur qui compare
  // 1 000 / 5 000 / 20 000 ne déclenche plus qu'UN calcul, celui du dernier
  // montant cliqué — le seul qu'il regarde.
  const demandePreregleeRef = useRef(false);
  useEffect(() => {
    if (!demandePreregleeRef.current) return;
    demandePreregleeRef.current = false;
    const minuterie = setTimeout(() => void demanderRef.current(), 350);
    return () => clearTimeout(minuterie);
  }, [capital]);

  /**
   * Les trois profils sur le MÊME capital et le même horizon, côte à côte.
   *
   * Les requêtes partent en SÉQUENCE, pas en Promise.all : les trois
   * recalculs partagent l'instantané de marché que la première met en
   * cache — lancées ensemble, chacune raterait le cache et paierait son
   * propre aller-retour vers Binance et Kraken (même raison que l'ordre
   * today → analyses de la page).
   */
  const comparer = useCallback(async () => {
    const valeur = analyserMontant(capital);
    if (valeur === null || valeur <= 0) return;
    setComparaisonEnCours(true);
    setComparaisonErreur(null);
    const acquis: { valeur: string; libelle: string; reco: Recommandation }[] = [];
    // ⚠️ L'échec était SILENCIEUX : un profil en 500 remettait simplement
    // `comparaison` à null, le bouton revenait à son libellé de repos, et le
    // message que le serveur avait nommé était jeté — le clic paraissait
    // n'avoir rien fait. On garde la première cause et on s'arrête : les
    // profils suivants échoueraient pareil, à un calcul serveur chacun.
    let panne: string | null = null;
    for (const p of PROFILS) {
      const r = await demanderRecommandation({
        capital: valeur,
        profil_risque: p.valeur,
        horizon_jours: horizon,
        ...(prefs && !preferencesVides(prefs) ? { contraintes: prefs } : {}),
      });
      // La comparaison n'abandonne pas ses requêtes — elle est séquentielle et
      // volontaire — mais le type le permet désormais, et l'ignorer
      // silencieusement laisserait passer un `acquis` incomplet.
      if (r === ABANDONNEE) continue;
      if (r.etat === "presente") {
        acquis.push({ valeur: p.valeur, libelle: p.libelle, reco: r.valeur });
      } else {
        panne = r.etat === "en_erreur" ? r.message : r.raison;
        break;
      }
    }
    setComparaison(panne === null && acquis.length === PROFILS.length ? acquis : null);
    setComparaisonErreur(panne);
    setComparaisonEnCours(false);
  }, [capital, horizon, prefs]);

  return (
    <section id="atelier" className="relative mx-auto w-full max-w-[1180px] px-6 py-32">
      {/* /55 et non /40 : 11 px sur noir, 3,66:1 mesuré au canvas — sous le
          seuil AA de 4,5. À 55 % le même gris rend 6,27:1. */}
      <p className="surtitre text-white/55">The product layer</p>
      {/* **« Répartition produite par un modèle », pas « portefeuille
          optimisé par IA ».** Le second promet une supériorité que le projet a
          lui-même mesurée comme indistinguable du hasard ; l'écrire ici
          contredirait les quinze écrans précédents. Le vocabulaire d'une
          interface est une affirmation au même titre qu'un chiffre. */}
      <h2 className="display-m mt-6 max-w-[28ch] text-white">
        A profile goes in,{" "}
        <span className="text-neutral-500">
          an allocation produced by the model comes out
        </span>
      </h2>
      <p className="mesure mt-6 text-[15px] leading-[1.65] text-white/55">
        The views come from the agents, the allocation comes from
        Black-Litterman, the bounds come from the risk guard — and the
        recommendation carries its assumptions with it: the market it is
        computed on, and the age of the views it rests on. No order is
        executed, here or anywhere else.
      </p>

      <div className="mt-14 grid gap-x-14 gap-y-8 md:grid-cols-[0.9fr_1.3fr_auto]">
        <div>
          <NumberInput
            value={capital}
            onChange={setCapital}
            // Entrée n'envoie RIEN quand le montant est refusé. Avant, la
            // touche appelait `demander`, qui re-validait et affichait un
            // message d'erreur : le contrat était tenu, mais l'écran laissait
            // croire qu'un calcul partait. Le bouton étant déjà éteint dans
            // ce cas, deux chemins d'envoi se comportaient différemment pour
            // la même saisie — c'est ça, le mauvais contrat.
            onSubmit={montantValide ? demander : undefined}
            libelle="Capital to allocate"
            suffixe="€"
            placeholder="5000"
            invalide={capital.trim() !== "" && !montantValide}
            // Ce que le champ refuse, à côté du champ. `invalide` colore, il
            // n'explique pas — et une bordure rouge sans phrase laisse
            // chercher ce qui ne va pas.
            erreur={
              capital.trim() === ""
                ? "Enter an amount."
                : montant === null
                  ? "Digits only — use a dot for decimals."
                  : montant <= 0
                    ? "The amount must be greater than zero."
                    : null
            }
          />
          {/* Un préréglage DEMANDE aussitôt : cliquer « 5 000 € » puis devoir
              encore cliquer « recommander » ferait deux gestes pour un. Le
              champ libre garde son geste explicite (Entrée ou le bouton). */}
          <div className="mt-3 flex gap-2">
            {PREREGLAGES_CAPITAL.map((montantPredefini) => (
              <button
                key={montantPredefini}
                type="button"
                onClick={() => {
                  setCapital(String(montantPredefini));
                  demandePreregleeRef.current = true;
                }}
                className={`font-mono text-[10.5px] tabular-nums transition-colors ${
                  capital === String(montantPredefini)
                    ? "text-white"
                    : "text-neutral-600 hover:text-neutral-300"
                }`}
              >
                {`€${montantPredefini.toLocaleString("en-US")}`}
              </button>
            ))}
          </div>
        </div>
        <SegmentedControl
          value={profil}
          onChange={setProfil}
          options={PROFILS}
          libelle="Risk tolerance"
        />
        <div className="filet flex items-end pt-5 md:pb-1">
          {/* ⚠️ **L'action principale du produit s'appelait « → recommend ».**
              Un verbe seul, en minuscules, précédé d'une flèche : le visiteur
              qui vient de saisir un montant ne sait pas ce qu'il obtiendra, ni
              même si c'est un verbe ou un nom. Le libellé dit désormais la
              SORTIE — c'est la seule question que le bouton doit lever.

              `aria-live` sur l'état de calcul : le bouton désarmé et son
              libellé « computing… » disent visuellement que ça travaille,
              mais un lecteur d'écran ne voit pas un bouton grisé. */}
          {/* ⚠️ Désarmé aussi pendant la LECTURE des préférences. La fenêtre
              est courte (aller-retour PostgREST mesuré à 90–350 ms) et
              n'existe que pour un utilisateur connecté — mais cliquer dedans
              envoyait une demande SANS ses exclusions, et le résultat ne le
              disait pas. Une demande qui part trop tôt vaut une demande
              fausse. */}
          <Button
            onClick={demander}
            disabled={enCours || !montantValide || lecturePrefs === "en_cours"}
          >
            {enCours
              ? "computing…"
              : lecturePrefs === "en_cours"
                ? "loading your preferences…"
                : "Build my portfolio →"}
          </Button>
          {/* ⚠️ La région annonce l'ISSUE, pas seulement le DÉBUT.
              Elle ne portait que « Computing your allocation », puis
              retombait à la chaîne vide — ce qui n'annonce rien, `aria-live`
              n'incluant pas les suppressions par défaut. Un lecteur d'écran
              entendait donc le produit se mettre au travail et jamais ce
              qu'il avait produit : ni le portefeuille, ni l'erreur, ni
              surtout le refus 409 qui NOMME la préférence à retirer — le
              message que ce dépôt a précisément réécrit pour être lisible. */}
          <span aria-live="polite" className="sr-only">
            {enCours
              ? "Computing your allocation"
              : resultat?.etat === "presente"
                ? `Portfolio ready: ${Object.keys(resultat.valeur.poids).length} assets.`
                : resultat?.etat === "en_erreur"
                  ? resultat.message
                  : resultat?.etat === "absente"
                    ? resultat.raison
                    : ""}
          </span>
        </div>
      </div>

      {/* La réponse à « modéré, ça se base sur quoi ? » : les bornes RÉELLES
          du profil choisi, lues sur l'API — celles que le garde-fou applique
          après l'optimiseur. La phrase suit le sélecteur : changer de profil
          change ces nombres sous les yeux. */}
      {bornes?.profils[profil] && (
        <p className="mt-4 font-mono text-[11px] leading-relaxed text-neutral-500">
          {/* ⚠️ `libelleProfil` et non la recherche recopiée : la fonction
              existait, inemployée, pendant que son expression exacte était
              écrite ici à la main. Le repli sur l'identifiant y est expliqué —
              montrer « modere » brut vaut mieux que rien, et infiniment mieux
              qu'un nom inventé. */}
          {`What “${libelleProfil(profil)}” bounds: ` +
            decrireLesBornes(bornes.profils[profil]) +
            ". Choices made by this project, not industry standards — applied after the optimiser, every correction logged."}
        </p>
      )}

      <div className="mt-8 max-w-md">
        <SegmentedControl
          value={horizon}
          onChange={setHorizon}
          options={HORIZONS}
          libelle="Holding horizon"
        />
        {/* Ce que l'horizon change — et ce qu'il ne change PAS. Sans cette
            phrase, on change « 180 jours » en « 1 an », on voit la même
            répartition, et on conclut à raison que le curseur est décoratif.
            La répartition est bien la même : elle est refaite à chaque
            rebalancement. Ce qui change, c'est combien il y en aura, donc la
            friction cumulée — chiffrée dans le résultat. */}
        <p className="mt-3 text-[12px] leading-relaxed text-neutral-500">
          {`The horizon does not change the allocation — it is rebuilt at every ` +
            `rebalancing (30 days). It changes how many rebalancings lie ahead, ` +
            `hence the cumulative friction cost, quantified in the result below.`}
        </p>
      </div>

      {/* ⚠️ Les préférences enregistrées n'ont PAS pu être lues.
          Sans cette ligne, le portefeuille ci-dessous serait présenté comme
          respectant des règles qu'il n'a jamais vues — la forme la plus
          coûteuse du reproche déjà reçu deux fois sur les préférences, parce
          que celle-ci est muette. On dit ce qui manque, et que rien n'est
          perdu : les préférences sont intactes en base, c'est la LECTURE qui
          a échoué. */}
      {lecturePrefs === "echec" && (
        <p
          role="status"
          className="mt-6 rounded-lg border border-amber-400/25 bg-amber-950/30 px-4 py-3 text-[12.5px] leading-relaxed text-amber-200"
        >
          We could not read your saved preferences, so anything built here does
          not apply them. Your preferences are unchanged — reload the page to
          use them.
        </p>
      )}

      {/* Le camion pendant le PREMIER calcul seulement : quand un résultat
          est déjà à l'écran, le bouton « computing… » suffit — recouvrir des
          poids encore valides d'un loader ferait croire qu'ils sont partis. */}
      {enCours && resultat === null && (
        <div className="filet mt-10 pt-8">
          <OrbitLoader texte="Computing your portfolio…" />
        </div>
      )}

      {resultat?.etat === "en_erreur" && (
        <p className="filet mt-10 whitespace-pre-line pt-5 font-mono text-[12px] leading-relaxed text-quant-down/90">
          {resultat.message}
        </p>
      )}
      {resultat?.etat === "absente" && (
        <p className="filet mt-10 pt-5 text-[13.5px] leading-relaxed text-neutral-400">
          {resultat.raison}
        </p>
      )}
      {resultat?.etat === "presente" && (
        <>
          <Resultat reco={resultat.valeur} />
          {/* La sauvegarde ne s'offre QU'APRÈS un résultat : proposer de
              garder quelque chose qui n'existe pas encore n'aurait pas de
              sens. Le composant décide seul quoi montrer selon la session —
              une invitation à se connecter, ou le champ de nom. */}
          <BoutonSauvegarder
            source={
              resultat.valeur as unknown as import("@/components/compte/sauvegarder").SourceSauvegarde
            }
          />
        </>
      )}

      {/* La comparaison ne se propose qu'une fois un premier résultat là :
          avant, l'écran n'a encore rien montré et trois colonnes d'un coup
          noieraient le geste principal. */}
      {resultat?.etat === "presente" && (
        <div className="mt-14">
          {comparaison === null && (
            <button
              type="button"
              onClick={() => void comparer()}
              disabled={comparaisonEnCours}
              className="filet w-full pt-5 text-left font-mono text-[11px] uppercase tracking-[0.16em] text-neutral-500 transition-colors hover:text-white disabled:opacity-50"
            >
              {comparaisonEnCours
                ? "computing all three profiles…"
                : "→ compare the three profiles on this capital"}
            </button>
          )}
          {comparaisonErreur && (
            <p className="mt-3 whitespace-pre-line font-mono text-[12px] leading-relaxed text-quant-down/90">
              {comparaisonErreur}
            </p>
          )}
          {comparaison && (
            <Comparaison lignes={comparaison} profilActif={profil} />
          )}
        </div>
      )}
    </section>
  );
}

/* ─────────────────────────── Comparaison ─────────────────────────── */

/**
 * Les trois profils côte à côte — le garde-fou devient visible EN DIFF.
 *
 * Une répartition seule ne dit pas ce que le profil a DÉCIDÉ : c'est l'écart
 * entre les trois colonnes qui le montre — le refuge qui grossit vers
 * « prudent », les corrections du garde-fou qui apparaissent là où
 * l'optimiseur sort des bornes. Mêmes conventions que le reste de l'écran :
 * la VaR est une perte, le signe moins est posé à l'affichage, et elle
 * n'apparaît pas quand le rapport de risque est dégradé — jamais un zéro
 * inventé à la place.
 */
function Comparaison({
  lignes,
  profilActif,
}: {
  lignes: { valeur: string; libelle: string; reco: Recommandation }[];
  profilActif: string;
}) {
  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
        the three profiles, same capital, same horizon
      </p>
      <div className="mt-5 grid gap-x-10 gap-y-10 md:grid-cols-3">
        {lignes.map(({ valeur, libelle, reco }) => {
          const tickers = Object.keys(reco.poids).filter(
            (t) => (reco.poids[t] ?? 0) > 0.0005,
          );
          const corrections = reco.garde_fou.modifie
            ? reco.garde_fou.journal.length
            : 0;
          const var95 = risqueEstDisponible(reco.risque)
            ? reco.risque.pertes_de_queue["95"]?.var_horizon_empirique
            : null;
          return (
            <div
              key={valeur}
              className={`filet pt-4 ${valeur === profilActif ? "" : "opacity-75"}`}
            >
              <p className="text-[14px] text-white/85">
                {libelle}
                {valeur === profilActif && (
                  <span className="ml-2 font-mono text-[9.5px] uppercase tracking-[0.14em] text-neutral-600">
                    selected
                  </span>
                )}
              </p>
              {/* La barre : une répartition se COMPARE d'un coup d'œil en
                  longueurs, pas en lisant douze nombres. Les nombres suivent. */}
              <div className="mt-3 flex h-1.5 w-full overflow-hidden">
                {tickers.map((t) => (
                  <div
                    key={t}
                    style={{
                      width: `${(reco.poids[t] ?? 0) * 100}%`,
                      background: tickerColor(t),
                    }}
                  />
                ))}
              </div>
              <ul className="mt-3 space-y-1">
                {tickers
                  .sort((a, b) => (reco.poids[b] ?? 0) - (reco.poids[a] ?? 0))
                  .map((t) => (
                    <li
                      key={t}
                      className="flex items-baseline justify-between font-mono text-[11px] tabular-nums"
                    >
                      <span className="flex items-center gap-2 text-neutral-400">
                        <span
                          className="h-1.5 w-1.5 rounded-full"
                          style={{ background: tickerColor(t) }}
                        />
                        {tickerLabel(t)}
                      </span>
                      <span className="text-neutral-300">
                        {formatPercentPlain(reco.poids[t] ?? 0, 1)}
                      </span>
                    </li>
                  ))}
              </ul>
              <p className="mt-4 text-[11.5px] leading-relaxed text-neutral-500">
                {var95 != null &&
                  `Measured extreme loss ${MINUS}${formatPercentPlain(Math.abs(var95), 1)} · `}
                {corrections > 0
                  ? `risk guard: ${corrections} correction${corrections > 1 ? "s" : ""}`
                  : "risk guard: no correction"}
              </p>
            </div>
          );
        })}
      </div>
      <p className="mt-6 text-[11.5px] leading-relaxed text-neutral-600">
        {`What the columns show is the risk guard: each profile’s bounds apply AFTER the optimiser, and the gap between the three allocations is exactly what they decided.`}
      </p>
    </div>
  );
}

/* ───────────────────────────── Résultat ───────────────────────────── */

function Resultat({ reco }: { reco: Recommandation }) {
  const hyp = reco.hypotheses;
  const perimees = hyp.vues_hors_de_leur_horizon;

  return (
    <div className="mt-16">
      {/* La carte d'identité de la recommandation : ses trois dates. Quand
          les vues sont sorties de leur horizon, l'alerte REMPLACE l'en-tête —
          c'est la donnée la plus importante de l'écran à ce moment-là. */}
      {/* Chaque phrase à interpolation est UNE expression littérale : le
          compilateur JSX de cette version supprime l'espace entre une
          expression et le texte adjacent selon la découpe des lignes — le
          rendu affichait « 30jours ». Mesuré dans le DOM, pas supposé, et un
          gabarit unique est immunisé contre tout reformatage. */}
      {perimees ? (
        <p className="flex gap-3 text-[13.5px] leading-relaxed text-quant-amber">
          <span className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-quant-amber" />
          <span>
            {`The views date from ${hyp.vues_datees_du} (${hyp.age_des_vues_jours} days ago): ` +
              `they have outlived the ${hyp.horizon_vues_jours}-day horizon they announced. ` +
              `This allocation describes a window that has already closed — ` +
              `re-run the agent chain before relying on it.`}
          </span>
        </p>
      ) : (
        <p className="font-mono text-[10.5px] uppercase tracking-[0.16em] text-neutral-600">
          {`created ${reco.creee_le} · market as of ${hyp.marche_arrete_le} · ` +
            `views from ${hyp.vues_datees_du} (${hyp.age_des_vues_jours} d)`}
        </p>
      )}

      <ProjectionDeLhorizon reco={reco} />

      <div className="mt-10 grid gap-x-14 gap-y-14 lg:grid-cols-[1.15fr_1fr]">
        <Repartition reco={reco} />
        <RisqueEtExplication reco={reco} />
      </div>
    </div>
  );
}

/**
 * Ce que l'horizon de détention décide — le bloc qui rend le sélecteur réel.
 *
 * Le coût de friction est une PERTE : `cout_cumule_pct` arrive positif du
 * serveur et le signe moins est posé ici, comme pour la VaR. Son hypothèse
 * est affichée avec lui — un chiffre d'estimation sans son hypothèse se lit
 * comme une mesure.
 */
function ProjectionDeLhorizon({ reco }: { reco: Recommandation }) {
  const h = reco.hypotheses.horizon;
  if (!h) return null;

  return (
    <div className="filet mt-8 pt-5">
      <p className="text-[13.5px] leading-relaxed text-neutral-300">
        {`Over your ${h.jours}-day horizon: ${h.rebalancements_prevus} ` +
          `rebalancings ahead` +
          (h.friction_estimee
            ? ` · estimated cumulative friction ${MINUS}${h.friction_estimee.cout_cumule_pct
                .toFixed(2)}% of capital`
            : "") +
          `. The allocation below does not change with the horizon: it is ` +
          `rebuilt at every rebalancing.`}
      </p>
      {h.friction_estimee && (
        <p className="mt-2 text-[11.5px] leading-relaxed text-neutral-600">
          {/* Littéraux aux espaces internes : la découpe JSX ne peut pas
              avaler d'espace, et « turnover » gagne son marqueur ⓘ. */}
          {`Estimate: ${h.rebalancements_prevus} rebalancings × average `}
          <Terme cle="turnover">turnover</Terme>
          {` ${formatPercentPlain(h.friction_estimee.turnover_par_rebalancement_suppose, 1)} ` +
            `× ${h.friction_estimee.bareme_tout_compris_pct
              .toFixed(2)}% fee schedule. ${h.friction_estimee.hypothese}`}
        </p>
      )}
    </div>
  );
}

/**
 * La répartition en euros — et ce que le garde-fou y a changé.
 *
 * `avant → après` n'apparaît que sur les lignes corrigées : c'est ce qui rend
 * une correction VISIBLE. Les montants suivent `poids` (après garde-fou), et
 * leur somme tombe juste par construction — plus forts restes, côté Python.
 */
function Repartition({ reco }: { reco: Recommandation }) {
  const garde = reco.garde_fou;
  const vues = reco.hypotheses.vues_utilisees;
  const lignes = Object.keys(reco.poids)
    .map((t) => ({
      ticker: t,
      poids: reco.poids[t] ?? 0,
      avant: garde.poids_avant[t] ?? 0,
      montant: reco.montants[t] ?? 0,
      corrige:
        garde.modifie &&
        Math.abs((garde.poids_apres[t] ?? 0) - (garde.poids_avant[t] ?? 0)) > 1e-6,
      vue: vues?.[t],
    }))
    .sort((a, b) => b.poids - a.poids);

  const total = lignes.reduce((s, l) => s + l.montant, 0);
  // Le seuil d'AFFICHAGE, pas un seuil de calcul : `clean_weights` tronque
  // déjà sous 1e-4 côté Python. Ici on décide seulement quelle ligne mérite
  // une explication.
  const estAZero = (p: number) => p < 0.0005;

  /**
   * ⚠️ **Deux causes très différentes menaient au même texte.**
   *
   * Un actif à 0 % parce que l'optimiseur n'en a pas voulu, et un actif à 0 %
   * parce que L'UTILISATEUR l'a exclu, recevaient tous deux « considered · the
   * optimiser held nothing here » — et la phrase sous le tableau attribuait à
   * l'optimiseur ce qu'une règle de l'utilisateur avait fait.
   *
   * C'est la pire forme du reproche déjà reçu sur les préférences : non
   * seulement l'écran n'aidait pas à voir qu'elles avaient mordu, mais il
   * disait le contraire. La liste vient des contraintes RÉELLEMENT appliquées
   * — celles que la réponse transporte — jamais des préférences courantes du
   * profil, qui peuvent avoir changé depuis.
   */
  const exclusParLutilisateur = new Set(
    ((reco.hypotheses.contraintes_utilisateur as { exclus?: string[] } | undefined)
      ?.exclus ?? []),
  );
  // La phrase du mécanisme ne parle QUE des zéros que l'optimiseur a produits.
  const aZero = lignes.filter(
    (l) => estAZero(l.poids) && !exclusParLutilisateur.has(l.ticker),
  );

  return (
    <div>
      <div className="filet-bas grid grid-cols-[1.15fr_1fr_1fr] gap-3 pb-3 font-mono text-[10px] uppercase tracking-[0.16em] text-white/35">
        <span>Asset</span>
        <span className="text-right">Weight</span>
        <span className="text-right">Amount</span>
      </div>
      {lignes.map((l) => (
        <div
          key={l.ticker}
          className="filet grid grid-cols-[1.15fr_1fr_1fr] items-baseline gap-3 py-4"
        >
          <span className="flex flex-col gap-1">
            <span className="flex items-baseline gap-2.5 text-[16px] tracking-[-0.015em] text-white/85">
              <span
                className="inline-block h-2 w-2 self-center rounded-full"
                style={{ background: tickerColor(l.ticker) }}
              />
              {tickerLabel(l.ticker)}
            </span>
            {/* ⚠️ **L'écran expliquait les ABSENCES et jamais les présences.**
                La vue de l'IA n'était rendue que sur les lignes à 0 % : on
                lisait BTC à 45 % sans un mot sur ce qui l'avait poussé là,
                alors que la donnée est dans la réponse pour CHAQUE actif.

                Une ligne à 0 % n'est pas une absence, et une ligne à 45 % n'est
                pas une évidence : les deux méritent la même phrase. Aucune
                donnée nouvelle, aucune requête de plus.

                ⚠️ Formulation prudente : la vue est l'entrée la plus LISIBLE,
                pas la cause unique — la covariance décide autant. « L'IA a
                choisi cet actif » serait faux. */}
            <span className="font-mono text-[10.5px] leading-relaxed text-neutral-500">
              {exclusParLutilisateur.has(l.ticker)
                ? "excluded by your own preferences — not by the model"
                : l.vue
                ? `AI view ${formatPercentPlain(l.vue.vue, 1)} over the period, confidence ${l.vue.confiance.toFixed(2)}`
                : estAZero(l.poids)
                ? "considered · the optimiser held nothing here"
                : "considered"}
            </span>
          </span>
          <span className="text-right font-mono text-[15px] tabular-nums text-neutral-300">
            {l.corrige && (
              <span className="mr-2 text-[12px] text-neutral-600">
                {formatPercentPlain(l.avant, 1)} →
              </span>
            )}
            {formatPercentPlain(l.poids, 1)}
          </span>
          <span className="text-right font-mono text-[15px] tabular-nums text-white">
            {`€${l.montant.toLocaleString("en-US", {
              minimumFractionDigits: 2,
              maximumFractionDigits: 2,
            })}`}
          </span>
        </div>
      ))}
      <div className="filet grid grid-cols-[1.15fr_1fr_1fr] gap-3 py-4">
        <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
          Total — the sum lands exactly
        </span>
        <span />
        <span className="text-right font-mono text-[15px] tabular-nums text-neutral-400">
          {`€${total.toLocaleString("en-US", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
          })}`}
        </span>
      </div>

      {/* Le MÉCANISME, dit une seule fois — pas répété sur chaque ligne.
          Formulation volontairement prudente : la vue est l'entrée la plus
          lisible, elle n'est pas la cause unique (la covariance décide
          autant). Écrire « l'IA a rejeté cet actif » serait faux. */}
      {/* ⚠️ Les préférences de l'utilisateur, dites AVANT le mécanisme du
          modèle : c'est la cause la plus proche de lui, et celle qu'il peut
          changer. La taire faisait passer sa propre règle pour une décision
          de l'optimiseur — exactement ce qui fait conclure que le produit
          n'écoute pas. */}
      {exclusParLutilisateur.size > 0 && (
        <p className="mesure mt-6 text-[12.5px] leading-relaxed text-neutral-400">
          {`Your preferences were applied: ${[...exclusParLutilisateur]
            .map((t) => tickerLabel(t))
            .join(", ")} ${exclusParLutilisateur.size === 1 ? "was" : "were"} excluded before the optimiser ran, so ${exclusParLutilisateur.size === 1 ? "it sits" : "they sit"} at 0% by your rule and not by the model's. Everything else below is the model's own doing.`}
        </p>
      )}

      {aZero.length > 0 && (
        <p className="mesure mt-6 text-[12.5px] leading-relaxed text-neutral-500">
          {`A 0% line is a result, not an omission. All ${lignes.length} assets are considered every time. The optimiser maximises the risk-adjusted expected return and never sells short, so whatever does not make the cut lands at exactly zero — here ${aZero
            .map((l) => tickerLabel(l.ticker))
            .join(", ")}. Change the views and the same asset can come back: over the 31 published periods, every one of the five is held at some point.`}
        </p>
      )}

      {garde.modifie && garde.journal.length > 0 && (
        <div className="mt-8">
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
            what the risk guard corrected, and why
          </p>
          <ul className="mt-4 space-y-2.5">
            {garde.journal.map((entree, i) => (
              <li key={i} className="flex gap-3 text-[12.5px] leading-relaxed text-neutral-400">
                <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-quant-cyan" />
                <span>{String(entree.raison ?? "")}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!garde.modifie && (
        <p className="mt-8 text-[12.5px] leading-relaxed text-neutral-600">
          {`The risk guard corrected nothing: the model’s allocation already fitted inside the bounds of the “${garde.profil}” profile.`}
        </p>
      )}
    </div>
  );
}

/**
 * Le risque en trois nombres, et l'explication en toutes lettres.
 *
 * La VaR citée est l'empirique — fenêtres glissantes. La mise à l'échelle en
 * √t existe dans la réponse mais n'est PAS reprise ici : c'est l'onglet
 * Risque qui montre les deux côte à côte, parce que là-bas leur écart EST le
 * propos. Ici on cite le chiffre défendable, seul.
 *
 * **Le rapport de risque peut légitimement manquer**, et l'ignorer a coûté un
 * écran blanc : sur une fenêtre trop courte (moins de 60 rendements), le
 * moteur refuse de produire un quantile de queue et la recommandation porte
 * `{indisponible: "..."}`. C'est un état VOULU — la répartition en euros
 * reste juste, et seul le bloc de risque doit se replier sur son message.
 */
function RisqueEtExplication({ reco }: { reco: Recommandation }) {
  const risque = reco.risque;

  if (!risqueEstDisponible(risque)) {
    return (
      <div>
        <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
          risk report unavailable
        </p>
        <p className="mt-4 max-w-[46ch] text-[13px] leading-relaxed text-neutral-400">
          {risque?.indisponible ??
            "The risk engine produced no report for this window."}
        </p>
        <p className="mt-4 max-w-[46ch] text-[12.5px] leading-relaxed text-neutral-600">
          The allocation opposite remains valid: it comes from the optimiser and
          the risk guard, neither of which depends on this report. What is
          missing is the extreme-loss measurement — and a refused measurement is
          worth more than one invented on too few observations.
        </p>
        <Explication reco={reco} />
      </div>
    );
  }

  const perte95 = risque.pertes_de_queue["95"];
  const conc = risque.concentration;

  return (
    <div>
      <div className="grid grid-cols-2 gap-x-10 gap-y-9 sm:grid-cols-3">
        <Mesure
          libelle={`extreme loss 95% · ${risque.horizon_jours} d`}
          definition={DEFINITIONS.var}
          // `historical_var` renvoie la perte en POSITIF (0,158 = « on perd
          // 15,8 % »). `formatPercent` préfixerait donc « + » — un signe de
          // GAIN sur une perte, sous une étiquette qui dit « perte ». Le
          // moteur de risque rend ce même champ en positif ; les
          // deux interfaces doivent raconter la même chose du même nombre.
          valeur={
            perte95?.var_horizon_empirique == null
              ? "—"
              : MINUS + formatPercentPlain(Math.abs(perte95.var_horizon_empirique), 1)
          }
          note="measured on rolling windows"
          accent
        />
        <Mesure
          libelle="annualised volatility"
          valeur={formatPercentPlain(risque.volatilite_annualisee, 1)}
          // « estimée sur », pas « fenêtre » : la première formulation
          // laissait croire que ces N jours devaient suivre l'horizon de
          // détention choisi — question posée, à raison. Ce sont N jours
          // d'HISTORIQUE, le paramètre audité du projet : l'horizon dit
          // jusqu'où l'on projette, la fenêtre dit depuis quoi l'on estime.
          // La définition de la FENÊTRE vit sur la note qui en parle ; le
          // libellé, lui, explique la volatilité — chaque ⓘ tient sa promesse.
          note={
            <Tooltip texte={DEFINITIONS.fenetreEstimation}>
              {`estimated over ${risque.fenetre.jours} d of history`}
            </Tooltip>
          }
          definition={GLOSSAIRE.volatility}
        />
        <Mesure
          libelle="effective assets"
          valeur={conc.nombre_effectif_actifs.toFixed(1)}
          note={`${tickerLabel(conc.actif_principal)} in front at ${formatPercentPlain(conc.poids_max, 0)}`}
          definition={
            "The inverse of the Herfindahl index: “you hold the equivalent of N " +
            "genuinely distinct lines”. Five assets that move together may only " +
            "be worth two."
          }
        />
      </div>

      {risque.avertissements.length > 0 && (
        <ul className="mt-10 space-y-2.5">
          {risque.avertissements.map((a, i) => (
            <li key={i} className="flex gap-3 text-[12.5px] leading-relaxed text-neutral-500">
              <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-quant-amber" />
              <span>{a}</span>
            </li>
          ))}
        </ul>
      )}

      <Explication reco={reco} />
    </div>
  );
}

/**
 * Ce que la recommandation dit d'elle-même, plus sa carte d'identité.
 *
 * Extrait pour être rendu dans les DEUX cas — risque disponible ou non. Les
 * mentions « aucune IA ne calcule les poids » et « ni conseil, ni exécution »
 * ne peuvent pas disparaître parce qu'un quantile manque : ce sont elles qui
 * cadrent ce que l'utilisateur a sous les yeux.
 */
function Explication({ reco }: { reco: Recommandation }) {
  const [ouvert, setOuvert] = useState(false);
  return (
    <div className="filet mt-10 pt-6">
      {/* « Why this allocation? » est une QUESTION, pas une étiquette — et
          c'est la première que pose quelqu'un qui vient de voir des poids
          apparaître. Mesuré au parcours utilisateur : l'explication existait
          déjà, sous un titre (« what this recommendation means ») que
          personne ne lisait comme une réponse à sa question.

          Elle est REPLIÉE par défaut : la répartition en euros est ce qu'on
          vient chercher, et six paragraphes entre elle et le reste la
          noieraient. Le contenu, lui, ne change pas d'un mot — il vient du
          serveur, qui seul sait ce que le garde-fou a corrigé. */}
      <button
        type="button"
        aria-expanded={ouvert}
        onClick={() => setOuvert((o) => !o)}
        className="flex w-full items-baseline justify-between gap-4 text-left transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
      >
        <span className="font-mono text-[11px] uppercase tracking-[0.18em] text-neutral-300">
          Why this allocation?
        </span>
        <span aria-hidden className="font-mono text-[11px] text-quant-cyan">
          {ouvert ? "−" : "+"}
        </span>
      </button>
      {!ouvert && (
        <p className="mt-2 text-[12.5px] leading-relaxed text-neutral-500">
          The views, the risk bounds that applied, and what would make this
          recommendation wrong.
        </p>
      )}
      {ouvert && (
      <>
      <ul className="mt-4 space-y-3">
        {reco.explication.map((phrase, i) => (
          <li key={i} className="text-[13px] leading-relaxed text-neutral-400">
            {phrase}
          </li>
        ))}
      </ul>
      <CeQuiPourraitLaRendreFausse reco={reco} />
      </>
      )}

      <p className="mt-8 font-mono text-[10.5px] leading-relaxed text-neutral-700">
        {`${reco.identifiant} · window ${hypFenetre(reco)} · assumed fees ` +
          `${formatPercentPlain(reco.hypotheses.bareme_frais_tout_compris, 2)} all-in`}
      </p>
    </div>
  );
}

/**
 * « Qu'est-ce qui pourrait la rendre fausse ? »
 *
 * **C'est la section la plus importante de l'écran, et elle manquait.**
 *
 * Le projet a mesuré que sa propre stratégie n'est pas distinguable du hasard,
 * que la consistance ne prédit pas l'erreur, et que le classement bascule à
 * 0,008 % de frais. Une interface qui produirait une répartition en euros sans
 * porter ces limites en face de l'utilisateur ferait exactement ce que quinze
 * écrans de démonstration s'interdisent — et ce serait le seul endroit du
 * projet à le faire, celui où un chiffre sort en euros.
 *
 * Les limites ne sont pas décoratives : chacune est un résultat mesuré, avec
 * son ordre de grandeur. Une liste de précautions vagues (« les marchés sont
 * risqués ») serait pire que rien, parce qu'elle donnerait l'apparence de la
 * prudence sans son contenu.
 *
 * Ce qui est DÉRIVÉ de la réponse est marqué comme tel ; le reste est une
 * propriété du dispositif, vraie pour toute recommandation qu'il produit.
 */
function CeQuiPourraitLaRendreFausse({ reco }: { reco: Recommandation }) {
  const hyp = reco.hypotheses;
  const limites: { titre: string; detail: string }[] = [
    {
      titre: "The measured advantage cannot be told apart from chance",
      detail:
        "Over the 31 backtest periods, the strategy that produces these views " +
        "leads buy-and-hold Bitcoin by 0.20 points on gross return, and falls " +
        "behind once fees are paid. The bootstrap gives a 50.6% chance that " +
        "the gross advantage is real: one coin flip.",
    },
    {
      titre: "The confidence the model shows does not measure its reliability",
      detail:
        "It comes from the dispersion of several answers to the same question. " +
        "Once view magnitude is partialled out it no longer predicts the error " +
        "(ρ = −0.046, p = 0.61): it measures the model’s timidity, not its " +
        "accuracy.",
    },
    {
      titre: "The ranking flips for almost no fees at all",
      detail:
        `This allocation assumes ${formatPercentPlain(hyp.bareme_frais_tout_compris, 2)} ` +
        "all-in per trade. Eight tenths of a basis point are enough to change " +
        "the strategy’s rank — the result survives no real fee schedule.",
    },
    {
      titre: "The views describe the recent past, not the future",
      detail:
        `They were produced on ${hyp.vues_datees_du ?? "—"} for a ` +
        `${hyp.horizon_vues_jours}-day horizon, over an estimation window of ` +
        `${hypFenetre(reco)}. The predicted direction is correct 47.1% of the ` +
        "time on the backtest: directional quality is that of chance.",
    },
  ];

  return (
    <div className="mt-9">
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-600">
        what could make it wrong
      </p>
      <ul className="mt-4 space-y-4">
        {limites.map((l) => (
          <li key={l.titre}>
            <p className="text-[13px] leading-snug text-neutral-300">{l.titre}</p>
            <p className="mt-1 max-w-[52ch] text-[12px] leading-relaxed text-neutral-600">
              {l.detail}
            </p>
          </li>
        ))}
      </ul>
      {/* Ce qui reste ici est un fait d'architecture, pas une mention légale :
          il n'existe aucun chemin de code vers un courtier. La formule
          « outil de recherche — » qui l'introduisait est partie avec les
          autres. C'est le seul écran du site qui sort un montant en euros,
          donc le seul où le dire ait une utilité. */}
      <p className="mt-6">
        <Badge ton="alerte">no order is ever executed</Badge>
      </p>
    </div>
  );
}

function hypFenetre(reco: Recommandation): string {
  return reco.hypotheses.fenetre_estimation.replace("->", "→");
}

function Mesure({
  libelle,
  valeur,
  note,
  accent = false,
  definition,
}: {
  libelle: string;
  valeur: string;
  note: ReactNode;
  accent?: boolean;
  /** Ce que le mot veut dire. Un renvoi vers un glossaire en bas de page
   *  revient à ne pas l'expliquer. */
  definition?: string;
}) {
  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-neutral-600">
        {definition ? <Tooltip texte={definition}>{libelle}</Tooltip> : libelle}
      </p>
      <p
        className={`mt-2 font-mono text-[30px] tabular-nums tracking-[-0.03em] ${
          accent ? "text-white" : "text-neutral-300"
        }`}
      >
        {valeur}
      </p>
      <p className="mt-1 text-[11.5px] leading-snug text-neutral-600">{note}</p>
    </div>
  );
}
