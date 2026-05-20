#!/usr/bin/env python3
"""
validate-mult-arch.py

Per-architecture digest validation BEFORE manifest push.
Fails the release if any architecture hasn't been tested/validated.
Used by: .github/workflows/release.yml (ci-validation job)
Also callable manually: python scripts/validate_multi_arch.py --manifest ...
Ref: orchestration-agent/AgentOrchestration#725
"""

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional


@dataclass
class ArchValidation:
    architecture: str          # amd64, arm64
    python_version: str        # "3.10", "3.11"
    status: str              # pending | running | passed | failed | missing
    digest: Optional[str] = None
    test_output: Optional[str] = None
    timestamp: Optional[str] = None


class MultiArchValidator:
    EXPECTED_ARCHITECTURES = ["amd64", "arm64"]
    EXPECTED_PYTHON_VERSIONS = ["3.10", "3.11"]

    def __init__(self, manifest_tag: str, registry: str = "ghcr.io"):
        self.manifest_tag = manifest_tag
        self.registry = registry
        self.results: List[ArchValidation] = []

    def validate(self, fail_fast: bool = False) -> bool:
        """Run full validation across all expected arch/versions."""
        all_passed = True
        for arch in self.EXPECTED_ARCHITECTURES:
            for py_ver in self.EXPECTED_PYTHON_VERSIONS:
                result = self._validate_single(arch, py_ver)
                self.results.append(result)
                if result.status != "passed":
                    all_passed = False
                    if fail_fast:
                        return False
        return all_passed

    def _validate_single(self, arch: str, py_ver: str) -> ArchValidation:
        """Build + validate a single architecture/Python combination."""
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat()

        build_tag = f"temp-{arch}-py{py_ver.replace('.', '')}"
        platform = f"linux/{arch}"

        # Step 1: Build image for specific arch
        print(f"🔨 Building {arch} / Python {py_ver} ...")
        build_cmd = [
            "docker", "buildx", "build",
            "--platform", platform,
            "--build-arg", f"PYTHON_VERSION={py_ver}",
            "-t", build_tag,
            "-f", "Dockerfile",
            "."
        ]
        build = subprocess.run(build_cmd, capture_output=True, text=True)
        if build.returncode != 0:
            return ArchValidation(
                architecture=arch, python_version=py_ver,
                status="failed", test_output=build.stderr[:500], timestamp=now
            )

        # Step 2: Run tests inside container (validation gate)
        print(f"🧪 Validating {arch} / Python {py_ver} ...")
        test_cmd = [
            "docker", "run", "--rm", build_tag,
            "uv", "run", "pytest", "tests/", "-q", "--tb=short"
        ]
        test = subprocess.run(test_cmd, capture_output=True, text=True)

        # Step 3: Capture digest
        inspect = subprocess.run(
            ["docker", "inspect", "--format={{index .RepoDigests 0}}", build_tag],
            capture_output=True, text=True
        )
        digest = inspect.stdout.strip() if inspect.returncode == 0 else None

        status = "passed" if test.returncode == 0 else "failed"
        return ArchValidation(
            architecture=arch, python_version=py_ver,
            status=status, digest=digest,
            test_output=test.stdout[:2000] if status == "passed" else test.stdout[:500],
            timestamp=now
        )

    def generate_manifest(self) -> dict:
        """Produce a structured manifest with validation results."""
        passed = [r for r in self.results if r.status == "passed"]
        failed = [r for r in self.results if r.status == "failed"]

        return {
            "manifest_tag": self.manifest_tag,
            "all_validated": len(failed) == 0,
            "total_expected": len(self.EXPECTED_ARCHITECTURES) * len(self.EXPECTED_PYTHON_VERSIONS),
            "validated_count": len(passed),
            "failed_count": len(failed),
            "timestamp": __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
            "per_architecture": [asdict(r) for r in self.results],
            "manifest_can_push": len(failed) == 0,
            "recommendation": "PUSH" if len(failed) == 0 else f"BLOCKED: {len(failed)} architectures failed validation"
        }

    def export_json(self, path: str) -> None:
        data = self.generate_manifest()
        Path(path).write_text(json.dumps(data, indent=2))
        print(f"📄 Manifest exported to {path}")


def main():
    parser = argparse.ArgumentParser(description="Validate multi-arch images before manifest push")
    parser.add_argument("--manifest-tag", required=True, help="Full manifest tag (e.g. ghcr.io/owner/repo:1.0.0)")
    parser.add_argument("--export", default="validation-manifest.json", help="Output JSON file")
    parser.add_argument("--fail-fast", action="store_true", help="Stop on first failure")
    parser.add_argument("--dry-run", action="store_true", help="Validate but do not block")
    args = parser.parse_args()

    validator = MultiArchValidator(manifest_tag=args.manifest_tag)
    ok = validator.validate(fail_fast=args.fail_fast)
    validator.export_json(args.export)

    data = validator.generate_manifest()
    print("\n" + "=" * 60)
    print("MULTI-ARCH VALIDATION REPORT")
    print("=" * 60)
    for r in data["per_architecture"]:
        icon = "✅" if r["status"] == "passed" else "❌"
        print(f"{icon} {r['architecture']:7} | Python {r['python_version']:5} | {r['status'].upper()}")
    print("-" * 60)
    print(f"Recommendation: {data['recommendation']}")
    print("=" * 60)

    if ok:
        print("\n🚀 Manifest push APPROVED")
        return 0
    else:
        print("\n🚫 Manifest push BLOCKED")
        if args.dry_run:
            print("  (dry-run: would have blocked)")
            return 0
        return 1


if __name__ == "__main__":
    sys.exit(main())
