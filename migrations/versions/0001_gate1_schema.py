"""Create the NoPe V1.1 operational ledger.

Revision ID: 0001_gate1_schema
Revises:
Create Date: 2026-07-22
"""

from __future__ import annotations

from alembic import op

from nope.persistence.schema_v1 import metadata

revision = "0001_gate1_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    metadata.create_all(bind=op.get_bind(), checkfirst=False)


def downgrade() -> None:
    for table in reversed(metadata.sorted_tables):
        op.drop_table(table.name)
