[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$path = Join-Path $root '.env'

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

$content = if (Test-Path -LiteralPath $path) { [IO.File]::ReadAllText($path) } else { '' }
function Get-Setting([string]$Name) {
    $match = [regex]::Match($script:content, "(?m)^$Name\s*=([^\r\n]*)")
    return $match.Groups[1].Value.Trim().Trim('"', "'")
}
function Set-Default([string]$Name, [string]$Value) {
    if (Get-Setting $Name) { return }
    $line = "$Name=$Value"
    $pattern = "(?m)^$Name[ \t]*=[ \t]*(?=\r?$)"
    if ($script:content -match $pattern) {
        $script:content = $script:content -replace $pattern, $line
    } else {
        $script:content = $script:content.TrimEnd() + "`r`n$line`r`n"
    }
}
if (-not (Get-Setting 'POSTGRES_PASSWORD') -and (Get-Setting 'VETT_POSTGRES_DSN')) {
    throw 'Set POSTGRES_PASSWORD to the existing Vett database password before running setup.'
}
if (-not (Get-Setting 'POSTGRES_PASSWORD')) {
    $volume = docker volume ls --filter 'name=^vett_postgres-data$' --format '{{.Name}}'
    if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Vett PostgreSQL volume.' }
    if ($volume) { throw 'Restore the original Vett PostgreSQL password for the existing volume.' }
    Set-Default 'POSTGRES_PASSWORD' (New-Secret)
}
$escaped = [Uri]::EscapeDataString((Get-Setting 'POSTGRES_PASSWORD'))
Set-Default 'VETT_POSTGRES_DSN' "postgresql://vett:${escaped}@postgres:5432/vett"
Set-Default 'JWT_SECRET' (New-Secret)
Set-Default 'AGENTOPS_TOKEN' (New-Secret)
Set-Default 'AGENTOPS_OPERATOR_TOKEN' (New-Secret)
Set-Default 'REDIS_URL' 'redis://redis:6379/0'
[IO.File]::WriteAllText($path, $content.TrimStart() + "`r`n", [Text.UTF8Encoding]::new($false))
Write-Output 'Vett integration configuration is present in the ignored .env.'
