[CmdletBinding()]
param(
    [ValidateSet('Dependencies', 'Checks', 'Retrieval', 'Cluster', 'Platform')]
    [string]$Mode = 'Checks',
    [string]$Resume,
    [string]$RunId
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Set-Location -LiteralPath $root
$artifactRoot = Join-Path $root '.artifacts/member2'
foreach ($directory in 'state', 'runners', 'logs', 'results', 'evidence') {
    New-Item -ItemType Directory -Path (Join-Path $artifactRoot $directory) -Force | Out-Null
}

function Write-State {
    Write-Result $statePath ($state | ConvertTo-Json -Depth 8)
}

function Invoke-Native {
    param([string]$Program)
    & $Program @args
    if ($LASTEXITCODE -ne 0) {
        $script:stageExit = $LASTEXITCODE
        throw "$Program exited with code $LASTEXITCODE."
    }
}

function Invoke-Stage {
    param([string]$Name, [scriptblock]$Command)
    if ($state.stages.$Name -and $state.stages.$Name.status -eq 'PASS') {
        return
    }
    $result = [pscustomobject]@{
        status = 'RUNNING'
        started_at = [DateTimeOffset]::Now.ToString('o')
        completed_at = $null
        exit_code = $null
        operation_id = $RunId
        results = $state.results
    }
    $state.stages | Add-Member -NotePropertyName $Name -NotePropertyValue $result -Force
    $state.stage = $Name
    Write-State
    Write-Output "[$([DateTimeOffset]::Now.ToString('o'))] $Name"
    $script:stageExit = 1
    try {
        & $Command
        $result.status = 'PASS'
        $result.exit_code = 0
    } catch {
        $result.status = 'FAIL'
        $result.exit_code = $script:stageExit
        [Console]::Error.WriteLine($_.ToString())
    } finally {
        $result.completed_at = [DateTimeOffset]::Now.ToString('o')
        Write-State
    }
}

function Get-Revision {
    $revision = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Could not read Git revision.' }
    return $revision
}

function Write-Result {
    param([string]$Path, [string]$Value)
    $temporary = "$Path.$PID.tmp"
    [IO.File]::WriteAllText($temporary, $Value)
    if ([IO.File]::Exists($Path)) {
        $backup = "$Path.$PID.bak"
        [IO.File]::Replace($temporary, $Path, $backup)
        [IO.File]::Delete($backup)
    } else {
        [IO.File]::Move($temporary, $Path)
    }
}

if (-not $RunId) {
    if ($Resume -and $Resume -notmatch '^phase1-[a-z]+-[0-9a-f-]+$') {
        throw 'Supply the operation ID shown by a previous launch.'
    }
    if ($Resume) {
        $previousPath = Join-Path $artifactRoot "state/$Resume.json"
        $previous = Get-Content -LiteralPath $previousPath -Raw | ConvertFrom-Json
        $active = if ($previous.pid) { Get-Process -Id $previous.pid -ErrorAction SilentlyContinue }
        if ($previous.status -in 'RUNNING','QUEUED' -and $active -and
            [Math]::Abs(($active.StartTime.ToUniversalTime() - ([DateTimeOffset]::Parse($previous.started_at)).UtcDateTime).TotalSeconds) -lt 120) {
            throw "Operation $Resume is still running."
        }
        if ($previous.revision -ne (Get-Revision)) {
            throw 'The Git revision changed. Start a new operation instead.'
        }
        $Mode = $previous.mode
    }
    $RunId = "phase1-$($Mode.ToLowerInvariant())-$([Guid]::NewGuid().ToString('N').Substring(0, 8))"
    $statePath = Join-Path $artifactRoot "state/$RunId.json"
    $stdout = Join-Path $artifactRoot "logs/$RunId.stdout.log"
    $stderr = Join-Path $artifactRoot "logs/$RunId.stderr.log"
    $shell = (Get-Process -Id $PID).Path
    $state = [pscustomobject]@{
        operation_id = $RunId
        pid = $null
        mode = $Mode
        revision = Get-Revision
        working_directory = $root
        command = "$shell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Mode $Mode -RunId $RunId"
        started_at = [DateTimeOffset]::Now.ToString('o')
        completed_at = $null
        stage = $null
        status = 'QUEUED'
        exit_code = $null
        stdout = $stdout
        stderr = $stderr
        results = Join-Path $artifactRoot "results/$RunId"
        resumed_from = $Resume
        stages = [pscustomobject]@{}
    }
    if ($Resume) {
        # Keep prior platform and dependency checkpoints when the inputs are unchanged.
        if ($Mode -in 'Dependencies', 'Cluster', 'Platform') {
            $state.stages = $previous.stages
        }
    }
    New-Item -ItemType Directory -Path $state.results -Force | Out-Null
    Write-State
    $arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Mode $Mode -RunId $RunId"
    try {
        $worker = Start-Process -FilePath $shell -ArgumentList $arguments -WorkingDirectory $root `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden -PassThru
    } catch {
        $state.status = 'FAIL'
        $state.completed_at = [DateTimeOffset]::Now.ToString('o')
        $state.exit_code = 1
        Write-State
        throw
    }
    [pscustomobject]@{operation_id = $RunId; pid = $worker.Id; state = $statePath; stdout = $stdout; stderr = $stderr}
    return
}

if ($RunId -notmatch '^phase1-[a-z]+-[0-9a-f-]+$') { throw 'Invalid operation ID.' }
$statePath = Join-Path $artifactRoot "state/$RunId.json"
$state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
$state.pid = $PID
$state.started_at = [DateTimeOffset]::Now.ToString('o')
$state.status = 'RUNNING'
Write-State
$env:UV_CACHE_DIR = Join-Path $artifactRoot 'uv-cache'

try {
    if ($Mode -eq 'Dependencies') {
        Invoke-Stage 'locked-sync' { Invoke-Native uv sync --locked }
    }
    if ($Mode -eq 'Checks') {
        Invoke-Stage 'ruff' { Invoke-Native uv run --locked ruff check . }
        Invoke-Stage 'mypy' {
            Invoke-Native uv run --locked mypy schemas services jobs/evaluation/tune_verdict.py eval/retrieval scripts
        }
        Invoke-Stage 'regression' {
            Invoke-Native uv run --locked pytest -q jobs/evaluation --tb=short `
                --basetemp "$($state.results)/pytest-temp" --junitxml "$($state.results)/pytest.xml"
        }
    }
    if ($Mode -in 'Cluster', 'Platform') {
        Invoke-Stage 'kind-calico-registry' {
            & (Join-Path $PSScriptRoot 'Initialize-Kind.ps1')
            $kubeconfig = Join-Path $artifactRoot 'state/kind-vett.kubeconfig'
            $summary = Invoke-Native kubectl --kubeconfig $kubeconfig get nodes -o wide
            Write-Result (Join-Path $state.results 'nodes.txt') ($summary -join [Environment]::NewLine)
            $summary
        }
        Invoke-Stage 'kubeconform' {
            $manifests = Invoke-Native kubectl kustomize k8s
            if (-not $manifests) { throw 'Kustomize returned an empty manifest.' }
            Write-Result (Join-Path $state.results 'manifests.yaml') ($manifests -join "`n")
            $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
            $manifests | docker run --rm -i ghcr.io/yannh/kubeconform:v0.7.0 -strict -summary -kubernetes-version 1.34.0
            if ($LASTEXITCODE -ne 0) { throw 'Kubernetes schema validation failed.' }
        }
    }
    if ($Mode -in 'Retrieval', 'Platform') {
        $ollama = if ($env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL.TrimEnd('/') } else { 'http://127.0.0.1:11434' }
        $env:OLLAMA_BASE_URL = $ollama
        $env:OLLAMA_EMBED_MODEL = 'nomic-embed-text'
        $env:VETT_RETRIEVAL_MIN_RECALL = '1.000'
        $env:VETT_RETRIEVAL_MIN_MRR = '0.950'
        Invoke-Stage 'embedding-model' {
            $models = (Invoke-RestMethod -Uri "$ollama/api/tags" -TimeoutSec 10).models
            if ($models.name -notcontains 'nomic-embed-text:latest') {
                if (-not ([Uri]$ollama).IsLoopback) { throw 'Provision nomic-embed-text on the configured Ollama endpoint.' }
                Write-Output 'Downloading nomic-embed-text through the running local Ollama service.'
                $body = @{model = 'nomic-embed-text'; stream = $false} | ConvertTo-Json -Compress
                $pull = Invoke-RestMethod -Uri "$ollama/api/pull" -Method Post -ContentType 'application/json' `
                    -Body $body -TimeoutSec 900
                if ($pull.status -ne 'success') { throw 'Ollama did not confirm the model pull.' }
            }
        }
        if ($state.stages.'embedding-model'.status -eq 'PASS') {
            Invoke-Stage 'retrieval' {
                Invoke-Native uv run --locked pytest -q -s eval/retrieval --tb=short `
                    --basetemp "$($state.results)/retrieval-temp" --junitxml "$($state.results)/retrieval.xml"
            }
        }
    }
    $failed = @($state.stages.PSObject.Properties.Value | Where-Object status -eq 'FAIL')
    if ($failed.Count) {
        $state.status = 'FAIL'
        $state.exit_code = $failed[0].exit_code
    } else {
        $state.status = 'PASS'
        $state.exit_code = 0
    }
} catch {
    [Console]::Error.WriteLine($_.ToString())
    $state.status = 'FAIL'
    $state.exit_code = 1
} finally {
    $state.completed_at = [DateTimeOffset]::Now.ToString('o')
    Write-State
}
exit $state.exit_code
