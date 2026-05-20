"""Tests for multi-architecture digest validation."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from scripts.validate_multi_arch import MultiArchValidator, ArchValidation, main


class TestArchValidation:
    """ArchValidation dataclass tests."""

    def test_basic_creation(self):
        av = ArchValidation(
            architecture="amd64",
            python_version="3.11",
            status="passed",
            digest="sha256:abc123",
            test_output="OK",
            timestamp="2026-05-20T17:00:00Z"
        )
        assert av.architecture == "amd64"
        assert av.digest.startswith("sha256:")

    def test_optional_fields(self):
        av = ArchValidation(
            architecture="arm64",
            python_version="3.10",
            status="pending"
        )
        assert av.digest is None
        assert av.test_output is None


class TestMultiArchValidator:
    """Core validation logic tests."""

    @patch("scripts.validate_multi_arch.subprocess.run")
    def test_all_passed(self, mock_run):
        # Simulate all builds + tests passing
        mock_run.side_effect = [
            MagicMock(returncode=0, stderr=""),           # docker build
            MagicMock(returncode=0, stdout="ok"),          # pytest
            MagicMock(returncode=0, stdout="ghcr.io/a@sha256:amd"), # inspect
        ] * 4  # 4 combinations

        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        ok = validator.validate()

        assert ok is True
        assert all(r.status == "passed" for r in validator.results)
        assert len(validator.results) == 4

    @patch("scripts.validate_multi_arch.subprocess.run")
    def test_build_failure_fails_fast(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=1, stderr="Docker build failed"),  # first build fails
        ]

        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        ok = validator.validate(fail_fast=True)

        assert ok is False
        assert len(validator.results) == 1
        assert validator.results[0].status == "failed"

    @patch("scripts.validate_multi_arch.subprocess.run")
    def test_test_failure(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=0, stderr=""),           # build passes
            MagicMock(returncode=1, stdout="1 failed"),   # pytest fails
            MagicMock(returncode=0, stdout="sha256:test"), # inspect
        ] * 4

        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        ok = validator.validate()

        assert ok is False
        assert any(r.status == "failed" for r in validator.results)

    def test_manifest_output(self):
        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        validator.results = [
            ArchValidation("amd64", "3.11", "passed", "sha256:a"),
            ArchValidation("arm64", "3.11", "passed", "sha256:b"),
        ]
        data = validator.generate_manifest()

        assert data["all_validated"] is True
        assert data["manifest_can_push"] is True
        assert data["recommendation"] == "PUSH"
        assert len(data["per_architecture"]) == 2

    def test_manifest_with_failures(self):
        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        validator.results = [
            ArchValidation("amd64", "3.11", "passed", "sha256:a"),
            ArchValidation("arm64", "3.11", "failed", None, "1 failed"),
        ]
        data = validator.generate_manifest()

        assert data["all_validated"] is False
        assert data["manifest_can_push"] is False
        assert "BLOCKED" in data["recommendation"]

    @patch("pathlib.Path.write_text")
    def test_export_json(self, mock_write):
        validator = MultiArchValidator("ghcr.io/test:1.0.0")
        validator.results = [ArchValidation("amd64", "3.11", "passed")]
        validator.export_json("test.json")
        mock_write.assert_called_once()
        written = json.loads(mock_write.call_args[0][0])
        assert written["all_validated"] is True


class TestCLI:
    """CLI argument parsing and main() tests."""

    @patch("scripts.validate_multi_arch.MultiArchValidator.validate")
    @patch("scripts.validate_multi_arch.MultiArchValidator.export_json")
    def test_main_all_passed_returns_zero(self, mock_export, mock_validate):
        mock_validate.return_value = True

        with patch("sys.argv", ["prog", "--manifest-tag", "ghcr.io/test:1.0.0"]):
            assert main() == 0

    @patch("scripts.validate_multi_arch.MultiArchValidator.validate")
    @patch("scripts.validate_multi_arch.MultiArchValidator.export_json")
    def test_main_failure_returns_one(self, mock_export, mock_validate):
        mock_validate.return_value = False

        with patch("sys.argv", ["prog", "--manifest-tag", "ghcr.io/test:1.0.0"]):
            assert main() == 1

    @patch("scripts.validate_multi_arch.MultiArchValidator.validate")
    @patch("scripts.validate_multi_arch.MultiArchValidator.export_json")
    def test_dry_run_returns_zero_despite_failure(self, mock_export, mock_validate):
        mock_validate.return_value = False

        with patch("sys.argv", ["prog", "--manifest-tag", "ghcr.io/test:1.0.0", "--dry-run"]):
            assert main() == 0


class TestIntegration:
    """Optional: runs only when Docker is available."""

    DOCKER_AVAILABLE = None

    @classmethod
    def setup_class(cls):
        cls.DOCKER_AVAILABLE = subprocess.run(
            ["docker", "--version"],
            capture_output=True
        ).returncode == 0

    @pytest.mark.skipif(not DOCKER_AVAILABLE, reason="Docker not available")
    def test_actual_docker_build(self, tmp_path, monkeypatch):
        """Slow test — builds real container."""
        import os
        os.chdir("/mnt/d/bounty-hunter/repos/agent-orchestration")

        validator = MultiArchValidator(
            manifest_tag="ghcr.io/orchestration-agent/AgentOrchestration:test"
        )
        ok = validator.validate(fail_fast=True)
        validator.export_json(str(tmp_path / "validation-manifest.json"))

        assert Path(tmp_path / "validation-manifest.json").exists()
