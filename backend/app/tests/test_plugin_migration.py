"""Regression coverage for the plugin catalog's durable schema dependency."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys


BACKEND_ROOT = Path(__file__).resolve().parents[2]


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
