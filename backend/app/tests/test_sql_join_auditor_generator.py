from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
BUILDER = ROOT / "release" / "build_sql_join_auditor.py"
PACKAGER = ROOT / "release" / "package_sql_join_auditor.py"


def test_generated_join_auditor_runner_is_self_contained(tmp_path):
    runner = tmp_path / "run_join_audit.py"
    generated = subprocess.run(
        [sys.executable, str(BUILDER), "--output", str(runner)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert generated.stdout.strip() == str(runner)
    source = runner.read_text(encoding="utf-8")
    assert "metrictrace_sdk" not in source
    assert len(source.encode("utf-8")) < 25_000

    orders, payments = tmp_path / "orders.csv", tmp_path / "payments.csv"
    manifest, sql = tmp_path / "datasets.json", tmp_path / "join.sql"
    orders.write_text("order_id,amount\n1,100\n2,50\n", encoding="utf-8")
    payments.write_text("payment_id,order_id\na,1\nb,1\n", encoding="utf-8")
    manifest.write_text(json.dumps({"orders": "orders.csv", "payments": "payments.csv"}), encoding="utf-8")
    sql.write_text(
        "SELECT SUM(orders.amount) FROM orders JOIN payments ON orders.order_id = payments.order_id",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            str(runner),
            "--dataset-manifest",
            str(manifest),
            "--sql-file",
            str(sql),
            "--allow-root",
            str(tmp_path),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["ok"] is True
    assert body["audit"]["joins"][0]["potential_aggregate_amplification"] is False
    assert len(body["audit"]["fingerprint"]) == 64


def test_join_auditor_archive_runner_executes_from_extraction(tmp_path):
    archive = tmp_path / "sql-join-auditor.zip"
    subprocess.run(
        [sys.executable, str(PACKAGER), str(archive)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "LICENSE",
            "COMMERCIAL_NOTICE.md",
            "LISTING.md",
            "README.md",
            "requirements.txt",
            "SKILL.md",
            "scripts/run_join_audit.py",
        }
        packaged.extractall(tmp_path / "extracted")

    data_root = tmp_path / "data"
    data_root.mkdir()
    (data_root / "left.csv").write_text("id\n1\n", encoding="utf-8")
    (data_root / "right.csv").write_text("id\n1\n", encoding="utf-8")
    manifest = data_root / "datasets.json"
    manifest.write_text(json.dumps({"left_table": "left.csv", "right_table": "right.csv"}), encoding="utf-8")
    sql = data_root / "join.sql"
    sql.write_text(
        "SELECT * FROM left_table JOIN right_table ON left_table.id = right_table.id",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            str(tmp_path / "extracted" / "scripts" / "run_join_audit.py"),
            "--dataset-manifest",
            str(manifest),
            "--sql-file",
            str(sql),
            "--allow-root",
            str(data_root),
        ],
        cwd=tmp_path / "extracted",
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["audit"]["supported"] is True
