-- `demo_runs` ne doit pas exister du point de vue d'un client.
--
-- Constaté en exerçant la pile RÉELLE : un utilisateur authentifié
-- interrogeant `/rest/v1/demo_runs` recevait **HTTP 200 avec un tableau
-- vide**. C'est correct au sens de la sécurité — RLS est activée sans aucune
-- politique, donc aucune ligne ne sort — mais deux choses clochent :
--
-- 1. **La table est ANNONCÉE.** PostgREST expose tout ce qui vit dans
--    `public` et sur quoi les rôles `anon`/`authenticated` ont des droits ;
--    Supabase les accorde par défaut. Le schéma OpenAPI du projet révèle donc
--    l'existence d'une table de budget et le nom de ses colonnes.
-- 2. **Une seule ligne suffirait à ouvrir la vanne.** Si quelqu'un ajoutait
--    un jour une politique de lecture « pour déboguer », les empreintes de
--    clients deviendraient publiques sans qu'aucun autre garde-fou ne
--    proteste. Retirer le DROIT, c'est fermer la porte plutôt que de compter
--    sur le fait que personne n'a la clé.
--
-- Le backend, lui, utilise la clé de SERVICE, qui n'est pas concernée par ces
-- révocations — c'est précisément la séparation voulue : cette table est un
-- état d'infrastructure, jamais une donnée d'utilisateur.
--
-- ⚠️ On ne révoque PAS sur `profiles`, `portfolios` ni `portfolio_versions` :
-- ces trois-là DOIVENT être accessibles au client, c'est RLS qui y décide
-- ligne par ligne. Confondre les deux cas rendrait le produit inutilisable.

DO $$
BEGIN
  -- Les rôles n'existent que chez Supabase ; sur un Postgres nu (le
  -- conteneur de vérification) il n'y a rien à révoquer, et la migration doit
  -- rester rejouable partout.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON public.demo_runs FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON public.demo_runs FROM authenticated;
  END IF;
END $$;
