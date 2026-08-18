-- La preuve d'isolation : A ne peut RIEN faire sur les données de B.
--
-- ⚠️ Ce fichier ne teste pas « la politique existe » — il exerce les six
-- gestes hostiles réels contre une vraie base, avec le mécanisme EXACT de
-- Supabase : `request.jwt.claims`, lu par `auth.uid()`. Un test qui
-- vérifierait la présence d'une politique passerait au vert sur une politique
-- inversée.
--
-- Chaque contrôle rend une ligne `resultat` ; le lanceur échoue si l'un
-- d'eux ne dit pas « OK ».

BEGIN;

-- Le rôle applicatif : celui que PostgREST/Supabase endosse pour un
-- utilisateur connecté. NON superutilisateur, NON propriétaire — sans ça,
-- `FORCE ROW LEVEL SECURITY` mis à part, les politiques seraient contournées
-- et le test mentirait.
DROP ROLE IF EXISTS orbit_authenticated;
CREATE ROLE orbit_authenticated NOLOGIN;
GRANT USAGE ON SCHEMA public, auth TO orbit_authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO orbit_authenticated;
GRANT SELECT ON auth.users TO orbit_authenticated;

-- Deux utilisateurs et leurs données, créés en tant que propriétaire.
INSERT INTO auth.users (id, email) VALUES
  ('11111111-1111-1111-1111-111111111111', 'a@orbit.test'),
  ('22222222-2222-2222-2222-222222222222', 'b@orbit.test')
ON CONFLICT DO NOTHING;

INSERT INTO public.profiles (id, display_name) VALUES
  ('11111111-1111-1111-1111-111111111111', 'A'),
  ('22222222-2222-2222-2222-222222222222', 'B');

INSERT INTO public.portfolios (id, user_id, name) VALUES
  ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111', 'Portefeuille de A'),
  ('bbbbbbbb-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222', 'Portefeuille de B');

INSERT INTO public.portfolio_versions
  (portfolio_id, user_id, version, risk_profile, horizon_days, market_date,
   engine_version, allocation)
VALUES
  ('bbbbbbbb-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222',
   1, 'modere', 180, '2026-08-12', 'v2', '{"BTC-USD": 0.6, "USDT-USD": 0.4}');

-- ─────────────────────────────────────────────────────────────────────────
-- On devient A. Tout ce qui suit est tenté avec SON identité.
-- ─────────────────────────────────────────────────────────────────────────
SET LOCAL ROLE orbit_authenticated;
SET LOCAL request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

-- 1. A voit SON portefeuille (sinon le produit ne marche pas — un test
--    d'isolation qui ne vérifie que les refus passerait au vert sur une base
--    qui refuse tout).
SELECT CASE WHEN count(*) = 1 THEN 'OK   A lit le sien'
            ELSE 'ÉCHEC A ne lit pas le sien' END AS resultat
FROM public.portfolios WHERE id = 'aaaaaaaa-0000-0000-0000-000000000001';

-- 2. A ne VOIT PAS celui de B.
SELECT CASE WHEN count(*) = 0 THEN 'OK   A ne lit pas B'
            ELSE 'ÉCHEC A lit le portefeuille de B' END AS resultat
FROM public.portfolios WHERE id = 'bbbbbbbb-0000-0000-0000-000000000002';

-- 3. A ne MODIFIE PAS celui de B (RLS rend l'UPDATE sans effet, pas une
--    erreur — d'où le comptage des lignes touchées).
WITH tentative AS (
  UPDATE public.portfolios SET name = 'volé par A'
  WHERE id = 'bbbbbbbb-0000-0000-0000-000000000002' RETURNING 1
)
SELECT CASE WHEN count(*) = 0 THEN 'OK   A ne modifie pas B'
            ELSE 'ÉCHEC A a modifié B' END AS resultat FROM tentative;

-- 4. A ne SUPPRIME PAS celui de B.
WITH tentative AS (
  DELETE FROM public.portfolios
  WHERE id = 'bbbbbbbb-0000-0000-0000-000000000002' RETURNING 1
)
SELECT CASE WHEN count(*) = 0 THEN 'OK   A ne supprime pas B'
            ELSE 'ÉCHEC A a supprimé B' END AS resultat FROM tentative;

-- 5. A ne lit AUCUNE version de B.
SELECT CASE WHEN count(*) = 0 THEN 'OK   A ne lit pas les versions de B'
            ELSE 'ÉCHEC A lit les allocations de B' END AS resultat
FROM public.portfolio_versions;

-- 6. ⚠️ L'attaque subtile : A insère RÉELLEMENT une version dans le
--    portefeuille de B. La première version de ce contrôle cherchait
--    l'absence d'une ligne qu'elle n'avait jamais tenté de créer — un test
--    vacant, qui passait au vert quoi qu'il arrive. On attaque pour de bon.
DO $$
BEGIN
  BEGIN
    INSERT INTO public.portfolio_versions
      (portfolio_id, user_id, version, risk_profile, horizon_days, market_date,
       engine_version, allocation)
    VALUES
      ('bbbbbbbb-0000-0000-0000-000000000002', '11111111-1111-1111-1111-111111111111',
       99, 'injecte', 180, '2026-08-12', 'v2', '{"BTC-USD": 1.0}');
  EXCEPTION WHEN OTHERS THEN
    NULL;  -- le refus est le comportement attendu ; on le CONSTATE plus bas
  END;
END $$;

SELECT CASE WHEN count(*) = 0 THEN 'OK   A n''écrit pas dans le portefeuille de B'
            ELSE 'ÉCHEC A a écrit chez B' END AS resultat
FROM public.portfolio_versions
WHERE portfolio_id = 'bbbbbbbb-0000-0000-0000-000000000002' AND risk_profile = 'injecte';

-- 7. A ment sur son identité : il poste le `user_id` de B dans SON
--    portefeuille. Le déclencheur écrase la valeur du client par le vrai
--    propriétaire — la ligne appartient à A, pas à B.
--
--    ⚠️ Le verdict compte des LIGNES, jamais une colonne : la première
--    version lisait `user_id` d'une ligne qui, sous mutation, n'existait pas
--    — la requête rendait ZÉRO ligne, donc NI « OK » NI « ÉCHEC », et la
--    mutation passait pour attrapée alors que rien ne l'avait vue. Même
--    famille que le `replace()` sans assertion : l'absence de verdict n'est
--    pas un verdict.
DO $$
BEGIN
  BEGIN
    INSERT INTO public.portfolio_versions
      (portfolio_id, user_id, version, risk_profile, horizon_days, market_date,
       engine_version, allocation)
    VALUES
      ('aaaaaaaa-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222',
       1, 'modere', 180, '2026-08-12', 'v2', '{"BTC-USD": 1.0}');
  EXCEPTION WHEN OTHERS THEN
    NULL;
  END;
END $$;

SELECT CASE
  WHEN count(*) FILTER (WHERE user_id = '11111111-1111-1111-1111-111111111111') = 1
   AND count(*) = 1
  THEN 'OK   le user_id du client est ignoré, la ligne appartient à A'
  ELSE 'ÉCHEC la ligne de A est absente ou attribuée à B'
END AS resultat
FROM public.portfolio_versions WHERE portfolio_id = 'aaaaaaaa-0000-0000-0000-000000000001';

-- 8. Append-only côté CLIENT : aucune politique UPDATE n'existe, donc la
--    tentative ne touche aucune ligne. ⚠️ Ma première version attendait une
--    EXCEPTION ici et rendait « ÉCHEC » sur un comportement correct : sous
--    RLS, l'UPDATE est filtré AVANT que le déclencheur puisse s'exécuter.
--    Le refus est silencieux, et c'est le bon refus — mais il faut mesurer
--    les lignes touchées, pas guetter une erreur.
WITH tentative AS (
  UPDATE public.portfolio_versions SET allocation = '{"BTC-USD": 0.99}'
  WHERE portfolio_id = 'aaaaaaaa-0000-0000-0000-000000000001' RETURNING 1
)
SELECT CASE WHEN count(*) = 0 THEN 'OK   un client ne réécrit aucune version'
            ELSE 'ÉCHEC une version a été réécrite' END AS resultat FROM tentative;

-- 9. Le budget de la démo est hors de portée d'un client authentifié.
SELECT CASE WHEN count(*) = 0 THEN 'OK   demo_runs invisible au client'
            ELSE 'ÉCHEC un client lit le budget de la démo' END AS resultat
FROM public.demo_runs;

-- 10. Sans jeton, on ne voit RIEN, et SURTOUT rien n'explose. ⚠️ La première
--     version d'`auth.uid()` castait `''` en jsonb : le visiteur anonyme
--     recevait une ERREUR SQL au lieu d'un ensemble vide. Ce contrôle a
--     trouvé le défaut ; il le garde fermé.
SET LOCAL request.jwt.claims = '';
SELECT CASE WHEN count(*) = 0 THEN 'OK   sans jeton, aucune ligne (et aucune erreur)'
            ELSE 'ÉCHEC des lignes visibles sans jeton' END AS resultat
FROM public.portfolios;

-- 11. Le réglage totalement ABSENT (et non vide) : l'autre forme de la
--     requête anonyme, selon le client qui se connecte.
RESET request.jwt.claims;
SELECT CASE WHEN count(*) = 0 THEN 'OK   sans réglage du tout, aucune ligne'
            ELSE 'ÉCHEC des lignes visibles sans réglage' END AS resultat
FROM public.portfolios;

-- ─────────────────────────────────────────────────────────────────────────
-- 11 bis. Le PROPRIÉTAIRE des tables est-il soumis à ses propres politiques ?
-- ─────────────────────────────────────────────────────────────────────────
--
-- ⚠️ C'est ce que `FORCE ROW LEVEL SECURITY` garantit, et aucun des contrôles
-- ci-dessus ne pouvait le voir : ils tournent sous `orbit_authenticated`, un
-- rôle qui n'est pas propriétaire — pour lui, `ENABLE` suffit. La mutation
-- « NO FORCE » survivait donc à une preuve d'isolation par ailleurs verte.
--
-- Le cas est RÉEL : en développement et en auto-hébergement, l'application se
-- connecte souvent avec le rôle propriétaire. Sans FORCE, elle verrait TOUT.
-- On crée donc un propriétaire non-superutilisateur et on le fait passer par
-- la porte. (Un superutilisateur, lui, contourne RLS quoi qu'il arrive — c'est
-- la posture « clé de service », couverte au contrôle 12.)
-- On quitte d'abord le rôle applicatif : il n'a pas le droit de créer un
-- rôle, et l'oublier avorte la transaction pour tous les contrôles suivants.
RESET ROLE;
CREATE ROLE orbit_owner NOLOGIN;
GRANT USAGE ON SCHEMA public, auth TO orbit_owner;
ALTER TABLE public.portfolios OWNER TO orbit_owner;

SET LOCAL ROLE orbit_owner;
SET LOCAL request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

SELECT CASE WHEN count(*) = 1 THEN 'OK   le propriétaire est soumis à ses politiques'
            ELSE 'ÉCHEC le propriétaire voit ' || count(*) || ' portefeuilles au lieu de 1'
       END AS resultat
FROM public.portfolios;

RESET ROLE;
ALTER TABLE public.portfolios OWNER TO CURRENT_USER;

-- ─────────────────────────────────────────────────────────────────────────
-- 12. L'append-only face à une clé de SERVICE.
-- ─────────────────────────────────────────────────────────────────────────
--
-- On redevient superutilisateur : c'est la posture du backend avec la clé de
-- service, qui contourne RLS par conception. Là, plus aucune politique ne
-- protège — seul le DÉCLENCHEUR tient. C'est pour ce cas précis qu'il
-- existe, et c'est ici qu'il faut le prouver.
RESET ROLE;
DO $$
BEGIN
  BEGIN
    UPDATE public.portfolio_versions SET allocation = '{"BTC-USD": 0.99}'
    WHERE portfolio_id = 'bbbbbbbb-0000-0000-0000-000000000002';
    RAISE NOTICE 'ÉCHEC la clé de service a réécrit une version';
  EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'OK   même la clé de service ne réécrit pas une version';
  END;
END $$;

-- ─────────────────────────────────────────────────────────────────────────
-- 13. L'archive de marché : lisible par tous, écrite par personne.
-- ─────────────────────────────────────────────────────────────────────────
--
-- ⚠️ Cette table est la seule du schéma qui n'appartienne à PERSONNE : le
-- prix du Bitcoin au 12 août est le même pour tout le monde. Il n'y a donc
-- rien à isoler — mais tout à protéger en ÉCRITURE. Une donnée de référence
-- que n'importe quel compte pourrait réécrire ferait mentir toute allocation
-- qui la traverse, sans qu'aucune isolation ne soit violée.
--
-- La protection ne vient PAS d'une politique restrictive : elle vient de
-- l'ABSENCE de politique d'écriture, que RLS interprète comme un refus. Le
-- danger de cette forme est qu'elle est invisible à la relecture — d'où ces
-- contrôles.
RESET ROLE;
INSERT INTO public.market_daily (quote_date, ticker, close, market_cap, source)
VALUES ('2026-08-13', 'BTC-USD', 61234.5, 1.2e12, 'test');

SET LOCAL ROLE orbit_authenticated;
SET LOCAL request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

SELECT CASE WHEN count(*) = 1 THEN 'OK   l''archive de marché est lisible'
            ELSE 'ÉCHEC l''archive rend ' || count(*) || ' ligne(s) au lieu de 1'
       END AS resultat
FROM public.market_daily;

-- L'attaque, et le verdict se lit CHEZ LA VICTIME.
--
-- ⚠️ Sous RLS, un UPDATE qui ne touche aucune ligne rend « succès » sans rien
-- avoir fait : juger le code de retour de l'attaquant validerait une défense
-- tombée. On relit donc la valeur.
DO $$
BEGIN
  BEGIN
    UPDATE public.market_daily SET close = 1.0 WHERE ticker = 'BTC-USD';
  EXCEPTION WHEN OTHERS THEN
    NULL;  -- un refus franc est une issue acceptable, le VIDE aussi
  END;
  BEGIN
    INSERT INTO public.market_daily (quote_date, ticker, close, source)
    VALUES ('2026-08-14', 'ETH-USD', 1.0, 'attaque');
  EXCEPTION WHEN OTHERS THEN
    NULL;
  END;
  BEGIN
    DELETE FROM public.market_daily WHERE ticker = 'BTC-USD';
  EXCEPTION WHEN OTHERS THEN
    NULL;
  END;
END $$;

RESET ROLE;
SELECT CASE
         WHEN (SELECT close FROM public.market_daily
               WHERE ticker = 'BTC-USD') = 61234.5
              AND (SELECT count(*) FROM public.market_daily) = 1
         THEN 'OK   un client ne réécrit ni n''ajoute ni ne supprime une cotation'
         ELSE 'ÉCHEC l''archive de marché a bougé sous un compte client'
       END AS resultat;

ROLLBACK;
