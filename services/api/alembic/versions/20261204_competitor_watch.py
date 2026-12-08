"""Competitor watch: watched sites, polite runs, listings (facts and prices), price history and new-product suggestions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
revision='20261204_competitor_watch'
down_revision='20261203_store_engagement'
branch_labels=depends_on=None


def owned():
    return [sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('competitor_sites',*owned(),
        sa.Column('name',sa.String(120),nullable=False),sa.Column('base_url',sa.String(300),nullable=False),
        sa.Column('seed_urls',JSONB,nullable=False,server_default='[]'),sa.Column('include_patterns',JSONB,nullable=False,server_default='[]'),
        sa.Column('max_pages',sa.Integer,nullable=False,server_default='40'),sa.Column('delay_seconds',sa.Integer,nullable=False,server_default='10'),
        sa.Column('schedule',sa.String(10),nullable=False,server_default='weekly'),sa.Column('is_active',sa.Boolean,nullable=False,server_default=sa.true()),
        sa.Column('terms_confirmed_by',UUID(as_uuid=True),sa.ForeignKey('users.id')),sa.Column('terms_confirmed_at',sa.DateTime(timezone=True)),
        sa.Column('notes',sa.Text,nullable=False,server_default=''),sa.Column('last_run_at',sa.DateTime(timezone=True)),sa.Column('next_run_at',sa.DateTime(timezone=True)),
        sa.Column('version',sa.Integer,nullable=False,server_default='1'),
        sa.UniqueConstraint('company_id','base_url',name='uq_competitor_site_url'),
        sa.CheckConstraint("schedule IN ('manual','daily','weekly','monthly')",name='ck_competitor_site_schedule'),
        sa.CheckConstraint('max_pages BETWEEN 1 AND 500',name='ck_competitor_site_pages'),sa.CheckConstraint('delay_seconds BETWEEN 5 AND 300',name='ck_competitor_site_delay'))
    op.create_table('competitor_runs',*owned(),
        sa.Column('site_id',UUID(as_uuid=True),sa.ForeignKey('competitor_sites.id'),nullable=False,index=True),
        sa.Column('status',sa.String(12),nullable=False,server_default='queued'),sa.Column('trigger',sa.String(12),nullable=False,server_default='schedule'),
        sa.Column('started_at',sa.DateTime(timezone=True)),sa.Column('finished_at',sa.DateTime(timezone=True)),
        *[sa.Column(k,sa.Integer,nullable=False,server_default='0') for k in ('pages_fetched','pages_disallowed','products_seen','price_changes','suggestions','ai_input_tokens','ai_output_tokens')],
        sa.Column('log',JSONB,nullable=False,server_default='[]'),sa.Column('message',sa.String(500),nullable=False,server_default=''),
        sa.CheckConstraint("status IN ('queued','running','completed','blocked','failed')",name='ck_competitor_run_status'))
    op.create_table('competitor_listings',*owned(),
        sa.Column('site_id',UUID(as_uuid=True),sa.ForeignKey('competitor_sites.id'),nullable=False,index=True),sa.Column('url',sa.String(600),nullable=False),
        sa.Column('name',sa.String(300),nullable=False),sa.Column('brand',sa.String(120),nullable=False,server_default=''),sa.Column('category',sa.String(160),nullable=False,server_default=''),
        sa.Column('pack_size',sa.String(120),nullable=False,server_default=''),sa.Column('specs',JSONB,nullable=False,server_default='[]'),
        sa.Column('currency',sa.String(3),nullable=False,server_default='INR'),sa.Column('price',sa.Numeric(18,4)),sa.Column('previous_price',sa.Numeric(18,4)),
        sa.Column('price_unit',sa.String(60),nullable=False,server_default=''),sa.Column('availability',sa.String(30),nullable=False,server_default='unknown'),
        sa.Column('source',sa.String(12),nullable=False,server_default='structured'),
        sa.Column('matched_product_id',UUID(as_uuid=True),sa.ForeignKey('products.id'),index=True),sa.Column('match_confirmed',sa.Boolean,nullable=False,server_default=sa.false()),
        sa.Column('first_seen_at',sa.DateTime(timezone=True),nullable=False),sa.Column('last_seen_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('price_changed_at',sa.DateTime(timezone=True)),sa.UniqueConstraint('site_id','url',name='uq_competitor_listing_url'))
    op.create_table('competitor_observations',*owned(),
        sa.Column('listing_id',UUID(as_uuid=True),sa.ForeignKey('competitor_listings.id'),nullable=False,index=True),
        sa.Column('run_id',UUID(as_uuid=True),sa.ForeignKey('competitor_runs.id'),nullable=False),sa.Column('price',sa.Numeric(18,4)),
        sa.Column('availability',sa.String(30),nullable=False,server_default='unknown'))
    op.create_table('competitor_suggestions',*owned(),
        sa.Column('listing_id',UUID(as_uuid=True),sa.ForeignKey('competitor_listings.id'),nullable=False),
        sa.Column('status',sa.String(10),nullable=False,server_default='pending'),sa.Column('draft',JSONB,nullable=False,server_default='{}'),
        sa.Column('product_id',UUID(as_uuid=True),sa.ForeignKey('products.id')),sa.Column('reviewed_by',UUID(as_uuid=True),sa.ForeignKey('users.id')),
        sa.Column('reviewed_at',sa.DateTime(timezone=True)),sa.Column('note',sa.String(300),nullable=False,server_default=''),
        sa.UniqueConstraint('listing_id',name='uq_competitor_suggestion_listing'),sa.CheckConstraint("status IN ('pending','approved','dismissed')",name='ck_competitor_suggestion_status'))


def downgrade():
    for t in ('competitor_suggestions','competitor_observations','competitor_listings','competitor_runs','competitor_sites'): op.drop_table(t)
