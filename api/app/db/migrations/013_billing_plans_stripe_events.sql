-- Stripe checkout writes single-module and pack plan codes onto organizations.plan.
-- 001/004 only allowed demo, pilot, starter, suite, and trial, so activating
-- cleaner / equity / tracker / closer (and admin packs) violated the check.
-- The API also widens this constraint on the first signed-in request and on
-- webhook handling so a database that has not run this file still catches up.
--
-- stripe_events records processed webhook ids so a replayed Stripe delivery
-- is ignored. Not applied automatically — run in the Supabase SQL editor
-- (or psql as the migration owner). Do not apply from this change set
-- against production as part of the code deploy.

ALTER TABLE organizations DROP CONSTRAINT IF EXISTS organizations_plan_check;
ALTER TABLE organizations ADD CONSTRAINT organizations_plan_check
  CHECK (plan IN (
    'demo',
    'pilot',
    'starter',
    'suite',
    'trial',
    'cleaner',
    'equity',
    'tracker',
    'closer',
    'cleaner_equity',
    'ta_pack',
    'none',
    'suspended'
  ));

CREATE TABLE IF NOT EXISTS stripe_events (
  event_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL,
  processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tra_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON stripe_events TO tra_app;
  END IF;
END $$;

ALTER TABLE stripe_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE stripe_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS stripe_events_admin ON stripe_events;
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE p.proname = 'app_is_admin' AND n.nspname = 'public'
  ) THEN
    CREATE POLICY stripe_events_admin ON stripe_events FOR ALL
      USING (app_is_admin())
      WITH CHECK (app_is_admin());
  END IF;
END $$;
