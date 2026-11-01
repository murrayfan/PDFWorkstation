param (
    [string]$ExePath = "dist\ExcelSheetToPDF.exe"
)

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Checking Authenticode Digital Signature..." -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

if (-not (Test-Path $ExePath)) {
    Write-Error "File not found: $ExePath"
    exit 1
}

$sig = Get-AuthenticodeSignature -FilePath $ExePath

Write-Host "Target File:      $ExePath"
Write-Host "Signature Status: $($sig.Status)"

if ($null -ne $sig.SignerCertificate) {
    Write-Host ""
    Write-Host "[Signer Certificate]" -ForegroundColor Green
    Write-Host "  Subject:     $($sig.SignerCertificate.Subject)"
    Write-Host "  Issuer:      $($sig.SignerCertificate.Issuer)"
    Write-Host "  Thumbprint:  $($sig.SignerCertificate.Thumbprint)"
    Write-Host "  Algorithm:   $($sig.SignerCertificate.SignatureAlgorithm.FriendlyName)"
    Write-Host "  Valid From:  $($sig.SignerCertificate.NotBefore.ToString('yyyy-MM-dd'))"
    Write-Host "  Valid Until: $($sig.SignerCertificate.NotAfter.ToString('yyyy-MM-dd'))"
} else {
    Write-Host "  No signature found on this file!" -ForegroundColor Red
}

if ($null -ne $sig.TimeStamperCertificate) {
    Write-Host ""
    Write-Host "[Timestamping Authority]" -ForegroundColor Green
    Write-Host "  TimeStamper: $($sig.TimeStamperCertificate.Subject)"
    Write-Host "  Expires:     $($sig.TimeStamperCertificate.NotAfter.ToString('yyyy-MM-dd'))"
}

Write-Host "==========================================================" -ForegroundColor Cyan
