from app.core.log_safety import safe_error


def test_safe_error_redacts_common_credentials():
    value = safe_error(
        "postgresql://alice:password@db.example/x token=abc Bearer secret-value"
    )

    assert "alice" not in value
    assert "password@" not in value
    assert "abc" not in value
    assert "secret-value" not in value


def test_safe_error_redacts_common_connector_tokens():
    value = safe_error("Slack rejected xoxb-123-secret-token and Notion rejected ntn_abc123")

    assert "xoxb-123-secret-token" not in value
    assert "ntn_abc123" not in value


def test_safe_error_redacts_provider_tokens_inside_upstream_error_text():
    value = safe_error('{"error": "invalid token xoxb-abc-def-123"}')

    assert "xoxb-abc-def-123" not in value

