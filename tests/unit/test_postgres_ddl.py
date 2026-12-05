"""The schema must compile for PostgreSQL with no code changes (only DATABASE_URL differs)."""

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db import models  # noqa: F401  (register tables)
from app.db.base import Base


def test_all_tables_compile_for_postgres() -> None:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]  # SQLAlchemy stub gap
    ddl = {name: str(CreateTable(table).compile(dialect=dialect)) for name, table in Base.metadata.tables.items()}

    assert "NUMERIC(20, 10)" in ddl["line_items"]
    assert "JSONB" in ddl["line_items"] and "JSONB" in ddl["findings"]
    assert "TIMESTAMP WITH TIME ZONE" in ddl["findings"]
    assert "CONSTRAINT ck_findings_confidence" in ddl["findings"]
    assert "CONSTRAINT uq_line_items_natural_key" in ddl["line_items"]
