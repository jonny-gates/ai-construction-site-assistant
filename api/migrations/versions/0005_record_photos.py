"""let a record point at the photos attached as evidence

photo_ids holds construction_photos ids. There is no foreign key because that table is built by a
notebook and isn't managed by these migrations.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-27

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "records",
        sa.Column(
            "photo_ids",
            postgresql.ARRAY(sa.BigInteger()),
            server_default=sa.text("'{}'::bigint[]"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("records", "photo_ids")
