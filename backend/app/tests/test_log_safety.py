from app.core.log_safety import safe_error


def test_safe_error_redacts_common_credentials():
    value = safe_error(
        "postgresql://alice:password@db.example/x token=abc Bearer secret-value"
    )

    assert "alice" not in value
    assert "password@" not in value
    assert "abc" not in value
    assert "secret-value" not in value
