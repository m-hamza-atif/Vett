[CmdletBinding()]
param(
    [ValidateSet('Platform', 'Deploy', 'Jenkins', 'JenkinsEvidence', 'Verification', 'Postchecks')]
    [string]$Mode = 'Deploy',
    [string]$Resume,
    [string]$Operation
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Set-Location -LiteralPath $root
$artifacts = Join-Path $root '.artifacts/member2'
$python = Join-Path $root '.venv/Scripts/python.exe'
$shell = (Get-Process -Id $PID).Path

if (-not $Operation) {
    $resumeArgument = ''
    if ($Resume) {
        if ($Resume -notmatch '^phase3-[a-z]+-[a-f0-9]{8}$') { throw 'Invalid Phase 3 operation identifier.' }
        $prior = Get-Content -Raw -LiteralPath (Join-Path $artifacts "state/$Resume.json") | ConvertFrom-Json
        $Mode = $prior.mode
        $active = if ($prior.pid) { Get-Process -Id $prior.pid -ErrorAction SilentlyContinue }
        if ($prior.status -in 'QUEUED','RUNNING' -and $active -and
            [Math]::Abs(($active.StartTime.ToUniversalTime() - ([DateTimeOffset]::Parse($prior.started_at)).UtcDateTime).TotalSeconds) -lt 120) {
            throw "Operation $Resume is still running."
        }
        $resumeArgument = " -Resume $Resume"
    }
    $Operation = "phase3-$($Mode.ToLowerInvariant())-$([Guid]::NewGuid().ToString('N').Substring(0, 8))"
    foreach ($directory in 'state', 'logs', "results/$Operation") {
        New-Item -ItemType Directory -Path (Join-Path $artifacts $directory) -Force | Out-Null
    }
    $statePath = Join-Path $artifacts "state/$Operation.json"
    $stdout = Join-Path $artifacts "logs/$Operation.stdout.log"
    $stderr = Join-Path $artifacts "logs/$Operation.stderr.log"
    $arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Mode $Mode -Operation $Operation$resumeArgument"
    $state = [ordered]@{
        operation_id = $Operation
        mode = $Mode
        resumed_from = $Resume
        pid = $null
        external_job_ids = @{}
        revision = (git rev-parse HEAD)
        branch = (git branch --show-current)
        working_directory = $root
        command = "$shell $arguments"
        started_at = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(5)).ToString('o')
        status = 'QUEUED'
        stage = $null
        exit_code = $null
        completed_at = $null
        stdout = $stdout
        stderr = $stderr
        results = Join-Path $artifacts "results/$Operation"
        stages = @{}
    }
    [IO.File]::WriteAllText($statePath, ($state | ConvertTo-Json -Depth 8))
    try {
        $worker = Start-Process -FilePath $shell -ArgumentList $arguments -WorkingDirectory $root `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden -PassThru
    } catch {
        $state.status = 'FAIL'
        $state.exit_code = 1
        $state.completed_at = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(5)).ToString('o')
        [IO.File]::WriteAllText($statePath, ($state | ConvertTo-Json -Depth 8))
        throw
    }
    [pscustomobject]@{operation_id = $Operation; pid = $worker.Id; state = $statePath; stdout = $stdout; stderr = $stderr}
    return
}

if ($Operation -notmatch '^phase3-[a-z]+-[a-f0-9]{8}$') { throw 'Invalid Phase 3 operation identifier.' }
$env:KUBECONFIG = Join-Path $artifacts 'state/kind-vett.kubeconfig'
& $python -u -m scripts.kubernetes.operation $Operation $PID
exit $LASTEXITCODE
