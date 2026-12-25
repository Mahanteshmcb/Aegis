param([string]$BackupName)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'backup-common.ps1')
Set-Location $PSScriptRoot

if (-not (Test-Path -LiteralPath $script:AegisEnvFile)) {
    throw 'Aegis has not been installed; there is no customer database to back up.'
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker is not available. Start Docker Desktop and retry the backup.'
}
if (-not $BackupName) {
    $BackupName = Read-Host 'Backup name (for example, before-update)'
}
$Passphrase = Read-AegisPassphrase
try {
    New-AegisEncryptedBackup -Name $BackupName -Passphrase $Passphrase
}
finally {
    $Passphrase = $null
}
Write-Warning 'The backup password is not stored. Keep it separately; a forgotten password cannot be recovered.'
