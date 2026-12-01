"""Storefront ratings & reviews and customer wishlists."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision='20261203_store_engagement'
down_revision='20261202_product_web'
branch_labels=depends_on=None


def upgrade():
    op.create_table('commerce_reviews',
        sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('item_id',UUID(as_uuid=True),nullable=False,index=True),sa.Column('customer_id',UUID(as_uuid=True),sa.ForeignKey('customers.id'),nullable=False,index=True),
        sa.Column('user_id',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False),sa.Column('author',sa.String(80),nullable=False),
        sa.Column('rating',sa.Integer(),nullable=False),sa.Column('title',sa.String(120),nullable=False,server_default=''),sa.Column('body',sa.Text(),nullable=False,server_default=''),
        sa.Column('verified',sa.Boolean(),nullable=False,server_default=sa.false()),sa.Column('status',sa.String(12),nullable=False,server_default='published'),
        sa.Column('moderation_note',sa.String(300),nullable=False,server_default=''),
        sa.UniqueConstraint('company_id','item_id','customer_id',name='uq_commerce_review_customer'),
        sa.CheckConstraint('rating BETWEEN 1 AND 5',name='ck_commerce_review_rating'),sa.CheckConstraint("status IN ('published','hidden')",name='ck_commerce_review_status'))
    op.create_table('commerce_wishlist_items',
        sa.Column('id',UUID(as_uuid=True),primary_key=True),sa.Column('company_id',UUID(as_uuid=True),sa.ForeignKey('companies.id'),nullable=False,index=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('user_id',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False,index=True),
        sa.Column('item_id',UUID(as_uuid=True),nullable=False),sa.UniqueConstraint('user_id','item_id',name='uq_commerce_wishlist_item'))


def downgrade():
    op.drop_table('commerce_wishlist_items')
    op.drop_table('commerce_reviews')
