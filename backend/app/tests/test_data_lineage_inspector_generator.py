from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PACKAGER = ROOT / "release" / "package_data_lineage_inspector.py"


def test_lineage_runner_executes_from_extracted_archive(tmp_path):
    archive = tmp_path / "lineage.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md", "requirements.txt", "SKILL.md", "scripts/run_lineage.py",
        }
        packaged.extractall(tmp_path / "extracted")
    sql = tmp_path / "metric.sql"
    sql.write_text("SELECT SUM(amount) AS total FROM orders", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(tmp_path / "extracted" / "scripts" / "run_lineage.py"), "inspect", "--sql-file", str(sql), "--tables", "orders"],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["lineage"]["source_tables"] == ["orders"]
