"""Initialize prerequisites and create local Secrets without printing their contents."""

import argparse
import hashlib
import json
import os
import secrets
from pathlib import Path
from urllib.parse import quote

from scripts.kubernetes.common import NAMESPACE, ROOT, capture_command, kubectl, object_json, run, write_json


OLLAMA_HOST = "192.168.65.254"
EMBED_DIGEST = "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"
METRICS_RELEASE = "https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.8.1/components.yaml"


def local_settings() -> dict[str, str]:
    local_file = ROOT / ".env"
    settings = {}
    if local_file.exists():
        for line in local_file.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            if separator and not name.lstrip().startswith("#"):
                settings[name.strip()] = value.strip().strip("'\"")
    return {**settings, **os.environ}


def secret_exists(name: str) -> bool:
    result = kubectl("get", "secret", name, "--ignore-not-found", "-o", "name", capture=True)
    return bool(result.stdout.strip())


def create_secret(name: str, values: dict[str, str]) -> None:
    if not secret_exists(name):
        manifest = {"apiVersion": "v1", "kind": "Secret",
                    "metadata": {"name": name, "namespace": NAMESPACE},
                    "type": "Opaque", "stringData": values}
        kubectl("create", "-f", "-", data=json.dumps(manifest))


def provision_secrets() -> None:
    settings = local_settings()
    postgres = settings.get("POSTGRES_PASSWORD") or secrets.token_hex(32)
    redis = secrets.token_hex(32)
    writer = settings.get("AGENTOPS_TOKEN") or secrets.token_hex(32)
    operator = settings.get("AGENTOPS_OPERATOR_TOKEN") or secrets.token_hex(32)
    if writer == operator:
        raise ValueError("Use separate AgenticOps ingestion and operator credentials in .env")
    create_secret("vett-postgres", {
        "POSTGRES_PASSWORD": postgres,
        "VETT_POSTGRES_DSN": f"postgresql://vett:{quote(postgres, safe='')}@postgres:5432/vett",
    })
    create_secret("vett-redis", {
        "REDIS_URL": f"redis://:{redis}@redis:6379/0",
        "password": redis,
        "users.acl": f"user default on #{hashlib.sha256(redis.encode()).hexdigest()} ~* &* +@all\n",
    })
    create_secret("vett-jwt", {"JWT_SECRET": settings.get("JWT_SECRET") or secrets.token_hex(32)})
    create_secret("vett-agentops-writer", {"AGENTOPS_TOKEN": writer})
    create_secret("vett-agentops-operator", {"AGENTOPS_OPERATOR_TOKEN": operator})
    create_secret("vett-hosted", {key: settings.get(key, "") for key in ("GROQ_API_KEY", "GITHUB_TOKEN")})


def preflight(directory: Path) -> None:
    nodes = object_json("get", "nodes", namespace=None)["items"]
    if [node["metadata"]["name"] for node in nodes] != ["vett-control-plane"]:
        raise RuntimeError("Expected the existing single-node Vett Kind cluster")
    if "10.244." not in nodes[0]["spec"]["podCIDR"] or ":" in nodes[0]["spec"]["podCIDR"]:
        raise RuntimeError("Review the local egress policy before using a different cluster network")
    kube_dns = object_json("get", "svc", "kube-dns", namespace="kube-system")["spec"]["clusterIP"]
    if kube_dns != "10.96.0.10":
        raise RuntimeError(f"Unexpected Vett service network: CoreDNS is {kube_dns}")
    for args in (("get", "nodes", "-o", "wide"), ("get", "sc"), ("get", "namespace", NAMESPACE)):
        evidence = capture_command(directory / (args[1] + ".json"), *args, namespace=None)
        if evidence["exit_code"]:
            raise RuntimeError(f"Preflight failed for {args[1]}")
    kubectl("rollout", "status", "daemonset/calico-node", "--timeout=30s", namespace="kube-system")
    hosts = run("docker", "exec", "vett-control-plane", "getent", "ahostsv4", "host.docker.internal", capture=True)
    if OLLAMA_HOST not in {line.split()[0] for line in hosts.stdout.splitlines()}:
        raise RuntimeError("Update both k8s/runtime.env and the Ollama NetworkPolicy to the verified host IP")
    endpoint = f"http://{OLLAMA_HOST}:11434/api"
    prefix = ("docker", "exec", "vett-control-plane", "curl", "-fsS", "--max-time", "5")
    version = json.loads(run(*prefix, endpoint + "/version", capture=True).stdout)["version"]
    models = json.loads(run(*prefix, endpoint + "/tags", capture=True).stdout)["models"]
    installed = {item["name"]: item["digest"] for item in models}
    write_json(directory / "ollama.json", {"version": version, "models": installed})
    if version != "0.32.4" or installed.get("nomic-embed-text:latest") != EMBED_DIGEST:
        raise RuntimeError("The existing Ollama runtime or embedding model differs from the retrieval baseline")
    runtime = dict(line.split("=", 1) for line in (ROOT / "k8s/runtime.env").read_text(encoding="utf-8").splitlines()
                   if line and not line.startswith("#"))
    missing = {runtime[key] for key in ("OLLAMA_MODEL", "SCORER_OLLAMA_MODEL")} - installed.keys()
    if missing:
        raise RuntimeError("Import the configured Ollama models before deployment: " + ", ".join(sorted(missing)))
    registry = run("docker", "exec", "vett-control-plane", "cat",
                   "/etc/containerd/certs.d/localhost:5001/hosts.toml", capture=True).stdout
    if "http://vett-kind-registry:5000" not in registry:
        raise RuntimeError("The existing Kind registry mirror is missing")


def ingress() -> None:
    kubectl("apply", "-f", "k8s/platform/ingress-controller.yaml", namespace=None)
    # This external controller needs the Kind API and only the two ingress backends.
    api = object_json("get", "svc", "kubernetes", namespace="default")["spec"]["clusterIP"]
    node = object_json("get", "node", "vett-control-plane", namespace=None)
    address = next(item["address"] for item in node["status"]["addresses"] if item["type"] == "InternalIP")
    routes = [
        {"to": [{"ipBlock": {"cidr": f"{api}/32"}}], "ports": [{"port": 443, "protocol": "TCP"}]},
        {"to": [{"ipBlock": {"cidr": f"{address}/32"}}], "ports": [{"port": 6443, "protocol": "TCP"}]},
    ]
    for name, port in (("ui", 8501), ("gateway-data", 8000)):
        routes.append({
            "to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}},
                    "podSelector": {"matchLabels": {"app": name}}}],
            "ports": [{"port": port, "protocol": "TCP"}],
        })
    policy = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
              "metadata": {"namespace": "vett-ingress", "name": "traefik-egress"},
              "spec": {"podSelector": {"matchLabels": {"app": "vett-traefik"}},
                       "policyTypes": ["Egress"], "egress": routes}}
    kubectl("apply", "-f", "-", namespace=None, data=json.dumps(policy))
    kubectl("rollout", "status", "deployment/traefik", "--timeout=360s", namespace="vett-ingress")


def metrics() -> None:
    namespace = "kube-system"
    existing = kubectl("get", "deployment", "metrics-server", "--ignore-not-found",
                       "-o", "name", namespace=namespace, capture=True)
    if not existing.stdout.strip():
        kubectl("apply", "-f", METRICS_RELEASE, namespace=None)
    deployment = object_json("get", "deployment", "metrics-server", namespace=namespace)
    current = deployment["spec"]["template"]["spec"]["containers"][0]
    if current["image"] == "registry.k8s.io/metrics-server/metrics-server:v0.8.1":
        args = current["args"]
        if "--kubelet-insecure-tls" not in args:
            patch = {"spec": {"template": {"spec": {"containers": [
                {"name": current["name"], "args": [*args, "--kubelet-insecure-tls"]}]}}}}
            kubectl("patch", "deployment", "metrics-server", "--type", "strategic",
                    "--patch", json.dumps(patch), namespace=namespace)
    kubectl("rollout", "status", "deployment/metrics-server", "--timeout=360s", namespace=namespace)
    kubectl("wait", "--for=condition=Available", "apiservice/v1beta1.metrics.k8s.io", "--timeout=120s", namespace=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "secrets", "ingress", "metrics"))
    parser.add_argument("--evidence", type=Path, default=ROOT / ".artifacts/member2/results/phase3-platform")
    args = parser.parse_args()
    if args.action == "preflight":
        preflight(args.evidence)
    else:
        {"secrets": provision_secrets, "ingress": ingress, "metrics": metrics}[args.action]()


if __name__ == "__main__":
    main()
