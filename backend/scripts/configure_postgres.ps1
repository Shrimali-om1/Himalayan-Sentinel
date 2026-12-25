<#
Enter the native database password privately. Only the ignored backend/.env
file is updated. Existing configured credentials are never overwritten.
#>
$ErrorActionPreference = 'Stop'
$envPath = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
$existing = if (Test-Path -LiteralPath $envPath) { [System.IO.File]::ReadAllText($envPath) } else { '' }
$unconfigured = 'DATABASE_URL=postgresql://sentinel_user@localhost:5432/himalayan_sentinel'
$lines = @($existing -split '\r?\n')
if ($existing -and $lines -notcontains $unconfigured) {
    throw 'backend/.env already has a different configuration. Edit it locally to preserve your settings.'
}
$secret = Read-Host 'Password for sentinel_user on localhost:5432' -AsSecureString
if ($secret.Length -eq 0) { throw 'A password is required.' }
$credential = [System.Net.NetworkCredential]::new('', $secret)
try {
    $encoded = [Uri]::EscapeDataString($credential.Password)
    $urlLine = "DATABASE_URL=postgresql://sentinel_user:${encoded}@localhost:5432/himalayan_sentinel"
    $configuration = if ($existing) {
        ($lines | ForEach-Object { if ($_ -eq $unconfigured) { $urlLine } else { $_ } }) -join "`n"
    } else {
        "$urlLine`nALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`nDEMO_MODE=true`n"
    }
    [System.IO.File]::WriteAllText($envPath, $configuration, [System.Text.UTF8Encoding]::new($false))
    Write-Host 'Configured private backend/.env. Run python scripts/check_local_integration.py next.'
} finally {
    $encoded = $null
    $configuration = $null
    $credential = $null
    $secret.Dispose()
}
