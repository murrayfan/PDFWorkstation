param (
    [string]$ExePath = "dist\PDFWorkstation.exe",
    
    # Mode 1: Use certificate thumbprint (for Domain or Local Machine certs)
    [string]$CertThumbprint = "",

    # Mode 2: Use external PFX certificate file (e.g. exported from another server)
    [string]$PfxPath = "",
    [string]$PfxPassword = "",

    # Mode 3: Fallback self-signed certificate settings
    [string]$PublisherName = "MyCompany Tools",
    [string]$Organization = "Internal Tools Team"
)

$ErrorActionPreference = "Stop"

# Scripts live in scripts/; resolve relative default paths against the repo root
$RepoRoot = Split-Path -Parent $PSScriptRoot
function Resolve-RepoPath([string]$p) {
    if ($p -and -not [System.IO.Path]::IsPathRooted($p) -and -not (Test-Path $p)) { return (Join-Path $RepoRoot $p) }
    return $p
}
$ExePath = Resolve-RepoPath $ExePath

if (-not (Test-Path $ExePath)) {
    if (Test-Path (Join-Path $RepoRoot "dist\ExcelSheetToPDF.exe")) {
        $ExePath = Join-Path $RepoRoot "dist\ExcelSheetToPDF.exe"
    } else {
        Write-Error "Target EXE not found: $ExePath"
        exit 1
    }
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Authenticode Code Signing Started for $ExePath..." -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$cert = $null

# Determine certificate source
if ($PfxPath -ne "") {
    Write-Host "[Source] Loading external PFX file: $PfxPath ..." -ForegroundColor Yellow
    if (-not (Test-Path $PfxPath)) {
        Write-Error "PFX file not found: $PfxPath"
        exit 1
    }
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2(
        $PfxPath,
        $PfxPassword,
        [System.Security.Cryptography.X509Certificates.X509KeyStorageFlags]::Exportable
    )
}
elseif ($CertThumbprint -ne "") {
    Write-Host "[Source] Locating certificate by Thumbprint: $CertThumbprint ..." -ForegroundColor Yellow
    $found = Get-Item "Cert:\CurrentUser\My\$CertThumbprint" -ErrorAction SilentlyContinue
    if ($null -eq $found) {
        $found = Get-Item "Cert:\LocalMachine\My\$CertThumbprint" -ErrorAction SilentlyContinue
    }
    if ($null -eq $found) {
        Write-Error "Certificate with thumbprint $CertThumbprint not found in Personal stores!"
        exit 1
    }
    $cert = $found
}
else {
    $fullSubject = "CN=" + $PublisherName + ", O=" + $Organization
    $existingCert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Where-Object { $_.Subject -like "*$PublisherName*" } | Select-Object -First 1

    if ($null -eq $existingCert) {
        Write-Host "[Source] Generating new Self-Signed Certificate ($fullSubject)..." -ForegroundColor Yellow
        $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $fullSubject -CertStoreLocation "Cert:\CurrentUser\My" -NotAfter (Get-Date).AddYears(5)
        Write-Host "   Done: New certificate created." -ForegroundColor Green
    } else {
        $cert = $existingCert
        Write-Host "[Source] Using existing certificate from CurrentUser store." -ForegroundColor Green
    }
}

Write-Host "Signing $ExePath with SHA-256 and DigiCert timestamp..." -ForegroundColor Yellow
$timestampUrl = "http://timestamp.digicert.com"

try {
    $sig = Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -TimestampServer $timestampUrl -HashAlgorithm "SHA256"
    Write-Host "   Done: Signed successfully with timestamp!" -ForegroundColor Green
} catch {
    Write-Warning "Timestamp server offline, signing offline..."
    $sig = Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -HashAlgorithm "SHA256"
    Write-Host "   Done: Signed successfully (offline)!" -ForegroundColor Green
}

$cerPath = Join-Path $RepoRoot "dist\PublisherCert.cer"
try {
    Export-Certificate -Cert $cert -FilePath $cerPath -Force | Out-Null
    Write-Host "Public certificate exported to: $cerPath" -ForegroundColor Green
} catch {
}

Write-Host ""
Write-Host "Signature Summary:" -ForegroundColor Cyan
Write-Host "  File:       $ExePath"
Write-Host "  Signer:     $($cert.Subject)"
Write-Host "  Issuer:     $($cert.Issuer)"
Write-Host "  Thumbprint: $($cert.Thumbprint)"
Write-Host "  Expires:    $($cert.NotAfter.ToString('yyyy-MM-dd'))"
Write-Host "==========================================================" -ForegroundColor Cyan
