"""Start the local Jenkins controller and preserve genuine rehearsal builds."""

import base64
import http.cookiejar
import json
import os
import secrets
import time
from hashlib import sha256
from http.client import RemoteDisconnected
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener
from xml.etree import ElementTree

from scripts.kubernetes.common import ROOT, kubectl, now, run, write_json


ARTIFACTS = ROOT / ".artifacts/member2"
PRIVATE = ARTIFACTS / "state/jenkins-local"
URL = "http://127.0.0.1:8085"
JOB = "/job/vett-rehearsal/"
CONTROLLER = "vett-jenkins-jenkins-1"
CONTROLLER_IMAGE = "vett-jenkins:2.580.3"


def prepare_credential() -> None:
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    password = PRIVATE / "admin-password"
    if not password.exists():
        password.write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
        password.chmod(0o600)
    kubectl("apply", "-f", "k8s/platform/jenkins-rbac.yaml")
    current = json.loads(kubectl("config", "view", "--minify", "--raw", "-o", "json",
                                 namespace=None, capture=True, quiet=True).stdout)
    cluster = current["clusters"][0]["cluster"]
    certificate_name = urlsplit(cluster["server"]).hostname
    cluster["server"] = "https://vett-control-plane:6443"
    cluster["tls-server-name"] = certificate_name
    token = kubectl("create", "token", "vett-jenkins", "--duration=168h", capture=True, quiet=True).stdout.strip()
    if not token or token.count(".") != 2:
        raise RuntimeError("The Kind API did not return a Jenkins service-account token")
    config = {"apiVersion": "v1", "kind": "Config", "clusters": [{"name": "vett", "cluster": cluster}],
              "users": [{"name": "vett-jenkins", "user": {"token": token}}],
              "contexts": [{"name": "vett-jenkins", "context": {"cluster": "vett", "user": "vett-jenkins",
                                                              "namespace": "idea-validator"}}],
              "current-context": "vett-jenkins"}
    write_json(PRIVATE / "kubeconfig", config)
    (PRIVATE / "kubeconfig").chmod(0o600)


def deployment_source(operation) -> Path:
    current = sorted((ARTIFACTS / "state").glob("phase3-deploy-*.json"),
                     key=lambda path: path.stat().st_mtime, reverse=True)
    if not current:
        raise RuntimeError("Run the Phase 3 deployment before setting up Jenkins")
    selected = current[0]
    # Let the detached deployment finish using the shared Docker/Ollama runtime.
    while True:
        state = json.loads(selected.read_text(encoding="utf-8"))
        if state["status"] not in {"RUNNING", "QUEUED"}:
            break
        time.sleep(20)
    if state["stages"].get("promote-local-release", {}).get("status") != "PASS":
        raise RuntimeError(f"The deployment {state['operation_id']} lacks a promoted local release")
    snapshot = Path(state["stages"]["freeze"]["results"]) / "snapshot"
    operation.state["deployment_operation"] = state["operation_id"]
    operation.state["snapshot"] = str(snapshot)
    operation.save()
    return snapshot


def setup(operation) -> None:
    snapshot = Path(operation.state["snapshot"]) if "snapshot" in operation.state else deployment_source(operation)
    # On resume the original controller may have finished starting after the worker exited.
    if operation.state["resumed_from"]:
        attached = run("docker", "exec", CONTROLLER, "cat", "/vett-rehearsal/fingerprint",
                       capture=True, check=False)
        expected = (snapshot / "fingerprint").read_text(encoding="utf-8").strip()
        if attached.returncode == 0 and attached.stdout.strip() == expected:
            connect_controller(operation, snapshot, reused=True)
            return
    prepare_credential()
    group = run("docker", "run", "--rm", "--volume", "/var/run/docker.sock:/var/run/docker.sock:ro",
                "--entrypoint", "stat", "redis:7-alpine", "-c", "%g", "/var/run/docker.sock", capture=True).stdout.strip()
    if not group.isdecimal():
        raise RuntimeError("Could not identify the Docker Desktop socket group")
    os.environ.update(VETT_DOCKER_GID=group, VETT_JENKINS_SECRETS=str(PRIVATE), VETT_JENKINS_SNAPSHOT=str(snapshot))
    write_json(operation.directory / "jenkins-settings.json",
               {"url": URL, "job": JOB, "socket_gid": group, "snapshot": str(snapshot)})
    image = run("docker", "image", "inspect", CONTROLLER_IMAGE, "--format", "{{.Id}}", capture=True, check=False)
    build_flag = "--no-build" if image.returncode == 0 else "--build"
    run("docker", "compose", "-f", "jenkins/compose.yaml", "up", "-d", build_flag, "--force-recreate", "jenkins")
    connect_controller(operation, snapshot, reused=False)


def connect_controller(operation, snapshot: Path, reused: bool) -> None:
    deadline = time.monotonic() + 240
    last_error: OSError | json.JSONDecodeError | None = None
    while time.monotonic() < deadline:
        try:
            connection = Jenkins()
            job = connection.get(JOB + "api/json")
            break
        except HTTPError as error:
            if error.code in {401, 403}:
                raise RuntimeError("Jenkins rejected the existing local credentials") from error
            last_error = error
            time.sleep(3)
        except (URLError, OSError, RemoteDisconnected, json.JSONDecodeError) as error:
            last_error = error
            time.sleep(5)
    else:
        run("docker", "logs", "--tail", "100", CONTROLLER, check=False)
        raise RuntimeError(f"The authenticated rehearsal job is unavailable at {URL}{JOB}") from last_error
    definition = connection.sync_rehearsal()
    write_json(operation.directory / "jenkins-readiness.json", {
        "checked_at": now(), "controller": CONTROLLER, "image": CONTROLLER_IMAGE, "reused_container": reused,
        "snapshot": str(snapshot), "pipeline_sha256": definition, "job": job["name"], "url": URL + JOB,
    })


class Jenkins:
    def __init__(self):
        password = (PRIVATE / "admin-password").read_text(encoding="utf-8").strip()
        auth = base64.b64encode(f"vett-local:{password}".encode()).decode()
        self.client = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.headers = {"Authorization": f"Basic {auth}"}

    def request(self, path: str, data: bytes | None = None, headers: dict | None = None):
        if urlsplit(path).netloc:
            path = urlsplit(path).path
        request = Request(URL + path, data, {**self.headers, **(headers or {})})
        with self.client.open(request, timeout=20) as response:
            return response.read(), response.headers

    def get(self, path: str) -> dict:
        return json.loads(self.request(path)[0])

    def post(self, path: str, data: bytes, content_type: str):
        crumb = self.get("/crumbIssuer/api/json")
        return self.request(path, data, {crumb["crumbRequestField"]: crumb["crumb"], "Content-Type": content_type})

    def sync_rehearsal(self) -> str:
        path = JOB + "config.xml"
        root = ElementTree.fromstring(self.request(path)[0])
        script = root.find("definition/script")
        if script is None:
            raise RuntimeError("The local Jenkins rehearsal job has no inline pipeline")
        source = (ROOT / "Jenkinsfile").read_text(encoding="utf-8")
        if script.text != source:
            script.text = source
            # Send an ASCII XML representation so Jenkins' request decoding preserves non-ASCII script text.
            config = ElementTree.tostring(root, encoding="us-ascii", xml_declaration=True)
            self.post(path, config, "application/xml; charset=utf-8")
            current = ElementTree.fromstring(self.request(path)[0]).findtext("definition/script")
            if current != source:
                raise RuntimeError("Jenkins did not save the updated rehearsal pipeline")
        return sha256(source.encode()).hexdigest()

    def enqueue(self, failure: bool) -> str:
        data = urlencode({"DEMONSTRATE_FAILURE": str(failure).lower(), "RUN_EVALUATION": "false"}).encode()
        _, headers = self.post(JOB + "buildWithParameters", data, "application/x-www-form-urlencoded")
        return urlsplit(headers["Location"]).path


def observe_build(operation, failure: bool) -> None:
    jenkins = Jenkins()
    identifier = "jenkins_failure" if failure else "jenkins_success"
    external = operation.state["external_job_ids"]
    record = external.get(identifier)
    resumed = operation.state["resumed_from"]
    if failure and resumed and record and record.get("result") == "FAILURE":
        previous = json.loads((ARTIFACTS / "state" / f"{resumed}.json").read_text(encoding="utf-8"))
        previous_console = Path(previous["results"]) / "jenkins_failure-console.txt"
        if previous_console.exists() and b"Controlled demonstration: gateway rollout failed" not in previous_console.read_bytes():
            # Preserve the completed run that failed before reaching the intended fault.
            external.setdefault("jenkins_rejected_failures", []).append(record)
            record = None
    if not record:
        pipeline = jenkins.sync_rehearsal()
        record = {"queued_at": now(), "queue": jenkins.enqueue(failure), "build": None,
                  "pipeline_sha256": pipeline}
        external[identifier] = record
        operation.save()
    deadline = time.monotonic() + 6500
    while not record["build"] and time.monotonic() < deadline:
        queue = jenkins.get(record["queue"] + "api/json")
        if queue.get("cancelled"):
            raise RuntimeError(f"Jenkins queue item cancelled: {record['queue']}")
        if queued := queue.get("executable"):
            record.update(build=queued["number"], url=f"{URL}{JOB}{queued['number']}/")
            operation.save()
            break
        time.sleep(5)
    if not record["build"]:
        raise RuntimeError("Jenkins did not start the queued build")
    path = f"{JOB}{record['build']}/"
    while time.monotonic() < deadline:
        status = jenkins.get(path + "api/json")
        if status.get("result"):
            break
        time.sleep(15)
    else:
        raise RuntimeError(f"Jenkins did not finish: {record['url']}")
    record.update(result=status["result"], completed_at=now())
    operation.save()
    write_json(operation.directory / f"{identifier}.json", status)
    write_json(operation.directory / f"{identifier}-stages.json", jenkins.get(path + "wfapi/describe"))
    console, _ = jenkins.request(path + "consoleText")
    (operation.directory / f"{identifier}-console.txt").write_bytes(console)
    if failure:
        if status["result"] != "FAILURE" or b"Controlled demonstration: gateway rollout failed" not in console:
            raise RuntimeError(f"Expected the isolated image-pull failure at {record['url']}")
        failed_pods, _ = jenkins.request(path + "artifact/delivery-evidence/failed-pods.json")
        pods = json.loads(failed_pods)["items"]
        (operation.directory / "jenkins-failed-pods.json").write_bytes(failed_pods)
        container_states = [row for pod in pods for row in pod.get("status", {}).get("containerStatuses", [])]
        if not any(row["image"].endswith(":deliberately-missing") and
                   row["state"].get("waiting", {}).get("reason") in {"ErrImagePull", "ImagePullBackOff"}
                   for row in container_states):
            raise RuntimeError("Jenkins did not record an image pull failure on the deliberately missing image")
        promoted = kubectl("get", "cm", "vett-active-release", "-o", "jsonpath={.data.tag}", capture=True).stdout.strip()
        gateway = kubectl("get", "deployment", "gateway-data", "-o",
                          "jsonpath={.spec.template.spec.containers[0].image}", capture=True).stdout.strip()
        if not gateway.endswith(f":{promoted}") or b"deployment \"gateway-data\" successfully rolled out" not in console:
            raise RuntimeError("Jenkins did not restore the previously promoted gateway")
        write_json(operation.directory / "jenkins-restored-release.json", {"image": gateway, "promoted_tag": promoted})
    elif status["result"] != "SUCCESS":
        raise RuntimeError(f"The Jenkins delivery failed: {record['url']}")


def evidence_stages(operation) -> dict:
    return {
        "successful-delivery": lambda: observe_build(operation, False),
        "controlled-failure": lambda: observe_build(operation, True),
    }


def setup_stages(operation) -> dict:
    return {"jenkins-controller": lambda: setup(operation), **evidence_stages(operation)}
