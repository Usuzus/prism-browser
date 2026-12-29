# Prizm Browser (Firefox/Gecko) — Zero-Compile Windows Packager
# Extracts a prebuilt Mozilla Firefox Windows x64 installer into a portable folder,
# applies Prizm policies, theme (userChrome.css), privacy user.js, and Prizm Shield (.xpi).
# The default is Firefox ESR so the bundled unsigned development XPI can be loaded.
#
# Usage (PowerShell):
#   .\package-prebuilt.ps1 -Download
#   .\package-prebuilt.ps1 -Download -Channel release -XpiPath "C:\path\signed.xpi"
#   .\package-prebuilt.ps1 -InstallerPath "C:\path\Firefox Setup.exe"
param(
    [switch]$Download,
    [string]$InstallerPath = "",
    [ValidateSet("esr", "release")]
    [string]$Channel = "esr",
    [string]$XpiPath = ""
)

$ErrorActionPreference = "Stop"
# Windows PowerShell 5.1 needs these assemblies loaded explicitly; pwsh on
# GitHub Actions also tolerates the loads.
Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.IO.Compression -ErrorAction SilentlyContinue
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$OutDir = Join-Path $ScriptDir "dist\PrizmBrowser"
$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("prism-ff-" + [System.Guid]::NewGuid().ToString("N"))
if (-not $XpiPath) {
    $XpiPath = Join-Path $RepoRoot "prism\firefox\prism-shield.xpi"
}

function Test-XpiSignature {
    param([string]$Path)

    try {
        $stream = [System.IO.File]::OpenRead($Path)
        try {
            $archive = [System.IO.Compression.ZipArchive]::new(
                $stream,
                [System.IO.Compression.ZipArchiveMode]::Read
            )
            try {
                foreach ($entry in $archive.Entries) {
                    $name = $entry.FullName.ToUpperInvariant()
                    if ($name.StartsWith("META-INF/") -and (
                        $name.EndsWith(".RSA") -or
                        $name.EndsWith(".DSA") -or
                        $name.EndsWith(".EC")
                    )) {
                        return $true
                    }
                }
            }
            finally {
                $archive.Dispose()
            }
        }
        finally {
            $stream.Dispose()
        }
    }
    catch {
        return $false
    }
    return $false
}

try {
    New-Item -ItemType Directory -Path $TempDir -Force | Out-Null

    if ($Download) {
        if ($InstallerPath) {
            throw "Use -Download or -InstallerPath, not both."
        }
        $InstallerPath = Join-Path $TempDir "FirefoxSetup.exe"
        $Product = if ($Channel -eq "esr") { "firefox-esr-latest-ssl" } else { "firefox-latest-ssl" }
        $Uri = "https://download.mozilla.org/?product=$Product&os=win64&lang=en-US"
        Write-Host "==> Downloading Firefox $Channel (Gecko) Windows x64..."
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            & curl.exe -fL --retry 3 --connect-timeout 20 --max-time 300 -o $InstallerPath $Uri
            if ($LASTEXITCODE -ne 0) {
                throw "Firefox download failed with curl.exe (exit code $LASTEXITCODE)."
            }
        }
        else {
            Invoke-WebRequest -Uri $Uri -OutFile $InstallerPath -UseBasicParsing -TimeoutSec 300
        }
    }

    if (-not $InstallerPath -or -not (Test-Path $InstallerPath)) {
        throw "Provide -Download or -InstallerPath pointing to a Firefox installer .exe"
    }
    if (-not (Test-Path $XpiPath)) {
        throw "Prizm Shield XPI not found: $XpiPath. Run 'python -m prism firefox --pack' first."
    }
    if ($Channel -eq "release" -and -not (Test-XpiSignature $XpiPath)) {
        throw "Stock Release/Beta Firefox requires a Mozilla-signed XPI. Use -Channel esr or provide an AMO-signed -XpiPath."
    }

    $SevenZipCommand = Get-Command 7z -ErrorAction SilentlyContinue
    $SevenZip = if ($null -ne $SevenZipCommand) { $SevenZipCommand.Path } else { $null }
    if (-not $SevenZip -and (Test-Path "C:\Program Files\7-Zip\7z.exe")) {
        $SevenZip = "C:\Program Files\7-Zip\7z.exe"
    }
    if (-not $SevenZip) {
        throw "7-Zip (7z.exe) is required to extract the portable Firefox core/ folder."
    }

    Write-Host "==> Extracting Gecko runtime with 7-Zip..."
    $ExtractDir = Join-Path $TempDir "extracted"
    & $SevenZip x $InstallerPath "-o$ExtractDir" -y | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "7-Zip could not extract the Firefox installer (exit code $LASTEXITCODE)."
    }

    $CoreDir = Join-Path $ExtractDir "core"
    if (-not (Test-Path $CoreDir)) {
        throw "Could not find core\ folder inside installer archive."
    }

    if (Test-Path $OutDir) { Remove-Item -Recurse -Force $OutDir }
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
    Get-ChildItem -Path $CoreDir -Force | Copy-Item -Recurse -Force -Destination $OutDir
    if (-not (Test-Path (Join-Path $OutDir "firefox.exe"))) {
        throw "The installer core/ folder did not contain firefox.exe."
    }

    $PrizmIcon = Join-Path $OutDir "prizm-browser-icon.png"
    python (Join-Path $RepoRoot "tools\create_prizm_icon.py") $PrizmIcon
    if ($LASTEXITCODE -ne 0) { throw "Could not generate the Prizm browser icon." }
    python (Join-Path $RepoRoot "tools\brand_firefox_bundle.py") $OutDir $PrizmIcon
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Prizm identity to the Firefox bundle." }

    Write-Host "==> Applying Prizm policies, theme, and Prizm Shield extension..."
    $DistExt = Join-Path $OutDir "distribution\extensions"
    $DefaultPref = Join-Path $OutDir "defaults\pref"
    $ProfChrome = Join-Path $OutDir "prism-profile\chrome"
    New-Item -ItemType Directory -Path $DistExt -Force | Out-Null
    New-Item -ItemType Directory -Path $DefaultPref -Force | Out-Null
    New-Item -ItemType Directory -Path $ProfChrome -Force | Out-Null

    Copy-Item -Force (Join-Path $ScriptDir "distribution\policies.json") (Join-Path $OutDir "distribution\policies.json")
    Copy-Item -Force $XpiPath (Join-Path $DistExt "prism-shield@prism-browser.local.xpi")

    $UserJsSource = Join-Path $RepoRoot "prism\firefox\user.js"
    $UserJsDest = Join-Path $OutDir "prism-profile\user.js"
    if ($Channel -eq "esr") {
        Copy-Item -Force $UserJsSource $UserJsDest
        # This default is also present before the first profile is created.
        # Stock Release/Beta builds do not honor it; that channel uses a signed XPI.
        $PrismPrefs = @'
pref("xpinstall.signatures.required", false);
pref("extensions.autoDisableScopes", 0);
'@
        Set-Content -Path (Join-Path $DefaultPref "prism.js") -Value $PrismPrefs -Encoding ASCII
    }
    else {
        # Do not leave an unsigned-extension override in a release profile.
        $ReleaseUserJs = Get-Content -Path $UserJsSource | Where-Object {
            $_ -notmatch 'xpinstall\.signatures\.required' -and
            $_ -notmatch 'extensions\.autoDisableScopes'
        }
        Set-Content -Path $UserJsDest -Value $ReleaseUserJs -Encoding ASCII
    }
    Copy-Item -Force (Join-Path $RepoRoot "prism\firefox\userChrome.css") (Join-Path $ProfChrome "userChrome.css")
    Copy-Item -Force (Join-Path $RepoRoot "prism\firefox\userContent.css") (Join-Path $ProfChrome "userContent.css")

    $LauncherBat = @'
@echo off
setlocal
set "HERE=%~dp0"
set "PROFILE=%USERPROFILE%\.prism-browser\prism-gecko-profile"
if not exist "%PROFILE%\chrome" mkdir "%PROFILE%\chrome"
copy /Y "%HERE%prism-profile\user.js" "%PROFILE%\user.js" >nul
copy /Y "%HERE%prism-profile\chrome\userChrome.css" "%PROFILE%\chrome\userChrome.css" >nul
copy /Y "%HERE%prism-profile\chrome\userContent.css" "%PROFILE%\chrome\userContent.css" >nul
start "" "%HERE%firefox.exe" -no-remote -profile "%PROFILE%" %*
'@
    Set-Content -Path (Join-Path $OutDir "launch-prizm.bat") -Value $LauncherBat -Encoding ASCII

    Write-Host "==> Done! Firefox $Channel bundle created with Prizm Shield."
    Write-Host "    Launch Prizm Browser with:"
    Write-Host "    $OutDir\launch-prizm.bat"
    if ($Channel -eq "release") {
        Write-Host "    Release channel: XPI signature metadata was detected; verify the AMO signature before distribution."
    }
    else {
        Write-Host "    ESR channel: unsigned development extensions are enabled for this Prizm profile."
    }
}
finally {
    if (Test-Path $TempDir) { Remove-Item -Recurse -Force $TempDir }
}
