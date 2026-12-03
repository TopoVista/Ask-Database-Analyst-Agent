"""Regression coverage for the plugin catalog's durable schema dependency."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory


BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _configured_alembic_head() -> str:
    config = Config(str(BACKEND_ROOT / "alembic" / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_current_head()


def test_fresh_alembic_upgrade_creates_plugin_connections(tmp_path):
    database = tmp_path / "migration-check.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite+aiosqlite:///{database.as_posix()}"
    environment["ENVIRONMENT"] = "test"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic/alembic.ini", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env=environment,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(database) as connection:
        names = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(plugin_connections)")
        }

    assert "plugin_connections" in names
    assert {"user_id", "plugin_id", "credentials_encrypted", "status"} <= columns


def test_long_revision_ids_follow_version_table_expansion():
    config = Config(str(BACKEND_ROOT / "alembic" / "alembic.ini"))
    scripts = ScriptDirectory.from_config(config)

    bridge = scripts.get_revision("013a_expand_alembic_version")
    first_long_revision = scripts.get_revision("014_add_bitemporal_snapshot_metadata")

    assert bridge is not None
    assert first_long_revision is not None
    assert bridge.down_revision == "013_add_metric_lineage_snapshots"
    assert first_long_revision.down_revision == bridge.revision
    assert len(first_long_revision.revision) > 32
    assert "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(255)" in Path(bridge.path).read_text()


def test_upgrade_from_revision_013_reaches_head_through_version_bridge(tmp_path):
    database = tmp_path / "upgrade-from-013.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite+aiosqlite:///{database.as_posix()}"
    environment["ENVIRONMENT"] = "test"

    for target in ("013_add_metric_lineage_snapshots", "head"):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic/alembic.ini", "upgrade", target],
            cwd=BACKEND_ROOT,
            env=environment,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    with sqlite3.connect(database) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]

    assert version == _configured_alembic_head()
