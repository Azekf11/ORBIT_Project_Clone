-- ═══════════════════════════════════════════════════════════════════════
-- 0009 — Les quatre colonnes JSONB d'une version sont BORNÉES en taille
-- ═══════════════════════════════════════════════════════════════════════
--
-- ## Le trou que ferme cette migration
--
-- `portfolio_versions` porte quatre colonnes JSONB, et **c'est le NAVIGATEUR
-- qui les écrit** : la décision d'architecture du projet est que les données
-- de l'utilisateur passent par PostgREST avec SON jeton, RLS arbitrant. Cela
-- vaut aussi pour l'écriture d'une version.
--
-- Conséquence : un utilisateur authentifié peut y poster ce qu'il veut, et
-- **RLS l'y autorise tout à fait légitimement** — c'est sa ligne, dans son
-- portefeuille. Rien ne bornait la taille. Quelques requêtes suffisent donc à
-- écrire des mégaoctets dans une base dont le palier est gratuit, sans
-- qu'aucune défense ne soit violée. Ce n'est pas une brèche d'isolation :
-- c'est un défaut de DIMENSIONNEMENT, et RLS ne peut rien contre lui.
--
-- La migration `0004` avait déjà tiré cette leçon pour `default_constraints`
-- (4 Ko). Les colonnes d'une version étaient restées sans borne alors qu'elles
-- sont écrites par le même chemin.
--
-- ## Pourquoi ces valeurs
--
-- Elles sont calées sur ce que le produit écrit RÉELLEMENT, avec une marge
-- large — une borne qui mordrait sur un usage normal serait pire que pas de
-- borne, puisqu'elle casserait la sauvegarde sans que l'utilisateur comprenne.
-- L'univers est de CINQ actifs et il est fixe (`noyau/config.py`) :
--
--   * `allocation`  — 5 poids            : quelques centaines d'octets ;
--   * `constraints` — exclusions + bornes : même ordre, borné en plus par la
--                     validation de `/api/recommend` ;
--   * `ai_views`    — 5 vues datées, chacune avec sa confiance ;
--   * `guard_log`   — une ligne par correction du garde-fou ; il mord sur
--                     29 périodes sur 31 dans la campagne, avec un motif par
--                     ligne, donc c'est la plus verbeuse des quatre.
--
-- 8 Ko pour les trois premières, 32 Ko pour le journal : deux ordres de
-- grandeur au-dessus de l'usage observé, et quatre ordres sous ce qu'un
-- script pourrait pousser.
--
-- ⚠️ **`pg_column_size` et non `length`** : elle mesure la représentation
-- STOCKÉE, compression TOAST comprise, c'est-à-dire ce que la base paie
-- réellement. `length(x::text)` mesurerait une chaîne que Postgres ne garde
-- pas sous cette forme. C'est déjà le choix de la migration `0004`.
--
-- ⚠️ **Ajoutées en `NOT VALID` puis validées** : sur une table qui contient
-- déjà des lignes, un `ADD CONSTRAINT` ordinaire les vérifie toutes en tenant
-- un verrou. Ici le volume est trivial, mais le motif est celui qui reste
-- correct le jour où il ne l'est plus — et la validation, elle, ne bloque pas
-- les écritures.

DO $$
BEGIN
  IF to_regclass('public.portfolio_versions') IS NULL THEN
    RETURN;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'allocation_bornee') THEN
    ALTER TABLE public.portfolio_versions
      ADD CONSTRAINT allocation_bornee
      CHECK (pg_column_size(allocation) <= 8192) NOT VALID;
    ALTER TABLE public.portfolio_versions VALIDATE CONSTRAINT allocation_bornee;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'contraintes_bornees') THEN
    ALTER TABLE public.portfolio_versions
      ADD CONSTRAINT contraintes_bornees
      CHECK (pg_column_size(constraints) <= 8192) NOT VALID;
    ALTER TABLE public.portfolio_versions VALIDATE CONSTRAINT contraintes_bornees;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'vues_ia_bornees') THEN
    ALTER TABLE public.portfolio_versions
      ADD CONSTRAINT vues_ia_bornees
      CHECK (ai_views IS NULL OR pg_column_size(ai_views) <= 8192) NOT VALID;
    ALTER TABLE public.portfolio_versions VALIDATE CONSTRAINT vues_ia_bornees;
  END IF;

  -- Le journal du garde-fou est le plus verbeux : une ligne par correction,
  -- chacune portant sa raison en toutes lettres.
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'journal_garde_fou_borne') THEN
    ALTER TABLE public.portfolio_versions
      ADD CONSTRAINT journal_garde_fou_borne
      CHECK (pg_column_size(guard_log) <= 32768) NOT VALID;
    ALTER TABLE public.portfolio_versions
      VALIDATE CONSTRAINT journal_garde_fou_borne;
  END IF;
END $$;

COMMENT ON CONSTRAINT allocation_bornee ON public.portfolio_versions IS
  'Le navigateur écrit cette colonne avec le jeton de l''utilisateur ; RLS '
  'autorise légitimement l''écriture, donc seule une borne de TAILLE empêche '
  'd''y pousser des mégaoctets.';
