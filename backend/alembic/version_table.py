from alembic.ddl.postgresql import PostgresqlImpl
from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table

VERSION_COLUMN_LENGTH = 128


def make_version_table(
    version_table: str,
    version_table_schema: str | None,
    version_table_pk: bool,
) -> Table:
    table = Table(
        version_table,
        MetaData(),
        Column("version_num", String(VERSION_COLUMN_LENGTH), nullable=False),
        schema=version_table_schema,
    )
    if version_table_pk:
        table.append_constraint(
            PrimaryKeyConstraint("version_num", name=f"{version_table}_pkc")
        )
    return table


class TwiggyPostgresqlImpl(PostgresqlImpl):
    """Keep the internal Alembic revision table wide enough for this history."""

    __dialect__ = "postgresql"

    def version_table_impl(
        self,
        *,
        version_table: str,
        version_table_schema: str | None,
        version_table_pk: bool,
        **_kwargs: object,
    ) -> Table:
        return make_version_table(
            version_table,
            version_table_schema,
            version_table_pk,
        )
