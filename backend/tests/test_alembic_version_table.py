from types import SimpleNamespace

import pytest
from sqlalchemy import Integer, String, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app import alembic_version_table as module


@pytest.mark.parametrize("initial", [None, String(32), String(128), String(256), Text()])
def test_version_table_ddl_is_additive(monkeypatch, initial):
    statements = []
    pg = postgresql.dialect()
    connection = SimpleNamespace(dialect=pg, execute=lambda stmt: statements.append(str(stmt)))
    inspection = SimpleNamespace(
        has_table=lambda name: initial is not None,
        get_columns=lambda name: [{"name": "version_num", "type": initial}],
    )
    monkeypatch.setattr(module, "inspect", lambda connection: inspection)
    if initial is None:
        from sqlalchemy import Table
        monkeypatch.setattr(Table, "create", lambda table, bind: statements.append(
            str(CreateTable(table).compile(dialect=pg))
        ))
    module.ensure_postgresql_version_table(connection)
    if initial is None:
        assert "VARCHAR(128) NOT NULL" in statements[0]
        assert "PRIMARY KEY (version_num)" in statements[0]
    elif initial.length == 32:
        assert statements == ["ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)"]
    else:
        assert statements == []


def test_invalid_version_table_fails_closed(monkeypatch):
    connection = SimpleNamespace(dialect=postgresql.dialect())
    monkeypatch.setattr(module, "inspect", lambda connection: SimpleNamespace(
        has_table=lambda name: True,
        get_columns=lambda name: [{"name": "version_num", "type": Integer()}],
    ))
    with pytest.raises(RuntimeError, match="Unknown"):
        module.ensure_postgresql_version_table(connection)
