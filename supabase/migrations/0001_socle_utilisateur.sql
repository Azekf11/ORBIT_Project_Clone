-- ORBIT — le socle multi-utilisateur.
--
-- Quatre tables, pas quarante. Chacune existe parce qu'une question réelle
-- s'y répond ; les entités écartées le sont explicitement en fin de fichier,
-- avec leur raison — une table qu'on ajoute « au cas où » est une table que
-- personne ne sait requêter six mois plus tard.
--
-- ⚠️ CE FICHIER EST LA SOURCE DE VÉRITÉ DU SCHÉMA. Aucune modification à la
-- main dans le tableau de bord Supabase : un état de base non versionné ne se
-- rejoue pas, et c'est exactement le défaut que le projet combat côté données
-- scientifiques depuis le début.
--
-- Compatible Supabase ET Postgres nu : `auth.users` n'existe que chez
-- Supabase, donc la référence est posée conditionnellement (voir plus bas).
-- Les tests d'isolation tournent contre un Postgres local en conteneur, avec
-- le MÊME mécanisme que Supabase — `request.jwt.claims`.

-- ─────────────────────────────────────────────────────────────────────────
-- Le socle d'identité
-- ─────────────────────────────────────────────────────────────────────────
--
-- Chez Supabase, l'identité vit dans `auth.users` (géré par GoTrue : mot de
-- passe, e-mail, confirmation, refresh). On ne la duplique JAMAIS — on
-- s'y réfère. En Postgres nu (tests, développement local), on fabrique un
-- schéma `auth` minimal qui porte la seule chose dont le schéma applicatif a
-- besoin : un identifiant et la fonction `auth.uid()`.

-- ⚠️ **Le calque n'est créé QUE si `auth.users` n'existe pas.** Sur un vrai
-- projet Supabase, cette table appartient à `supabase_auth_admin` et le rôle
-- de migration n'a AUCUN droit sur le schéma `auth` : un
-- `CREATE TABLE IF NOT EXISTS auth.users` y échoue en
-- « permission denied for schema auth », parce que le contrôle de PERMISSION
-- précède celui d'EXISTENCE — `IF NOT EXISTS` ne protège de rien ici.
-- Constaté au premier `db push` réel, pas à la relecture.
--
-- La garde est donc une INTERROGATION du catalogue, exécutée avant toute
-- tentative : Supabase garde ses objets, Postgres nu reçoit le minimum.
DO $calque$
BEGIN
  IF to_regclass('auth.users') IS NULL THEN
    CREATE SCHEMA IF NOT EXISTS auth;
    CREATE TABLE auth.users (
      id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      email      text UNIQUE,
      created_at timestamptz NOT NULL DEFAULT now()
    );
  END IF;

  -- `auth.uid()` : l'identité de l'appelant, lue dans les claims du JWT que
  -- PostgREST/Supabase pose sur la session. C'est LE point sur lequel repose
  -- toute l'isolation — jamais un `user_id` envoyé par le navigateur.
  --
  -- Supabase fournit la SIENNE, et c'est elle qui fait autorité : on ne la
  -- remplace pas (on n'en aurait d'ailleurs pas le droit). Celle qui suit
  -- n'existe que pour les Postgres nus — conteneur de test, développement.
  --
  -- ⚠️ Le `nullif` porte sur la CHAÎNE, avant le cast en jsonb. Une première
  -- version castait d'abord : sur une requête anonyme, `request.jwt.claims`
  -- vaut la chaîne vide, et `''::jsonb` LÈVE — donc `auth.uid()` explosait
  -- au lieu de rendre NULL, et un visiteur non connecté déclenchait une
  -- erreur serveur là où la réponse correcte est « aucune ligne ». Trouvé
  -- par le test d'isolation.
  IF to_regprocedure('auth.uid()') IS NULL THEN
    EXECUTE $fn$
      CREATE FUNCTION auth.uid() RETURNS uuid
      LANGUAGE sql STABLE AS $corps$
        SELECT nullif(
          nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub',
          ''
        )::uuid
      $corps$
    $fn$;
  END IF;
END
$calque$;

-- ─────────────────────────────────────────────────────────────────────────
-- 1. profiles — qui est l'utilisateur, et ce qu'il préfère par défaut
-- ─────────────────────────────────────────────────────────────────────────
--
-- Pourquoi elle existe : `auth.users` appartient à GoTrue et ne doit pas
-- porter de champ métier. Tout ce que le PRODUIT sait de l'utilisateur vit
-- ici, en 1-1.
--
-- Pourquoi pas de table `user_preferences` séparée : une préférence est un
-- attribut du profil, pas une entité. Une table de plus imposerait une
-- jointure à chaque chargement d'écran pour zéro gain de requêtabilité.
CREATE TABLE IF NOT EXISTS public.profiles (
  id                uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  display_name      text,
  -- Le profil de risque PAR DÉFAUT. Contrainte de valeurs volontairement
  -- absente : les profils valides vivent dans `risk_guard.PROFILS` côté
  -- Python, et les recopier ici garantirait la divergence au premier ajout
  -- (même raison qu'aucun Enum de route ne les recopie).
  default_risk_profile text NOT NULL DEFAULT 'modere',
  default_horizon_days integer NOT NULL DEFAULT 180
    CHECK (default_horizon_days BETWEEN 1 AND 365),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE public.profiles IS
  'Ce que le PRODUIT sait de l''utilisateur. 1-1 avec auth.users, supprimé en cascade.';

-- ─────────────────────────────────────────────────────────────────────────
-- 2. portfolios — le contenant nommé, mutable
-- ─────────────────────────────────────────────────────────────────────────
--
-- Pourquoi elle existe : « mon portefeuille équilibré » est une chose que
-- l'utilisateur nomme, renomme, archive. Elle est SÉPARÉE de ses résultats
-- parce qu'un contenant se modifie et qu'un résultat, lui, ne doit jamais
-- être réécrit (voir `portfolio_versions`).
CREATE TABLE IF NOT EXISTS public.portfolios (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  -- Lisible par un humain : « My balanced crypto portfolio », jamais
  -- « portfolio_1728392019 ».
  name        text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  -- Suppression DOUCE : l'utilisateur récupère un portefeuille effacé par
  -- erreur, et les versions gardent leur parent. La suppression définitive
  -- est un geste explicite (RGPD : la cascade sur auth.users, elle, efface
  -- réellement tout).
  archived_at timestamptz
);

-- Un utilisateur ne nomme pas deux portefeuilles pareil : l'index est
-- PARTIEL (les archivés ne bloquent pas la réutilisation d'un nom) et
-- insensible à la casse, parce que « Balanced » et « balanced » sont le même
-- nom pour la personne qui les lit.
CREATE UNIQUE INDEX IF NOT EXISTS portfolios_nom_unique_par_utilisateur
  ON public.portfolios (user_id, lower(btrim(name)))
  WHERE archived_at IS NULL;

-- La requête de l'écran « mes portefeuilles » : les miens, récents d'abord.
CREATE INDEX IF NOT EXISTS portfolios_par_utilisateur
  ON public.portfolios (user_id, updated_at DESC)
  WHERE archived_at IS NULL;

-- ─────────────────────────────────────────────────────────────────────────
-- 3. portfolio_versions — le résultat, IMMUABLE
-- ─────────────────────────────────────────────────────────────────────────
--
-- Pourquoi elle existe, et pourquoi elle est append-only : un résultat porte
-- une date, des données de marché et une version de moteur. Le réécrire
-- quand l'utilisateur change une contrainte détruirait la seule chose qui
-- rend une allocation défendable — sa reproductibilité. Changer une
-- contrainte crée donc une VERSION, jamais un UPDATE.
--
-- Le partage relationnel/JSONB suit une règle simple : **est une colonne ce
-- qu'on filtre, trie ou agrège ; est du JSONB ce qu'on relit en bloc.**
CREATE TABLE IF NOT EXISTS public.portfolio_versions (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  portfolio_id   uuid NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
  -- Dénormalisé À DESSEIN : la politique RLS doit pouvoir décider SANS
  -- jointure (une politique qui joint est une politique qu'on finit par
  -- désactiver « pour la performance »). Un déclencheur garantit qu'il
  -- correspond toujours au propriétaire du portefeuille.
  user_id        uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  version        integer NOT NULL CHECK (version >= 1),

  -- ── Ce qu'on filtre, trie, compare : des colonnes ──
  risk_profile   text NOT NULL,
  horizon_days   integer NOT NULL CHECK (horizon_days BETWEEN 1 AND 365),
  capital_cents  bigint CHECK (capital_cents IS NULL OR capital_cents > 0),
  -- En CENTIMES et en entier : un montant en flottant finit par afficher
  -- 4999.999999 dans un total, et ce produit sort des euros à l'écran.
  currency       char(3) NOT NULL DEFAULT 'EUR',
  -- L'horloge des DONNÉES, distincte de celle de la ligne : « calculé le
  -- 12 » sur « le marché du 11 » est une phrase que le produit doit pouvoir
  -- écrire (les trois horloges du projet).
  market_date    date NOT NULL,
  views_dated    date,
  engine_version text NOT NULL,

  -- ── Ce qu'on relit en bloc : du JSONB ──
  -- L'allocation figée : {"BTC-USD": 0.42, …}. Jamais recalculée à la
  -- relecture — c'est ce que l'utilisateur a vu et accepté.
  allocation     jsonb NOT NULL,
  -- Les contraintes utilisateur EFFECTIVEMENT appliquées (leur forme
  -- canonique, pas la saisie brute).
  constraints    jsonb NOT NULL DEFAULT '{}'::jsonb,
  -- Le journal du garde-fou : chaque correction avec sa raison. C'est ce qui
  -- rend « pourquoi 42 % ? » répondable des mois plus tard.
  guard_log      jsonb NOT NULL DEFAULT '[]'::jsonb,
  -- Les vues IA utilisées, telles qu'elles étaient. Sans elles, une
  -- allocation ne se rejoue pas — la leçon la plus chère du projet.
  ai_views       jsonb,

  created_at     timestamptz NOT NULL DEFAULT now(),

  -- L'allocation est un objet de poids, jamais un tableau ni un scalaire.
  CONSTRAINT allocation_est_un_objet CHECK (jsonb_typeof(allocation) = 'object'),
  CONSTRAINT contraintes_sont_un_objet CHECK (jsonb_typeof(constraints) = 'object'),
  CONSTRAINT versions_uniques UNIQUE (portfolio_id, version)
);

CREATE INDEX IF NOT EXISTS versions_par_portefeuille
  ON public.portfolio_versions (portfolio_id, version DESC);

COMMENT ON TABLE public.portfolio_versions IS
  'APPEND-ONLY. Une modification de contrainte crée une version, ne réécrit rien.';

-- ── Les deux invariants que le code applicatif ne doit pas avoir à tenir ──

-- (a) `user_id` d'une version = propriétaire de son portefeuille. Sans ce
--     déclencheur, un client qui poste un `user_id` mensonger contournerait
--     la politique RLS de lecture (elle compare `user_id`, pas la jointure).
CREATE OR REPLACE FUNCTION public.version_herite_du_proprietaire()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE proprietaire uuid;
BEGIN
  SELECT user_id INTO proprietaire FROM public.portfolios WHERE id = NEW.portfolio_id;
  IF proprietaire IS NULL THEN
    RAISE EXCEPTION 'portefeuille % introuvable', NEW.portfolio_id;
  END IF;
  -- On IMPOSE, on ne valide pas : ce que le client a envoyé n'a aucune
  -- autorité ici.
  NEW.user_id := proprietaire;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS versions_heritent_du_proprietaire ON public.portfolio_versions;
CREATE TRIGGER versions_heritent_du_proprietaire
  BEFORE INSERT OR UPDATE ON public.portfolio_versions
  FOR EACH ROW EXECUTE FUNCTION public.version_herite_du_proprietaire();

-- (b) Append-only, appliqué par la BASE. Une politique RLS peut être
--     contournée par une clé de service ; un déclencheur, non.
CREATE OR REPLACE FUNCTION public.versions_sont_immuables()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION
    'portfolio_versions est append-only : créez une nouvelle version.';
END $$;

DROP TRIGGER IF EXISTS versions_jamais_reecrites ON public.portfolio_versions;
CREATE TRIGGER versions_jamais_reecrites
  BEFORE UPDATE ON public.portfolio_versions
  FOR EACH ROW EXECUTE FUNCTION public.versions_sont_immuables();

-- ─────────────────────────────────────────────────────────────────────────
-- 4. demo_budget — l'état partagé qui NE PEUT PAS rester en mémoire
-- ─────────────────────────────────────────────────────────────────────────
--
-- Pourquoi elle existe : c'est le seul état mutable dont la duplication a un
-- COÛT RÉEL. Le budget de la démo est calé sous un plafond fournisseur
-- (~4 exécutions/jour) ; deux instances Render avec des compteurs en mémoire
-- le doublent en silence, et les exécutions en trop échouent à mi-chaîne sur
-- un quota — l'écran montrerait des agents tombés que personne ne saurait
-- expliquer.
--
-- Une ligne par lancement, pas un compteur : un compteur ne sait pas
-- oublier, et la fenêtre est glissante (24 h). Le volume est trivial
-- (~6/jour), donc compter des lignes est gratuit et auditable.
CREATE TABLE IF NOT EXISTS public.demo_runs (
  id          bigserial PRIMARY KEY,
  -- Empreinte de l'adresse, JAMAIS l'adresse : le projet ne journalise
  -- aucune IP client, et cette table ne doit pas devenir l'exception.
  client_hash text NOT NULL,
  started_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS demo_runs_fenetre ON public.demo_runs (started_at DESC);
CREATE INDEX IF NOT EXISTS demo_runs_par_client ON public.demo_runs (client_hash, started_at DESC);

COMMENT ON TABLE public.demo_runs IS
  'Budget de la démo publique, PARTAGÉ entre instances. Purgé au-delà de la fenêtre.';

-- ─────────────────────────────────────────────────────────────────────────
-- `updated_at` tenu par la base
-- ─────────────────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION public.touche_updated_at()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS profiles_updated_at ON public.profiles;
CREATE TRIGGER profiles_updated_at BEFORE UPDATE ON public.profiles
  FOR EACH ROW EXECUTE FUNCTION public.touche_updated_at();

DROP TRIGGER IF EXISTS portfolios_updated_at ON public.portfolios;
CREATE TRIGGER portfolios_updated_at BEFORE UPDATE ON public.portfolios
  FOR EACH ROW EXECUTE FUNCTION public.touche_updated_at();

-- ─────────────────────────────────────────────────────────────────────────
-- CE QUI N'EXISTE PAS, ET POURQUOI
-- ─────────────────────────────────────────────────────────────────────────
--
-- `portfolio_assets` — l'univers est fixe (5 actifs). Une ligne par actif
--   n'apporterait que des jointures ; le JSONB `allocation` se lit en bloc,
--   ce qui est exactement l'usage.
--
-- `market_snapshots` — recalculable à volonté, 0 appel de modèle. Persister
--   du recalculable, c'est du stockage sans question à laquelle répondre.
--   Ce qui compte est déjà dans la version : `market_date`.
--
-- `agent_runs` / `agent_views` — la chaîne live n'est pas dans le chemin
--   d'une requête utilisateur, et ses vues sont copiées dans la version qui
--   les a utilisées. Deviendra utile le jour où l'historique des courses
--   sera un écran ; pas avant.
--
-- `backtest_runs` — le backtest est GELÉ, servi depuis un fichier. Une table
--   suggérerait qu'on le relance, ce que le projet s'interdit.
--
-- `chat_sessions` / `chat_messages` — avec l'assistant, pas avant.
--
-- `audit_logs` — Supabase journalise déjà l'authentification, et
--   `portfolio_versions` EST le journal d'audit du produit (append-only,
--   horodaté, attribué). Une table de plus dupliquerait cette vérité.
--
-- `orders` / `exchange_connections` / `positions` — aucune exécution
--   d'ordre n'existe ni n'est prévue dans ce périmètre. Le schéma ne les
--   rend pas impossibles : ils se grefferaient sur `portfolio_versions`
--   (une exécution référence LA version qu'elle applique). Voir
--   docs/architecture/future-exchange-integration.md.
