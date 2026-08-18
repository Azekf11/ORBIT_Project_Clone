-- L'archive de marché — garder ce que le système a réellement VU.
--
-- ## Pourquoi cette table existe
--
-- Deux demandes indépendantes se rejoignent ici, et c'est ce qui justifie la
-- table plutôt qu'un simple cache :
--
-- 1. **la rétention** est demandée : les données de marché et les backtests
--    doivent être conservés sur la durée, au lieu d'être recollectés à
--    chaque exécution ;
-- 2. **la priorité n°1 de la revue externe** — la provenance — est mesurée
--    comme cassée EN AMONT : `docs/research/provenance-des-decisions.md`
--    établit que les entrées des agents sont stockées **0 fois sur 155**. Les
--    prix horodatés sont l'un des deux maillons manquants.
--
-- Une seule table répond aux deux : ce que l'API a collecté un jour donné
-- reste écrit, daté, avec sa source.
--
-- ## ⚠️ Ce que cette table N'EST PAS
--
-- Elle **ne remplace aucun chiffre publié**. `backtest_progress.json` et
-- `backtest_results.json` restent gelés dans le dépôt et font foi ; cette
-- table archive le flux LIVE, à partir d'aujourd'hui. Confondre les deux
-- rouvrirait le défaut n°1 du projet — deux chiffres plausibles, aucun moyen
-- de savoir lequel fait foi.
--
-- Elle **n'est pas non plus une base vectorielle**, et la question a été
-- posée : voir `docs/vector-database-decision.md`. Ce sont des NOMBRES
-- interrogés par date et par actif — exactement ce qu'un index B-tree sert, et
-- exactement ce qu'une recherche par similarité ne sert pas.
--
-- ## Le modèle de données
--
-- Une ligne par (date, actif). Pas de JSONB : chaque champ est filtré ou agrégé
-- individuellement, donc c'est une COLONNE — la règle de partage du dépôt,
-- « est une colonne ce qu'on filtre, est du JSONB ce qu'on relit en bloc ».

CREATE TABLE IF NOT EXISTS public.market_daily (
  -- La date de la COTATION, pas celle de la collecte : c'est elle qui indexe
  -- une série temporelle, et deux collectes du même jour ne doivent pas
  -- produire deux vérités.
  quote_date  date        NOT NULL,
  ticker      text        NOT NULL,
  close       double precision NOT NULL,
  -- La capitalisation est facultative : CoinGecko exige une clé, et l'API
  -- doit pouvoir archiver les prix même quand elle manque. Un zéro inventé
  -- serait une donnée fabriquée — principe n°1.
  market_cap  double precision,
  -- D'où vient la ligne. Sans ce champ, une archive devient invérifiable dès
  -- que la source change : « d'où sort ce prix » n'aurait plus de réponse.
  source      text        NOT NULL,
  collected_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT market_daily_pk PRIMARY KEY (quote_date, ticker),
  -- Un prix négatif ou nul n'est pas une cotation : c'est un défaut de
  -- collecte, et le laisser entrer contaminerait toute série qui le traverse.
  CONSTRAINT market_daily_close_positif CHECK (close > 0),
  CONSTRAINT market_daily_cap_positive CHECK (market_cap IS NULL OR market_cap > 0),
  CONSTRAINT market_daily_source_bornee CHECK (length(source) BETWEEN 1 AND 64)
);

-- Le seul motif de lecture réel : « la série de cet actif sur cette période ».
-- L'ordre des colonnes suit ce motif ; l'inverse imposerait un balayage.
CREATE INDEX IF NOT EXISTS market_daily_serie
  ON public.market_daily (ticker, quote_date DESC);

COMMENT ON TABLE public.market_daily IS
  'Archive du flux de marché LIVE : une ligne par (date, actif), avec sa '
  'source. NE fait PAS foi pour les chiffres publiés, qui restent gelés dans '
  'les JSON du dépôt.';

-- ─────────────────────────── RLS ───────────────────────────
--
-- ⚠️ Cette table n'appartient à PERSONNE, et c'est ce qui la distingue de
-- toutes les autres du schéma. `profiles`, `portfolio_versions` et les
-- préférences portent un `user_id` et se filtrent par `auth.uid()`. Ici il
-- n'y a pas de propriétaire : le prix du Bitcoin au 12 août est le même pour
-- tout le monde.
--
-- La conséquence est qu'il n'y a rien à ISOLER — mais tout à protéger en
-- ÉCRITURE. Une donnée de référence que n'importe quel compte pourrait
-- réécrire serait pire qu'absente : elle ferait mentir toute allocation qui
-- la traverse, sans qu'aucune isolation ne soit violée.
ALTER TABLE public.market_daily ENABLE ROW LEVEL SECURITY;

-- Lecture ouverte, y compris anonyme : ORBIT est explorable sans compte, et
-- ces données sont publiques par nature (elles viennent de Binance et Kraken).
DROP POLICY IF EXISTS market_daily_lecture_publique ON public.market_daily;
CREATE POLICY market_daily_lecture_publique
  ON public.market_daily FOR SELECT
  USING (true);

-- ⚠️ AUCUNE politique d'écriture. Sous RLS, l'absence de politique INTERDIT
-- l'opération : `anon` et `authenticated` ne peuvent donc ni insérer, ni
-- modifier, ni supprimer. Seule la clé de service — qui contourne RLS et ne
-- quitte jamais le serveur — écrit ici.
--
-- On ferme AUSSI la porte au niveau des droits, et pas seulement des
-- politiques : la leçon de la migration 0005 est que `REVOKE ... FROM anon`
-- ne retire rien tant que `PUBLIC` porte le droit.
--
-- ⚠️ Les rôles `anon` et `authenticated` sont propres à Supabase : le
-- Postgres jetable de `verifier.sh` ne les a pas, et un `REVOKE` nu y échoue
-- avec « role does not exist ». L'en-tête de ces migrations promet d'être
-- compatible AVEC ET SANS Supabase — la promesse se tient ici comme en 0003.
REVOKE INSERT, UPDATE, DELETE ON public.market_daily FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE INSERT, UPDATE, DELETE ON public.market_daily FROM anon;
    GRANT SELECT ON public.market_daily TO anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE INSERT, UPDATE, DELETE ON public.market_daily FROM authenticated;
    GRANT SELECT ON public.market_daily TO authenticated;
  END IF;
END $$;
