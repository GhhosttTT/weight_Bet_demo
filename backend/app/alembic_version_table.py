"""Additive PostgreSQL compatibility for the existing Alembic revision IDs."""
from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table, inspect, text

VERSION_TABLE = "alembic_version"
VERSION_WIDTH = 128


def ensure_postgresql_version_table(connection):
    """Use only from the online migration transaction, after detecting an empty DB."""
    if connection.dialect.name != "postgresql":
        return
    inspector = inspect(connection)
    if not inspector.has_table(VERSION_TABLE):
        Table(
            VERSION_TABLE, MetaData(),
            Column("version_num", String(VERSION_WIDTH), nullable=False),
            PrimaryKeyConstraint("version_num", name="alembic_version_pkc"),
        ).create(connection)
        return

    column = next(
        (item for item in inspector.get_columns(VERSION_TABLE) if item["name"] == "version_num"),
        None,
    )
    if column is None or not isinstance(column["type"], String):
        raise RuntimeError("Unknown alembic_version.version_num type; inspect before migrating.")
    length = column["type"].length
    if length is not None and length < VERSION_WIDTH:
        # Fixed identifiers and a fixed target width in the current migration schema.
        # Widen only; preserve rows, PK, and any existing wider/unbounded type.
        connection.execute(text(
            "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)"
        ))
