from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PACKAGER = ROOT / "release" / "package_metric_definition_reviewer.py"


def test_metric_definition_reviewer_runs_from_extracted_archive(tmp_path):
    archive = tmp_path / "metric-definition-reviewer.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md",
            "requirements.txt", "SKILL.md", "scripts/run_definition_review.py",
        }
        packaged.extractall(tmp_path / "extracted")
    dataset = tmp_path / "orders.csv"
    dataset.write_text("amount\n10\n20\n", encoding="utf-8")
    baseline = tmp_path / "baseline.sql"
    baseline.write_text("SELECT SUM(amount) FROM source_data", encoding="utf-8")
    candidate = tmp_path / "candidate.sql"
    candidate.write_text("SELECT SUM(amount) FROM source_data WHERE amount > 10", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(tmp_path / "extracted" / "scripts" / "run_definition_review.py"),
         "--dataset", str(dataset), "--baseline-sql-file", str(baseline),
         "--candidate-sql-file", str(candidate), "--allow-root", str(tmp_path),
         "--max-absolute-difference", "0"],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert result.returncode == 3, result.stderr
    report = json.loads(result.stdout)["regression"]
    assert report["status"] == "FAIL"
    assert report["baseline"]["value"] == "30"
    assert report["candidate"]["value"] == "20"
