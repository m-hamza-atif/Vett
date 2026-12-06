[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$artifactRoot = Join-Path $root '.artifacts/member2'
$runnerDirectory = Join-Path $artifactRoot 'runners'
$kubeconfig = Join-Path $artifactRoot 'state/kind-vett.kubeconfig'
$registry = 'vett-kind-registry'
$registryImage = 'registry:3.0.0'
$cluster = 'vett'

function Invoke-Checked {
    $program, $arguments = $args
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with code $LASTEXITCODE." }
}

$engine = Invoke-Checked docker info --format '{{.OSType}}'
if ($engine -ne 'linux') { throw 'Vett requires Docker Desktop to use the Linux engine.' }
New-Item -ItemType Directory -Path $runnerDirectory -Force | Out-Null

$installedKind = Get-Command kind -CommandType Application -ErrorAction SilentlyContinue
if ($installedKind) {
    $kind = $installedKind.Source
} else {
    $kind = Join-Path $runnerDirectory 'kind-v0.31.0.exe'
    $architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    if ($architecture -ne 'X64') { throw 'Install a Kind binary for this Windows architecture and put it on PATH.' }
    $checksum = '2c3a9ff954de16244380778683cf99e271bfc2fac9c6c4e797e4623c45e59d9d'
    if (-not (Test-Path -LiteralPath $kind)) {
        $download = "$kind.download"
        Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/kubernetes-sigs/kind/releases/download/v0.31.0/kind-windows-amd64' -OutFile $download
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $checksum) {
            throw 'Downloaded Kind checksum mismatch.'
        }
        Move-Item -LiteralPath $download -Destination $kind
    }
    if ((Get-FileHash -LiteralPath $kind -Algorithm SHA256).Hash -ne $checksum) { throw 'Cached Kind checksum mismatch.' }
}

Write-Output 'Preparing the Vett local registry on 127.0.0.1:5001'
$registries = Invoke-Checked docker ps -a --filter "name=^/$registry$" --format '{{.Names}}'
if ($registries -notcontains $registry) {
    Invoke-Checked docker run -d --restart unless-stopped --name $registry --network bridge `
        --publish '127.0.0.1:5001:5000' $registryImage
} else {
    $binding = Invoke-Checked docker inspect --format '{{json .HostConfig.PortBindings}}' $registry | ConvertFrom-Json
    if ($binding.'5000/tcp'.Count -ne 1 -or $binding.'5000/tcp'[0].HostIp -ne '127.0.0.1' -or
        $binding.'5000/tcp'[0].HostPort -ne '5001') {
        throw "Existing $registry uses a different port binding."
    }
    if ((Invoke-Checked docker inspect --format '{{.State.Running}}' $registry) -ne 'true') {
        Invoke-Checked docker start $registry
    }
}

Write-Output 'Preparing the Kind control-plane node'
New-Item -ItemType Directory -Path (Split-Path -Parent $kubeconfig) -Force | Out-Null
$clusters = Invoke-Checked $kind get clusters
if ($clusters -notcontains $cluster) {
    Invoke-Checked $kind create cluster --name $cluster --config (Join-Path $root 'k8s/kind-config.yaml') --kubeconfig $kubeconfig
} else {
    Invoke-Checked $kind export kubeconfig --name $cluster --kubeconfig $kubeconfig
}
$node = @(Invoke-Checked $kind get nodes --name $cluster)
if ($node.Count -ne 1 -or $node[0] -ne 'vett-control-plane') { throw 'The existing Kind cluster does not match the Vett foundation.' }
$kindnet = Invoke-Checked kubectl --kubeconfig $kubeconfig -n kube-system get daemonset kindnet --ignore-not-found -o name
if ($kindnet) { throw 'The existing Vett cluster uses kindnet. Use a Kind cluster created with k8s/kind-config.yaml.' }
$network = Invoke-Checked docker inspect --format '{{json .NetworkSettings.Networks.kind}}' $registry
if ($network -eq 'null') { Invoke-Checked docker network connect kind $registry }
$registryDirectory = '/etc/containerd/certs.d/localhost:5001'
Invoke-Checked docker exec $node[0] mkdir -p $registryDirectory
"[host.`"http://${registry}:5000`"]" | docker exec -i $node[0] cp /dev/stdin "$registryDirectory/hosts.toml"
if ($LASTEXITCODE -ne 0) { throw 'Could not configure the local registry in containerd.' }

Write-Output 'Applying Calico v3.33.1'
$calico = Join-Path $artifactRoot 'runners/calico-v3.33.1.yaml'
if (-not (Test-Path -LiteralPath $calico)) {
    Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/calico.yaml' -OutFile "$calico.download"
    Move-Item -LiteralPath "$calico.download" -Destination $calico
}
Invoke-Checked kubectl --kubeconfig $kubeconfig apply --server-side --field-manager=vett-calico -f $calico
Invoke-Checked kubectl --kubeconfig $kubeconfig -n kube-system rollout status daemonset/calico-node --timeout=300s
Invoke-Checked kubectl --kubeconfig $kubeconfig wait --for=condition=Ready "node/$($node[0])" --timeout=300s
Invoke-Checked kubectl --kubeconfig $kubeconfig -n kube-system rollout status deployment/coredns --timeout=300s
Invoke-Checked kubectl --kubeconfig $kubeconfig apply -f (Join-Path $root 'k8s/namespace.yaml') `
    -f (Join-Path $root 'k8s/local-registry.yaml')

Write-Output 'Verifying registry push, pull from Kind and cluster DNS'
$probeSource = 'busybox:1.37.0'
$probeImage = 'localhost:5001/vett-cluster-probe:1.37.0'
$probeImages = Invoke-Checked docker image ls --filter "reference=$probeSource" --format '{{.Repository}}:{{.Tag}}'
if ($probeImages -notcontains $probeSource) { Invoke-Checked docker pull $probeSource }
Invoke-Checked docker tag $probeSource $probeImage
Invoke-Checked docker push $probeImage
$pod = "vett-foundation-$([Guid]::NewGuid().ToString('N').Substring(0, 8))"
Invoke-Checked kubectl --kubeconfig $kubeconfig -n idea-validator run $pod --image=$probeImage `
    --image-pull-policy=Always --restart=Never --labels=app=vett-foundation-probe --command '--' nslookup kubernetes.default.svc.cluster.local
try {
    Invoke-Checked kubectl --kubeconfig $kubeconfig -n idea-validator wait --for=jsonpath='{.status.phase}'=Succeeded "pod/$pod" --timeout=120s
    Invoke-Checked kubectl --kubeconfig $kubeconfig -n idea-validator logs $pod
} catch {
    kubectl --kubeconfig $kubeconfig -n idea-validator describe pod $pod
    throw
} finally {
    Invoke-Checked kubectl --kubeconfig $kubeconfig -n idea-validator delete "pod/$pod" --wait=false --ignore-not-found
}
Invoke-Checked kubectl --kubeconfig $kubeconfig -n kube-system get pods -l k8s-app=calico-node -o wide
Invoke-Checked kubectl --kubeconfig $kubeconfig get namespace idea-validator
