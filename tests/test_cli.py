"""Tests for CLI argument validation."""

import subprocess
import sys


def test_reject_unsupported_output_mode():
    """Unsupported output modes must be rejected by the parser."""
    result = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "deploy", "--output", "xml", "fake.json"],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "invalid choice" in result.stderr.lower() or "error" in result.stderr.lower()


def test_accept_supported_output_modes():
    """Supported output modes must be accepted."""
    for mode in ("json", "text", "yaml"):
        result = subprocess.run(
            [sys.executable, "-m", "src.cli.main", "status", "--output", mode],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"mode {mode} should be accepted"
