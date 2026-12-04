[CmdletBinding()]
param(
    [ValidateSet('Setup', 'Images', 'Verify', 'Live')]
    [string]$Mode = 'Verify',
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
    $binary = $args[0]
    $nativeArguments = $args | Select-Object -Skip 1
    & $binary @nativeArguments
    if ($LASTEXITCODE -ne 0) {
        $script:stageExit = $LASTEXITCODE
        throw "$binary exited with code $LASTEXITCODE."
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

function Invoke-Probe([string]$Name) {
    Invoke-Native uv run --locked --no-sync python -m scripts.member2.verify_phase2 $Name $state.smoke
}

function Invoke-ScoringProbe([string]$Name) {
    Invoke-Native uv run --locked --no-sync python -m scripts.member2.verify_scoring_live $Name $state.smoke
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
    if ($Resume -and $Resume -notmatch '^phase2-[a-z]+-[0-9a-f-]+$') {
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
    $RunId = "phase2-$($Mode.ToLowerInvariant())-$([Guid]::NewGuid().ToString('N').Substring(0, 8))"
    $statePath = Join-Path $artifactRoot "state/$RunId.json"
    $stdout = Join-Path $artifactRoot "logs/$RunId.stdout.log"
    $stderr = Join-Path $artifactRoot "logs/$RunId.stderr.log"
    $shell = (Get-Process -Id $PID).Path
    $state = [pscustomobject]@{
        operation_id = $RunId
        pid = $null
        mode = $Mode
        revision = Get-Revision
        branch = (git branch --show-current)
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
        smoke = if ($Resume -and $previous.smoke) { $previous.smoke } else { Join-Path $artifactRoot "results/$RunId/smoke" }
        resumed_from = $Resume
        stages = [pscustomobject]@{}
    }
    if ($Resume) {
        # Keep successful stages and their original artifact paths.
        if ($Mode -eq $previous.mode) {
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

if ($RunId -notmatch '^phase2-[a-z]+-[0-9a-f-]+$') { throw 'Invalid operation ID.' }
$statePath = Join-Path $artifactRoot "state/$RunId.json"
$state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
$state.pid = $PID
$state.started_at = [DateTimeOffset]::Now.ToString('o')
$state.status = 'RUNNING'
Write-State
$env:UV_CACHE_DIR = Join-Path $artifactRoot 'uv-cache'

try {
    if ($Mode -eq 'Setup') {
        Invoke-Stage 'lock' { Invoke-Native uv lock }
        if ($state.stages.lock.status -eq 'PASS') {
            Invoke-Stage 'locked-sync' { Invoke-Native uv sync --locked }
        }
        Invoke-Stage 'instructor-docs' {
            Invoke-Native uv run --no-project --with pypdf python scripts/member2/read_phase2_sources.py $state.results
        }
    }
    if ($Mode -eq 'Images') {
        Invoke-Stage 'compose-config' {
            & (Join-Path $PSScriptRoot 'Initialize-Phase2Env.ps1')
            Invoke-Native docker compose --profile integration config --quiet
        }
        if ($state.stages.'compose-config'.status -eq 'PASS') {
            Invoke-Stage 'build' {
                $services = @('gateway-data','agentops','agents-orch','kb-analyst','ui')
                $installed = docker image ls --format '{{.Repository}}:{{.Tag}}'
                if ($LASTEXITCODE -ne 0) { throw 'Could not list local images.' }
                foreach ($item in @('scouts-tools:vett-scouts','scorer-verdict:vett-scorer')) {
                    $service, $image = $item.Split(':')
                    if ($installed -notcontains "${image}:local") { $services += $service }
                }
                Invoke-Native docker compose --profile integration build @services
            }
        }
        if ($state.stages.build.status -eq 'PASS') {
            $env:TRIVY_CACHE_DIR = Join-Path $artifactRoot 'trivy-cache'
            $trivy = Join-Path $artifactRoot 'runners/trivy-0.70.0/trivy.exe'
            if (-not (Test-Path -LiteralPath $trivy)) { $trivy = 'trivy' }
            Invoke-Stage 'scan-gateway' {
                Invoke-Native $trivy image --scanners vuln --severity CRITICAL --exit-code 1 --format json `
                    --output (Join-Path $state.results 'gateway-trivy.json') 'vett-gateway:local'
            }
            Invoke-Stage 'scan-agentops' {
                Invoke-Native $trivy image --scanners vuln --severity CRITICAL --exit-code 1 --format json `
                    --output (Join-Path $state.results 'agentops-trivy.json') 'vett-agentops:local'
            }
        }
    }
    if ($Mode -eq 'Verify') {
        Invoke-Stage 'lint' { Invoke-Native uv run --locked --no-sync ruff check . }
        Invoke-Stage 'types' {
            Invoke-Native uv run --locked --no-sync mypy schemas services jobs/evaluation/tune_verdict.py eval/retrieval scripts
        }
        Invoke-Stage 'workflow-syntax' {
            $actionlint = Join-Path $artifactRoot 'runners/actionlint-1.7.7/actionlint.exe'
            if (Test-Path -LiteralPath $actionlint) { Invoke-Native $actionlint -no-color .github/workflows/pr-checks.yml }
            else { throw 'Actionlint executable was not found in the Phase 1 tools directory.' }
        }
        Invoke-Stage 'stores' {
            & (Join-Path $PSScriptRoot 'Initialize-Phase2Env.ps1')
            $map = Join-Path $artifactRoot 'state/phase2-test-ports.yml'
            Write-Result $map @'
services:
  postgres:
    ports: ["127.0.0.1::5432"]
  redis:
    ports: ["127.0.0.1::6379"]
'@
            Invoke-Native docker compose -f docker-compose.yml -f $map --profile integration up -d --wait postgres redis
        }
        if ($state.stages.stores.status -eq 'PASS') {
            Invoke-Stage 'regression' {
                $map = Join-Path $artifactRoot 'state/phase2-test-ports.yml'
                $dbPort = ((docker compose -f docker-compose.yml -f $map --profile integration port postgres 5432) -split ':')[-1]
                $redisPort = ((docker compose -f docker-compose.yml -f $map --profile integration port redis 6379) -split ':')[-1]
                if ($dbPort -notmatch '^\d+$' -or $redisPort -notmatch '^\d+$') { throw 'Test store ports were not assigned.' }
                $line = Get-Content -LiteralPath '.env' | Where-Object { $_ -match '^VETT_POSTGRES_DSN=' } | Select-Object -First 1
                $dsn = ($line -replace '^VETT_POSTGRES_DSN=', '').Trim().Trim('"', "'")
                $builder = New-Object System.UriBuilder($dsn)
                $builder.Host = '127.0.0.1'
                $builder.Port = [int]$dbPort
                $env:VETT_TEST_POSTGRES_DSN = $builder.Uri.OriginalString
                $env:VETT_TEST_REDIS_URL = "redis://127.0.0.1:$redisPort/14"
                Invoke-Native uv run --locked --no-sync pytest -q -p no:cacheprovider jobs/evaluation --tb=short `
                    --basetemp (Join-Path $state.results 'pytest-temp') --junitxml (Join-Path $state.results 'pytest.xml')
            }
        }
        Invoke-Stage 'ollama-model' { Invoke-Probe 'model' }
        if ($state.stages.'ollama-model'.status -eq 'PASS') {
            Invoke-Stage 'compose-stack' {
                Invoke-Native docker compose --profile integration up --no-build -d --wait --wait-timeout 180
                $summary = docker compose --profile integration ps --format json
                if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the Compose stack.' }
                Write-Result (Join-Path $state.results 'compose.jsonl') ($summary -join "`n")
                Invoke-Probe 'ready'
            }
        }
        if ($state.stages.'compose-stack'.status -eq 'PASS') { Invoke-Stage 'seed' { Invoke-Probe 'seed' } }
        if ($state.stages.seed.status -eq 'PASS') {
            Invoke-Stage 'profile' { Invoke-Probe 'profile' }
            Invoke-Stage 'validate' { Invoke-Probe 'validate' }
            Invoke-Stage 'discover' { Invoke-Probe 'discover' }
        }
        if ($state.stages.validate.status -eq 'PASS') {
            Invoke-Stage 'challenge' { Invoke-Probe 'challenge' }
            Invoke-Stage 'whatif' { Invoke-Probe 'whatif' }
            Invoke-Stage 'history' { Invoke-Probe 'history' }
            Invoke-Stage 'observe' { Invoke-Probe 'observe' }
        }
    }
    if ($Mode -eq 'Live') {
        Invoke-Stage 'score-response-body' { Invoke-ScoringProbe 'diagnose' }
        if ($state.stages.'score-response-body'.status -eq 'PASS') {
            Invoke-Stage 'build-orchestrator' { Invoke-Native docker compose --profile integration build agents-orch }
        }
        if ($state.stages.'build-orchestrator'.status -eq 'PASS') {
            Invoke-Stage 'restart-orchestrator' {
                $counts = docker compose --profile integration exec -T postgres psql -XqAt -U vett -d vett `
                    -c "SELECT count(*) FROM runs WHERE status NOT IN ('complete','failed');"
                if ($LASTEXITCODE -ne 0 -or $counts -notmatch '^0$') { throw 'The orchestrator still has active runs.' }
                Invoke-Native docker compose --profile integration up -d --no-deps --no-build --wait agents-orch
            }
        }
        if ($state.stages.'restart-orchestrator'.status -eq 'PASS') {
            Invoke-Stage 'prepare-scoring-profile' { Invoke-ScoringProbe 'prepare' }
        }
        if ($state.stages.'prepare-scoring-profile'.status -eq 'PASS') {
            Invoke-Stage 'scored-validate' { Invoke-ScoringProbe 'scored_validate' }
            Invoke-Stage 'supported-discover' { Invoke-ScoringProbe 'supported_discover' }
            Invoke-Stage 'comparison-challenge' { Invoke-ScoringProbe 'compare_challenge' }
            Invoke-Stage 'live-acceptance' { Invoke-ScoringProbe 'acceptance' }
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
