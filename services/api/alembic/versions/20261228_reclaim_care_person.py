"""RECLAIM family care: the age of the person cared for and the attendant the family would prefer.

Revision ID: 20261228_reclaim_care_person
Revises: 20261227_reclaim_family_care
"""
import sqlalchemy as sa
from alembic import op

revision = '20261228_reclaim_care_person'
down_revision = '20261227_reclaim_family_care'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('reclaim_cases', sa.Column('person_age', sa.Integer, nullable=True))
    op.add_column('reclaim_cases', sa.Column('attendant', sa.String(10), nullable=False, server_default='any'))
    op.create_check_constraint('ck_reclaim_case_attendant', 'reclaim_cases', "attendant IN ('any','female','male')")
    op.create_check_constraint('ck_reclaim_case_person_age', 'reclaim_cases', 'person_age IS NULL OR person_age BETWEEN 1 AND 120')


def downgrade():
    op.drop_constraint('ck_reclaim_case_person_age', 'reclaim_cases', type_='check')
    op.drop_constraint('ck_reclaim_case_attendant', 'reclaim_cases', type_='check')
    op.drop_column('reclaim_cases', 'attendant')
    op.drop_column('reclaim_cases', 'person_age')
