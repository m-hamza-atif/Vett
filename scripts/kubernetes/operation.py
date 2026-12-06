"""Execute resumable stages in the detached Phase 3 PowerShell worker."""

import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

from scripts.kubernetes import platform
from scripts.kubernetes.common import ROOT, now, write_json


INDEPENDENT_CHECKS = {
    "network-policy", "resource-samples", "build-evaluation", "push-evaluation", "evaluation",
    "live-workflows", "rollout-and-rollback", "storage-restart", "autoscaling",
}
PREREQUISITES = {"push-evaluation": "build-evaluation", "evaluation": "push-evaluation"}


class Operation:
    def __init__(self, name: str, pid: int):
        self.path = ROOT / ".artifacts/member2/state" / f"{name}.json"
        self.state = json.loads(self.path.read_text(encoding="utf-8"))
        self.state.update(status="RUNNING", pid=pid, worker_pid=os.getpid(), started_at=now())
        self.directory = Path(self.state["results"])
        self.save()

    def save(self):
        write_json(self.path, self.state)

    def run(self) -> int:
        if previous_id := self.state["resumed_from"]:
            previous = json.loads(self.path.with_name(f"{previous_id}.json").read_text(encoding="utf-8"))
            if previous["revision"] != self.state["revision"]:
                raise RuntimeError("Start a fresh operation after changing the Git revision")
            self.state["stages"] = previous["stages"]
            self.state["external_job_ids"] = previous["external_job_ids"]
            for field in ("snapshot", "deployment_operation"):
                if field in previous:
                    self.state[field] = previous[field]
        if self.state["mode"] == "Platform":
            stages = {
                "preflight": lambda: platform.preflight(self.directory),
                "secrets": platform.provision_secrets,
                "ingress": platform.ingress,
                "metrics": platform.metrics,
            }
        else:
            from scripts.kubernetes.delivery import stages_for
            stages = stages_for(self)
        exit_code = 0
        for name, action in stages.items():
            if self.state["stages"].get(name, {}).get("status") == "PASS":
                continue
            record = {"started_at": now(), "status": "RUNNING", "exit_code": None,
                      "results": str(self.directory), "operation_id": self.state["operation_id"]}
            self.state["stages"][name] = record
            self.state["stage"] = name
            self.save()
            print(f"[{now()}] {name}", flush=True)
            prerequisite = PREREQUISITES.get(name)
            if prerequisite and self.state["stages"].get(prerequisite, {}).get("status") != "PASS":
                record.update(status="BLOCKED", reason=f"{prerequisite} failed", completed_at=now())
                self.save()
                exit_code = exit_code or 1
                continue
            try:
                action()
            except Exception as error:
                code = error.returncode if isinstance(error, subprocess.CalledProcessError) else 1
                record.update(status="FAIL", exit_code=code, completed_at=now())
                if name not in INDEPENDENT_CHECKS:
                    raise
                traceback.print_exc()
                self.save()
                exit_code = exit_code or code
                continue
            record.update(status="PASS", exit_code=0, completed_at=now())
            self.save()
        return exit_code

def main():
    operation = Operation(sys.argv[1], int(sys.argv[2]))
    code = 0
    try:
        code = operation.run()
    except Exception as error:
        traceback.print_exc()
        code = error.returncode if isinstance(error, subprocess.CalledProcessError) else 1
    operation.state.update(status="FAIL" if code else "PASS", exit_code=code, completed_at=now())
    operation.save()
    sys.exit(code)


if __name__ == "__main__":
    main()
