from pathlib import Path


def test_runtime_image_includes_metrictrace_sdk() -> None:
    dockerfile = Path(__file__).resolve().parents[2] / "Dockerfile"

    assert "COPY metrictrace_sdk ./metrictrace_sdk" in dockerfile.read_text(encoding="utf-8")
