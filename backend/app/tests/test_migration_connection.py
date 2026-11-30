from pathlib import Path


def test_migrations_disable_asyncpg_prepared_statement_cache() -> None:
    migration_environment = (
        Path(__file__).resolve().parents[2] / "alembic" / "env.py"
    ).read_text(encoding="utf-8")

    assert "prepared_statement_cache_size=0" in migration_environment
    assert "migration_database_url(DATABASE_URL)" in migration_environment
    assert "prepared_statement_name_func" in migration_environment
    assert "__alembic_{uuid4()}__" in migration_environment
    assert 'driver_connection.execute("DISCARD ALL")' in migration_environment
