param(
    [string]$AdminEmail,
    [string]$BackupName
)
$ErrorActionPreference = 'Stop'
$EnvFile = Join-Path $PSScriptRoot '.env.customer'

if (Test-Path -LiteralPath $EnvFile) {
    $BootstrapPending = @(Get-Content -LiteralPath $EnvFile | Where-Object {
        $_ -match '^AEGIS_BOOTSTRAP_ADMIN_(EMAIL|PASSWORD)=.+$'
    }).Count -gt 0
    if ($BootstrapPending) {
        Write-Output '[AEGIS_PROGRESS:5] Continuing incomplete first-time setup; no existing application database needs a backup'
    }
    else {
        Write-Output '[AEGIS_PROGRESS:5] Creating a safety backup before updating'
        & (Join-Path $PSScriptRoot 'backup.ps1') -BackupName $BackupName
    }
}

& (Join-Path $PSScriptRoot 'install.ps1') -AdminEmail $AdminEmail
