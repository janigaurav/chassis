"""Drop obsolete model_aliases table and alias_fallback settings.

Revision ID: 0002_drop_model_aliases
Revises: 0001_initial_schema
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_drop_model_aliases"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_model_aliases_alias", table_name="model_aliases")
    op.drop_table("model_aliases")
    op.execute(sa.text("DELETE FROM settings WHERE key LIKE 'alias\\_%' ESCAPE '\\'"))


def downgrade() -> None:
    op.create_table(
        "model_aliases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("alias", sa.String(length=128), nullable=False),
        sa.Column("model_id", sa.String(length=36), nullable=False),
        sa.Column("runtime_instance_id", sa.String(length=36), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["runtime_instance_id"], ["runtime_instances.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("alias"),
    )
    op.create_index("ix_model_aliases_alias", "model_aliases", ["alias"], unique=True)
