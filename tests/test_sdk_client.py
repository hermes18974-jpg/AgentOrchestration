"""Regression tests for SDK client auth validation."""
import os
import pytest
from src.sdk.client import OrchestratorClient


class TestSDKClientAuth:
    def test_rejects_missing_api_key(self, monkeypatch):
        """AO_API_KEY unset + no kwarg → clear ValueError."""
        monkeypatch.delenv("AO_API_KEY", raising=False)
        with pytest.raises(ValueError, match="AO_API_KEY is required"):
            OrchestratorClient()

    def test_accepts_explicit_api_key(self):
        """Passing api_key= bypasses env check."""
        client = OrchestratorClient(api_key="test-key-123")
        assert client.api_key == "test-key-123"
        assert client.base_url == "https://api.agent-orchestrator.io"

    def test_accepts_api_key_from_env(self, monkeypatch):
        """AO_API_KEY set in env → client initializes fine."""
        monkeypatch.setenv("AO_API_KEY", "env-key-456")
        client = OrchestratorClient()
        assert client.api_key == "env-key-456"
