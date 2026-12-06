"""Build, deliver and recover Vett releases from Jenkins or the local worker."""

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import yaml

from scripts.kubernetes.common import NAMESPACE, REGISTRY, ROOT, SERVICES, capture_command, kubectl, object_json, run


ACTIVE = "vett-active-release"
MANAGER = "vett-delivery"


def image(service: str, tag: str) -> str:
    return f"{REGISTRY}/{service}:{tag}"


def build(tag: str, revision: str, source: Path, evaluation: bool = False) -> None:
    for name in (("evaluation",) if evaluation else SERVICES):
        dockerfile = "jenkins/evaluation.Dockerfile" if evaluation else f"services/{name.replace('-', '_')}/Dockerfile"
        target = image(name, tag)
        found = run("docker", "image", "inspect", target, "--format",
                    '{{index .Config.Labels "io.vett.source"}}', capture=True, check=False)
        if found.returncode == 0:
            if found.stdout.strip() != revision:
                raise RuntimeError(f"Image tag already exists with a different revision: {target}")
            continue
        run("docker", "build", "--label", f"io.vett.source={revision}",
            "-t", target, "-f", str(source / dockerfile), str(source))


def push(tag: str, evaluation: bool = False) -> None:
    for name in (("evaluation",) if evaluation else SERVICES):
        run("docker", "push", image(name, tag))


def render(tag: str, source: Path = ROOT) -> list[dict]:
    manifests = run("kubectl", "kustomize", str(source / "k8s"), "--load-restrictor", "LoadRestrictionsNone",
                    capture=True).stdout
    objects = [obj for obj in yaml.safe_load_all(manifests) if obj and obj["metadata"].get("namespace") == NAMESPACE]
    # Network isolation is in place before workload creation.
    ordered = sorted(objects, key=lambda obj: obj["kind"] in {"Deployment", "StatefulSet", "CronJob"})
    for obj in ordered:
        if obj["kind"] == "Deployment":
            name = obj["metadata"]["name"]
            obj["spec"]["template"]["spec"]["containers"][0]["image"] = image(name, tag)
        if obj["kind"] == "CronJob":
            obj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["image"] = image("scouts-tools", tag)
    return ordered


def apply(objects: list[dict]) -> None:
    manifest = {"apiVersion": "v1", "kind": "List", "items": objects}
    kubectl("apply", "--server-side", "--force-conflicts", f"--field-manager={MANAGER}", "-f", "-", data=json.dumps(manifest))


def readiness(timeout: int = 330) -> None:
    for workload in ("statefulset/postgres", "statefulset/redis", *(f"deployment/{name}" for name in SERVICES)):
        kubectl("rollout", "status", workload, f"--timeout={timeout}s")


def deploy(tag: str, source: Path, evidence: Path, failure_demo: bool = False) -> None:
    evidence.mkdir(parents=True, exist_ok=True)
    objects = render(tag, source)
    (evidence / "candidate.yaml").write_text(yaml.safe_dump_all(objects, sort_keys=False), encoding="utf-8")
    prior = kubectl("get", "configmap", ACTIVE, "--ignore-not-found",
                    "-o", "jsonpath={.data.manifests}", capture=True).stdout
    (evidence / "previous.yaml").write_text(prior, encoding="utf-8")
    if failure_demo:
        if not prior or not tag.startswith("dev-"):
            raise RuntimeError("The failure demo requires a healthy promoted local release")
        gateway = next(obj for obj in objects if obj["metadata"]["name"] == "gateway-data" and obj["kind"] == "Deployment")
        gateway["spec"]["template"]["spec"]["containers"][0]["image"] = image("gateway-data", "deliberately-missing")
    (evidence / "attempted.yaml").write_text(yaml.safe_dump_all(objects, sort_keys=False), encoding="utf-8")
    apply([obj for obj in objects if obj["kind"] not in {"Deployment", "CronJob"}])
    for name in ("postgres", "redis"):
        kubectl("rollout", "status", f"statefulset/{name}", "--timeout=330s")
    apply([obj for obj in objects if obj["kind"] in {"Deployment", "CronJob"}])
    if failure_demo:
        observed = capture_command(evidence / "failed-rollout.json", "rollout", "status",
                                   "deployment/gateway-data", "--timeout=85s")
        capture_command(evidence / "failed-pods.json", "get", "pods", "-l", "app=gateway-data", "-o", "json")
        if observed["exit_code"] == 0:
            raise RuntimeError("The deliberately missing image unexpectedly rolled out")
        raise RuntimeError("Controlled demonstration: gateway rollout failed after selecting a deliberately missing image")
    readiness()


def promote(tag: str, revision: str, evidence: Path) -> None:
    manifest = (evidence / "candidate.yaml").read_text(encoding="utf-8")
    record = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": ACTIVE, "namespace": NAMESPACE},
              "data": {"tag": tag, "revision": revision, "manifests": manifest}}
    apply([record])


def rollback(evidence: Path) -> None:
    prior = evidence / "previous.yaml"
    if not prior.exists() or not prior.stat().st_size:
        print("No promoted release is recorded. Initial candidate and persistent volumes are available for diagnosis.")
        return
    apply(list(yaml.safe_load_all(prior.read_text(encoding="utf-8"))))
    readiness()
    capture_command(evidence / "restored-pods.json", "get", "pods", "-o", "wide")


def wait_job(name: str, evidence: Path) -> None:
    evidence.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 2450
    terminal = set()
    while time.monotonic() < deadline:
        status = object_json("get", "job", name, quiet=True).get("status", {})
        terminal = {item["type"] for item in status.get("conditions", []) if item["status"] == "True"}
        if terminal & {"Complete", "Failed"}:
            break
        time.sleep(5)
    capture_command(evidence / f"{name}-job.json", "get", "job", name, "-o", "json")
    logs = capture_command(evidence / f"{name}-logs.json", "logs", f"job/{name}")
    print(logs["stdout"], flush=True)
    if logs["exit_code"] or "Complete" not in terminal:
        raise RuntimeError(f"Kubernetes Job {name} failed; see {evidence}")


def ingest(name: str, evidence: Path) -> None:
    existing = kubectl("get", "job", name, "--ignore-not-found", "-o", "name", capture=True)
    if not existing.stdout.strip():
        kubectl("create", "job", name, "--from=cronjob/scouts-ingestion")
    wait_job(name, evidence)


def evaluate(tag: str, source: Path, name: str, evidence: Path) -> None:
    existing = kubectl("get", "job", name, "--ignore-not-found", "-o", "name", capture=True)
    if not existing.stdout.strip():
        runtime = object_json("get", "deployment", "kb-analyst")["spec"]["template"]["spec"]["containers"][0]["env"]
        runtime_name = next(row["valueFrom"]["configMapKeyRef"]["name"] for row in runtime
                            if row["name"] == "OLLAMA_BASE_URL")
        job = yaml.safe_load((source / "k8s/eval-job.yaml").read_text(encoding="utf-8"))
        job["metadata"]["name"] = name
        container = job["spec"]["template"]["spec"]["containers"][0]
        container["image"] = image("evaluation", tag)
        for row in container["env"]:
            if "valueFrom" in row:
                row["valueFrom"]["configMapKeyRef"]["name"] = runtime_name
        kubectl("create", "-f", "-", data=json.dumps(job))
    wait_job(name, evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "push", "deploy", "rollback", "promote", "ingest", "evaluate"))
    parser.add_argument("--tag")
    parser.add_argument("--revision")
    parser.add_argument("--name")
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--evidence", type=Path, default=ROOT / "delivery-evidence")
    parser.add_argument("--evaluation-image", action="store_true")
    parser.add_argument("--failure-demo", action="store_true")
    args = parser.parse_args()
    if args.action in {"build", "push", "deploy", "promote", "evaluate"} and not (
        args.tag and re.fullmatch(r"(?:[0-9a-f]{7}|dev-[0-9a-f]{16})", args.tag)
    ):
        parser.error("Supply a seven-character commit tag or a dev content tag")
    if args.action in {"ingest", "evaluate"} and not args.name:
        parser.error("Supply a unique Kubernetes Job name")
    if args.action in {"build", "promote"} and not args.revision:
        parser.error("Supply the full source revision or development fingerprint")
    actions = {
        "build": lambda: build(args.tag, args.revision, args.source, args.evaluation_image),
        "push": lambda: push(args.tag, args.evaluation_image),
        "deploy": lambda: deploy(args.tag, args.source, args.evidence, args.failure_demo),
        "rollback": lambda: rollback(args.evidence),
        "promote": lambda: promote(args.tag, args.revision, args.evidence),
        "ingest": lambda: ingest(args.name, args.evidence),
        "evaluate": lambda: evaluate(args.tag, args.source, args.name, args.evidence),
    }
    try:
        actions[args.action]()
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, end="")
        raise


if __name__ == "__main__":
    main()
