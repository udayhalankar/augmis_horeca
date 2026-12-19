"""Pincode areas: mark areas drawn from post office locations (no official boundary) as approximate.

Revision ID: 20270101_pincode_area_approx
Revises: 20261231_pincode_areas
"""
import sqlalchemy as sa
from alembic import op

revision = '20270101_pincode_area_approx'
down_revision = '20261231_pincode_areas'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('ref_pincode_areas', sa.Column('approximate', sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('ref_pincode_areas', 'approximate')
