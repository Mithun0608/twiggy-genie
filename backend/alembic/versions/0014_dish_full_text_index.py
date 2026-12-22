"""Add a PostgreSQL full-text GIN index for dish text."""

from alembic import op

revision = "0014_dish_full_text_index"
down_revision = "0013_dish_semantic_embeddings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX ix_dishes_search_fts ON dishes USING gin (
            to_tsvector('simple'::regconfig,
                coalesce(name, '') || ' ' || coalesce(description, '') || ' ' || coalesce(cuisine, ''))
        )
    """)


def downgrade() -> None:
    op.execute("DROP INDEX ix_dishes_search_fts")
