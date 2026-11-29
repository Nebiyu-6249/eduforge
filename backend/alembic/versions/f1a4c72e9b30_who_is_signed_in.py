"""who is signed in: Entra object id, sign-in name, and the demo role

A faculty row gains the two things Entra gives us about a person on first
sign-in -- their stable object id and their sign-in name -- and, for the hosted
demo only, which seeded account it is. Roles themselves are never stored for a
real person: they come from the token, because granting one is IT's act.

Revision ID: f1a4c72e9b30
Revises: e7c3a91b2d58
Create Date: 2026-11-29 09:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f1a4c72e9b30'
down_revision: str | Sequence[str] | None = 'e7c3a91b2d58'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('faculty', schema=None) as b:
        b.add_column(sa.Column('entra_oid', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('upn', sa.String(length=320), nullable=True))
        b.add_column(sa.Column('demo_role', sa.String(length=40), nullable=True))
        b.create_index('ix_faculty_entra_oid', ['entra_oid'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('faculty', schema=None) as b:
        b.drop_index('ix_faculty_entra_oid')
        b.drop_column('demo_role')
        b.drop_column('upn')
        b.drop_column('entra_oid')
