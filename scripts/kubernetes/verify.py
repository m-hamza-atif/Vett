"""Collect live Kubernetes acceptance evidence in the detached operation."""

import contextlib
import ipaddress
import json
import socket
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from scripts.kubernetes.common import ROOT, SERVICES, capture_command, kubectl, object_json, run, write_json
from scripts.kubernetes.platform import EMBED_DIGEST


BASE = "http://127.0.0.1:8080"
GET_JSON = "import json,sys; from urllib.request import urlopen; print(json.dumps(json.load(urlopen(sys.argv[1],timeout=5))))"
POSTGRES_QUERY = 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U vett -d vett -Atqc "$1"'


def pod_check(directory: Path, name: str, workload: str, code: str, *arguments: str) -> dict:
    return capture_command(directory / f"{name}.json", "exec", f"deployment/{workload}",
                           "--", "python", "-u", "-c", code, *arguments)


def success(result: dict) -> str:
    if result["exit_code"]:
        raise RuntimeError(f"Command failed: {result['command']!r}: {result['stderr'].strip()}")
    return result["stdout"].strip()


def network(directory: Path) -> None:
    dns = """import socket, sys
for name in sys.argv[1:]:
    print(name, socket.gethostbyname(name))
"""
    destination = "example.com"
    resolution = success(pod_check(directory, "scouts-resolve", "scouts-tools", dns, destination))
    address = resolution.split()[-1]
    if not isinstance(ipaddress.ip_address(address), ipaddress.IPv4Address) or not ipaddress.ip_address(address).is_global:
        raise RuntimeError("The approved destination did not resolve to a public IPv4 address")
    success(pod_check(directory, "orchestrator-dns", "agents-orch", dns, "kb-analyst", "redis"))
    external = r"""import http.client, socket, ssl, sys
host, address = sys.argv[1:]
try:
    raw = socket.create_connection((address, 443), timeout=5)
except TimeoutError:
    print(f"TCP timeout connecting to {address}:443")
    sys.exit(23)
with raw, ssl.create_default_context().wrap_socket(raw, server_hostname=host) as tls:
    tls.sendall(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
    reply = http.client.HTTPResponse(tls)
    reply.begin()
    print(f"Verified TLS for {host} at {address}: HTTP {reply.status}")
    if not 200 <= reply.status < 400:
        sys.exit(24)
"""
    allowed = pod_check(directory, "m5-external-allowed", "scouts-tools", external, destination, address)
    blocked = pod_check(directory, "non-m5-external-blocked", "agents-orch", external, destination, address)
    success(allowed)
    if blocked["exit_code"] != 23 or f"TCP timeout connecting to {address}:443" not in blocked["stdout"]:
        raise RuntimeError("The non-M5 test did not demonstrate a blocked TCP connection to the verified destination")
    for name, target in (("ui", "http://gateway-data:8000/ready"),
                         ("agents-orch", "http://kb-analyst:8000/health"),
                         ("scouts-tools", "http://kb-analyst:8000/coverage")):
        success(pod_check(directory, f"{name}-internal", name, GET_JSON, target))
    ollama = "http://192.168.65.254:11434/api/version"
    for service in ("kb-analyst", "scorer-verdict", "agents-orch"):
        observation = success(pod_check(directory, f"{service}-ollama", service, GET_JSON, ollama))
        if json.loads(observation)["version"] != "0.32.4":
            raise RuntimeError(f"Unexpected Ollama daemon reached by {service}")
    denied = """import socket, sys
try:
    connection = socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=5)
except TimeoutError:
    print("Denied by TCP timeout")
    sys.exit(23)
connection.close()
print("Unexpectedly connected")
"""
    for workload, target, port in (("ui", "postgres", "5432"), ("scouts-tools", "192.168.65.254", "11434")):
        result = pod_check(directory, f"{workload}-blocked-{port}", workload, denied, target, port)
        if result["exit_code"] != 23 or "Denied by TCP timeout" not in result["stdout"]:
            raise RuntimeError(f"Expected inaccessible {target}:{port} from {workload}")
    models = success(pod_check(directory, "ollama-models", "kb-analyst", GET_JSON,
                              "http://192.168.65.254:11434/api/tags"))
    if EMBED_DIGEST not in {item["digest"] for item in json.loads(models)["models"]}:
        raise RuntimeError("The in-cluster embedding model failed the baseline digest check")
    write_json(directory / "network-summary.json", {"status": "PASS", "approved_domain": destination,
                                                     "ipv4": address, "negative_exit_code": 23})


def resources(directory: Path) -> None:
    for filename, arguments in {
        "pods": ("get", "pods", "-o", "wide"),
        "rollout-objects": ("get", "deploy,sts,svc,ingress,pvc,cronjob,job,hpa"),
        "hpa": ("describe", "hpa", "gateway-data"),
    }.items():
        success(capture_command(directory / f"{filename}.json", *arguments))
    pods = object_json("get", "pods")["items"]
    write_json(directory / "images.json", {
        pod["metadata"]["name"]: [
            {"image": container["image"], "image_id": container["imageID"], "ready": container["ready"]}
            for container in pod["status"].get("containerStatuses", [])
        ]
        for pod in pods
    })
    print("Sampling the ready, seeded stack. See the deployment operation for overlapping workflow load.", flush=True)
    complete = 0
    for index in range(12):
        if index:
            time.sleep(16)
        sample = capture_command(directory / f"resources-sample-{index + 1}.json", "top", "pods", "--containers")
        output = success(sample)
        print(output, flush=True)
        if all(any(line.startswith(name + "-") for line in output.splitlines())
               for name in (*SERVICES, "redis", "postgres")):
            complete += 1
        if complete == 3:
            return
    raise RuntimeError("Three complete metric samples were unavailable within the measurement window")


@contextlib.contextmanager
def forwarding(directory: Path, target: str, remote_port: int):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    command = ["kubectl", "-n", "idea-validator", "port-forward", "--address", "127.0.0.1", target,
               f"{port}:{remote_port}"]
    name = target.split("/")[-1]
    with (directory / f"{name}-port-forward.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log)
        try:
            for _ in range(50):
                if process.poll() is not None:
                    break
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        pass
                    break
                except OSError:
                    time.sleep(0.2)
            else:
                raise RuntimeError(f"Port-forward did not start: {command!r}")
            if process.poll() is not None:
                raise RuntimeError(f"Port-forward exited: {command!r}")
            yield f"http://127.0.0.1:{port}"
        finally:
            process.terminate()
            process.wait(timeout=10)


def workflows(directory: Path) -> None:
    from scripts.member2.verify_phase2 import Smoke

    with forwarding(directory, "svc/agentops", 8000) as ops:
        checks = Smoke(directory / "workflows", workflow_timeout=1320)
        checks.gateway = BASE + "/api"
        checks.ui = BASE
        checks.ops = ops
        checks.login()
        for stage in ("profile", "validate", "discover", "whatif", "challenge", "history", "observe"):
            print(f"Running Kubernetes workflow check: {stage}", flush=True)
            getattr(checks, stage)()
        validate = json.loads((checks.directory / "validate.json").read_text(encoding="utf-8"))
        discover = json.loads((checks.directory / "discover.json").read_text(encoding="utf-8"))
        challenge = json.loads((checks.directory / "challenge.json").read_text(encoding="utf-8"))
        verdict = validate["verdicts"][0]
        trace = validate["run_id"] if "run_id" in validate else checks.state["validate"]
        proof = pod_check(directory, "agentops-volume-read", "agentops",
                          "from pathlib import Path; import sys; p=Path('/app/data/traces') / (sys.argv[1]+'.jsonl'); "
                          "print(p.stat().st_size, len(p.read_text().splitlines()))", trace)
        success(proof)
        write_json(directory / "live-outcomes.json", {
            "validate_run": trace, "verdict": verdict, "discover_proposals": len(discover["proposals"]),
            "challenge_advanced_version": challenge.get("version", 0) > verdict["version"],
        })
        capture_command(directory / "resources-post-workflows.json", "top", "pods", "--containers")


def gateway_revision() -> dict:
    item = object_json("get", "deployment", "gateway-data")
    return {"revision": item["metadata"]["annotations"].get("deployment.kubernetes.io/revision"),
            "image": item["spec"]["template"]["spec"]["containers"][0]["image"],
            "ready_replicas": item.get("status", {}).get("readyReplicas", 0)}


def set_gateway(image: str) -> None:
    kubectl("set", "image", "deployment/gateway-data", f"gateway-data={image}", "--field-manager=vett-delivery")


def rollout(directory: Path) -> None:
    from scripts.kubernetes.smoke import smoke

    initial = gateway_revision()
    original = initial["image"]
    candidate = original + "-rollout"
    attempt = original + "-deliberately-missing"
    write_json(directory / "rollout-initial.json", initial)
    run("docker", "tag", original, candidate)
    run("docker", "push", candidate)
    try:
        set_gateway(candidate)
        success(capture_command(directory / "rollout-valid.json", "rollout", "status", "deployment/gateway-data", "--timeout=160s"))
        updated = gateway_revision()
        write_json(directory / "rollout-updated.json", updated)
        if updated["image"] != candidate or updated["revision"] == initial["revision"] or not updated["ready_replicas"]:
            raise RuntimeError("Valid gateway rolling update was not observed")
        set_gateway(attempt)
        failed = capture_command(directory / "rollout-bad.json", "rollout", "status", "deployment/gateway-data", "--timeout=70s")
        pod_states = success(capture_command(directory / "rollout-bad-pods.json", "get", "pods", "-l", "app=gateway-data", "-o", "json"))
        reasons = {state.get("state", {}).get("waiting", {}).get("reason")
                   for pod in json.loads(pod_states)["items"] for state in pod["status"].get("containerStatuses", [])}
        if failed["exit_code"] == 0 or not {"ErrImagePull", "ImagePullBackOff"} & reasons:
            raise RuntimeError("The expected image-pull failure did not occur")
        smoke(BASE, directory / "during-bad-rollout-smoke.json")
        success(capture_command(directory / "rollout-undo.json", "rollout", "undo", "deployment/gateway-data"))
        success(capture_command(directory / "rollout-restored.json", "rollout", "status", "deployment/gateway-data", "--timeout=160s"))
        restored = gateway_revision()
        write_json(directory / "rollout-after-undo.json", restored)
        if restored["image"] != candidate or not restored["ready_replicas"]:
            raise RuntimeError("Undo did not restore a ready gateway with the previous image")
    finally:
        set_gateway(original)
        kubectl("rollout", "status", "deployment/gateway-data", "--timeout=160s")
    smoke(BASE, directory / "post-rollback-smoke.json")


def persistence(directory: Path) -> None:
    key = f"phase3:{uuid4().hex}"
    marker = uuid4().hex
    query = "SELECT count(*) FROM users; SELECT count(*) FROM idea_versions; SELECT count(*) FROM traces_index;"
    redis = ("exec", "statefulset/redis", "--", "redis-cli", "--raw")
    postgres = ("exec", "statefulset/postgres", "--", "sh", "-ec", POSTGRES_QUERY, "verify", query)
    coverage = ("kb-analyst", GET_JSON, "http://127.0.0.1:8000/coverage")
    db_before = success(capture_command(directory / "postgres-before.json", *postgres))
    if any(int(count) < 1 for count in db_before.splitlines()):
        raise RuntimeError("The PostgreSQL schema has no persistent application evidence")
    kb_before = json.loads(success(pod_check(directory, "kb-before", *coverage)))
    success(capture_command(directory / "redis-write.json", *redis, "SET", key, marker, "EX", "1800"))
    auth = capture_command(directory / "redis-anonymous.json", "exec", "statefulset/redis", "--",
                           "env", "-u", "REDISCLI_AUTH", "redis-cli", "--raw", "PING")
    if "NOAUTH" not in auth["stdout"] + auth["stderr"]:
        raise RuntimeError("Redis accepted unauthenticated traffic")
    try:
        for workload in ("statefulset/postgres", "statefulset/redis", "deployment/kb-analyst", "deployment/agentops"):
            kubectl("rollout", "restart", workload)
            kubectl("rollout", "status", workload, "--timeout=300s")
        db_after = success(capture_command(directory / "postgres-after.json", *postgres))
        kb_after = json.loads(success(pod_check(directory, "kb-after", *coverage)))
        persisted = success(capture_command(directory / "redis-after.json", *redis, "GET", key))
        if db_before != db_after or kb_before["by_source"] != kb_after["by_source"] or persisted != marker:
            raise RuntimeError("Stored PostgreSQL, Redis or KB data did not survive the controlled restart")
        if (directory / "live-outcomes.json").exists():
            trace = json.loads((directory / "live-outcomes.json").read_text(encoding="utf-8"))["validate_run"]
            success(pod_check(directory, "agentops-volume-after-restart", "agentops",
                              "from pathlib import Path; import sys; p=Path('/app/data/traces') / (sys.argv[1]+'.jsonl'); "
                              "assert p.stat().st_size > 0; print(p.stat().st_size)", trace))
    finally:
        kubectl(*redis, "DEL", key, check=False)


def autoscaling(directory: Path) -> None:
    code = """import concurrent.futures, time
from urllib.request import urlopen
end = time.monotonic() + 100
def load(_):
    replies = 0
    while time.monotonic() < end:
        with urlopen('http://gateway-data:8000/health', timeout=2) as response:
            if response.status == 200:
                replies += 1
    return replies
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as engine:
    print('Successful health responses:', sum(engine.map(load, range(8))))
"""
    initial = object_json("get", "hpa", "gateway-data")["status"]
    if not initial.get("currentMetrics"):
        raise RuntimeError("Gateway HPA has no live resource metric")
    write_json(directory / "hpa-before.json", initial)
    command = ["kubectl", "-n", "idea-validator", "exec", "deployment/ui", "--", "python", "-u", "-c", code]
    with (directory / "hpa-load.log").open("w", encoding="utf-8") as log:
        load = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            observations = []
            while load.poll() is None:
                observations.append(object_json("get", "hpa", "gateway-data")["status"])
                write_json(directory / "hpa-load-samples.json", observations)
                time.sleep(12)
            if load.returncode:
                raise RuntimeError("The controlled gateway health load failed")
        finally:
            if load.poll() is None:
                load.terminate()
                load.wait(timeout=10)
    success(capture_command(directory / "hpa-after.json", "get", "hpa", "gateway-data", "-o", "wide"))
    if not any(sample.get("currentReplicas", 0) > initial.get("currentReplicas", 0) for sample in observations):
        raise RuntimeError("HPA received metrics but did not scale during the bounded health-only load")
