from pathlib import Path
import os,sqlite3,subprocess,sys

BACKEND=Path(__file__).resolve().parents[2]
PRIOR="020_add_plugin_connections"
REPAIR="021_reconcile_runtime_evidence_tables"

def upgrade(database,revision,action="upgrade"):
    env={**os.environ,"DATABASE_URL":f"sqlite+aiosqlite:///{database.as_posix()}","ENVIRONMENT":"test"}
    return subprocess.run([sys.executable,"-m","alembic","-c","alembic/alembic.ini",action,revision],
        cwd=BACKEND,env=env,text=True,capture_output=True,timeout=60)

def test_repair_creates_missing_tables_and_preserves_compatible_existing_data(tmp_path):
    database=tmp_path/"runtime.db"
    first=upgrade(database,PRIOR);assert first.returncode==0,first.stderr
    with sqlite3.connect(database) as conn:
        names={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"workspace_audit_events","runtime_heartbeats","incident_notification_targets"}.isdisjoint(names)
    repaired=upgrade(database,REPAIR);assert repaired.returncode==0,repaired.stderr
    with sqlite3.connect(database) as conn:
        names={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"workspace_audit_events","runtime_heartbeats","incident_notification_targets"}<=names
        conn.execute("INSERT INTO runtime_heartbeats(id,component,instance_key,updated_at) VALUES (?,?,?,?)",("0"*32,"worker","a"*64,"2027-01-01T00:00:00Z"))
        conn.execute("DROP INDEX idx_workspace_audit_events_workspace_created")
    rolled=upgrade(database,PRIOR,"downgrade");assert rolled.returncode==0,rolled.stderr
    repeated=upgrade(database,REPAIR);assert repeated.returncode==0,repeated.stderr
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT component,instance_key FROM runtime_heartbeats").fetchall()==[("worker","a"*64)]
        indexes={r[1] for r in conn.execute("PRAGMA index_list(workspace_audit_events)")}
        assert "idx_workspace_audit_events_workspace_created" in indexes

def test_repair_refuses_incompatible_existing_table_without_touching_its_rows(tmp_path):
    database=tmp_path/"incompatible.db"
    first=upgrade(database,PRIOR);assert first.returncode==0,first.stderr
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE runtime_heartbeats (id TEXT PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO runtime_heartbeats VALUES ('local-test','preserve')")
    refused=upgrade(database,REPAIR)
    assert refused.returncode!=0 and "incompatible" in refused.stderr
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT * FROM runtime_heartbeats").fetchall()==[("local-test","preserve")]
        assert {r[1] for r in conn.execute("PRAGMA table_info(runtime_heartbeats)")}=={"id","note"}

def test_repair_refuses_partial_unique_and_lookup_indexes(tmp_path):
    database=tmp_path/"partial.db"
    result=upgrade(database,PRIOR);assert result.returncode==0,result.stderr
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE runtime_heartbeats(id CHAR(32) NOT NULL PRIMARY KEY, component VARCHAR(32) NOT NULL, instance_key VARCHAR(64) NOT NULL, updated_at DATETIME NOT NULL)")
        db.execute("CREATE UNIQUE INDEX uq_runtime_heartbeat_instance ON runtime_heartbeats(component,instance_key) WHERE component='worker'")
    result=upgrade(database,REPAIR);assert result.returncode!=0 and "incompatible" in result.stderr

def test_repair_refuses_restrictive_check(tmp_path):
    database=tmp_path/"check.db"
    result=upgrade(database,PRIOR);assert result.returncode==0,result.stderr
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE runtime_heartbeats(id CHAR(32) NOT NULL PRIMARY KEY, component VARCHAR(32) NOT NULL CHECK(component='worker'), instance_key VARCHAR(64) NOT NULL, updated_at DATETIME NOT NULL, UNIQUE(component,instance_key))")
    result=upgrade(database,REPAIR);assert result.returncode!=0 and "incompatible" in result.stderr

def test_repair_refuses_custom_trigger(tmp_path):
    database=tmp_path/"trigger.db"
    result=upgrade(database,REPAIR);assert result.returncode==0,result.stderr
    assert upgrade(database,PRIOR,"downgrade").returncode==0
    with sqlite3.connect(database) as db:
        db.execute("CREATE TRIGGER bad BEFORE INSERT ON runtime_heartbeats BEGIN SELECT RAISE(ABORT,'blocked'); END")
    result=upgrade(database,REPAIR);assert result.returncode!=0 and "incompatible" in result.stderr
