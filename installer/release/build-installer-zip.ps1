<#
.SYNOPSIS
    Packages a complete self-contained offline/online JRDU4311-OpenWrt-Installer-Windows.zip.
#>
param(
    [string]$CacheDir = "$env:TEMP\jrdu4311_installer_cache",
    [string]$OutZip = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$WinSrc = Join-Path $RepoRoot "installer\windows"
$FwSrc = Join-Path $RepoRoot "firmware\downloads"
if (-not $OutZip) {
    $OutZip = Join-Path $PSScriptRoot "JRDU4311-OpenWrt-Installer-Windows.zip"
}

$Meta = Get-Content (Join-Path $WinSrc "checksums\runtime-checksums.json") -Raw | ConvertFrom-Json
$Manifest = Get-Content (Join-Path $RepoRoot "firmware\manifest.json") -Raw | ConvertFrom-Json

New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null

function Ensure-VerifiedCached {
    param([string]$Url, [string]$Filename, [string]$ExpectedSha)
    $dst = Join-Path $CacheDir $Filename
    if ((Test-Path $dst) -and ((Get-FileHash $dst -Algorithm SHA256).Hash.ToLower() -eq $ExpectedSha.ToLower())) {
        return $dst
    }
    Write-Host "Downloading $Filename ..." -ForegroundColor Yellow
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $dst -UseBasicParsing -TimeoutSec 60
    $actual = (Get-FileHash $dst -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $ExpectedSha.ToLower()) {
        Remove-Item -Force $dst -ErrorAction SilentlyContinue
        throw "SHA-256 mismatch for $Filename ($actual != $ExpectedSha)"
    }
    return $dst
}

$PyZip = Ensure-VerifiedCached -Url $Meta.python_embed.url -Filename $Meta.python_embed.filename -ExpectedSha $Meta.python_embed.sha256
$WhlFile = Ensure-VerifiedCached -Url $Meta.pyserial.url -Filename $Meta.pyserial.filename -ExpectedSha $Meta.pyserial.sha256

$StageBase = Join-Path $CacheDir "stage"
$StageDir = Join-Path $StageBase "JRDU4311-OpenWrt-Installer-Windows"
if (Test-Path $StageBase) { Remove-Item -Recurse -Force $StageBase }
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

# Copy installer scripts & docs (exclude tests/, logs/, runtime/, vendor/ caches)
foreach ($item in @("START-HERE.bat", "install.ps1", "installer.py", "requirements.lock", "README.md", "checksums", "diagrams", "tools", "firmware")) {
    Copy-Item -Recurse -Force (Join-Path $WinSrc $item) (Join-Path $StageDir $item)
}

# Bundle verified firmware binaries
$StageFwDl = Join-Path $StageDir "firmware\downloads"
New-Item -ItemType Directory -Force -Path $StageFwDl | Out-Null
foreach ($e in $Manifest.files) {
    $srcBin = Join-Path $FwSrc $e.filename
    $dstBin = Join-Path $StageFwDl $e.filename
    Copy-Item -Force $srcBin $dstBin
    $actual = (Get-FileHash $dstBin -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $e.sha256.ToLower()) {
        throw "Firmware SHA-256 mismatch for $($e.filename)"
    }
}

# Bundle portable Python 3.12.8 embeddable
$StagePy = Join-Path $StageDir "runtime\portable-python"
New-Item -ItemType Directory -Force -Path $StagePy | Out-Null
Expand-Archive -Path $PyZip -DestinationPath $StagePy -Force
$pthPath = (Get-ChildItem -Path $StagePy -Filter "python*._pth")[0].FullName
[System.IO.File]::WriteAllLines($pthPath, @("python312.zip", ".", "..\..\vendor\pyserial", "..\..", "import site"), [System.Text.UTF8Encoding]::new($false))

# Bundle unpacked pure-Python pyserial 3.5
$StageSerial = Join-Path $StageDir "vendor\pyserial"
$WhlZip = Join-Path $CacheDir "pyserial.whl.zip"
Copy-Item -Force $WhlFile $WhlZip
New-Item -ItemType Directory -Force -Path $StageSerial | Out-Null
Expand-Archive -Path $WhlZip -DestinationPath $StageSerial -Force
Remove-Item -Force $WhlZip -ErrorAction SilentlyContinue

# Self-test the staged portable Python + pyserial + installer --help BEFORE zipping
$StagedPyExe = Join-Path $StagePy "python.exe"
& $StagedPyExe -c "import sys, serial, serial.tools.list_ports; print('PORTABLE_PY:', sys.version.split()[0], 'PYSERIAL:', serial.__version__)"
if ($LASTEXITCODE -ne 0) { throw "Staged portable Python + pyserial test failed!" }
& $StagedPyExe (Join-Path $StageDir "installer.py") --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Staged installer.py --help failed!" }

if (Test-Path $OutZip) { Remove-Item -Force $OutZip }
Compress-Archive -Path $StageDir -DestinationPath $OutZip -CompressionLevel Optimal
$ZipSha = (Get-FileHash $OutZip -Algorithm SHA256).Hash.ToLower()
$ZipSize = (Get-Item $OutZip).Length
Write-Host "BUILT ZIP: $OutZip ($ZipSize bytes, SHA256=$ZipSha)" -ForegroundColor Green
"$ZipSha  $(Split-Path $OutZip -Leaf)" | Set-Content -Path "$OutZip.sha256" -Encoding Ascii
