"""Build and inspect the local Metric Definition Reviewer release archive."""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from build_sql_regression_guardian import build
from validate_historical_metric_debugger_zip import validate_archive


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "metric-definition-reviewer"
EXPECTED_FILES = frozenset({
    "LICENSE", "COMMERCIAL_NOTICE.md", "LISTING.md", "README.md", "requirements.txt", "SKILL.md",
    "scripts/run_definition_review.py",
})
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


def _write(archive: zipfile.ZipFile, path: Path, name: str) -> None:
    info = zipfile.ZipInfo(name, date_time=ZIP_TIMESTAMP)
    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
    archive.writestr(info, path.read_bytes())


def build_archive(output: Path, *, force: bool = False) -> Path:
    static = EXPECTED_FILES - {"scripts/run_definition_review.py"}
    required = [ROOT / "LICENSE", *(SKILL / item for item in static if item != "LICENSE")]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Release ZIP cannot be built; missing: " + ", ".join(missing))
    if output.exists() and not force:
        raise FileExistsError(f"Refusing to replace existing artifact: {output}")
    build(
        SKILL / "scripts" / "run_definition_review.py",
        generated_by="release/package_metric_definition_reviewer.py",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        _write(archive, ROOT / "LICENSE", "LICENSE")
        for path in sorted(SKILL.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                _write(archive, path, path.relative_to(SKILL).as_posix())
    validation = validate_archive(output, EXPECTED_FILES)
    if validation.status != "pass":
        output.unlink()
        raise ValueError("Release ZIP failed local validation: " + validation.as_json())
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=ROOT / "release" / "metric-definition-reviewer-0.2.0.zip")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        print(build_archive(args.output, force=args.force))
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
