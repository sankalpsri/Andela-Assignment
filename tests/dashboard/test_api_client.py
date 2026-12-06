"""`ApiClient` against a mock transport: headers, retries, errors, downloads."""

import json
from collections.abc import Callable

import httpx2
import pytest
from pydantic import SecretStr
from structlog.testing import capture_logs

from dashboard.api_client import (
    REQUEST_ID_HEADER,
    ApiClient,
    ApiError,
    DataClient,
    RulesClient,
    SyncClient,
    http_client,
)
from dashboard.config import DashboardSettings, RetrySettings

PREFIX = "/api/v1"
FAST_RETRY = RetrySettings(max_attempts=3, backoff_base_s=0.001, backoff_max_s=0.002)
SYNC_TIMEOUT = httpx2.Timeout(600, connect=3)

type Handler = Callable[[httpx2.Request], httpx2.Response]


class Recorder:
    """Mock transport handler that answers from a list and keeps the requests."""

    def __init__(self, *responses: httpx2.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response


def _client(handler: Handler) -> ApiClient:
    http = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://api.test")
    return ApiClient(http, PREFIX, FAST_RETRY, "X-Actor")


def _data_client(handler: Handler) -> DataClient:
    http = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://api.test")
    return DataClient(http, PREFIX, FAST_RETRY)


def _sync_client(handler: Handler) -> SyncClient:
    http = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://api.test")
    return SyncClient(http, PREFIX, FAST_RETRY, SYNC_TIMEOUT)


def _problem(status: int, detail: str) -> httpx2.Response:
    body = {"type": "about:blank", "title": "t", "status": status, "detail": detail, "correlation_id": "c"}
    return httpx2.Response(status, json=body, headers={"content-type": "application/problem+json"})


def test_get_sends_prefix_and_a_fresh_request_id() -> None:
    recorder = Recorder(httpx2.Response(200, json={"findings_by_status": {}}))
    api = _client(recorder)
    assert api.summary() == {"findings_by_status": {}}
    api.summary()
    first, second = recorder.requests
    assert first.url.path == "/api/v1/summary"
    assert first.headers[REQUEST_ID_HEADER] != second.headers[REQUEST_ID_HEADER]


def test_list_findings_sends_filters_and_paging() -> None:
    recorder = Recorder(httpx2.Response(200, json={"items": [], "total": 0}))
    _client(recorder).list_findings({"status": "open", "min_savings": 2.5}, 25, 50)
    params = recorder.requests[0].url.params
    assert (params["status"], params["min_savings"], params["limit"], params["offset"]) == ("open", "2.5", "25", "50")


def test_from_settings_sends_the_api_key_and_sets_timeouts() -> None:
    base = DashboardSettings(_env_file=None)
    settings = base.model_copy(update={"api_key": SecretStr("dash-key")})
    api = ApiClient.from_settings(settings, http_client(settings))
    try:
        http = api._http  # inspecting the configured client
        assert http.headers[settings.api_key_header] == "dash-key"
        assert http.timeout.connect == settings.timeout.connect_s
        assert http.timeout.read == settings.timeout.read_s
    finally:
        api.close()


def test_without_api_key_no_key_header_is_sent() -> None:
    settings = DashboardSettings(_env_file=None)
    api = ApiClient.from_settings(settings, http_client(settings))
    try:
        assert "X-API-Key" not in api._http.headers
    finally:
        api.close()


def test_transient_get_failures_are_retried_and_logged() -> None:
    recorder = Recorder(_problem(503, "db down"), httpx2.Response(200, json={"ok": True}))
    with capture_logs() as logs:
        assert _client(recorder).get_finding(3) == {"ok": True}
    assert len(recorder.requests) == 2
    assert [log["event"] for log in logs] == ["api_retry"]
    assert logs[0]["log_level"] == "warning"
    assert logs[0]["attempt"] == 1


def test_retries_stop_after_max_attempts_with_a_friendly_message() -> None:
    recorder = Recorder(httpx2.ReadTimeout("slow"))
    with pytest.raises(ApiError, match="did not answer in time"):
        _client(recorder).summary()
    assert len(recorder.requests) == FAST_RETRY.max_attempts


def test_connection_errors_say_the_api_is_unreachable() -> None:
    with pytest.raises(ApiError, match="Cannot reach the API"):
        _data_client(Recorder(httpx2.ConnectError("refused"))).run_analysis()


@pytest.mark.parametrize("status", [400, 401, 404, 409, 422])
def test_client_errors_are_not_retried_and_carry_the_problem_detail(status: int) -> None:
    recorder = Recorder(_problem(status, f"problem {status}"))
    with pytest.raises(ApiError) as caught:
        _client(recorder).remediation_plan(1)
    assert (caught.value.message, caught.value.status) == (f"problem {status}", status)
    assert len(recorder.requests) == 1


def test_non_json_error_bodies_use_the_reason_phrase() -> None:
    with pytest.raises(ApiError, match="Forbidden"):
        _client(Recorder(httpx2.Response(403, text="<html>nope</html>"))).summary()


def test_actions_are_never_retried_and_send_actor_and_note() -> None:
    recorder = Recorder(_problem(503, "busy"))
    with pytest.raises(ApiError) as caught:
        _client(recorder).act(5, "approve", "ann", "looks idle")
    assert caught.value.status == 503
    (request,) = recorder.requests
    assert (request.method, request.url.path) == ("POST", "/api/v1/findings/5/approve")
    assert request.headers["X-Actor"] == "ann"
    assert json.loads(request.content) == {"note": "looks idle"}


def test_action_without_note_sends_no_body() -> None:
    recorder = Recorder(httpx2.Response(200, json={"finding": {"status": "ignored"}, "audit": []}))
    assert _client(recorder).act(5, "ignore", "ann", None)["finding"] == {"status": "ignored"}
    assert recorder.requests[0].content == b""


def test_uploads_are_multipart_and_not_retried() -> None:
    recorder = Recorder(_problem(502, "upstream"))
    with pytest.raises(ApiError):
        _data_client(recorder).upload("aws.csv", b"a,b\n1,2\n", "billing", "aws")
    (request,) = recorder.requests
    body = request.content
    assert b'name="kind"' in body
    assert b"billing" in body
    assert b'name="provider"' in body
    assert b'filename="aws.csv"' in body


def test_upload_without_provider_omits_the_field() -> None:
    recorder = Recorder(httpx2.Response(201, json={"upload": {}}))
    _data_client(recorder).upload("m.csv", b"x", "metrics", None)
    assert b'name="provider"' not in recorder.requests[0].content


def test_upload_without_kind_lets_the_api_detect_it() -> None:
    recorder = Recorder(httpx2.Response(201, json={"upload": {}}))
    _data_client(recorder).upload("m.csv", b"x", None, None)
    body = recorder.requests[0].content
    assert b'name="kind"' not in body
    assert b'filename="m.csv"' in body


def test_list_uploads_is_retried_and_pages_from_the_start() -> None:
    recorder = Recorder(_problem(503, "busy"), httpx2.Response(200, json={"items": [], "total": 0}))
    assert _data_client(recorder).list_uploads(10) == {"items": [], "total": 0}
    request = recorder.requests[-1]
    assert (request.url.path, request.url.params["limit"], request.url.params["offset"]) == (
        "/api/v1/uploads",
        "10",
        "0",
    )
    assert len(recorder.requests) == 2


def test_health_is_not_retried() -> None:
    recorder = Recorder(httpx2.ConnectError("refused"))
    with pytest.raises(ApiError, match="Cannot reach the API"):
        _client(recorder).health()
    assert len(recorder.requests) == 1


def test_health_answers_when_the_api_is_up() -> None:
    recorder = Recorder(httpx2.Response(200, json={"status": "ok"}))
    assert _client(recorder).health() == {"status": "ok"}


def test_script_download_uses_the_attachment_filename() -> None:
    headers = {
        "content-disposition": 'attachment; filename="cco-remediation-1.sh"',
        "content-type": "text/x-shellscript",
    }
    recorder = Recorder(httpx2.Response(200, content=b"#!/bin/bash\n", headers=headers))
    script = _client(recorder).script("sh")
    assert recorder.requests[0].url.params["format"] == "sh"
    assert (script.filename, script.media_type, script.content) == (
        "cco-remediation-1.sh",
        "text/x-shellscript",
        b"#!/bin/bash\n",
    )


def test_script_download_without_filename_falls_back() -> None:
    script = _client(Recorder(httpx2.Response(200, content=b"x"))).script("py")
    assert script.filename == "remediation.py"


def test_sync_sources_is_retried() -> None:
    recorder = Recorder(_problem(503, "busy"), httpx2.Response(200, json={"sources": []}))
    assert _sync_client(recorder).sync_sources() == {"sources": []}
    assert [r.url.path for r in recorder.requests] == ["/api/v1/sync/sources"] * 2


def test_sync_is_not_retried_and_uses_the_long_timeout() -> None:
    recorder = Recorder(_problem(502, "AWS S3 list failed"))
    with pytest.raises(ApiError, match="AWS S3 list failed"):
        _sync_client(recorder).sync(["aws_s3_cur"], 7)
    (request,) = recorder.requests
    assert (request.method, request.url.path) == ("POST", "/api/v1/sync")
    assert json.loads(request.content) == {"sources": ["aws_s3_cur"], "lookback_days": 7}
    assert request.extensions["timeout"]["read"] == 600


def test_sync_without_options_sends_no_body() -> None:
    recorder = Recorder(httpx2.Response(200, json={"sources": []}))
    _sync_client(recorder).sync(None, None)
    assert recorder.requests[0].content == b""


def test_sync_client_from_settings_uses_the_sync_timeout() -> None:
    settings = DashboardSettings(_env_file=None)
    http = http_client(settings)
    try:
        client = SyncClient.from_settings(settings, http)
        assert client._timeout.read == settings.timeout.sync_read_s  # inspecting the configured client
    finally:
        http.close()


def _rules_client(handler: Handler) -> RulesClient:
    http = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://api.test")
    return RulesClient(http, PREFIX, FAST_RETRY, "X-Actor")


def test_rules_calls() -> None:
    recorder = Recorder(httpx2.Response(200, json={"items": []}))
    client = _rules_client(recorder)
    client.list_rules()
    client.save_rule("idle_vm", False, {"cpu_threshold_pct": 3.0}, "ann")
    client.reset_rule("idle_vm")
    get, put, delete = recorder.requests
    assert (get.method, get.url.path) == ("GET", "/api/v1/rules")
    assert (put.method, put.url.path, put.headers["X-Actor"]) == ("PUT", "/api/v1/rules/idle_vm", "ann")
    assert json.loads(put.content) == {"is_enabled": False, "params": {"cpu_threshold_pct": 3.0}}
    assert (delete.method, delete.url.path) == ("DELETE", "/api/v1/rules/idle_vm")


def test_execute_is_never_retried_and_uses_its_own_timeout() -> None:
    recorder = Recorder(_problem(503, "busy"))
    http = httpx2.Client(transport=httpx2.MockTransport(recorder), base_url="http://api.test")
    client = ApiClient(http, PREFIX, FAST_RETRY, "X-Actor", httpx2.Timeout(900, connect=3))
    with pytest.raises(ApiError):
        client.execute([1, 2], False, "EXECUTE", "ann")
    (request,) = recorder.requests
    assert (request.method, request.url.path, request.headers["X-Actor"]) == (
        "POST",
        "/api/v1/remediation/execute",
        "ann",
    )
    assert json.loads(request.content) == {"finding_ids": [1, 2], "dry_run": False, "confirm": "EXECUTE"}
    assert request.extensions["timeout"]["read"] == 900


def test_rules_client_from_settings_and_execute_timeout() -> None:
    settings = DashboardSettings(_env_file=None)
    http = http_client(settings)
    try:
        RulesClient.from_settings(settings, http)
        api = ApiClient.from_settings(settings, http)
        assert api._execute_timeout is not None  # inspecting the configured client
        assert api._execute_timeout.read == settings.timeout.execute_read_s
    finally:
        http.close()
