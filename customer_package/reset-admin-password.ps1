#requires -Version 5.1
param([switch]$FromLauncher)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path -LiteralPath '.env.customer' -PathType Leaf)) {
    throw 'The Aegis installation file .env.customer was not found. Run this from the existing package folder.'
}

$HelperPath = Join-Path $PSScriptRoot 'reset-admin-password.py'
if (-not (Test-Path -LiteralPath $HelperPath -PathType Leaf)) {
    throw 'The password recovery helper was not found. Extract the latest package files into this installation folder.'
}
$Volume = $HelperPath + ':/tmp/aegis-reset-admin-password.py:ro'
$ComposeArguments = @(
    '--project-name', 'aegis-customer',
    '--env-file', '.env.customer',
    '-f', 'docker-compose.yml',
    '-f', 'deploy/compose.local.yml',
    '-f', 'deploy/compose.customer.yml'
)

function Invoke-AegisCompose {
    param([string[]]$Arguments, [string]$StandardInput)
    $PreviousErrorActionPreference = $ErrorActionPreference
    $PreviousDatabaseUrl = $env:DATABASE_URL
    try {
        $ErrorActionPreference = 'Continue'
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
        if ($null -ne $StandardInput) {
            $PreviousOutputEncoding = $OutputEncoding
            try {
                $OutputEncoding = New-Object System.Text.UTF8Encoding
                $StandardInput | & docker compose @ComposeArguments @Arguments
                $script:AegisComposeExitCode = $LASTEXITCODE
            }
            finally {
                $OutputEncoding = $PreviousOutputEncoding
            }
        }
        else {
            & docker compose @ComposeArguments @Arguments
            $script:AegisComposeExitCode = $LASTEXITCODE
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
}

$PreviousErrorActionPreference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    Write-Output 'Checking that the existing PostgreSQL database is available'
    Invoke-AegisCompose -Arguments @('up', '--detach', '--wait', '--wait-timeout', '180', 'postgres')
    $ComposeExitCode = $script:AegisComposeExitCode
}
finally {
    $ErrorActionPreference = $PreviousErrorActionPreference
}
if ($ComposeExitCode -ne 0) {
    throw "Could not start or verify PostgreSQL (Docker Compose exit code $ComposeExitCode). No database data was changed."
}

if ($FromLauncher) {
    $RecoveryPayload = [Console]::In.ReadLine()
    if ([string]::IsNullOrWhiteSpace($RecoveryPayload)) {
        throw 'The recovery form did not provide administrator details. No changes were made.'
    }
}

Write-Output 'The utility will change only the selected administrator password, and only if it still matches the known development default.'
if (-not $FromLauncher) {
    Write-Output 'Enter the new password at the secure prompt; it is not written to the command line or a file.'
}
$PreviousErrorActionPreference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    $RunArguments = @('run', '--rm', '--no-deps')
    $RunStandardInput = $null
    if ($FromLauncher) {
        $RunArguments += '-T'
        $RunStandardInput = $RecoveryPayload
    }
    $RunArguments += @('--volume', $Volume, '--entrypoint', 'python', 'backend', '/tmp/aegis-reset-admin-password.py')
    if ($FromLauncher) {
        $RunArguments += '--stdin-base64'
    }
    Invoke-AegisCompose -Arguments $RunArguments -StandardInput $RunStandardInput
    $ComposeExitCode = $script:AegisComposeExitCode
}
finally {
    $ErrorActionPreference = $PreviousErrorActionPreference
}
if ($ComposeExitCode -ne 0) {
    throw "Password recovery did not complete (Docker Compose exit code $ComposeExitCode). Review the messages above."
}
