"""Regression tests for SDK agent decorator version string validation."""

import pytest
from src.sdk.decorators import agent, _validate_version


class TestValidateVersion:
    """Test _validate_version directly."""

    def test_valid_simple_semver(self):
        assert _validate_version("1.0.0") == "1.0.0"

    def test_valid_zero_version(self):
        assert _validate_version("0.0.0") == "0.0.0"

    def test_valid_large_numbers(self):
        assert _validate_version("10.20.30") == "10.20.30"

    def test_valid_prerelease(self):
        assert _validate_version("1.0.0-alpha") == "1.0.0-alpha"

    def test_valid_prerelease_with_dot(self):
        assert _validate_version("1.0.0-alpha.1") == "1.0.0-alpha.1"

    def test_valid_build_metadata(self):
        assert _validate_version("1.0.0+build.1") == "1.0.0+build.1"

    def test_valid_prerelease_and_build(self):
        assert _validate_version("1.0.0-alpha+build.001") == "1.0.0-alpha+build.001"

    def test_strips_whitespace(self):
        assert _validate_version("  1.0.0  ") == "1.0.0"

    def test_rejects_empty_string(self):
        with pytest.raises(ValueError, match="non-empty string"):
            _validate_version("")

    def test_rejects_whitespace_only(self):
        with pytest.raises(ValueError, match="non-empty string"):
            _validate_version("   ")

    def test_rejects_none(self):
        with pytest.raises(ValueError, match="non-empty string"):
            _validate_version(None)  # type: ignore[arg-type]

    def test_rejects_integer(self):
        with pytest.raises(ValueError, match="non-empty string"):
            _validate_version(1)  # type: ignore[arg-type]

    def test_rejects_two_parts(self):
        with pytest.raises(ValueError, match="semantic versioning"):
            _validate_version("1.0")

    def test_rejects_four_parts(self):
        with pytest.raises(ValueError, match="semantic versioning"):
            _validate_version("1.0.0.0")

    def test_rejects_text_prefix(self):
        with pytest.raises(ValueError, match="semantic versioning"):
            _validate_version("v1.0.0")

    def test_rejects_leading_zeros(self):
        with pytest.raises(ValueError, match="semantic versioning"):
            _validate_version("01.0.0")

    def test_rejects_negative(self):
        with pytest.raises(ValueError, match="semantic versioning"):
            _validate_version("-1.0.0")


class TestAgentDecoratorVersionValidation:
    """Test that the agent decorator validates version strings at decoration time."""

    def test_agent_decorator_accepts_valid_version(self):
        @agent(name="test-agent", version="1.2.3")
        class TestAgent:
            pass

        assert TestAgent.__agent_config__["version"] == "1.2.3"

    def test_agent_decorator_default_version_is_valid(self):
        @agent(name="test-agent")
        class TestAgent:
            pass

        assert TestAgent.__agent_config__["version"] == "1.0.0"

    def test_agent_decorator_rejects_invalid_version(self):
        with pytest.raises(ValueError, match="Invalid agent version"):
            @agent(name="test-agent", version="not-a-version")
            class TestAgent:
                pass

    def test_agent_decorator_rejects_two_part_version(self):
        with pytest.raises(ValueError, match="Invalid agent version"):
            @agent(name="test-agent", version="1.0")
            class TestAgent:
                pass

    def test_agent_decorator_rejects_v_prefix(self):
        with pytest.raises(ValueError, match="Invalid agent version"):
            @agent(name="test-agent", version="v1.0.0")
            class TestAgent:
                pass

    def test_agent_decorator_accepts_prerelease(self):
        @agent(name="test-agent", version="2.0.0-beta.1")
        class TestAgent:
            pass

        assert TestAgent.__agent_config__["version"] == "2.0.0-beta.1"

    def test_agent_decorator_accepts_build_metadata(self):
        @agent(name="test-agent", version="1.0.0+build.42")
        class TestAgent:
            pass

        assert TestAgent.__agent_config__["version"] == "1.0.0+build.42"