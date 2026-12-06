"""Coordinate the frozen development release and its acceptance stages."""

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

import yaml

from scripts.kubernetes import platform, release
from scripts.kubernetes.common import ROOT, kubectl, run, write_json
from scripts.kubernetes.smoke import smoke, wait_gateway


INGRESS = "http://127.0.0.1:8080"


def freeze(directory: Path, base: str) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "source"
    source.mkdir(exist_ok=False)
    paths = run("git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", capture=True).stdout
    fingerprint = hashlib.sha256()
    for filename in sorted(set(paths.split("\0")) - {""}):
        path = ROOT / filename
        if not path.is_file():
            continue
        destination = source / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        fingerprint.update(filename.encode() + b"\0" + hashlib.sha256(destination.read_bytes()).digest())
    digest = fingerprint.hexdigest()
    tag = "dev-" + digest[:16]
    for name, value in (("fingerprint", digest), ("tag", tag), ("base", base)):
        (directory / name).write_text(value + "\n", encoding="utf-8")
    result = {"source": str(source), "base_git_revision": base, "fingerprint": digest, "tag": tag}
    write_json(directory / "source.json", result)
    return result


class Delivery:
    def __init__(self, operation):
        self.operation = operation
        self.directory = operation.directory
        self.evidence = self.directory / "release"

    def path(self, stage: str) -> Path:
        return Path(self.operation.state["stages"][stage]["results"])

    def source_info(self) -> dict:
        return json.loads((self.path("freeze") / "snapshot/source.json").read_text(encoding="utf-8"))

    def freeze(self) -> None:
        freeze(self.directory / "snapshot", self.operation.state["revision"])

    def validate(self) -> None:
        info = self.source_info()
        source = Path(info["source"])
        objects = release.render(info["tag"], source)
        manifest = yaml.safe_dump_all(objects, sort_keys=False)
        (self.directory / "rendered.yaml").write_text(manifest, encoding="utf-8")
        kubectl("apply", "--dry-run=server", "--server-side", "--field-manager=vett-delivery",
                "-f", "-", data=manifest)
        kubectl("create", "--dry-run=server", "-f", "k8s/eval-job.yaml")

    def build(self, evaluation: bool = False) -> None:
        info = self.source_info()
        release.build(info["tag"], info["fingerprint"], Path(info["source"]), evaluation)

    def push(self, evaluation: bool = False) -> None:
        release.push(self.source_info()["tag"], evaluation)

    def deploy(self) -> None:
        info = self.source_info()
        try:
            release.deploy(info["tag"], Path(info["source"]), self.evidence)
        except Exception:
            release.rollback(self.evidence)
            raise

    def deploy_evidence(self) -> Path:
        return self.path("deploy") / "release"

    def job_name(self, action: str) -> str:
        name = f"{self.operation.state['operation_id']}-{action}"
        self.operation.state["external_job_ids"][action] = name
        self.operation.save()
        return name

    def ingest(self) -> None:
        release.ingest(self.job_name("ingestion"), self.directory / "jobs")

    def smoke(self) -> None:
        try:
            smoke(INGRESS, self.directory / "ingress-smoke.json")
        except Exception:
            release.rollback(self.deploy_evidence())
            if (self.deploy_evidence() / "previous.yaml").stat().st_size:
                self.operation.state["stages"]["deploy"]["status"] = "NOT RUN"
            raise

    def ingress(self) -> None:
        platform.ingress()
        wait_gateway(INGRESS)

    def promote(self) -> None:
        info = self.source_info()
        release.promote(info["tag"], info["fingerprint"], self.deploy_evidence())

    def evaluate(self) -> None:
        info = self.source_info()
        release.evaluate(info["tag"], Path(info["source"]), self.job_name("evaluation"), self.directory / "jobs")

    def verify(self, task: str) -> None:
        from scripts.kubernetes import verify
        evidence = self.directory / "verification"
        evidence.mkdir(exist_ok=True)
        getattr(verify, task)(evidence)

    def wait_for_delivery_work(self) -> None:
        paths = ROOT / ".artifacts/member2/state"
        files = [path for pattern in ("phase3-deploy-*.json", "phase3-jenkins-*.json")
                 for path in paths.glob(pattern)]
        deadline = time.monotonic() + 12600
        while time.monotonic() < deadline:
            active = [json.loads(path.read_text(encoding="utf-8")) for path in files]
            active = [state for state in active if state["status"] in {"RUNNING", "QUEUED"}]
            if not active:
                return
            if os.name == "nt":
                for state in active:
                    if state.get("pid"):
                        processes = run("tasklist", "/FI", f"PID eq {state['pid']}", "/FO", "CSV", "/NH",
                                        capture=True, quiet=True).stdout
                        if f'"{state["pid"]}"' not in processes:
                            raise RuntimeError(f"Operation {state['operation_id']} may have stopped. Resume it first.")
            time.sleep(30)
        raise RuntimeError("Timed out waiting for the detached deployment and Jenkins work")


def stages_for(operation) -> dict:
    mode = operation.state["mode"]
    if mode == "Jenkins":
        from scripts.kubernetes.jenkins import setup_stages
        return setup_stages(operation)
    if mode == "JenkinsEvidence":
        from scripts.kubernetes.jenkins import evidence_stages
        return evidence_stages(operation)
    delivery = Delivery(operation)
    if mode == "Postchecks":
        return {
            "post-rollback-ingress": lambda: smoke(INGRESS, delivery.directory / "post-rollback-ingress.json"),
            "resource-samples": lambda: delivery.verify("resources"),
        }
    if mode == "Verification":
        return {
            "network-policy": lambda: delivery.verify("network"),
            "resource-samples": lambda: delivery.verify("resources"),
            "drain-shared-runtime": delivery.wait_for_delivery_work,
            "freeze": delivery.freeze,
            "build-evaluation": lambda: delivery.build(evaluation=True),
            "push-evaluation": lambda: delivery.push(evaluation=True),
            "evaluation": delivery.evaluate,
        }
    return {
        "freeze": delivery.freeze,
        "manifests": delivery.validate,
        "build": delivery.build,
        "push": delivery.push,
        "deploy": delivery.deploy,
        "ingestion": delivery.ingest,
        "ingress-controller": delivery.ingress,
        "ingress-smoke": delivery.smoke,
        "promote-local-release": delivery.promote,
        "network-policy": lambda: delivery.verify("network"),
        "resource-samples": lambda: delivery.verify("resources"),
        "build-evaluation": lambda: delivery.build(evaluation=True),
        "push-evaluation": lambda: delivery.push(evaluation=True),
        "evaluation": delivery.evaluate,
        "live-workflows": lambda: delivery.verify("workflows"),
        "rollout-and-rollback": lambda: delivery.verify("rollout"),
        "storage-restart": lambda: delivery.verify("persistence"),
        "autoscaling": lambda: delivery.verify("autoscaling"),
    }
