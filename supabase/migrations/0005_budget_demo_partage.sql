-- Le budget de la démo, PARTAGÉ entre instances.
--
-- **Le défaut corrigé, et il est chiffré** : les compteurs vivaient dans la
-- mémoire du processus. Deux instances Render = budget DOUBLÉ en silence, sur
-- un plafond fournisseur qui, lui, ne double pas (~4 exécutions/jour, 20
-- appels chacune). Les exécutions en trop ne seraient pas refusées : elles
-- partiraient puis échoueraient à mi-chaîne sur un quota, et l'écran
-- montrerait des agents tombés que personne ne saurait expliquer.
--
-- ⚠️ **Pourquoi une FONCTION et pas trois requêtes.** « Lire le compteur,
-- décider, insérer » laisse une fenêtre entre la lecture et l'écriture : deux
-- instances qui vérifient au même instant voient toutes deux « il reste un
-- créneau » et le budget de 6 en paie 7. La vérification et la réservation
-- sont donc UNE instruction, exécutée dans Postgres. C'est exactement le rôle
-- que jouait `threading.Lock` dans un seul processus — transposé là où
-- plusieurs processus peuvent le partager.
--
-- ⚠️ **L'horloge change de nature, et c'est le fond du correctif.**
-- `time.monotonic()` est propre à un processus : deux instances ne peuvent pas
-- comparer leurs valeurs. `now()` de la base est une horloge COMMUNE. Sans ce
-- changement, une table partagée ne servirait à rien.

CREATE OR REPLACE FUNCTION public.reserver_creneau_demo(
  empreinte_client text,
  plafond_global integer,
  plafond_par_client integer,
  fenetre_s integer,
  attente_s integer
) RETURNS jsonb
LANGUAGE plpgsql
-- `SECURITY DEFINER` : la fonction s'exécute avec les droits de son
-- propriétaire, donc elle lit et écrit `demo_runs` alors que la migration
-- 0003 en a révoqué l'accès à `anon` et `authenticated`. C'est voulu — le
-- budget n'est pas une donnée d'utilisateur, et personne ne doit pouvoir
-- l'interroger ligne à ligne (les empreintes de clients y figurent).
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  debut_fenetre timestamptz := now() - make_interval(secs => fenetre_s);
  total_global integer;
  total_client integer;
  dernier timestamptz;
  restant integer;
BEGIN
  -- ⚠️ `FOR UPDATE` n'a pas de sens ici (on compte des lignes, on n'en
  -- verrouille aucune). C'est un verrou CONSULTATIF qui sérialise les
  -- réservations concurrentes : sans lui, deux transactions comptent le même
  -- état avant que l'autre n'insère. Le verrou est libéré à la fin de la
  -- transaction, donc jamais tenu plus que le temps de cette fonction.
  PERFORM pg_advisory_xact_lock(hashtext('orbit:budget-demo'));

  -- La purge d'abord : la fenêtre est GLISSANTE, et une table qui garde tout
  -- ferait ralentir le comptage indéfiniment. On garde une marge d'une
  -- fenêtre pour l'audit, pas plus.
  DELETE FROM public.demo_runs
   WHERE started_at < now() - make_interval(secs => fenetre_s * 2);

  -- Le budget GLOBAL en premier : c'est la borne que la rotation d'adresses
  -- ne contourne pas, donc celle qui protège réellement le quota du
  -- fournisseur. Le contrôle par client ne raffine qu'ensuite.
  SELECT count(*) INTO total_global
    FROM public.demo_runs WHERE started_at >= debut_fenetre;

  IF total_global >= plafond_global THEN
    SELECT extract(epoch FROM (min(started_at) + make_interval(secs => fenetre_s) - now()))::int + 1
      INTO restant FROM public.demo_runs WHERE started_at >= debut_fenetre;
    RETURN jsonb_build_object(
      'refus', format(
        'The public demo has reached its global budget for this window (%s runs across all visitors). It opens again in about %s hour(s).',
        plafond_global, greatest(1, restant / 3600)),
      'retry_after', greatest(1, restant));
  END IF;

  SELECT count(*), max(started_at) INTO total_client, dernier
    FROM public.demo_runs
   WHERE client_hash = empreinte_client AND started_at >= debut_fenetre;

  IF dernier IS NOT NULL
     AND dernier > now() - make_interval(secs => attente_s) THEN
    restant := extract(epoch FROM (dernier + make_interval(secs => attente_s) - now()))::int + 1;
    RETURN jsonb_build_object(
      'refus', format(
        'The demo just ran from your address. Please wait %s seconds before launching it again.',
        greatest(1, restant)),
      'retry_after', greatest(1, restant));
  END IF;

  IF total_client >= plafond_par_client THEN
    SELECT extract(epoch FROM (min(started_at) + make_interval(secs => fenetre_s) - now()))::int + 1
      INTO restant FROM public.demo_runs
     WHERE client_hash = empreinte_client AND started_at >= debut_fenetre;
    RETURN jsonb_build_object(
      'refus', format(
        'The public demo is limited to %s runs per visitor per %s hours, and this address has used them. It opens again in about %s hour(s).',
        plafond_par_client, greatest(1, fenetre_s / 3600), greatest(1, restant / 3600)),
      'retry_after', greatest(1, restant));
  END IF;

  INSERT INTO public.demo_runs (client_hash) VALUES (empreinte_client);
  RETURN jsonb_build_object('refus', NULL);
END $$;

COMMENT ON FUNCTION public.reserver_creneau_demo IS
  'Vérifie ET réserve en UNE instruction. Sans atomicité, deux instances '
  'voient le même « il reste un créneau » et le budget est dépassé.';

-- Le remboursement : si le lancement n'a finalement pas eu lieu (le journal
-- ne s'arme pas, le fil ne démarre pas), on rend le jeton. Sans lui, un
-- serveur en panne de disque épuiserait la démo pour tout le monde sans avoir
-- lancé une seule chaîne.
CREATE OR REPLACE FUNCTION public.annuler_creneau_demo(empreinte_client text)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  DELETE FROM public.demo_runs
   WHERE id = (SELECT id FROM public.demo_runs
                WHERE client_hash = empreinte_client
                ORDER BY started_at DESC LIMIT 1);
$$;

-- ⚠️ Exécutables par le SERVICE seulement. `anon` et `authenticated` n'ont
-- aucune raison d'appeler ces fonctions : c'est le backend qui arbitre la
-- démo, et une fonction `SECURITY DEFINER` exposée au public serait une porte
-- dérobée vers une table volontairement fermée (migration 0003).
-- ⚠️ **`FROM PUBLIC` d'abord, et c'est LE point.** Postgres accorde `EXECUTE`
-- à `PUBLIC` sur toute fonction nouvellement créée : révoquer sur `anon` et
-- `authenticated` ne retire RIEN tant que `PUBLIC` le porte encore. Mesuré —
-- un anonyme appelait `reserver_creneau_demo` en HTTP 200, c'est-à-dire
-- consommait le budget de la démo et écrivait dans une table que la migration
-- 0003 avait fermée. Une fonction `SECURITY DEFINER` ouverte au public est
-- une porte dérobée vers ce qu'elle protège.
REVOKE EXECUTE ON FUNCTION public.reserver_creneau_demo(text, integer, integer, integer, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.annuler_creneau_demo(text) FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE EXECUTE ON FUNCTION public.reserver_creneau_demo(text, integer, integer, integer, integer) FROM anon;
    REVOKE EXECUTE ON FUNCTION public.annuler_creneau_demo(text) FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE EXECUTE ON FUNCTION public.reserver_creneau_demo(text, integer, integer, integer, integer) FROM authenticated;
    REVOKE EXECUTE ON FUNCTION public.annuler_creneau_demo(text) FROM authenticated;
  END IF;
  -- `service_role` doit garder l'accès : c'est le backend qui arbitre.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    GRANT EXECUTE ON FUNCTION public.reserver_creneau_demo(text, integer, integer, integer, integer) TO service_role;
    GRANT EXECUTE ON FUNCTION public.annuler_creneau_demo(text) TO service_role;
  END IF;
END $$;
