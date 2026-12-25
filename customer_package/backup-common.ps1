$script:AegisRoot = $PSScriptRoot
$script:AegisProject = 'aegis-customer'
$script:AegisEnvFile = Join-Path $script:AegisRoot '.env.customer'
$script:AegisBackupDirectory = Join-Path $script:AegisRoot 'customer-data\backups'
$script:AegisWorkDirectory = '/tmp/aegis-backup-work'

function Invoke-AegisCompose {
    param([string[]]$ComposeArguments, [string]$StandardInput)
    $Arguments = @(
        'compose', '--progress', 'plain', '--project-name', $script:AegisProject,
        '--env-file', $script:AegisEnvFile,
        '-f', 'docker-compose.yml',
        '-f', 'deploy/compose.local.yml',
        '-f', 'deploy/compose.customer.yml'
    ) + $ComposeArguments
    $PreviousErrorActionPreference = $ErrorActionPreference
    $PreviousDatabaseUrl = $env:DATABASE_URL
    try {
        $ErrorActionPreference = 'Continue'
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
        if ($null -ne $StandardInput) {
            $PreviousOutputEncoding = $OutputEncoding
            try {
                $OutputEncoding = New-Object System.Text.UTF8Encoding
                $StandardInput | & docker @Arguments 2>&1 | ForEach-Object { Write-Output $_ }
                $ComposeExitCode = $LASTEXITCODE
            }
            finally {
                $OutputEncoding = $PreviousOutputEncoding
            }
        }
        else {
            & docker @Arguments 2>&1 | ForEach-Object { Write-Output $_ }
            $ComposeExitCode = $LASTEXITCODE
        }
    }
    finally {
        if ($null -ne $PreviousDatabaseUrl) {
            $env:DATABASE_URL = $PreviousDatabaseUrl
        }
        else {
            Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
        }
        $ErrorActionPreference = $PreviousErrorActionPreference
    }
    if ($ComposeExitCode -ne 0) {
        throw "Docker Compose failed (exit code $ComposeExitCode)."
    }
}

function Protect-AegisPath {
    param([string]$Path, [switch]$Directory)
    $Identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    if ($Directory) {
        & icacls.exe $Path /inheritance:r /grant:r "${Identity}:(OI)(CI)F" | Out-Null
    }
    else {
        & icacls.exe $Path /inheritance:r /grant:r "${Identity}:F" | Out-Null
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Could not restrict permissions on $Path."
    }
}

function ConvertFrom-AegisSecureString {
    param([System.Security.SecureString]$Value)
    $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer)
    }
}

function Read-AegisPassphrase {
    if ([Console]::IsInputRedirected) {
        $Value = [Console]::In.ReadLine()
        if ($null -eq $Value) {
            throw 'No backup password was received.'
        }
    }
    else {
        $First = Read-Host 'Backup password (at least 16 characters)' -AsSecureString
        $Second = Read-Host 'Confirm backup password' -AsSecureString
        $Value = ConvertFrom-AegisSecureString $First
        $Confirmation = ConvertFrom-AegisSecureString $Second
        if ($Value -cne $Confirmation) {
            throw 'The backup passwords did not match.'
        }
    }

    $ByteCount = [System.Text.Encoding]::UTF8.GetByteCount($Value)
    if ($ByteCount -lt 16 -or $ByteCount -gt 1024) {
        throw 'Use a backup password between 16 and 1024 UTF-8 bytes.'
    }
    return $Value
}

function Get-AegisBackupName {
    param([string]$Name)
    $SafeName = ($Name.Trim() -replace '[^A-Za-z0-9._@ -]', '-' -replace '\s+', '-').Trim([char[]]@('.', '-', ' '))
    if (-not $SafeName) {
        throw 'Enter a backup name containing letters or numbers.'
    }
    if ($SafeName.Length -gt 48) {
        $SafeName = $SafeName.Substring(0, 48).TrimEnd([char[]]@('.', '-', ' '))
    }
    return $SafeName
}

function Convert-AegisLegacyBackups {
    param([string]$Passphrase)
    $LegacyBackups = @(Get-ChildItem -LiteralPath $script:AegisBackupDirectory -Filter 'aegis-db-*.dump' -File)
    foreach ($LegacyBackup in $LegacyBackups) {
        if ($LegacyBackup.Name -notmatch '^aegis-db-\d{8}-\d{6}-[a-f0-9]{32}\.dump$') {
            Write-Warning "Legacy plaintext backup has an unrecognized name and was left untouched: $($LegacyBackup.Name)"
            continue
        }

        $EncryptedName = $LegacyBackup.Name -replace '\.dump$', '.aegisbackup'
        $EncryptedPath = Join-Path $script:AegisBackupDirectory $EncryptedName
        $LegacyId = [Guid]::NewGuid().ToString('N')
        $LegacySourcePath = "$script:AegisWorkDirectory/$LegacyId.dump"
        $LegacyEncryptedPath = "$script:AegisWorkDirectory/$LegacyId.aegisbackup"
        try {
            if (Test-Path -LiteralPath $EncryptedPath) {
                Remove-Item -LiteralPath $EncryptedPath -Force
            }
            Invoke-AegisCompose -ComposeArguments @('cp', $LegacyBackup.FullName, "postgres:$LegacySourcePath")
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chown', '70:70', $LegacySourcePath)
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'chmod', '600', $LegacySourcePath)
            Invoke-AegisCompose -ComposeArguments @(
                'run', '--rm', '--no-deps', '-T', 'backup', 'encrypt', $LegacySourcePath, $LegacyEncryptedPath
            ) -StandardInput $Passphrase
            Invoke-AegisCompose -ComposeArguments @('cp', "postgres:$LegacyEncryptedPath", $EncryptedPath)
            $Encrypted = Get-Item -LiteralPath $EncryptedPath
            if ($Encrypted.Length -le 52) {
                throw 'The converted encrypted backup is empty or incomplete.'
            }
            Protect-AegisPath -Path $EncryptedPath
            [System.IO.File]::SetLastWriteTimeUtc($EncryptedPath, $LegacyBackup.LastWriteTimeUtc)
            Remove-Item -LiteralPath $LegacyBackup.FullName -Force
            Write-Output "Encrypted legacy backup: $EncryptedName"
        }
        catch {
            Write-Warning "Legacy plaintext backup was not converted and remains in place: $($LegacyBackup.Name). $($_.Exception.Message)"
        }
        finally {
            try {
                Invoke-AegisCompose -ComposeArguments @(
                    'exec', '-T', 'postgres', 'sh', '-c',
                    "rm -f '$LegacySourcePath' '$LegacyEncryptedPath' '$LegacyEncryptedPath.partial'"
                )
            }
            catch {
                Write-Warning "Could not remove temporary legacy-backup data from the Docker volume: $($_.Exception.Message)"
            }
        }
    }
}

function New-AegisEncryptedBackup {
    param([string]$Name, [string]$Passphrase)
    $SafeName = Get-AegisBackupName $Name
    New-Item -ItemType Directory -Force -Path $script:AegisBackupDirectory | Out-Null
    Protect-AegisPath -Path (Join-Path $script:AegisRoot 'customer-data') -Directory
    Protect-AegisPath -Path $script:AegisBackupDirectory -Directory

    $BackupId = [Guid]::NewGuid().ToString('N')
    $Timestamp = (Get-Date).ToUniversalTime().ToString('yyyyMMdd-HHmmss')
    $BackupPath = Join-Path $script:AegisBackupDirectory ("aegis-{0}-{1}-{2}.aegisbackup" -f $SafeName, $Timestamp, $BackupId)
    $RawPath = "$script:AegisWorkDirectory/$BackupId.dump"
    $EncryptedPath = "$script:AegisWorkDirectory/$BackupId.aegisbackup"
    $BackupCompleted = $false

    try {
        Write-Output '[AEGIS_PROGRESS:10] Preparing encrypted database backup'
        Invoke-AegisCompose -ComposeArguments @('build', 'backup')
        Invoke-AegisCompose -ComposeArguments @('up', '--detach', '--wait', 'postgres')

        Write-Output '[AEGIS_PROGRESS:40] Creating a consistent PostgreSQL snapshot'
        $DumpCommand = "mkdir -p $script:AegisWorkDirectory && chown 70:70 $script:AegisWorkDirectory && chmod 700 $script:AegisWorkDirectory && umask 077 && pg_dump --no-password --format=custom --no-owner --no-acl --username=`"`$POSTGRES_USER`" `"`$POSTGRES_DB`" > '$RawPath' && chown 70:70 '$RawPath' && chmod 600 '$RawPath'"
        Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $DumpCommand)

        Write-Output '[AEGIS_PROGRESS:65] Encrypting backup with AES-256-GCM'
        Invoke-AegisCompose -ComposeArguments @(
            'run', '--rm', '--no-deps', '-T', 'backup', 'encrypt', $RawPath, $EncryptedPath
        ) -StandardInput $Passphrase

        Write-Output '[AEGIS_PROGRESS:85] Saving encrypted backup'
        Invoke-AegisCompose -ComposeArguments @('cp', "postgres:$EncryptedPath", $BackupPath)
        $Backup = Get-Item -LiteralPath $BackupPath
        if ($Backup.Length -le 52) {
            throw 'The encrypted database backup is empty or incomplete.'
        }
        Protect-AegisPath -Path $BackupPath
        $BackupCompleted = $true

        Convert-AegisLegacyBackups -Passphrase $Passphrase
        $Backups = @(Get-ChildItem -LiteralPath $script:AegisBackupDirectory -Filter '*.aegisbackup' -File |
            Sort-Object LastWriteTimeUtc -Descending)
        foreach ($OldBackup in ($Backups | Select-Object -Skip 3)) {
            Remove-Item -LiteralPath $OldBackup.FullName -Force
            Write-Output "Removed backup beyond the three-backup retention limit: $($OldBackup.Name)"
        }
    }
    catch {
        if (-not $BackupCompleted -and (Test-Path -LiteralPath $BackupPath)) {
            Remove-Item -LiteralPath $BackupPath -Force
        }
        throw
    }
    finally {
        $CleanupCommand = "rm -f '$RawPath' '$EncryptedPath' '$RawPath.partial' '$EncryptedPath.partial'"
        try {
            Invoke-AegisCompose -ComposeArguments @('exec', '-T', 'postgres', 'sh', '-c', $CleanupCommand)
        }
        catch {
            Write-Warning "Could not remove temporary backup data from the Docker volume: $($_.Exception.Message)"
        }
    }

    Write-Output '[AEGIS_PROGRESS:100] Encrypted database backup completed'
    Write-Output "Backup saved to $BackupPath"
}
