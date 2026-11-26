"""Step 18 shared audit attribution, retention guards and idle sessions."""
from alembic import op

revision='20261123_security'
down_revision='3ef8faf64359'
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""
    CREATE TABLE security_rate_buckets(key varchar(64) NOT NULL,slot bigint NOT NULL,count integer NOT NULL,PRIMARY KEY(key,slot));
    ALTER TABLE crm_territory_allocations ADD COLUMN is_active boolean NOT NULL DEFAULT true;
    ALTER TABLE auth_sessions ADD COLUMN last_seen_at timestamptz NOT NULL DEFAULT now();
    ALTER TABLE audit_events ADD COLUMN ip_address varchar(100);
    ALTER TABLE audit_events ADD COLUMN actor_roles jsonb NOT NULL DEFAULT '[]';
    CREATE INDEX ix_audit_company_date ON audit_events(company_id,created_at);
    CREATE FUNCTION nexa_redact(data jsonb) RETURNS jsonb LANGUAGE plpgsql IMMUTABLE AS $$
    DECLARE result jsonb; entry record;
    BEGIN
      IF data IS NULL THEN RETURN NULL; END IF;
      IF jsonb_typeof(data)='object' THEN
        result='{}';
        FOR entry IN SELECT * FROM jsonb_each(data) LOOP
          result=result || jsonb_build_object(entry.key,CASE
            WHEN entry.key ~* '(password|secret|token|encryption|bank_account|bank_name|account_holder|ifsc|storage_key|tracking_key|access_key)'
              THEN to_jsonb('[redacted]'::text) ELSE nexa_redact(entry.value) END);
        END LOOP;
        RETURN result;
      ELSIF jsonb_typeof(data)='array' THEN
        SELECT coalesce(jsonb_agg(nexa_redact(value)),'[]') INTO result FROM jsonb_array_elements(data);
        RETURN result;
      END IF;
      RETURN data;
    END $$;
    CREATE FUNCTION nexa_audit_metadata() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      NEW.ip_address=coalesce(NEW.ip_address,nullif(current_setting('nexa.ip_address',true),''));
      NEW.actor_roles=coalesce(nullif(current_setting('nexa.roles',true),'')::jsonb,NEW.actor_roles,'[]'::jsonb);
      NEW.before_data=nexa_redact(NEW.before_data); NEW.after_data=nexa_redact(NEW.after_data);
      RETURN NEW;
    END $$;
    CREATE TRIGGER nexa_audit_metadata BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION nexa_audit_metadata();
    CREATE TRIGGER nexa_audit_immutable BEFORE UPDATE OR DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION finance_immutable();
    CREATE FUNCTION nexa_record_change() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE old_data jsonb; new_data jsonb; data jsonb; action text; actor uuid;
    BEGIN
      IF TG_OP <> 'INSERT' THEN old_data=to_jsonb(OLD); END IF;
      IF TG_OP <> 'DELETE' THEN new_data=to_jsonb(NEW); END IF;
      IF TG_OP='UPDATE' AND old_data=new_data THEN RETURN NEW; END IF;
      data=coalesce(new_data,old_data);
      actor=nullif(current_setting('nexa.actor_id',true),'')::uuid;
      action=CASE WHEN TG_OP='INSERT' THEN 'record.created' WHEN TG_OP='DELETE' THEN 'record.deleted'
        WHEN new_data->>'is_active'='false' AND old_data->>'is_active'='true' THEN 'record.deactivated'
        WHEN new_data->'status' IS DISTINCT FROM old_data->'status' THEN 'record.status_changed' ELSE 'record.updated' END;
      INSERT INTO audit_events(id,company_id,actor_id,action,entity_type,entity_id,before_data,after_data,request_id,created_at,actor_roles)
      VALUES(gen_random_uuid(),(data->>'company_id')::uuid,actor,action,TG_TABLE_NAME,data->>'id',old_data,new_data,
        coalesce(nullif(current_setting('nexa.request_id',true),''),'database'),now(),'[]');
      RETURN coalesce(NEW,OLD);
    END $$;
    CREATE FUNCTION nexa_no_delete() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Business records cannot be deleted; cancel, deactivate or archive instead' USING ERRCODE='23514'; END $$;
    DO $$ DECLARE item record; BEGIN
      FOR item IN SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='company_id'
        AND table_name NOT IN ('audit_events','roles','supplier_rate_buckets')
        AND EXISTS(SELECT 1 FROM information_schema.columns c WHERE c.table_schema='public' AND c.table_name=columns.table_name AND c.column_name='id')
      LOOP
        EXECUTE format('CREATE TRIGGER nexa_changes AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION nexa_record_change()',item.table_name);
        -- Editable line revisions are retained in audit snapshots and existing
        -- document revision events; transaction identities are never deleted.
        IF item.table_name NOT IN ('sales_order_lines','procurement_lines') THEN
          EXECUTE format('CREATE TRIGGER nexa_retain BEFORE DELETE ON %I FOR EACH ROW EXECUTE FUNCTION nexa_no_delete()',item.table_name);
        END IF;
      END LOOP;
    END $$;
    """)


def downgrade():
    op.execute("""
    DO $$ DECLARE item record; BEGIN
      FOR item IN SELECT event_object_table,trigger_name FROM information_schema.triggers
        WHERE trigger_schema='public' AND trigger_name IN ('nexa_changes','nexa_retain','nexa_audit_metadata','nexa_audit_immutable')
      LOOP EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I',item.trigger_name,item.event_object_table); END LOOP;
    END $$;
    DROP FUNCTION nexa_record_change(); DROP FUNCTION nexa_no_delete(); DROP FUNCTION nexa_audit_metadata(); DROP FUNCTION nexa_redact(jsonb);
    DROP TABLE security_rate_buckets;
    DROP INDEX ix_audit_company_date;
    ALTER TABLE audit_events DROP COLUMN ip_address, DROP COLUMN actor_roles;
    ALTER TABLE crm_territory_allocations DROP COLUMN is_active;
    ALTER TABLE auth_sessions DROP COLUMN last_seen_at;
    """)
