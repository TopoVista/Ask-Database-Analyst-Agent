"""Exercise actual Alembic transitions on a disposable SQLite database."""
from pathlib import Path
import os
import sqlite3
import subprocess
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[2]
PRIOR = "022_add_small_snapshot_byte_store"
CANDIDATE = "023_dataset_hash_not_identity"


def migrate(database, revision, action="upgrade"):
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}", "ENVIRONMENT": "test"}
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic/alembic.ini", action, revision],
        cwd=BACKEND, env=env, text=True, capture_output=True, timeout=60,
    )


def version(db, identity, source, digest, parent=None):
    db.execute(
        """INSERT INTO dataset_versions (id,source_id,parent_version_id,manifest_uri,content_hash,row_count,
        byte_size,schema_json,consistency_level,status,temporal_summary)
        VALUES (?,?,?,?,?,1,3,'{}','import','ready','{}')""",
        (identity,source,parent,f"synthetic/{source}/{identity}/manifest.json",digest),
    )


def test_hash_migration_preserves_existing_evidence_and_refuses_lossy_rollback(tmp_path):
    path = tmp_path / "migration.db"
    step = migrate(path, PRIOR)
    assert step.returncode == 0, step.stderr
    with sqlite3.connect(path) as db:
        for key in ("a", "b"):
            db.execute("INSERT INTO workspaces(id,name) VALUES (?,?)", (key*32,key))
            db.execute("INSERT INTO metric_sources(id,workspace_id,name,source_type,capture_status,capabilities,capture_config) VALUES (?,?,?,'fixture','ready','{}','{}')",(key.upper()*32,key*32,key))
        version(db,"1"*32,"A"*32,"d"*64)
        version(db,"2"*32,"A"*32,"e"*64,"1"*32)
        db.execute("INSERT INTO snapshot_byte_objects(workspace_id,dataset_version_id,object_key,body,sha256,byte_size) VALUES (?,?,?,?,?,?)",("a"*32,"1"*32,"synthetic-byte",b"abc","f"*64,3))
        before = db.execute("SELECT * FROM dataset_versions ORDER BY id").fetchall()
        evidence = db.execute("SELECT * FROM snapshot_byte_objects").fetchall()
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            version(db,"3"*32,"B"*32,"d"*64)

    step = migrate(path, CANDIDATE)
    assert step.returncode == 0, step.stderr
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT * FROM dataset_versions ORDER BY id").fetchall() == before
        assert db.execute("SELECT * FROM snapshot_byte_objects").fetchall() == evidence
        # A lossless downgrade is supported, then the migration can be reapplied.
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert "idx_dataset_versions_source_capture" in {r[1] for r in db.execute("PRAGMA index_list(dataset_versions)")}
    step = migrate(path, PRIOR, "downgrade")
    assert step.returncode == 0, step.stderr
    step = migrate(path, CANDIDATE)
    assert step.returncode == 0, step.stderr
    with sqlite3.connect(path) as db:
        version(db,"3"*32,"B"*32,"d"*64)
        version(db,"4"*32,"A"*32,"d"*64,"1"*32)
        # Manifest URI uniqueness, PKs and version reference integrity remain.
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE dataset_versions SET manifest_uri=(SELECT manifest_uri FROM dataset_versions WHERE id=?) WHERE id=?",("1"*32,"4"*32))
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        after = db.execute("SELECT * FROM dataset_versions ORDER BY id").fetchall()
    step = migrate(path, PRIOR, "downgrade")
    assert step.returncode != 0 and "refusing lossy downgrade" in step.stderr
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (CANDIDATE,)
        assert db.execute("SELECT * FROM dataset_versions ORDER BY id").fetchall() == after
        assert db.execute("SELECT * FROM snapshot_byte_objects").fetchall() == evidence
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
