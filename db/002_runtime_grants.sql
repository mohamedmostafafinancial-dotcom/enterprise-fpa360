-- Create fpa_app as a LOGIN, NOSUPERUSER, NOBYPASSRLS role before running this file.
BEGIN;
GRANT USAGE ON SCHEMA fpa TO fpa_app;
GRANT EXECUTE ON FUNCTION fpa.has_company(uuid), fpa.actor() TO fpa_app;
GRANT SELECT ON ALL TABLES IN SCHEMA fpa TO fpa_app;
GRANT INSERT ON fpa.imports, fpa.source_lines, fpa.versions, fpa.plan_lines, fpa.assumptions, fpa.commitments, fpa.open_items, fpa.cash_movements, fpa.variance_notes, fpa.accounts TO fpa_app;
GRANT UPDATE ON fpa.imports, fpa.versions, fpa.plan_lines, fpa.assumptions, fpa.commitments, fpa.open_items, fpa.cash_movements, fpa.variance_notes TO fpa_app;
COMMIT;
