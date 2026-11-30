from pathlib import Path


def test_sync_postgresql_driver_is_packaged_for_startup_migration_guard() -> None:
    requirements = (Path(__file__).resolve().parents[2] / "requirements.txt").read_text(
        encoding="utf-8"
    )

    assert "psycopg2-binary==2.9.9" in requirements
