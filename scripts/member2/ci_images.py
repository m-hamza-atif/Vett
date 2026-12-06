"""List the application images required on a Vett pull request."""

import argparse
import json
from pathlib import Path
import subprocess

CORE_SERVICES = ("ui", "scouts_tools", "kb_analyst", "agents_orch", "scorer_verdict")
PHASE_TWO_TESTS = {"gateway_data": "test_gateway*.py", "agentops": "test_agentops*.py"}


def required_images(base: str) -> list[dict[str, str]]:
    # The initial release base may have no services directory.
    tracked_in_base = {
        Path(directory).name
        for directory in subprocess.check_output(
            ["git", "ls-tree", "-d", "--name-only", base, "--", "services/"],
            text=True,
        ).splitlines()
    }
    services = list(CORE_SERVICES)
    for service, test_pattern in PHASE_TWO_TESTS.items():
        directory = Path("services", service)
        if service in tracked_in_base or directory.is_dir():
            services.append(service)
            if not any(Path("jobs/evaluation").glob(test_pattern)):
                raise ValueError(f"{service} requires jobs/evaluation/{test_pattern}")

    matrix = []
    for service in services:
        dockerfile = Path("services", service, "Dockerfile")
        if not dockerfile.is_file():
            raise ValueError(f"Required Dockerfile missing: {dockerfile.as_posix()}")
        matrix.append({"image": service.replace("_", "-"), "dockerfile": dockerfile.as_posix()})
    return matrix


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Git commit at the base of the pull request")
    args = parser.parse_args()
    try:
        print(json.dumps(required_images(args.base)))
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
