"""named timing sets

Revision ID: 398c528f9f04
Revises: d9944126eefa
Create Date: 2026-11-25 19:14:04.303791

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "398c528f9f04"
down_revision: str | Sequence[str] | None = "d9944126eefa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add names, an active flag, and an optional recipe link to timing sets."""
    # Existing rows predate names and the active flag, so give them a temporary
    # server default, backfill the active flag, then drop the defaults.
    with op.batch_alter_table("timings", schema=None) as batch_op:
        batch_op.add_column(sa.Column("name", sa.String(length=100), nullable=False, server_default="Default"))
        batch_op.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("0")))
        batch_op.add_column(sa.Column("recipe_pk", sa.Integer(), nullable=True))

    op.execute("UPDATE timings SET is_active = 1")

    with op.batch_alter_table("timings", schema=None) as batch_op:
        batch_op.alter_column("name", server_default=None)
        batch_op.alter_column("is_active", server_default=None)
        batch_op.create_index(
            "uq_timings_one_active_per_user",
            ["user_pk"],
            unique=True,
            sqlite_where=sa.text("is_active = 1"),
        )
        batch_op.create_unique_constraint("uq_timings_user_pk_name", ["user_pk", "name"])
        batch_op.create_foreign_key(
            "fk_timings_recipe_pk_recipes",
            "recipes",
            ["recipe_pk"],
            ["pk"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    """Remove the timing-set columns.

    The downgrade is lossy: every set's name, active flag, and recipe link are
    discarded, and multiple sets per user collapse into the old singleton model.
    """
    with op.batch_alter_table("timings", schema=None) as batch_op:
        batch_op.drop_constraint("fk_timings_recipe_pk_recipes", type_="foreignkey")
        batch_op.drop_constraint("uq_timings_user_pk_name", type_="unique")
        batch_op.drop_index("uq_timings_one_active_per_user")
        batch_op.drop_column("recipe_pk")
        batch_op.drop_column("is_active")
        batch_op.drop_column("name")
