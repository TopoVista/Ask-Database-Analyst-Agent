from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

from metrictrace_sdk.local_replay import LocalReplayLimits, run_local_four_way
from metrictrace_sdk.reporting import create_report


ROOT = Path(__file__).resolve().parents[3]
PACKAGER = ROOT / "release" / "package_decision_evidence_verifier.py"


def test_decision_evidence_verifier_runs_from_extracted_archive(tmp_path):
    archive = tmp_path / "decision-evidence-verifier.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md",
            "requirements.txt", "SKILL.md", "scripts/run_verifier.py",
        }
        packaged.extractall(tmp_path / "extracted")
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("amount\n10\n", encoding="utf-8")
    new.write_text("amount\n8\n", encoding="utf-8")
    sql = "SELECT SUM(amount) FROM source_data"
    limits = LocalReplayLimits(timeout_seconds=15)
    report = create_report(
        str(old), str(new), sql, sql,
        run_local_four_way(str(old), str(new), sql, sql, limits), limits,
    )
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(tmp_path / "extracted" / "scripts" / "run_verifier.py"),
         "verify", "--report", str(report_path)],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verification"]["valid"] is True
