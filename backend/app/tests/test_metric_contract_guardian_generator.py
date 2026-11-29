from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
BUILDER = ROOT / "release" / "build_metric_contract_guardian.py"
PACKAGER = ROOT / "release" / "package_metric_contract_guardian.py"


def test_contract_guardian_runner_executes_from_generated_source_and_archive(tmp_path):
    runner = tmp_path / "run_contracts.py"
    subprocess.run([sys.executable, str(BUILDER), "--output", str(runner)], cwd=ROOT, check=True)
    assert "metrictrace_sdk" not in runner.read_text(encoding="utf-8")

    archive = tmp_path / "metric-contract-guardian.zip"
    subprocess.run([sys.executable, str(PACKAGER), str(archive)], cwd=ROOT, check=True)
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md", "requirements.txt", "SKILL.md", "scripts/run_contracts.py",
        }
        packaged.extractall(tmp_path / "extracted")

    data = tmp_path / "orders.csv"
    manifest = tmp_path / "datasets.json"
    contracts = tmp_path / "contracts.json"
    data.write_text("order_id,amount\n1,10\n", encoding="utf-8")
    manifest.write_text(json.dumps({"orders": "orders.csv"}), encoding="utf-8")
    contracts.write_text(json.dumps([{
        "id": "nonnegative", "type": "non_negative", "table": "orders", "column": "amount"
    }]), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable, str(tmp_path / "extracted" / "scripts" / "run_contracts.py"),
            "--dataset-manifest", str(manifest), "--contracts", str(contracts),
            "--allow-root", str(tmp_path),
        ],
        cwd=tmp_path / "extracted", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["ok"] is True
    assert body["contracts"]["summary"]["mandatory_passed"] is True
