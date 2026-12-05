"""App startup creates the database tables."""

from fastapi.testclient import TestClient
from sqlalchemy import inspect


def test_startup_creates_tables(client: TestClient) -> None:
    database = client.app.state.container.database  # type: ignore[attr-defined]
    assert {"uploads", "line_items", "inventory", "metrics", "findings", "audit_events"} <= set(
        inspect(database.engine).get_table_names()
    )
