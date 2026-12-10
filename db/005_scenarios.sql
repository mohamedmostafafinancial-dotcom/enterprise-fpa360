BEGIN;
SET search_path=fpa,public;
CREATE TABLE scenario_specs(company_id uuid REFERENCES companies, id uuid, name text NOT NULL, sales numeric(9,6) NOT NULL CHECK(sales BETWEEN -.99 AND 3), cogs numeric(9,6) NOT NULL CHECK(cogs BETWEEN -.99 AND 3), opex numeric(9,6) NOT NULL CHECK(opex BETWEEN -.99 AND 3), collection_delay numeric(9,3) NOT NULL CHECK(abs(collection_delay)<=365), interest_delta numeric(20,4) NOT NULL DEFAULT 0, capex_delta numeric(20,4) NOT NULL DEFAULT 0, owner uuid NOT NULL, reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY(company_id,id), UNIQUE(company_id,name));
ALTER TABLE scenario_specs ENABLE ROW LEVEL SECURITY;
CREATE POLICY company_isolation ON scenario_specs USING(has_company(company_id)) WITH CHECK(has_company(company_id));
CREATE TRIGGER audit_changes AFTER INSERT ON scenario_specs FOR EACH ROW EXECUTE FUNCTION audit_change();
GRANT SELECT,INSERT ON scenario_specs TO fpa_app;
COMMIT;
