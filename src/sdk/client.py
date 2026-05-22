"""Orchestrator API client SDK."""

import json
import logging
import os
import socket
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from src.common.metrics import metrics


logger = logging.getLogger("orchestrator.sdk.client")


class SDKTransportError(RuntimeError):
    """Raised when an SDK request fails before receiving an HTTP response.
    
    Includes safe request context (method + path) without sensitive headers or tokens.
    """

    def __init__(self, method: str, path: str, cause: Exception):
        self.method = method
        self.path = path
        self.cause = cause
        super().__init__(f"{method} {path} failed: {type(cause).__name__}: {cause}")


class OrchestratorClient:
    def __init__(self, base_url: str = None, api_key: str = None):
        self.base_url = base_url or os.getenv(
            "AO_API_URL", "https://api.agent-orchestrator.io"
        )
        self.api_key = api_key or os.getenv("AO_API_KEY", "")
        self._session = None

    def _request(self, method: str, path: str, data: Dict = None) -> Dict:
        url = f"{self.base_url}/api/v2{path}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = json.dumps(data).encode() if data else None
        req = Request(url, data=body, headers=headers, method=method)

        try:
            with urlopen(req) as resp:
                return json.loads(resp.read().decode())
        except HTTPError as e:
            # Include safe request context (method + path) without sensitive headers
            metrics.increment("sdk.error", 1)
            metrics.increment(f"sdk.error.http.{e.code}", 1)
            logger.warning(
                "SDK HTTP error",
                extra={
                    "sdk_method": method,
                    "sdk_path": path,
                    "sdk_status": e.code,
                    "sdk_error_type": "HTTPError",
                },
            )
            return {
                "error": e.code,
                "message": e.reason,
                "method": method,
                "path": path,
            }
        except (URLError, OSError, socket.timeout) as e:
            # Wrap transport errors with safe context without exposing tokens
            metrics.increment("sdk.error", 1)
            metrics.increment(f"sdk.error.transport.{type(e).__name__}", 1)
            logger.error(
                "SDK transport error",
                extra={
                    "sdk_method": method,
                    "sdk_path": path,
                    "sdk_error_type": type(e).__name__,
                },
            )
            raise SDKTransportError(method, path, e) from e

    def register_agent(self, name: str, agent_type: str, config: Dict = None) -> Dict:
        return self._request("POST", "/agents", {
            "name": name,
            "agent_type": agent_type,
            "config": config or {},
        })

    def list_agents(self, status: str = None) -> Dict:
        path = "/agents"
        if status:
            path += f"?status={status}"
        return self._request("GET", path)

    def get_agent(self, agent_id: str) -> Dict:
        return self._request("GET", f"/agents/{agent_id}")

    def delete_agent(self, agent_id: str) -> Dict:
        return self._request("DELETE", f"/agents/{agent_id}")

    def start_agent(self, agent_id: str) -> Dict:
        return self._request("POST", f"/agents/{agent_id}/start")

    def stop_agent(self, agent_id: str) -> Dict:
        return self._request("POST", f"/agents/{agent_id}/stop")
