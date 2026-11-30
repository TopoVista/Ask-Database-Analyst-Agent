from pathlib import Path

from app.db_migrations import synchronous_migration_url


def test_migrations_disable_asyncpg_prepared_statement_cache() -> None:
    migration_environment = (
        Path(__file__).resolve().parents[2] / "alembic" / "env.py"
    ).read_text(encoding="utf-8")

    assert "prepared_statement_cache_size=0" in migration_environment
    assert "migration_database_url(DATABASE_URL)" in migration_environment
    assert "prepared_statement_name_func" in migration_environment
    assert "__alembic_{uuid4()}__" in migration_environment
    assert 'driver_connection.execute("DISCARD ALL")' in migration_environment


def test_startup_migration_url_translates_asyncpg_ssl_option() -> None:
    url = synchronous_migration_url(
        "postgresql+asyncpg://user:secret@db.example.com:5432/metrictrace?ssl=require"
    )

    assert url.startswith("postgresql+psycopg2://user:secret@db.example.com:5432/metrictrace")
    assert "sslmode=require" in url
    assert "ssl=require" not in url


def test_startup_migration_url_translates_aiosqlite_driver() -> None:
    assert synchronous_migration_url("sqlite+aiosqlite:///./metrictrace.db") == "sqlite:///./metrictrace.db"
