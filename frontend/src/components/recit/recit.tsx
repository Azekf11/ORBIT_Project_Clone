"use client";

import { motion } from "motion/react";
import { ScrollCue, ScrollFade, Stage } from "@/components/scroll/stage";
import { RaccourcisFlottants } from "@/components/ui/raccourcis";
import { GiantStat, StageEyebrow, StatCaption } from "@/components/scroll/giant-stat";
import { BlackLittermanScene } from "@/components/scroll/bl-scene";
import { AllocationScene, VerdictScene } from "@/components/scroll/allocation-scene";
import { TodayScene } from "@/components/scroll/today-scene";
import { AccueilScene } from "@/components/scroll/accueil-scene";
import {
  CarteDeChapitre,
  usePlansCinematiques,
  type PlanCharge,
} from "@/components/scroll/sequence-cinematique";
import { CHAPITRES_ILLUSTRES } from "@/lib/chapitres";
import { PipelineScene } from "@/components/scroll/pipeline-scene";
import { SalleDesAgents } from "@/components/agents/salle-des-agents";
import { AtelierRecommandation } from "@/components/recommandation/atelier-recommandation";
import { BootstrapScene } from "@/components/scroll/bootstrap-scene";
import { ClassementScene } from "@/components/scroll/classement-scene";
import { CalibrationScene } from "@/components/scroll/calibration-scene";
import { FraisScene, MargeDerisoire } from "@/components/scroll/frais-scene";
import { RegimesScene } from "@/components/scroll/regimes-scene";
import { RisqueIndisponible, RisqueScene } from "@/components/scroll/risque-scene";
import { PuissanceScene } from "@/components/scroll/puissance-scene";
import { messageDe, valeurOuNull } from "@/lib/api";
import type {
  AgentsReport,
  AnalysesData,
  BLDiagnostics,
  DashboardData,
} from "@/lib/types";

/**
 * LE RÉCIT — l'assemblage des scènes, et rien d'autre.
 *
 * **Pourquoi il ne vit plus dans `page.tsx`.** La page orchestrait seize
 * scènes en plus de charger les données, de gérer ses trois écrans d'attente
 * et de composer son habillage : elle était devenue le framework de
 * l'application. Toute modification du récit — insérer une scène, en
 * réordonner deux — obligeait à relire une page qui parle aussi de `fetch`,
 * de `useEffect` et de mesure de défilement.
 *
 * Le partage est celui-ci, et il tient en une phrase : **la page va chercher
 * les données et décide s'il y a de quoi raconter ; le récit raconte.**
 *
 * ## L'ordre des scènes EST l'argument
 *
 * Il n'est pas décoratif et il ne se réarrange pas librement. Deux exemples
 * qui coûteraient cher à inverser :
 *
 *  - la **puissance** vient juste après le **bootstrap**. Séparées, les deux
 *    scènes disent deux choses ; enchaînées, elles n'en disent qu'une, et
 *    solide : « pas distinguable du hasard », puis « le dispositif ne pouvait
 *    rien distinguer » ;
 *  - le **balayage du seuil** suit immédiatement le découpage en régimes.
 *    Montrer le découpage sans son balayage présenterait un échantillonnage
 *    qui s'est bien passé comme s'il était un résultat.
 *
 * ## Ce qui n'est PAS une scène, et pourquoi
 *
 * L'atelier de recommandation et la salle des agents sont des composants
 * ordinaires, hors défilement. On y revient, on y tape un montant, on regarde
 * une chaîne tourner pendant trois minutes : les accrocher à une progression
 * de défilement obligerait à tenir la molette immobile pendant ce temps.
 */
export function Recit({
  data,
  analyses,
  report,
  diag,
}: {
  data: DashboardData;
  analyses: AnalysesData | null;
  /** Déjà extraits par la page : c'est leur ABSENCE qui lui fait afficher
   *  l'écran d'installation, donc ils sont garantis non nuls ici. */
  report: AgentsReport;
  diag: BLDiagnostics;
}) {
  const backtest = data ? valeurOuNull(data.backtest) : null;
  const today = data?.today ? valeurOuNull(data.today) : null;
  const robustesse = data ? valeurOuNull(data.robustesse) : null;

  // Habillage optionnel : `null` tant que les trois plans ne se décodent pas.
  // Un clone frais du dépôt n'a pas les images et n'a donc pas cette scène —
  // le reste du récit est identique.
  const plans = usePlansCinematiques();

  const calibration = analyses ? valeurOuNull(analyses.calibration) : null;
  const frais = analyses ? valeurOuNull(analyses.frais) : null;
  const risque = analyses ? valeurOuNull(analyses.risque) : null;
  const puissance = analyses ? valeurOuNull(analyses.puissance) : null;

  // Moyennes pondérées par la CAPITALISATION : un prior d'équilibre est par
  // construction une grandeur de marché, moyenner USDT et BTC à parts égales
  // n'aurait aucun sens financier.
  const assets = Object.entries(diag.per_asset);
  const totalCap = assets.reduce((s, [, a]) => s + a.market_cap, 0) || 1;
  const capWeighted = (pick: (a: (typeof assets)[number][1]) => number) =>
    assets.reduce((s, [, a]) => s + pick(a) * a.market_cap, 0) / totalCap;

  const marketImplied = capWeighted((a) => a.prior);
  const investorView = capWeighted((a) => a.view);

  // Actif dont le modèle déplace le plus la vue : c'est celui qui illustre le
  // mieux ce que Black-Litterman fait, donc celui qu'on met en scène.
  const showcaseTicker =
    assets.length > 0
      ? assets.reduce((best, cur) =>
          Math.abs(cur[1].shift) > Math.abs(best[1].shift) ? cur : best,
        )[0]
      : "BTC-USD";

  return (
      <main className="relative">
        {/* ─────────────── 1. Accueil ───────────────
            Trois temps : ce que c'est, ce que ça a donné, ce qu'on va voir.
            Elle remplace l'ancienne accroche, qui posait un titre et
            enchaînait — un lecteur qui arrivait n'avait aucun cadre pour
            interpréter les quinze écrans suivants. */}
        <Stage height="340vh">
          {(p) => (
            <>
              {/* `EtatIndisponible` n'est PAS superposé ici : la colonne de
                  droite de l'accueil porte déjà l'absence de marché, et le
                  bloc flottant se posait par-dessus le texte. */}
              <AccueilScene
                progress={p}
                backtest={backtest}
                today={today}
                messageMarche={data.today ? messageDe(data.today) : null}
                marcheEnCours={data.today === null}
              />
              <ScrollCue progress={p} />
            </>
          )}
        </Stage>

        {/* ────── Carte du chapitre 01 ──────
            Les trois images de synthèse ne forment plus un bloc : chacune
            OUVRE un chapitre et porte son numéro, son titre et sa ligne de
            contexte. Voir `lib/chapitres.ts` pour le choix des trois. */}
        <Chapitre plans={plans} rang={0} />

        {/* ────── ACTE I · la carte du mécanisme, avant le détail ──────
            REMONTÉE AVANT le marché. Elle donne les six étapes d'un coup
            d'œil, donc elle sert de plan de lecture pour tout l'acte I. Elle
            se trouvait ENTRE les deux scènes du marché — le tableau du jour
            puis le chiffre d'équilibre — et coupait en deux un même sujet :
            on quittait le marché pour un schéma, puis on y revenait. */}
        <Stage height="450vh" id="pipeline">
          {(p) => <PipelineScene progress={p} />}
        </Stage>

        {/* ────────── ACTE I · 1. Le marché, aujourd'hui ────────── */}
        {today && (
          <Stage height="160vh" id="aujourdhui">
            {(p) => <TodayScene progress={p} today={today} />}
          </Stage>
        )}

        {/* ────── ACTE I · 1 bis. Ce que le marché implique déjà ────── */}
        <Stage height="170vh" id="marche">
          {(p) => (
            <div className="flex flex-col items-center px-6 text-center">
              <StageEyebrow progress={p}>The market</StageEyebrow>
              <ScrollFade progress={p} className="mt-8" scaleFrom={0.9} scaleTo={1.12}>
                <GiantStat
                  progress={p}
                  value={marketImplied}
                  className="text-[74px] text-neutral-100 glow-soft sm:text-[150px]"
                />
              </ScrollFade>
              <StatCaption
                progress={p}
                className="mt-10 max-w-lg text-[15px] leading-relaxed text-neutral-400"
              >
                This is the equilibrium return{" "}
                <strong className="text-neutral-200">already priced in</strong>{" "}
                {`by the market over ${diag.horizon_days ?? 30} days, derived from market capitalisations. No forecast in there: only what the sum of existing positions implies.`}
              </StatCaption>
            </div>
          )}
        </Stage>

        {/* ─────────────── 3. Les agents ─────────────── */}
        <Stage height="170vh" id="agents">
          {(p) => (
            <div className="flex flex-col items-center px-6 text-center">
              <StageEyebrow progress={p}>The agents</StageEyebrow>
              <ScrollFade progress={p} className="mt-8" scaleFrom={0.9} scaleTo={1.12}>
                <GiantStat
                  progress={p}
                  value={investorView}
                  className="text-[74px] text-quant-cyan glow-cyan sm:text-[150px]"
                />
              </ScrollFade>
              <StatCaption
                progress={p}
                className="mt-10 max-w-lg text-[15px] leading-relaxed text-neutral-400"
              >
                This is what the analysts think, over the same horizon. Their
                confidence is not declared: it is{" "}
                <strong className="text-neutral-200">
                  measured from the dispersion
                </strong>{" "}
                of repeated answers to the identical question.
              </StatCaption>
            </div>
          )}
        </Stage>

        {/* ─────────────── ACTE I · 3. La consistance ───────────────
            REMONTÉE ICI depuis la fin de la mise à l'épreuve, et c'est le
            déplacement qui change le plus la lisibilité du récit. La question
            « peut-on croire ce que disent les agents ? » se pose au moment
            précis où on vient de les rencontrer — pas douze écrans plus loin,
            au milieu du bootstrap, quand le lecteur a cessé d'y penser.

            Le résultat reste NÉGATIF et présenté comme tel : la consistance
            mesure la timidité d'une vue, pas sa fiabilité. Le remonter n'est
            pas l'adoucir — c'est le mettre là où il répond à une question que
            le lecteur vient de se poser. */}
        {calibration && (
          <Stage height="410vh" id="calibration">
            {(p) => <CalibrationScene progress={p} rapport={calibration} />}
          </Stage>
        )}

        {/* ─────────────── ACTE I · 4. Black-Litterman ───────────────
            Le point où l'IA rend la main aux mathématiques. */}
        <Stage height="250vh" id="modele">
          {(p) => (
            <BlackLittermanScene progress={p} diag={diag} ticker={showcaseTicker} />
          )}
        </Stage>

        {/* ─────────────── ACTE I · 5. Le garde-fou ───────────────
            REMONTÉE ICI depuis la toute fin de la mise à l'épreuve. Le
            garde-fou BORNE la sortie de l'optimiseur : le montrer après
            l'allocation revenait à expliquer la contrainte une fois le
            résultat déjà admis. Entre le modèle et l'allocation, il se lit
            pour ce qu'il est — la dernière étape avant qu'un poids existe. */}
        {analyses && (
          <Stage height={risque ? "260vh" : "180vh"} id="risque">
            {(p) =>
              risque ? (
                <RisqueScene progress={p} risque={risque} />
              ) : (
                <RisqueIndisponible progress={p} message={messageDe(analyses.risque)} />
              )
            }
          </Stage>
        )}

        {/* ─────────────── ACTE I · 6. L'allocation ───────────────
            La conclusion du premier acte : vues → mathématiques → bornes. */}
        <Stage height="150vh" id="allocation">
          {(p) => <AllocationScene progress={p} report={report} />}
        </Stage>

        {/* ══════════ Passage ACTE I → ACTE II ══════════ */}
        <TransitionDActe
          id="acte-preuve"
          eyebrow="Act II · Evidence"
          question="The machine is built. Did it ever work?"
          contenu="31 historical evaluation periods, nine strategies replayed on the same price path, and a ranking whose leader changes ten times."
        />

        {/* ────── Carte du chapitre 03 : le passé rejoué ────── */}
        <Chapitre plans={plans} rang={1} />

        {/* ─────────────── 6. Le verdict ─────────────── */}
        {backtest && (
          <Stage height="190vh" id="verdict">
            {(p) => <VerdictScene progress={p} results={backtest} />}
          </Stage>
        )}

        {/* ────── 6 bis. Le classement rejoué période par période ────── */}
        {backtest && (
          <Stage height="440vh" id="classement">
            {(p) => <ClassementScene progress={p} backtest={backtest} />}
          </Stage>
        )}

        {/* ══════════ Passage ACTE II → ACTE III ══════════ */}
        <TransitionDActe
          id="acte-epreuve"
          eyebrow="Act III · Scrutiny"
          question="A backtest is not a proof. Let's try to break it."
          contenu="Trading fees, bootstrap resampling, statistical power and market regimes — including two hypotheses this project tested and refuted."
        />

        {/* ────── Carte du chapitre 04 : la mise à l'épreuve ────── */}
        <Chapitre plans={plans} rang={2} />

        {/* ────── ACTE III · 9. Les frais : d'où vient la troisième place ────── */}
        {frais && (
          <Stage height="460vh" id="frais">
            {(p) => (
              <FraisScene progress={p} rapport={frais} backtest={backtest} />
            )}
          </Stage>
        )}
        {frais && backtest && (
          <Stage height="150vh" id="marge">
            {(p) => (
              <MargeDerisoire progress={p} backtest={backtest} rapport={frais} />
            )}
          </Stage>
        )}

        {/* ────── 7. Le bootstrap : l'écart n'est pas distinguable du hasard ────── */}
        {backtest && (
          <Stage height="350vh" id="robustesse">
            {(p) => (
              <BootstrapScene
                progress={p}
                backtest={backtest}
                robustesse={robustesse}
              />
            )}
          </Stage>
        )}

        {/* ────── 7 bis. La puissance : le bootstrap ne pouvait rien voir ──────
            Elle vient JUSTE APRÈS le bootstrap, et c'est l'ordre qui fait
            l'argument : « pas distinguable du hasard » puis « le dispositif
            ne pouvait rien distinguer ». Séparées, les deux scènes disent
            deux choses ; enchaînées, elles en disent une seule et solide. */}
        {puissance && (
          <Stage height="330vh" id="puissance">
            {(p) => <PuissanceScene progress={p} rapport={puissance} />}
          </Stage>
        )}

        {/* ────── 7 ter. Les régimes : la seule piste qui survit ────── */}
        {robustesse?.regimes && (
          <Stage height="300vh" id="regimes">
            {(p) => (
              <RegimesScene progress={p} robustesse={robustesse} backtest={backtest} />
            )}
          </Stage>
        )}

        {/* ══════════ Passage ACTE III → ACTE IV ══════════
            La question qui rend l'atelier légitime. Sans elle, le formulaire
            arrivait après quinze écrans de statistiques comme une calculette
            posée là ; après elle, il est l'application de tout ce qui
            précède. */}
        <TransitionDActe
          id="acte-aujourdhui"
          eyebrow="Act IV · Today"
          question="So what would this model actually recommend today?"
          contenu="Turning the research into a portfolio decision: a capital amount and a risk profile go in, a dated euro allocation comes out."
        />

        {/* La couche produit — un formulaire, pas une scène : on y revient,
            on y tape un montant, on compare deux profils. L'accrocher au
            défilement obligerait à tenir la molette immobile en tapant. */}
        <AtelierRecommandation />

        {/* La salle des agents n'est PAS une scène de scrollytelling : elle
            se lit d'un bloc et se met à jour toute seule pendant qu'on la
            regarde. La coller à une progression de défilement obligerait à
            rester immobile au bon endroit pendant trois minutes. */}
        <SalleDesAgents />

        <MethodFooter report={report} />

        {/* L'accès direct aux deux écrans interactifs, visible dès qu'on a
            quitté l'accueil — dont le sommaire cliquable fait le même travail
            en mieux tant qu'il est à l'écran. */}
        <RaccourcisFlottants />
      </main>
  );
}

/**
 * Le passage d'un acte au suivant — une respiration, pas un écran de plus.
 *
 * **Ce que ça répare.** Le récit enchaînait l'allocation et le backtest sans
 * rien dire : le lecteur passait d'« voici le portefeuille » à « voici des
 * statistiques » sans savoir qu'on venait de changer de question. Trois
 * charnières existaient dans le raisonnement sans exister à l'écran —
 * le modèle est construit → a-t-il marché ? → peut-on y croire ? → que
 * ferait-il aujourd'hui ?
 *
 * **Aucun élément visuel nouveau.** `StageEyebrow` et `ScrollFade` sont ceux
 * de toutes les autres scènes, la typographie est `display-m` du système, et
 * la progression vient du même `Stage`. Une charnière qui introduirait sa
 * propre grammaire visuelle ferait exactement ce qu'on cherche à éviter :
 * donner l'impression de changer de site en changeant de chapitre.
 *
 * `id` est une ANCRE : le sommaire y mène, et `test_contrat_web.py` vérifie
 * que chaque ancre déclarée existe réellement dans le rendu.
 */
function TransitionDActe({
  id,
  eyebrow,
  question,
  contenu,
}: {
  id: string;
  eyebrow: string;
  question: string;
  /**
   * Ce que l'acte CONTIENT, en une ligne — ajouté le 2026-08-10.
   *
   * La charnière posait une question et laissait le lecteur la traverser sans
   * savoir combien d'écrans elle ouvrait ni sur quoi. Une ligne de contenu
   * (« fees, bootstrap, statistical power, regimes ») transforme la charnière
   * en panneau indicateur : on sait ce qui vient, donc on peut décider de le
   * lire ou d'utiliser le sommaire flottant. C'est le même geste que le
   * `detail` des chapitres de l'accueil.
   */
  contenu: string;
}) {
  // 140vh : assez pour que la charnière occupe l'écran seule un instant —
  // c'est tout son rôle — sans devenir une scène qu'on croit devoir lire.
  // Mesurée : elle n'apporte plus rien passé la moitié de son trajet.
  return (
    <Stage height="140vh" id={id}>
      {(p) => (
        <div className="flex flex-col items-center px-6 text-center">
          <StageEyebrow progress={p}>{eyebrow}</StageEyebrow>
          <ScrollFade progress={p} className="mt-10" scaleFrom={0.94} scaleTo={1.06}>
            <p className="display-m mesure text-balance text-neutral-100">
              {question}
            </p>
          </ScrollFade>
          <StatCaption
            progress={p}
            className="mt-6 max-w-md text-[13.5px] leading-relaxed text-neutral-400"
          >
            {contenu}
          </StatCaption>
        </div>
      )}
    </Stage>
  );
}

/**
 * Une carte de chapitre, ou rien du tout.
 *
 * **Rien du tout est le cas par défaut** : les trois images de synthèse ne
 * sont pas versionnées, donc un clone frais du dépôt — et la CI — ne les a
 * pas. Une carte qui se monterait quand même ferait défiler trois écrans de
 * noir au milieu du récit, et le site n'aurait l'air cassé que pour ceux qui
 * ne l'ont pas construit.
 *
 * `rang` désigne la carte (0, 1, 2), pas le chapitre : c'est
 * `CHAPITRES_ILLUSTRES` qui fait la correspondance, et c'est lui aussi qui
 * décide de la transition. Passer le numéro de chapitre ici obligerait à le
 * répéter à deux endroits.
 */
function Chapitre({ plans, rang }: { plans: PlanCharge[] | null; rang: number }) {
  if (!plans) return null;
  const { index, transition } = CHAPITRES_ILLUSTRES[rang];
  return (
    <Stage height="300vh" id={`chapitre-${index + 1}`}>
      {(p) => (
        <CarteDeChapitre
          progress={p}
          plan={plans[rang]}
          index={index}
          transition={transition}
        />
      )}
    </Stage>
  );
}

/**
 * Le pied de page — apparition liée à sa PROPRE entrée dans le cadre, pas à
 * une progression de document.
 *
 * **Le défaut corrigé se mesurait, pas se relisait** : tout en bas de page,
 * l'opacité calculée du pied valait `0`. Sa fenêtre était
 * `useTransform(scrollYProgress, [0.93, 0.99], [0, 1])`, donc suspendue à la
 * hauteur du document — or cette hauteur CHANGE après le premier rendu, quand
 * les analyses ajoutent quatre scènes. La mesure de `useScroll()` et la
 * réalité divergent, et le pied ne s'affiche jamais : la méthode et les
 * sources restaient invisibles.
 *
 * `whileInView` ne dépend d'aucune mesure globale : le pied apparaît quand il
 * entre dans le cadre, ce qui est exactement ce qu'on veut dire. `once` évite
 * qu'il clignote si l'on remonte puis redescend.
 */
function MethodFooter({ report }: { report: AgentsReport }) {
  return (
    <motion.footer
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.3 }}
      transition={{ duration: 0.6, ease: "easeOut" }}
      className="relative mx-auto max-w-2xl px-6 pb-28 pt-16 text-center"
    >
      <p className="font-mono text-[10.5px] uppercase tracking-[0.26em] text-neutral-600">
        Method
      </p>
      <p className="mt-5 text-[13px] leading-relaxed text-neutral-500">
        {`Views produced by ${report.fournisseurs?.modele_vues ?? "—"}, audits by ${report.fournisseurs?.modele_audit ?? "—"} · ${report.n_appels_llm} model calls · ${report.horizon_jours}-day horizon. In backtest, views must come from a model whose knowledge cutoff precedes the period being tested.`}
      </p>
      {/* La phrase « ceci est un outil de recherche, pas un conseil en
          investissement » fermait ce pied de page. Elle est partie : elle ne
          dit rien que le site n'ait déjà démontré sur quinze écrans, et une
          mention de ce type se lit comme une formalité, pas comme un
          résultat. Ce qui reste est vérifiable — les cinq sources sont
          nommées, et « aucune donnée simulée » est une contrainte tenue par
          `strict_mode=True` dans tout le backend. */}
      <p className="mt-4 text-[12px] leading-relaxed text-neutral-600">
        Real sources only: Binance, Kraken, Coinbase, CoinGecko, FRED. No
        simulated data — an unavailable source raises an exception, never a
        fallback value.
      </p>
    </motion.footer>
  );
}
