BEGIN;
SET search_path=fpa,public;
CREATE TABLE packs(company_id uuid REFERENCES companies,id uuid NOT NULL,name text NOT NULL,sha256 text NOT NULL CHECK(length(sha256)=64),data jsonb NOT NULL CHECK(jsonb_typeof(data)='object'),status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','approved','rejected')), actor_id uuid NOT NULL, reviewer_id uuid, reason text, created_at timestamptz NOT NULL DEFAULT now(), reviewed_at timestamptz, PRIMARY KEY(company_id,id), UNIQUE(company_id,sha256), CHECK(reviewer_id IS NULL OR reviewer_id<>actor_id));
ALTER TABLE packs ENABLE ROW LEVEL SECURITY;
CREATE POLICY company_isolation ON packs USING(has_company(company_id)) WITH CHECK(has_company(company_id));
CREATE FUNCTION freeze_pack() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,fpa AS $$BEGIN IF OLD.status<>'draft' OR NEW.status NOT IN ('approved','rejected') OR NEW.reviewer_id IS NULL OR NEW.reviewed_at IS NULL OR (to_jsonb(NEW)-ARRAY['status','reviewer_id','reason','reviewed_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','reviewer_id','reason','reviewed_at']) THEN RAISE EXCEPTION 'Immutable pack'; END IF; RETURN NEW; END $$;
CREATE TRIGGER lock_pack BEFORE UPDATE ON packs FOR EACH ROW EXECUTE FUNCTION freeze_pack();
CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE ON packs FOR EACH ROW EXECUTE FUNCTION audit_change();
GRANT SELECT,INSERT,UPDATE ON packs TO fpa_app;
COMMIT;
BEGIN;
-- Production identity is verified in the API before setting the transaction-local actor.
CREATE FUNCTION fpa.record_login() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,fpa AS $$INSERT INTO fpa.audit_log(company_id,actor_id,operation,relation,reason) SELECT company_id,user_id,'LOGIN','sessions','Authenticated sign-in' FROM fpa.memberships WHERE user_id=fpa.actor() AND active$$;
REVOKE ALL ON FUNCTION fpa.record_login() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fpa.record_login() TO fpa_app;
COMMIT;
