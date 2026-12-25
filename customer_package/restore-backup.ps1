param(
    [string]$BackupPath,
    [switch]$Confirmed
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'backup-common.ps1')
Set-Location $PSScriptRoot

if (-not (Test-Path -LiteralPath $script:AegisEnvFile)) {
    throw 'Aegis has not been installed; there is no database to restore.'
}
if (-not $BackupPath) {
    $BackupPath = Read-Host 'Full path to the encrypted Aegis backup'
}
$BackupDirectory = [System.IO.Path]::GetFullPath($script:AegisBackupDirectory)
$ResolvedBackupPath = (Resolve-Path -LiteralPath $BackupPath -ErrorAction Stop).Path
if (-not $ResolvedBackupPath.StartsWith($BackupDirectory + [System.IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
    [System.IO.Path]::GetExtension($ResolvedBackupPath) -ne '.aegisbackup') {
    throw 'Select an .aegisbackup file from customer-data\backups.'
}
if (-not $Confirmed) {
    $Confirmation = Read-Host 'This replaces the current database after creating a safety backup. Type RESTORE to continue'
    if ($Confirmation -cne 'RESTORE') {
        throw 'Restore was cancelled; the current database was not changed.'
    }
}
$Passphrase = Read-AegisPassphrase

$BackupId = [Guid]::NewGuid().ToString('N')
$StagedPath = "$script:AegisWorkDirectory/$BackupId.aegisbackup"
$RestoredPath = "$script:AegisWorkDirectory/$BackupId.dump"
$SafetyRestorePath = "$script:AegisWorkDirectory/$BackupId-safety.dump"
$WorkSetupCommand = "mkdir -p $script:AegisWorkDirectory && chown 70:70 $script:AegisWorkDirectory && chmod 700 $script:AegisWorkDirectory"
$ServicesStopped = $false
$SafetyBackup = $null
$RestoreError = $null

try {
    Invoke-AegisCompose -ComposeArguments @('up', '--detach', '--wait', 'postgres')
    Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $WorkSetupCommand)
    Invoke-AegisCompose -ComposeArguments @('cp', $ResolvedBackupPath, "postgres:$StagedPath")
    Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chown', '70:70', $StagedPath)
    Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chmod', '600', $StagedPath)

    Write-Output '[AEGIS_PROGRESS:25] Verifying and decrypting the selected backup'
    Invoke-AegisCompose -ComposeArguments @(
        'run', '--rm', '--no-deps', '-T', 'backup', 'decrypt', $StagedPath, $RestoredPath
    ) -StandardInput $Passphrase

    Write-Output '[AEGIS_PROGRESS:45] Creating a safety backup of the current database'
    New-AegisEncryptedBackup -Name 'before-restore' -Passphrase $Passphrase
    $SafetyBackup = Get-ChildItem -LiteralPath $script:AegisBackupDirectory -Filter '*.aegisbackup' -File |
        Where-Object { $_.Name -like 'aegis-before-restore-*' } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    if ($null -eq $SafetyBackup) {
        throw 'The pre-restore safety backup could not be located; the database was not changed.'
    }

    Write-Output '[AEGIS_PROGRESS:70] Stopping application services for database restore'
    Invoke-AegisCompose -ComposeArguments @('stop', 'backend', 'frontend', 'edge')
    $ServicesStopped = $true
    $RestoreCommand = "pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --username=`"`$POSTGRES_USER`" --dbname=`"`$POSTGRES_DB`" '$RestoredPath'"
    Write-Output '[AEGIS_PROGRESS:82] Restoring the selected database'
    Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $RestoreCommand)
    Write-Output '[AEGIS_PROGRESS:90] Applying migrations for this package version'
    Invoke-AegisCompose -ComposeArguments @('run', '--rm', '--no-deps', 'migrate')
}
catch {
    $RestoreError = $_
    if ($ServicesStopped -and $null -ne $SafetyBackup) {
        try {
            Write-Warning 'Restore failed; rolling the database back from the encrypted safety backup.'
            $SafetyStagedPath = "$script:AegisWorkDirectory/$BackupId-safety.aegisbackup"
            Invoke-AegisCompose -ComposeArguments @('cp', $SafetyBackup.FullName, "postgres:$SafetyStagedPath")
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chown', '70:70', $SafetyStagedPath)
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chmod', '600', $SafetyStagedPath)
            Invoke-AegisCompose -ComposeArguments @(
                'run', '--rm', '--no-deps', '-T', 'backup', 'decrypt', $SafetyStagedPath, $SafetyRestorePath
            ) -StandardInput $Passphrase
            $RollbackCommand = "pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --username=`"`$POSTGRES_USER`" --dbname=`"`$POSTGRES_DB`" '$SafetyRestorePath'"
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $RollbackCommand)
            Write-Warning "The pre-restore database was restored from $($SafetyBackup.FullName)."
        }
        catch {
            throw "Database restore failed, and automatic rollback also failed: $($_.Exception.Message). The encrypted safety backup is at $($SafetyBackup.FullName)."
        }
    }
}
finally {
    try {
        $CleanupCommand = "rm -f '$StagedPath' '$RestoredPath' '$SafetyRestorePath' '$StagedPath.partial' '$RestoredPath.partial' '$SafetyRestorePath.partial' '$script:AegisWorkDirectory/$BackupId-safety.aegisbackup'"
        Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $CleanupCommand)
    }
    catch {
        Write-Warning "Could not remove temporary restore data from the Docker volume: $($_.Exception.Message)"
    }
    if ($ServicesStopped) {
        Invoke-AegisCompose -ComposeArguments @('up', '--detach', '--wait', '--wait-timeout', '300')
    }
    $Passphrase = $null
}

if ($null -ne $RestoreError) {
    throw $RestoreError
}
Write-Output '[AEGIS_PROGRESS:100] Selected database backup restored'
Write-Output 'Aegis services have been restarted. Sign in using the credentials present in the restored backup.'
