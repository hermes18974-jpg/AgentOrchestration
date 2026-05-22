import json
import socket
from urllib.error import HTTPError, URLError
from unittest.mock import MagicMock, patch

import pytest

import src.sdk.client as client_module
from src.sdk.client import OrchestratorClient, SDKTransportError


def test_http_error_includes_safe_context(monkeypatch):
    """HTTPError responses must include method and path without sensitive data."""
    def mock_urlopen(request):
        raise HTTPError(
            url=request.full_url,
            code=503,
            msg="Service Unavailable",
            hdrs={"Content-Type": "application/json"},
            fp=None,
        )

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient(
        base_url="https://orchestrator.example",
        api_key="super-secret-token-12345",
    )

    response = client.register_agent("worker", "processor")

    assert response["error"] == 503
    assert response["message"] == "Service Unavailable"
    assert response["method"] == "POST"
    assert response["path"] == "/agents"
    # Sensitive data must NOT leak
    assert "super-secret-token-12345" not in str(response)
    assert "Authorization" not in str(response)
    assert "https://orchestrator.example" not in str(response)


def test_urlerror_transport_error(monkeypatch):
    """URLError must raise SDKTransportError with safe context."""
    def mock_urlopen(_request):
        raise URLError("connection refused")

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient(
        base_url="https://orchestrator.example",
        api_key="credential-value",
    )

    with pytest.raises(SDKTransportError) as exc_info:
        client.register_agent("worker", "processor")

    err = exc_info.value
    assert err.method == "POST"
    assert err.path == "/agents"
    assert "connection refused" in str(err)
    assert "credential-value" not in str(err)
    assert "https://orchestrator.example" not in str(err)


def test_socket_timeout_transport_error(monkeypatch):
    """socket.timeout must raise SDKTransportError with safe context."""
    def mock_urlopen(_request):
        raise socket.timeout("timed out")

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient(
        base_url="https://orchestrator.example",
        api_key="credential-value",
    )

    with pytest.raises(SDKTransportError) as exc_info:
        client._request("PUT", "/agents/abc-123")

    err = exc_info.value
    assert err.method == "PUT"
    assert err.path == "/agents/abc-123"
    assert "timed out" in str(err)


def test_oserror_transport_error(monkeypatch):
    """OSError must raise SDKTransportError with safe context."""
    def mock_urlopen(_request):
        raise OSError("Network unreachable")

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient(
        base_url="https://orchestrator.example",
        api_key="credential-value",
    )

    with pytest.raises(SDKTransportError) as exc_info:
        client._request("DELETE", "/agents/123")

    assert str(exc_info.value).startswith("DELETE /agents/123 failed:")


def test_metrics_are_recorded_on_http_error(monkeypatch):
    """HTTP errors must increment sdk.error metric counters."""
    from src.common.metrics import metrics

    before = metrics.snapshot()["counters"].get("sdk.error", 0)
    before_503 = metrics.snapshot()["counters"].get("sdk.error.http.503", 0)

    def mock_urlopen(request):
        raise HTTPError(
            url=request.full_url,
            code=503,
            msg="Service Unavailable",
            hdrs={},
            fp=None,
        )

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient()
    client._request("GET", "/agents")

    after = metrics.snapshot()["counters"]["sdk.error"]
    after_503 = metrics.snapshot()["counters"]["sdk.error.http.503"]
    assert after == before + 1
    assert after_503 == before_503 + 1


def test_metrics_are_recorded_on_transport_error(monkeypatch):
    """Transport errors must increment sdk.error metric counters."""
    from src.common.metrics import metrics

    before = metrics.snapshot()["counters"].get("sdk.error", 0)

    def mock_urlopen(_request):
        raise URLError("dns failure")

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient()

    with pytest.raises(SDKTransportError):
        client._request("GET", "/agents")

    after = metrics.snapshot()["counters"]["sdk.error"]
    assert after == before + 1


def test_successful_request_does_not_record_error_metrics(monkeypatch):
    """Successful requests must NOT increment error counters."""
    from src.common.metrics import metrics

    before = metrics.snapshot()["counters"].get("sdk.error", 0)

    def mock_urlopen(_request):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"id": "agent-1"}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    monkeypatch.setattr(client_module, "urlopen", mock_urlopen)
    client = OrchestratorClient()
    client._request("POST", "/agents")

    after = metrics.snapshot()["counters"].get("sdk.error", 0)
    assert after == before
