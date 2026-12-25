param([string]$AdminEmail)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Project = 'aegis-customer'
$EnvFile = Join-Path $Root '.env.customer'
$DataDir = Join-Path $Root 'customer-data'
$TlsDir = Join-Path $DataDir 'tls'
$MediaDir = Join-Path $DataDir 'media'
$AdminFile = Join-Path $DataDir 'initial-admin.txt'
Set-Location $Root

function Invoke-AegisCompose {
    param([string[]]$ComposeArguments)
    $Arguments = @(
        'compose', '--progress', 'plain', '--project-name', $Project, '--env-file', $EnvFile,
        '-f', 'docker-compose.yml',
        '-f', 'deploy/compose.local.yml',
        '-f', 'deploy/compose.customer.yml'
    ) + $ComposeArguments
    $PreviousErrorActionPreference = $ErrorActionPreference
    $PreviousDatabaseUrl = $env:DATABASE_URL
    try {
        $ErrorActionPreference = 'Continue'
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
        & docker @Arguments 2>&1 | ForEach-Object { Write-Output $_ }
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
}

function Write-AegisProgress {
    param([int]$Percent, [string]$Message)
    Write-Output ("[AEGIS_PROGRESS:{0}] {1}" -f $Percent, $Message)
}

function New-AegisSecret {
    $Bytes = New-Object byte[] 32
    $Generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $Generator.GetBytes($Bytes)
        return ([BitConverter]::ToString($Bytes)).Replace('-', '').ToLowerInvariant()
    }
    finally {
        $Generator.Dispose()
        [Array]::Clear($Bytes, 0, $Bytes.Length)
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

Write-AegisProgress 5 'Checking Docker and required tools'
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Install and start Docker Desktop with the WSL2 backend, then rerun this installer.'
}
& docker compose version *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker Compose v2 is required.'
}
& docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker is not running. Start Docker Desktop and rerun this installer.'
}

New-Item -ItemType Directory -Force -Path $TlsDir, $MediaDir | Out-Null
Protect-AegisPath -Path $DataDir -Directory

if (-not (Test-Path -LiteralPath $EnvFile)) {
    Write-AegisProgress 10 'Preparing first-run configuration'
    $ExistingVolume = & docker volume ls --filter "name=${Project}_postgres_data" --format '{{.Name}}'
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not inspect Docker volumes.'
    }
    if ($ExistingVolume) {
        throw "Refusing to reuse database volume $ExistingVolume without its original credentials."
    }

    if (-not $AdminEmail) {
        $AdminEmail = Read-Host 'Initial administrator email'
    }
    if ($AdminEmail -notmatch '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$') {
        throw 'Enter a valid email address using standard characters.'
    }
    $PostgresPassword = New-AegisSecret
    $MigratorPassword = New-AegisSecret
    $AppPassword = New-AegisSecret
    $JwtSecret = New-AegisSecret
    $AdminPassword = New-AegisSecret
    $Environment = @(
        'POSTGRES_DB=aegis_db'
        'POSTGRES_USER=aegis_bootstrap'
        "POSTGRES_PASSWORD=$PostgresPassword"
        "AEGIS_MIGRATOR_PASSWORD=$MigratorPassword"
        "AEGIS_APP_PASSWORD=$AppPassword"
        "DATABASE_URL=postgresql+psycopg2://aegis_app:$AppPassword@postgres:5432/aegis_db"
        "MIGRATION_DATABASE_URL=postgresql+psycopg2://aegis_migrator:$MigratorPassword@postgres:5432/aegis_db"
        "JWT_SECRET_KEY=$JwtSecret"
        'CORS_ORIGINS=["https://aegis.localhost"]'
        'AEGIS_ALLOWED_HOSTS=["aegis.localhost","127.0.0.1"]'
        'NEXT_PUBLIC_API_URL=https://aegis.localhost'
        'AEGIS_LOCAL_TLS_DIR=./customer-data/tls'
        'AEGIS_PILOT_MEDIA_DIR=./customer-data/media'
        "AEGIS_BOOTSTRAP_ADMIN_EMAIL=$AdminEmail"
        "AEGIS_BOOTSTRAP_ADMIN_PASSWORD=$AdminPassword"
    )
    [System.IO.File]::WriteAllLines($EnvFile, $Environment, [System.Text.Encoding]::ASCII)
    Protect-AegisPath -Path $EnvFile
    @(
        "Administrator: $AdminEmail"
        "One-time password: $AdminPassword"
        'Change this password after the first sign-in, then delete this file.'
    ) | Set-Content -LiteralPath $AdminFile -Encoding ASCII
    Protect-AegisPath -Path $AdminFile
}

Write-AegisProgress 18 'Preparing local TLS certificate and protected data folders'
$Certificate = Join-Path $TlsDir 'pilot.crt'
$PrivateKey = Join-Path $TlsDir 'pilot.key'
if (-not (Test-Path -LiteralPath $Certificate) -and -not (Test-Path -LiteralPath $PrivateKey)) {
    $TlsPath = (Resolve-Path -LiteralPath $TlsDir).Path
    $CertificateScriptName = '.aegis-generate-tls-' + [Guid]::NewGuid().ToString('N') + '.sh'
    $CertificateScriptPath = Join-Path $TlsDir $CertificateScriptName
    $CertificateCommand = @'
set -eu
trap 'rm -f /tls/ca.key /tls/pilot.csr /tls/ca.srl' EXIT
for attempt in 1 2 3 4 5; do
    if apk add --no-cache openssl >/dev/null; then
        break
    fi
    if [ "$attempt" -eq 5 ]; then
        echo 'Unable to download OpenSSL after five attempts; check Docker DNS and network access.' >&2
        exit 1
    fi
    delay=$((attempt * 3))
    echo "OpenSSL download failed; retrying in ${delay}s ($attempt/5)." >&2
    sleep "$delay"
done
openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -keyout /tls/ca.key -out /tls/ca.crt -subj /CN=Aegis-Local-Localhost-CA -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign
openssl req -new -newkey rsa:3072 -nodes -keyout /tls/pilot.key -out /tls/pilot.csr -subj /CN=aegis.localhost -addext subjectAltName=DNS:aegis.localhost
openssl x509 -req -in /tls/pilot.csr -CA /tls/ca.crt -CAkey /tls/ca.key -CAcreateserial -out /tls/pilot.crt -days 365 -sha256 -copy_extensions copy
'@
    $CertificateCommand = $CertificateCommand -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText($CertificateScriptPath, $CertificateCommand, [System.Text.Encoding]::ASCII)
    $PreviousErrorActionPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & docker run --rm --mount "type=bind,source=$TlsPath,target=/tls" --entrypoint sh alpine:3.23 "/tls/$CertificateScriptName" 2>&1 | ForEach-Object { Write-Output $_ }
        $CertificateExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
        if (Test-Path -LiteralPath $CertificateScriptPath) {
            Remove-Item -LiteralPath $CertificateScriptPath -Force
        }
    }
    if ($CertificateExitCode -ne 0) {
        throw 'Could not generate the local TLS certificate. Check Docker DNS/network access and retry; setup credentials were preserved.'
    }
    Protect-AegisPath -Path $PrivateKey
}
elseif (-not (Test-Path -LiteralPath $Certificate) -or -not (Test-Path -LiteralPath $PrivateKey)) {
    throw 'TLS directory must contain both pilot.crt and pilot.key; refusing partial replacement.'
}

Write-AegisProgress 25 'Building Docker images, starting services, and applying database migrations'
Invoke-AegisCompose -ComposeArguments @('config', '--quiet')
Invoke-AegisCompose -ComposeArguments @('up', '--detach', '--build', '--wait', '--wait-timeout', '300')

$Environment = Get-Content -LiteralPath $EnvFile
$HasBootstrap = $false
for ($Index = 0; $Index -lt $Environment.Count; $Index++) {
    if ($Environment[$Index] -match '^AEGIS_BOOTSTRAP_ADMIN_(EMAIL|PASSWORD)=.+$') {
        $Environment[$Index] = ($Environment[$Index] -split '=', 2)[0] + '='
        $HasBootstrap = $true
    }
}
if ($HasBootstrap) {
    Write-AegisProgress 92 'Finishing administrator setup'
    [System.IO.File]::WriteAllLines($EnvFile, $Environment, [System.Text.Encoding]::ASCII)
    Protect-AegisPath -Path $EnvFile
    Invoke-AegisCompose -ComposeArguments @('up', '--detach', '--force-recreate', '--wait', '--wait-timeout', '180', 'backend')
}

Write-AegisProgress 100 'Installation or update completed'
Write-Output 'Aegis is running at https://aegis.localhost'
if (Test-Path -LiteralPath $AdminFile) {
    Write-Output "Initial login details: $AdminFile"
}
