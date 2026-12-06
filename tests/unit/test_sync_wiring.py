"""Sync settings and wiring: sources exist only when their key setting is set (ADR 0003)."""

import sys
from typing import Any

import pytest
from pydantic import ValidationError as SettingsError

from app.bootstrap import build_aws_source, build_azure_source, build_container, build_sync_service
from app.config.settings import Settings
from app.core.errors import ConfigurationError
from app.core.ingestion.service import UploadService
from app.core.time import SystemClock

BUCKET = "billing-exports"
SCOPE = "/subscriptions/00000000-0000-0000-0000-000000000001"


def _with_sync(settings: Settings, **groups: dict[str, Any]) -> Settings:  # reason: pydantic field overrides
    sync = settings.sync.model_copy(
        update={name: getattr(settings.sync, name).model_copy(update=values) for name, values in groups.items()}
    )
    return settings.model_copy(update={"sync": sync})


def test_no_source_without_its_setting(settings: Settings, upload_service: UploadService) -> None:
    assert build_sync_service(settings, upload_service, SystemClock()).sources() == []


def test_environment_variables_turn_sources_on(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    monkeypatch.setenv("SYNC__AWS__BUCKET", BUCKET)
    monkeypatch.setenv("SYNC__AZURE__SCOPE", SCOPE)
    configured = Settings(_env_file=None, environment="test", database_url=settings.database_url)
    container = build_container(configured)
    try:
        sources = container.services.sync.sources()
        assert [(s.name, s.provider.value) for s in sources] == [
            ("aws_s3_cur", "aws"),
            ("azure_cost_details", "azure"),
        ]
    finally:
        container.close()


def test_aws_client_has_timeouts_and_no_sdk_retries(settings: Settings) -> None:
    source = build_aws_source(_with_sync(settings, aws={"bucket": BUCKET, "region": "eu-west-1"}))
    try:
        config = source._client.meta.config  # type: ignore[attr-defined]  # inspecting the built boto3 client
        assert (config.connect_timeout, config.read_timeout) == (settings.sync.timeout.connect_s, 60)
        assert config.retries["total_max_attempts"] == 1
        assert source._client.meta.region_name == "eu-west-1"  # type: ignore[attr-defined]
    finally:
        source.close()


def test_azure_source_is_built_without_calling_azure(settings: Settings) -> None:
    source = build_azure_source(_with_sync(settings, azure={"scope": SCOPE}))
    assert source.name == "azure_cost_details"
    source.close()


@pytest.mark.parametrize(("module", "builder"), [("boto3", build_aws_source), ("azure.identity", build_azure_source)])
def test_missing_cloud_extra_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, module: str, builder: Any
) -> None:
    monkeypatch.setitem(sys.modules, module, None)  # makes `import module` fail
    configured = _with_sync(settings, aws={"bucket": BUCKET}, azure={"scope": SCOPE})
    with pytest.raises(ConfigurationError, match="--extra cloud"):
        builder(configured)


@pytest.mark.parametrize(
    ("env", "value"),
    [
        ("SYNC__AWS__BUCKET", "Not_A_Bucket"),
        ("SYNC__AWS__KEY_PATTERN", "(unclosed"),
        ("SYNC__AZURE__SCOPE", "subscriptions/x"),
        ("SYNC__AZURE__MANAGEMENT_URL", "http://management.azure.com"),
        ("SYNC__LOOKBACK_DAYS", "500"),
    ],
)
def test_invalid_sync_settings_fail_at_startup(monkeypatch: pytest.MonkeyPatch, env: str, value: str) -> None:
    monkeypatch.setenv(env, value)
    with pytest.raises(SettingsError):
        Settings(_env_file=None, environment="test")
