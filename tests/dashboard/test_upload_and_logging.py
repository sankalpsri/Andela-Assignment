"""Upload helper of the Upload page, and dashboard logging setup."""

import json
import logging
from dataclasses import dataclass

import pytest
import structlog

from dashboard.api_client import ApiError, Json
from dashboard.config import DashboardLoggingSettings
from dashboard.logging_setup import ROOT_LOGGER, configure_logging
from dashboard.views.upload import AUTO_DETECT, upload_files
from tests.dashboard.fakes import UPLOAD_REPORT, FakeApi


@dataclass(frozen=True)
class _File:
    name: str
    content: bytes

    def getvalue(self) -> bytes:
        return self.content


def test_upload_files_sends_each_file_with_an_explicit_kind_and_provider() -> None:
    api = FakeApi()
    results = upload_files(api, [_File("a.csv", b"1"), _File("b.json", b"2")], "billing", "azure")
    assert [(result.name, result.report, result.error) for result in results] == [
        ("a.csv", UPLOAD_REPORT, None), ("b.json", UPLOAD_REPORT, None)
    ]  # fmt: skip
    assert api.calls == [("upload", "a.csv", "billing", "azure"), ("upload", "b.json", "billing", "azure")]


def test_auto_detect_sends_neither_kind_nor_provider() -> None:
    api = FakeApi()
    upload_files(api, [_File("m.csv", b"x")], AUTO_DETECT, AUTO_DETECT)
    assert api.calls == [("upload", "m.csv", None, None)]


def test_a_rejected_file_is_reported_and_the_others_still_go_through() -> None:
    class _RejectFirst(FakeApi):
        def upload(self, filename: str, content: bytes, kind: str | None, provider: str | None) -> Json:
            if filename == "a.csv":
                self.calls.append(("upload", filename, kind, provider))
                raise ApiError("Duplicate upload", 409)
            return super().upload(filename, content, kind, provider)

    api = _RejectFirst()
    results = upload_files(api, [_File("a.csv", b"1"), _File("b.csv", b"2")], AUTO_DETECT, AUTO_DETECT)
    assert [(result.name, result.error) for result in results] == [("a.csv", "Duplicate upload"), ("b.csv", None)]
    assert len(api.calls) == 2


def test_json_logging_goes_to_the_dashboard_logger(capsys: pytest.CaptureFixture[str]) -> None:
    logger = logging.getLogger(ROOT_LOGGER)
    saved = (logger.level, logger.propagate, list(logger.handlers))
    try:
        logger.handlers.clear()
        configure_logging(DashboardLoggingSettings(level="INFO", format="json"))
        configure_logging(DashboardLoggingSettings(level="INFO", format="json"))  # idempotent: one handler
        assert len(logger.handlers) == 1
        structlog.get_logger("dashboard.test").info("api_retry", attempt=2)
        structlog.get_logger("dashboard.test").debug("hidden")
        (line,) = capsys.readouterr().err.strip().splitlines()
        event = json.loads(line)
        assert (event["event"], event["level"], event["logger"], event["attempt"]) == (
            "api_retry",
            "info",
            "dashboard.test",
            2,
        )
        assert event["timestamp"].endswith("Z")
    finally:
        logger.handlers[:] = saved[2]
        logger.setLevel(saved[0])
        logger.propagate = saved[1]
        structlog.reset_defaults()
