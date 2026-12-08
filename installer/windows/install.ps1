<#
.SYNOPSIS
    Bootstraps portable Python 3.12, pyserial 3.5, and OpenSSH, then launches installer.py.
#>
param(
    [switch]$Install,
    [switch]$Resume,
    [switch]$VerifyOnly,
    [switch]$DryRun,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

# Support "--verify-only" style switches passed from batch files or CLI
$ForwardArgs = New-Object System.Collections.Generic.List[string]
$ResolvedMode = "--install"
if ($VerifyOnly) { $ResolvedMode = "--verify-only" }
elseif ($DryRun) { $ResolvedMode = "--dry-run" }
elseif ($Resume) { $ResolvedMode = "--resume" }
elseif ($Install) { $ResolvedMode = "--install" }

foreach ($a in $ExtraArgs) {
    switch ($a) {
        "--verify-only" { $ResolvedMode = "--verify-only" }
        "--dry-run"     { $ResolvedMode = "--dry-run" }
        "--resume"      { $ResolvedMode = "--resume" }
        "--install"     { $ResolvedMode = "--install" }
        default         { $ForwardArgs.Add($a) }
    }
}

Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "  JRDU4311 OpenWrt Bootstrap - Checking Portable Runtime & Tools" -ForegroundColor Cyan
Write-Host "========================================================================" -ForegroundColor Cyan

if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Host "[ERROR] A 64-bit version of Windows (x64) is required for the bundled portable Python runtime." -ForegroundColor Red
    exit 10
}

$ChecksumsFile = Join-Path $Root "checksums\runtime-checksums.json"
if (-not (Test-Path $ChecksumsFile)) {
    Write-Host "[ERROR] Missing checksum manifest: $ChecksumsFile" -ForegroundColor Red
    exit 11
}
$RuntimeMeta = Get-Content $ChecksumsFile -Raw | ConvertFrom-Json

$TempDir = Join-Path $Root "logs\tmp"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

function Get-VerifiedFile {
    param(
        [string]$Url,
        [string]$DestPath,
        [string]$ExpectedSha256,
        [string]$Label
    )
    $PartPath = "$DestPath.part"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Write-Host "  Downloading $Label (attempt $attempt/3)..." -ForegroundColor Yellow
            Invoke-WebRequest -Uri $Url -OutFile $PartPath -UseBasicParsing -TimeoutSec 60
            $actual = (Get-FileHash -Path $PartPath -Algorithm SHA256).Hash.ToLower()
            if ($actual -ne $ExpectedSha256.ToLower()) {
                Remove-Item -Force $PartPath -ErrorAction SilentlyContinue
                throw "SHA-256 mismatch for $Label! Expected $ExpectedSha256, got $actual"
            }
            Move-Item -Force $PartPath $DestPath
            Write-Host "  Verified $Label SHA-256 OK." -ForegroundColor Green
            return
        }
        catch {
            Write-Host "  Attempt $attempt failed: $($_.Exception.Message)" -ForegroundColor Red
            if ($attempt -eq 3) { throw }
            Start-Sleep -Seconds 2
        }
    }
}

function Write-EmbedPth {
    param([string]$PythonDir)
    $pthFiles = Get-ChildItem -Path $PythonDir -Filter "python*._pth" -ErrorAction SilentlyContinue
    if (-not $pthFiles) {
        $pthPath = Join-Path $PythonDir "python312._pth"
    } else {
        $pthPath = $pthFiles[0].FullName
    }
    $pthLines = @(
        "python312.zip",
        ".",
        "..\..\vendor\pyserial",
        "..\..",
        "import site"
    )
    [System.IO.File]::WriteAllLines($pthPath, $pthLines, [System.Text.UTF8Encoding]::new($false))
}

# 1. Portable Python 3.12.8
$PyDir = Join-Path $Root "runtime\portable-python"
$PyExe = Join-Path $PyDir "python.exe"
$PyOk = $false
if (Test-Path $PyExe) {
    try {
        & $PyExe -c "import sys; assert sys.version_info[:2] == (3, 12)" 2>$null
        if ($LASTEXITCODE -eq 0) { $PyOk = $true }
    } catch { $PyOk = $false }
}

if (-not $PyOk) {
    Write-Host "[Runtime] Portable Python not found or incomplete. Installing Python $($RuntimeMeta.python_embed.version)..." -ForegroundColor Yellow
    $PyZip = Join-Path $TempDir $RuntimeMeta.python_embed.filename
    Get-VerifiedFile -Url $RuntimeMeta.python_embed.url -DestPath $PyZip -ExpectedSha256 $RuntimeMeta.python_embed.sha256 -Label "Python $($RuntimeMeta.python_embed.version) Embed (x64)"
    if (Test-Path $PyDir) { Remove-Item -Recurse -Force $PyDir }
    New-Item -ItemType Directory -Force -Path $PyDir | Out-Null
    Expand-Archive -Path $PyZip -DestinationPath $PyDir -Force
    Remove-Item -Force $PyZip -ErrorAction SilentlyContinue
    Write-EmbedPth -PythonDir $PyDir
    & $PyExe -c "import sys; assert sys.version_info[:2] == (3, 12)"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Portable Python failed self-test after extraction." -ForegroundColor Red
        exit 12
    }
} else {
    # Ensure ._pth points cleanly to vendor\pyserial regardless of where folder was extracted
    Write-EmbedPth -PythonDir $PyDir
}
Write-Host "[OK] Portable Python ready: $PyExe" -ForegroundColor Green

# 2. Vendored pyserial 3.5
$PySerialDir = Join-Path $Root "vendor\pyserial"
$SerialOk = $false
try {
    & $PyExe -c "import serial, serial.tools.list_ports; assert hasattr(serial, 'Serial')" 2>$null
    if ($LASTEXITCODE -eq 0) { $SerialOk = $true }
} catch { $SerialOk = $false }

if (-not $SerialOk) {
    Write-Host "[Deps] Installing vendored pyserial $($RuntimeMeta.pyserial.version)..." -ForegroundColor Yellow
    $WhlPath = Join-Path $TempDir $RuntimeMeta.pyserial.filename
    Get-VerifiedFile -Url $RuntimeMeta.pyserial.url -DestPath $WhlPath -ExpectedSha256 $RuntimeMeta.pyserial.sha256 -Label "pyserial $($RuntimeMeta.pyserial.version)"
    $WhlZip = "$WhlPath.zip"
    Copy-Item -Force $WhlPath $WhlZip
    if (Test-Path $PySerialDir) { Remove-Item -Recurse -Force $PySerialDir }
    New-Item -ItemType Directory -Force -Path $PySerialDir | Out-Null
    Expand-Archive -Path $WhlZip -DestinationPath $PySerialDir -Force
    Remove-Item -Force $WhlPath, $WhlZip -ErrorAction SilentlyContinue
    & $PyExe -c "import serial, serial.tools.list_ports; assert hasattr(serial, 'Serial')"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Vendored pyserial failed import check." -ForegroundColor Red
        exit 13
    }
}
Write-Host "[OK] pyserial ready (isolated inside vendor\pyserial)" -ForegroundColor Green

# 3. OpenSSH Client (System32\OpenSSH -> PATH -> Win32-OpenSSH fallback)
function Find-OpenSsh {
    $sysDir = Join-Path $env:WINDIR "System32\OpenSSH"
    $candidates = @(
        @{ ssh = (Join-Path $sysDir "ssh.exe"); scp = (Join-Path $sysDir "scp.exe") },
        @{ ssh = (Join-Path $Root "vendor\openssh\ssh.exe"); scp = (Join-Path $Root "vendor\openssh\scp.exe") }
    )
    foreach ($c in $candidates) {
        if ((Test-Path $c.ssh) -and (Test-Path $c.scp)) { return $c }
    }
    $cmdSsh = Get-Command ssh.exe -ErrorAction SilentlyContinue
    $cmdScp = Get-Command scp.exe -ErrorAction SilentlyContinue
    if ($cmdSsh -and $cmdScp) {
        return @{ ssh = $cmdSsh.Source; scp = $cmdScp.Source }
    }
    return $null
}

$SshTools = Find-OpenSsh
if (-not $SshTools) {
    Write-Host "[Tools] Built-in Windows OpenSSH not found. Downloading official Win32-OpenSSH..." -ForegroundColor Yellow
    $SshZip = Join-Path $TempDir $RuntimeMeta.win32_openssh.filename
    Get-VerifiedFile -Url $RuntimeMeta.win32_openssh.url -DestPath $SshZip -ExpectedSha256 $RuntimeMeta.win32_openssh.sha256 -Label "Win32-OpenSSH"
    $SshExtDir = Join-Path $TempDir "openssh_extract"
    if (Test-Path $SshExtDir) { Remove-Item -Recurse -Force $SshExtDir }
    Expand-Archive -Path $SshZip -DestinationPath $SshExtDir -Force
    $Inner = Get-ChildItem -Path $SshExtDir -Directory | Select-Object -First 1
    $VendorSsh = Join-Path $Root "vendor\openssh"
    if (Test-Path $VendorSsh) { Remove-Item -Recurse -Force $VendorSsh }
    New-Item -ItemType Directory -Force -Path $VendorSsh | Out-Null
    Copy-Item -Force (Join-Path $Inner.FullName "*") $VendorSsh -Recurse
    Remove-Item -Recurse -Force $SshZip, $SshExtDir -ErrorAction SilentlyContinue
    $SshTools = Find-OpenSsh
    if (-not $SshTools) {
        Write-Host "[ERROR] Failed to configure OpenSSH client (ssh.exe / scp.exe)." -ForegroundColor Red
        exit 14
    }
}
Write-Host "[OK] OpenSSH client ready: $($SshTools.ssh)" -ForegroundColor Green

# 4. Launch Python 10-stage installer
$InstallerPy = Join-Path $Root "installer.py"
$AllArgs = @("-u", $InstallerPy, "--root", $Root, "--ssh-exe", $SshTools.ssh, "--scp-exe", $SshTools.scp, $ResolvedMode) + $ForwardArgs
& $PyExe @AllArgs
exit $LASTEXITCODE
