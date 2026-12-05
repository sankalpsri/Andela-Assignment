"""Dashboard settings: YAML defaults, env overrides, validation, secret handling."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from dashboard.config import CONFIG_FILE_ENV, DashboardSettings


def _load() -> DashboardSettings:
    return DashboardSettings(_env_file=None)  # isolated from any local .env


def test_defaults_come_from_the_committed_yaml() -> None:
    settings = _load()
    assert settings.api_base_url == "http://127.0.0.1:8000"
    assert settings.api_prefix == "/api/v1"
    assert settings.api_key is None
    assert settings.retry.max_attempts >= 1
    assert settings.timeout.connect_s > 0


def test_env_overrides_top_level_and_nested_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DASHBOARD_API_BASE_URL", "https://cco.example.test:8443")
    monkeypatch.setenv("DASHBOARD_TIMEOUT__READ_S", "12.5")
    monkeypatch.setenv("DASHBOARD_API_KEY", "dash-secret-value")
    settings = _load()
    assert settings.api_base_url == "https://cco.example.test:8443"
    assert settings.timeout.read_s == 12.5
    assert settings.api_key is not None
    assert settings.api_key.get_secret_value() == "dash-secret-value"
    assert "dash-secret-value" not in repr(settings)


def test_config_file_can_be_replaced(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    original = (Path(__file__).resolve().parents[2] / "config" / "dashboard.yaml").read_text(encoding="utf-8")
    custom = tmp_path / "dashboard.yaml"
    custom.write_text(original.replace("page_size: 25", "page_size: 7"), encoding="utf-8")
    monkeypatch.setenv(CONFIG_FILE_ENV, str(custom))
    assert _load().page_size == 7


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("DASHBOARD_API_BASE_URL", "ftp://nope"),
        ("DASHBOARD_PAGE_SIZE", "0"),
        ("DASHBOARD_RETRY__MAX_ATTEMPTS", "0"),
        ("DASHBOARD_ACTOR", "bad;actor"),
    ],
)
def test_invalid_values_fail_fast(monkeypatch: pytest.MonkeyPatch, variable: str, value: str) -> None:
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError):
        _load()
