param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Trust', 'Remove')]
    [string]$Action,
    [string]$ExpectedSha256
)

$ErrorActionPreference = 'Stop'
$CertificatePath = Join-Path $PSScriptRoot 'customer-data\tls\ca.crt'
if (-not (Test-Path -LiteralPath $CertificatePath -PathType Leaf)) {
    throw 'The local Aegis CA certificate was not found.'
}

$Certificate = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new($CertificatePath)
$Hasher = [System.Security.Cryptography.SHA256]::Create()
$Store = [System.Security.Cryptography.X509Certificates.X509Store]::new(
    [System.Security.Cryptography.X509Certificates.StoreName]::Root,
    [System.Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser
)
try {
    if ($Certificate.Subject -ne 'CN=Aegis-Local-Localhost-CA' -or $Certificate.Issuer -ne $Certificate.Subject) {
        throw 'The certificate is not the expected self-signed Aegis local CA.'
    }
    $BasicConstraints = $Certificate.Extensions |
        Where-Object { $_.Oid.Value -eq '2.5.29.19' } |
        Select-Object -First 1
    if (-not $BasicConstraints -or -not ([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]$BasicConstraints).CertificateAuthority) {
        throw 'The Aegis certificate does not have CA signing constraints.'
    }
    $KeyUsage = $Certificate.Extensions |
        Where-Object { $_.Oid.Value -eq '2.5.29.15' } |
        Select-Object -First 1
    if (-not $KeyUsage -or
        (([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]$KeyUsage).KeyUsages -band
            [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign) -eq 0) {
        throw 'The Aegis certificate is not allowed to sign certificates.'
    }
    if ([DateTime]::UtcNow -lt $Certificate.NotBefore.ToUniversalTime() -or
        [DateTime]::UtcNow -gt $Certificate.NotAfter.ToUniversalTime()) {
        throw 'The Aegis CA certificate is not currently valid.'
    }

    $Fingerprint = [BitConverter]::ToString($Hasher.ComputeHash($Certificate.RawData)).Replace('-', '')
    if ([string]::IsNullOrWhiteSpace($ExpectedSha256)) {
        Write-Output "Certificate SHA-256 fingerprint: $Fingerprint"
        $ExpectedSha256 = Read-Host "Type the fingerprint to confirm $Action"
    }
    if ($ExpectedSha256 -notmatch '^[A-Fa-f0-9]{64}$') {
        throw 'The confirmation must be a 64-character SHA-256 fingerprint.'
    }
    if (-not [string]::Equals($Fingerprint, $ExpectedSha256, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The CA fingerprint changed after confirmation. Review it again before trusting this certificate.'
    }

    $Store.Open([System.Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
    $Matches = @($Store.Certificates | Where-Object {
        [string]::Equals($_.Thumbprint, $Certificate.Thumbprint, [StringComparison]::OrdinalIgnoreCase)
    })

    if ($Action -eq 'Trust') {
        if ($Matches.Count -eq 0) {
            $Store.Add($Certificate)
            Write-Output '[AEGIS_PROGRESS:100] Aegis CA trusted for this Windows user'
        }
        else {
            Write-Output 'This Aegis CA is already trusted for this Windows user.'
        }
        Write-Output 'Restart the browser to use the updated certificate trust.'
    }
    elseif ($Matches.Count -eq 0) {
        Write-Output 'This Aegis CA is not currently trusted for this Windows user.'
    }
    else {
        foreach ($Match in $Matches) {
            $Store.Remove($Match)
        }
        Write-Output '[AEGIS_PROGRESS:100] Aegis CA trust removed for this Windows user'
    }
}
finally {
    if ($Store) {
        $Store.Close()
        $Store.Dispose()
    }
    $Hasher.Dispose()
    $Certificate.Dispose()
}
