$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
Write-Output '[AEGIS_PROGRESS:10] Starting Aegis services'
$PreviousErrorActionPreference = $ErrorActionPreference
$PreviousDatabaseUrl = $env:DATABASE_URL
try {
    $ErrorActionPreference = 'Continue'
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    & docker compose --progress plain --project-name aegis-customer --env-file .env.customer -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.customer.yml up --detach --wait 2>&1 | ForEach-Object { Write-Output $_ }
    $ComposeExitCode = $LASTEXITCODE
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
Write-Output '[AEGIS_PROGRESS:100] Aegis is ready'
Write-Output 'Aegis is running at https://aegis.localhost'
