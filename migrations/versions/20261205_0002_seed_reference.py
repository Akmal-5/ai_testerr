"""Seed reference data: programming languages and levels (T8).

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LANGUAGES = ["Python", "C#", "PHP"]
LEVELS = [("Junior", 1), ("Middle", 2), ("Senior", 3)]


def upgrade() -> None:
    languages = sa.table("programming_languages", sa.column("name", sa.String))
    levels = sa.table("levels", sa.column("name", sa.String), sa.column("rank", sa.Integer))
    op.bulk_insert(languages, [{"name": n} for n in LANGUAGES])
    op.bulk_insert(levels, [{"name": n, "rank": r} for n, r in LEVELS])


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM levels WHERE name IN ('Junior', 'Middle', 'Senior')"))
    op.execute(sa.text("DELETE FROM programming_languages WHERE name IN ('Python', 'C#', 'PHP')"))
