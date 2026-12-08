from unittest.mock import MagicMock, Mock

import pytest

from bank_repository import connection


def test_pool_lifecycle_and_direct_writer_connections(monkeypatch):
    settings = Mock(return_value=("dsn", "project"))
    monkeypatch.setattr(connection, "connection_settings", settings)
    monkeypatch.delenv("BANK_POOL_MIN_SIZE", raising=False)
    monkeypatch.delenv("BANK_POOL_MAX_SIZE", raising=False)
    pool = Mock()
    factory = Mock(return_value=pool)
    monkeypatch.setattr(connection, "ConnectionPool", factory)
    validate = Mock()
    monkeypatch.setattr(connection, "validate_identity", validate)
    writer = MagicMock()
    monkeypatch.setattr(connection.psycopg, "connect", Mock(return_value=writer))

    try:
        connection.start_runtime_pool()
        connection.start_runtime_pool()
        factory.assert_called_once()
        pool.open.assert_called_once()
        options = factory.call_args.kwargs
        assert (options["min_size"], options["max_size"]) == (1, 4)

        for physical_connection in (Mock(), Mock()):
            options["configure"](physical_connection)
            validate.assert_called_with(physical_connection, "project")
            physical_connection.commit.assert_called_once()

        for setting, bootstrap in (
            ("BANK_MIGRATION_DATABASE_URL", True),
            ("BANK_INGEST_DATABASE_URL", False),
        ):
            with connection.connect(setting, bootstrap=bootstrap) as checked_out:
                assert checked_out is writer
            settings.assert_called_with(setting)
            validate.assert_called_with(writer, "project", bootstrap=bootstrap)

        pool.connection.assert_not_called()
    finally:
        connection.close_runtime_pool()
    pool.close.assert_called_once()


def test_pool_configuration_rejects_wrong_identity():
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = {"agent": False, "installed": True}
    conn.execute.return_value.fetchall.return_value = [{"project_ref": "other"}]
    with pytest.raises(ValueError, match="identity mismatch"):
        connection.configure_runtime_connection(conn, "expected")
    conn.commit.assert_not_called()

