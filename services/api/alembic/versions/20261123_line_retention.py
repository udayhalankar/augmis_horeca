"""Retain committed detail rows while allowing audited pre-approval revisions."""
from alembic import op
revision='20261123_line_retention'
down_revision='20261123_security'
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""
    CREATE FUNCTION nexa_retain_detail() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE parent_status text; parent_kind text; direct_order boolean;
    BEGIN
      IF TG_TABLE_NAME='sales_order_lines' THEN
        SELECT status,quotation_id IS NULL INTO parent_status,direct_order FROM sales_orders
          WHERE id=OLD.order_id AND company_id=OLD.company_id FOR UPDATE;
        IF parent_status='draft' AND direct_order THEN RETURN OLD; END IF;
      ELSE
        SELECT status,kind INTO parent_status,parent_kind FROM procurement_documents
          WHERE id=OLD.document_id AND company_id=OLD.company_id FOR UPDATE;
        IF parent_status='draft' OR (parent_kind='quotation' AND parent_status='submitted')
          OR (parent_kind='invoice' AND parent_status IN ('received','held','rejected')) THEN RETURN OLD; END IF;
      END IF;
      RAISE EXCEPTION 'Committed transaction lines cannot be deleted; retain the original document' USING ERRCODE='23514';
    END $$;
    CREATE TRIGGER nexa_retain BEFORE DELETE ON sales_order_lines FOR EACH ROW EXECUTE FUNCTION nexa_retain_detail();
    CREATE TRIGGER nexa_retain BEFORE DELETE ON procurement_lines FOR EACH ROW EXECUTE FUNCTION nexa_retain_detail();
    """)

def downgrade():
    op.execute('DROP TRIGGER nexa_retain ON sales_order_lines; DROP TRIGGER nexa_retain ON procurement_lines; DROP FUNCTION nexa_retain_detail();')
