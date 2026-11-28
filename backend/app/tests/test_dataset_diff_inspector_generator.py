from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
BUILDER = ROOT / "release" / "build_dataset_diff_inspector.py"
PACKAGER = ROOT / "release" / "package_dataset_diff_inspector.py"


def test_generated_dataset_diff_runner_is_self_contained(tmp_path):
    runner = tmp_path / "run_dataset_diff.py"
    subprocess.run([sys.executable, str(BUILDER), "--output", str(runner)], cwd=ROOT, check=True)
    source = runner.read_text(encoding="utf-8")
    assert "metrictrace_sdk" not in source

    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("id,amount\na,10\nb,20\n", encoding="utf-8")
    new.write_text("id,amount\na,12\nc,30\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable, str(runner), "--old-dataset", str(old), "--new-dataset", str(new),
            "--keys", "id", "--allow-root", str(tmp_path),
        ],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["comparison"]["summary"] == {
        "mode": "stable_key", "comparable": True, "inserted": 1, "deleted": 1, "modified": 1, "unchanged": 0,
    }


def test_dataset_diff_archive_runner_executes_from_extraction(tmp_path):
    archive = tmp_path / "dataset-diff-inspector.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md", "requirements.txt", "SKILL.md", "scripts/run_dataset_diff.py",
        }
        packaged.extractall(tmp_path / "extracted")
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("id\na\n", encoding="utf-8")
    new.write_text("id\nb\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable, str(tmp_path / "extracted" / "scripts" / "run_dataset_diff.py"),
            "--old-dataset", str(old), "--new-dataset", str(new), "--keys", "id", "--allow-root", str(tmp_path),
        ],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["comparison"]["summary"]["inserted"] == 1
