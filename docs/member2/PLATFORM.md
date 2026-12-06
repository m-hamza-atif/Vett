# Phase 1 local platform

This runbook covers the original Kind and Calico foundation. The seven-service deployment and final Jenkins delivery are recorded in the [Phase 3 runbook](PHASE3.md).

From the Vett root, start Docker Desktop with Linux containers. Use Python 3.12, uv and kubectl on PATH. The detached launcher reuses Kind on PATH or downloads and checksum-verifies the pinned Windows x64 Kind executable in the ignored runner directory. Ollama is needed for retrieval only. The runner reuses the local endpoint's embedding model when available and can fetch it through the running local Ollama service. The pure-Python checks use the repository lockfile.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase1.ps1 -Mode Platform
```

`Platform` runs the cluster checks, schema validation, model setup and retrieval in sequence. Use `-Mode Cluster` for Kind and manifest checks, `-Mode Retrieval` for the retrieval gate, or `-Mode Checks` for Ruff, mypy and offline application tests. To point retrieval at a separately managed Ollama instance, set `OLLAMA_BASE_URL` before launch and make `nomic-embed-text` available there.

The Kind bootstrap creates `vett` with one control-plane node, no kindnet, and the Calico CNI. It publishes the registry on `127.0.0.1:5001`, joins it to the Kind Docker network and configures the node to pull `localhost:5001/<image>:<tag>`. The host port `127.0.0.1:8080` maps to node port 30080 for the ingress. The bootstrap creates `idea-validator` and runs a short-lived pod pulled from the registry that resolves `kubernetes.default.svc.cluster.local`. Phase 3 added the full application and its NetworkPolicies. [Kind local registry](https://kind.sigs.k8s.io/docs/user/local-registry/) [Calico on Kind](https://docs.tigera.io/calico/latest/getting-started/kubernetes/kind)

## Monitor or resume from PowerShell

Copy the `operation_id` printed by the launcher. Check the top-level `status` and `exit_code`, then expand `stages` for the individual results. The state and logs stay available after PowerShell or Codex closes.

```powershell
$runId = '<operation_id>'
$statePath = ".artifacts/member2/state/$runId.json"
$job = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
Get-Content -LiteralPath $job.stdout -Tail 25
Get-Content -LiteralPath $job.stderr -Tail 25
$job | Select-Object operation_id, pid, revision, stage, status, exit_code, completed_at
$job.stages | ConvertTo-Json -Depth 6
if ($job.pid) { Get-Process -Id $job.pid -ErrorAction SilentlyContinue }
```

To follow live progress, run `Get-Content -LiteralPath $job.stdout -Tail 15 -Wait`. Ctrl+C exits the log view. To stop the Vett operation itself, verify that the process still has the matching operation ID before stopping that process tree.

```powershell
if ($job.pid -and $job.status -in 'RUNNING','QUEUED') {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($job.pid)"
    if ($process -and $process.CommandLine -like "*-RunId $runId*") {
        taskkill.exe /PID $job.pid /T /F
    }
}
```

An interrupted worker can leave its last status at RUNNING. Once its process has exited, use `-Resume` with the previous operation ID if the revision and the implementation inputs are the same. The new operation links back to the previous state and retains passed platform stages. Start a fresh operation after changing implementation inputs. Cluster creation reuses the project registry and Kind cluster on an interrupted setup.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase1.ps1 -Resume $runId
```

To inspect the Phase 1 cluster without changing the default Kubernetes context, use the ignored kubeconfig for this project.

```powershell
$vettKubeconfig = (Resolve-Path '.artifacts/member2/state/kind-vett.kubeconfig').Path
kubectl --kubeconfig $vettKubeconfig get nodes -o wide
kubectl --kubeconfig $vettKubeconfig -n kube-system get pods -l k8s-app=calico-node -o wide
kubectl --kubeconfig $vettKubeconfig get namespace idea-validator
kubectl --kubeconfig $vettKubeconfig -n kube-public get configmap local-registry-hosting -o yaml
```
