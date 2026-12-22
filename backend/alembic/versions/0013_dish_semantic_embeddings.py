"""Add versioned pgvector embeddings to dishes."""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0013_dish_semantic_embeddings"
down_revision = "0012_restaurant_image_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("dishes", sa.Column("embedding", Vector(384), nullable=True))
    op.add_column("dishes", sa.Column("embedding_model", sa.String(120), nullable=True))
    op.add_column("dishes", sa.Column("embedding_content_hash", sa.String(64), nullable=True))
    op.create_index(
        "ix_dishes_embedding_hnsw", "dishes", ["embedding"],
        postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_dishes_embedding_hnsw", table_name="dishes")
    op.drop_column("dishes", "embedding_content_hash")
    op.drop_column("dishes", "embedding_model")
    op.drop_column("dishes", "embedding")
