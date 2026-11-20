param (
    [string]$CertPath = "dist\PublisherCert.cer"
)

$ErrorActionPreference = "Stop"

# Scripts live in scripts/; resolve relative default paths against the repo root
$RepoRoot = Split-Path -Parent $PSScriptRoot
function Resolve-RepoPath([string]$p) {
    if ($p -and -not [System.IO.Path]::IsPathRooted($p) -and -not (Test-Path $p)) { return (Join-Path $RepoRoot $p) }
    return $p
}
$CertPath = Resolve-RepoPath $CertPath

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Installing Certificate to Trusted Store..." -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

if (-not (Test-Path $CertPath)) {
    Write-Error "Certificate file not found: $CertPath"
    exit 1
}

$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($CertPath)

# 1. Import to CurrentUser\TrustedPublisher
$pubStore = New-Object System.Security.Cryptography.X509Certificates.X509Store "TrustedPublisher", "CurrentUser"
$pubStore.Open("ReadWrite")
$pubStore.Add($cert)
$pubStore.Close()
Write-Host " [1/2] Imported to CurrentUser\TrustedPublisher successfully." -ForegroundColor Green

Write-Host " [2/2] To install into Root CA without popup, import via certmgr.msc or certutil." -ForegroundColor Yellow

Write-Host ""
Write-Host "Certificate Details:" -ForegroundColor Cyan
Write-Host "Subject:    $($cert.Subject)"
Write-Host "Thumbprint: $($cert.Thumbprint)"
Write-Host "Expires:    $($cert.NotAfter.ToString('yyyy-MM-dd'))"
Write-Host "==========================================================" -ForegroundColor Cyan
