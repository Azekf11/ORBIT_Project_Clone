-- ORBIT — Row Level Security.
--
-- **Le principe** : l'isolation entre utilisateurs est appliquée par la BASE,
-- pas par le code applicatif. Un `WHERE user_id = ?` oublié dans une route
-- est un incident ; une politique RLS oubliée est visible dans ce fichier.
-- Les deux couches existent, et c'est celle-ci qui a le dernier mot.
--
-- ⚠️ **`auth.uid()` vient du JETON, jamais du corps de la requête.** Aucune
-- politique de ce fichier ne lit un `user_id` fourni par le client : elles le
-- COMPARENT à l'identité authentifiée. C'est la différence entre une
-- autorisation et une suggestion.
--
-- ⚠️ **`FORCE ROW LEVEL SECURITY`** : sans lui, le PROPRIÉTAIRE des tables
-- échappe à ses propres politiques. En développement, la connexion applicative
-- est souvent le propriétaire — les tests passeraient au vert sur une
-- isolation qui ne protège rien en production.

-- ─────────────────────────────────────────────────────────────────────────
-- profiles — chacun voit et modifie le sien, et seulement le sien
-- ─────────────────────────────────────────────────────────────────────────
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS profiles_lecture ON public.profiles;
CREATE POLICY profiles_lecture ON public.profiles
  FOR SELECT USING (id = auth.uid());

DROP POLICY IF EXISTS profiles_creation ON public.profiles;
CREATE POLICY profiles_creation ON public.profiles
  -- `WITH CHECK` et non `USING` : sur un INSERT, la ligne n'existe pas
  -- encore. Se tromper de clause laisse créer une ligne au nom d'autrui.
  FOR INSERT WITH CHECK (id = auth.uid());

DROP POLICY IF EXISTS profiles_modification ON public.profiles;
CREATE POLICY profiles_modification ON public.profiles
  -- Les DEUX clauses : `USING` décide quelle ligne est modifiable, `WITH
  -- CHECK` décide ce qu'elle a le droit de devenir. Sans la seconde, on peut
  -- modifier SA ligne pour la donner à quelqu'un d'autre.
  FOR UPDATE USING (id = auth.uid()) WITH CHECK (id = auth.uid());

DROP POLICY IF EXISTS profiles_suppression ON public.profiles;
CREATE POLICY profiles_suppression ON public.profiles
  FOR DELETE USING (id = auth.uid());

-- ─────────────────────────────────────────────────────────────────────────
-- portfolios — le contenant
-- ─────────────────────────────────────────────────────────────────────────
ALTER TABLE public.portfolios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portfolios FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS portfolios_lecture ON public.portfolios;
CREATE POLICY portfolios_lecture ON public.portfolios
  FOR SELECT USING (user_id = auth.uid());

DROP POLICY IF EXISTS portfolios_creation ON public.portfolios;
CREATE POLICY portfolios_creation ON public.portfolios
  FOR INSERT WITH CHECK (user_id = auth.uid());

DROP POLICY IF EXISTS portfolios_modification ON public.portfolios;
CREATE POLICY portfolios_modification ON public.portfolios
  FOR UPDATE USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());

DROP POLICY IF EXISTS portfolios_suppression ON public.portfolios;
CREATE POLICY portfolios_suppression ON public.portfolios
  FOR DELETE USING (user_id = auth.uid());

-- ─────────────────────────────────────────────────────────────────────────
-- portfolio_versions — lecture et création seulement
-- ─────────────────────────────────────────────────────────────────────────
--
-- Aucune politique UPDATE : la table est append-only, et l'absence de
-- politique vaut refus sous RLS. Le déclencheur de la migration 0001 tient
-- l'invariant même face à une clé de service — deux serrures, parce que
-- celle-ci saute quand quelqu'un se connecte en `service_role`.
ALTER TABLE public.portfolio_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portfolio_versions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS versions_lecture ON public.portfolio_versions;
CREATE POLICY versions_lecture ON public.portfolio_versions
  FOR SELECT USING (user_id = auth.uid());

DROP POLICY IF EXISTS versions_creation ON public.portfolio_versions;
CREATE POLICY versions_creation ON public.portfolio_versions
  -- Deux conditions, et la seconde n'est PAS décorative — mesuré le
  -- 2026-08-12 par mutation croisée. Retirer l'`EXISTS` seul ne produit
  -- aucune brèche : le déclencheur impose `user_id` = propriétaire, donc
  -- B ≠ auth.uid() et le `WITH CHECK` refuse. Mais casser les DEUX ouvre le
  -- trou pour de bon — l'attaquant poste SON propre `user_id` dans le
  -- portefeuille d'autrui, le déclencheur ne corrige plus, le `WITH CHECK`
  -- sur `user_id` seul accepte : « ÉCHEC A a écrit chez B » constaté.
  --
  -- Les deux couches se couvrent donc mutuellement, et c'est délibéré : le
  -- déclencheur protège le chemin CLÉ DE SERVICE (où RLS ne s'applique pas),
  -- la politique protège le chemin CLIENT (où le déclencheur pourrait être
  -- remplacé par une migration maladroite). Aucune des deux ne doit être
  -- retirée au motif que « le test reste vert sans elle ».
  FOR INSERT WITH CHECK (
    user_id = auth.uid()
    AND EXISTS (
      SELECT 1 FROM public.portfolios p
      WHERE p.id = portfolio_id AND p.user_id = auth.uid()
    )
  );

DROP POLICY IF EXISTS versions_suppression ON public.portfolio_versions;
CREATE POLICY versions_suppression ON public.portfolio_versions
  -- La suppression reste possible : le droit à l'effacement prime sur
  -- l'append-only, qui protège contre la RÉÉCRITURE silencieuse — pas contre
  -- une suppression assumée.
  FOR DELETE USING (user_id = auth.uid());

-- ─────────────────────────────────────────────────────────────────────────
-- demo_runs — aucun accès client
-- ─────────────────────────────────────────────────────────────────────────
--
-- RLS activée SANS aucune politique : la table n'appartient à personne, et
-- seul le backend (clé de service) la manipule. Un client authentifié ne doit
-- ni lire le budget global — il porte une empreinte d'adresse — ni le
-- modifier.
ALTER TABLE public.demo_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.demo_runs FORCE ROW LEVEL SECURITY;
