from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PACKAGER = ROOT / "release" / "package_sql_safety_auditor.py"


def test_sql_safety_auditor_runs_from_extracted_archive(tmp_path):
    archive = tmp_path / "sql-safety-auditor.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md",
            "requirements.txt", "SKILL.md", "scripts/run_sql_audit.py",
        }
        packaged.extractall(tmp_path / "extracted")
    accepted = subprocess.run(
        [sys.executable, str(tmp_path / "extracted" / "scripts" / "run_sql_audit.py"),
         "--sql", "SELECT SUM(amount) FROM orders", "--tables", "orders"],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout)["normalized_sql"] == "SELECT SUM(amount) FROM orders"
    rejected = subprocess.run(
        [sys.executable, str(tmp_path / "extracted" / "scripts" / "run_sql_audit.py"),
         "--sql", "SELECT * FROM read_csv_auto('private.csv')", "--tables", "orders"],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert rejected.returncode == 2
    assert json.loads(rejected.stdout)["error"]["code"] == "invalid_sql"
