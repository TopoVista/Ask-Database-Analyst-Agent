"""Additive upgrade preserves legacy query history even with SQLite FKs on."""
from pathlib import Path
import runpy

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_project_migration_preserves_parent_and_history(tmp_path):
    migration = runpy.run_path(str(Path(__file__).resolve().parents[2] / "alembic/versions/024_add_private_chat_projects.py"))
    engine = create_engine(f"sqlite:///{tmp_path/'migration.db'}")
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.execute(text("CREATE TABLE users (id CHAR(32) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE db_connections (id CHAR(32) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE query_sessions (id CHAR(32) PRIMARY KEY, title TEXT)"))
        conn.execute(text("CREATE TABLE query_history (id CHAR(32) PRIMARY KEY, session_id CHAR(32) REFERENCES query_sessions(id) ON DELETE CASCADE)"))
        conn.execute(text("INSERT INTO query_sessions VALUES ('s1','Saved chat')"))
        conn.execute(text("INSERT INTO query_history VALUES ('h1','s1')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
        assert conn.execute(text("SELECT title,project_id FROM query_sessions WHERE id='s1'")).one() == ("Saved chat",None)
        assert conn.execute(text("SELECT id,session_id FROM query_history")).one() == ("h1","s1")
        assert any(fk["referred_table"]=="chat_projects" for fk in inspect(conn).get_foreign_keys("query_sessions"))
