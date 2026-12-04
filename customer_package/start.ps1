$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$PreviousErrorActionPreference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    $ComposeOutput = & docker compose --project-name aegis-customer --env-file .env.customer -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.customer.yml up --detach --wait 2>&1
    $ComposeExitCode = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $PreviousErrorActionPreference
}
if ($ComposeExitCode -ne 0) {
    $ComposeOutput | ForEach-Object { Write-Output $_ }
    throw "Docker Compose failed (exit code $ComposeExitCode)."
}
Write-Output 'Aegis is running at https://aegis.localhost'
