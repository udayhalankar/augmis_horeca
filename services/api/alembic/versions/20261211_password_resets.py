"""Password reset links."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision='20261211_password_resets'
down_revision='20261210_reclaim_registration'
branch_labels=depends_on=None


def upgrade():
    op.create_table('password_resets',sa.Column('id',UUID(as_uuid=True),primary_key=True),
        sa.Column('user_id',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=False,index=True),sa.Column('token_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('created_by',UUID(as_uuid=True),sa.ForeignKey('users.id'),nullable=True),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,index=True),
        sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('used_at',sa.DateTime(timezone=True),nullable=True))


def downgrade():
    op.drop_table('password_resets')
