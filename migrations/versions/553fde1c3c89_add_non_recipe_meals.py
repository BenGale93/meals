"""add non-recipe meals

Revision ID: 553fde1c3c89
Revises: 398c528f9f04
Create Date: 2026-12-03 19:37:36.708379

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "553fde1c3c89"
down_revision: str | Sequence[str] | None = "398c528f9f04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the recipe/meal flag and mark existing empty recipes as meals."""
    # Existing rows are all treated as recipes first so the column can be added as NOT
    # NULL. Recipes with neither ingredients nor instructions were the old way of faking
    # a non-recipe meal, so the backfill turns them into meals.
    with op.batch_alter_table("recipes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("is_recipe", sa.Boolean(), nullable=False, server_default=sa.text("1")))

    op.execute(
        """
        UPDATE recipes
        SET is_recipe = 0
        WHERE TRIM(COALESCE(instructions, '')) = ''
          AND NOT EXISTS (
              SELECT 1 FROM recipe_ingredients WHERE recipe_ingredients.recipe_pk = recipes.pk
          )
        """
    )

    with op.batch_alter_table("recipes", schema=None) as batch_op:
        batch_op.alter_column("is_recipe", server_default=None)


def downgrade() -> None:
    """Drop the recipe/meal flag.

    The downgrade is lossy: whether a row was a recipe or a meal is discarded, so every
    row is a recipe again.
    """
    with op.batch_alter_table("recipes", schema=None) as batch_op:
        batch_op.drop_column("is_recipe")
