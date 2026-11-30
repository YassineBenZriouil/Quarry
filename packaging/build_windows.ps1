<#
.SYNOPSIS
  Build Quarry for Windows: PyInstaller one-folder app + bundled Tesseract + Inno Setup installer.

.DESCRIPTION
  Output:
    dist\Quarry\                                   Quarry.exe, quarry-cli.exe, _internal\, tesseract\
    dist\Quarry-Windows-Setup.exe                 Inno Setup installer (fixed name: the website
                                                  links to releases/latest/download/<name>)

  Tesseract source (first match wins):
    1. -TesseractDir <folder containing tesseract.exe>
    2. an existing install in "C:\Program Files\Tesseract-OCR" (e.g. `choco install tesseract`)
    3. the UB-Mannheim installer from -TesseractInstallerUrl, installed silently into
       build\tesseract-stage (needs admin, as on GitHub runners)
  The folder is copied to dist\Quarry\tesseract\, where quarry.core.platform.find_tesseract()
  looks ("<exe dir>\tesseract\tesseract.exe", tessdata in "<exe dir>\tesseract\tessdata").

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Languages eng,osd,deu,fra
#>
[CmdletBinding()]
param(
  [string]$TesseractDir = "",
  [string]$TesseractInstallerUrl = "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe",
  [string[]]$Languages = @("eng", "osd"),
  [switch]$NoTesseract,
  [switch]$NoInstaller,
  [string]$Iscc = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

$Version = (Select-String -Path "src\quarry\__init__.py" -Pattern '^__version__ = "(.+)"').Matches[0].Groups[1].Value
$AppDir = Join-Path $Root "dist\Quarry"
Write-Host "==> Quarry $Version (Windows x64)"

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
  & $Exe @Arguments
  if ($LASTEXITCODE -ne 0) { throw "$Exe $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
}

# ---------------------------------------------------------------- PyInstaller
Invoke-Checked "uv" @("sync", "--locked", "--group", "build")
Write-Host "==> PyInstaller"
if (Test-Path $AppDir) { Remove-Item -Recurse -Force $AppDir }
if (Test-Path "build\quarry") { Remove-Item -Recurse -Force "build\quarry" }
Invoke-Checked "uv" @("run", "--group", "build", "pyinstaller", "--noconfirm", "--clean",
  "--distpath", "dist", "--workpath", "build\quarry", "packaging\quarry.spec")
foreach ($exe in @("Quarry.exe", "quarry-cli.exe")) {
  if (-not (Test-Path (Join-Path $AppDir $exe))) { throw "PyInstaller did not produce $exe" }
}

# ---------------------------------------------------------------- Tesseract
if (-not $NoTesseract) {
  Write-Host "==> Tesseract"
  $src = $null
  if ($TesseractDir) {
    $src = $TesseractDir
  } elseif (Test-Path "$env:ProgramFiles\Tesseract-OCR\tesseract.exe") {
    $src = "$env:ProgramFiles\Tesseract-OCR"
  } else {
    $stage = Join-Path $Root "build\tesseract-stage"
    if (-not (Test-Path "$stage\tesseract.exe")) {
      New-Item -ItemType Directory -Force -Path "build" | Out-Null
      $setup = Join-Path $Root "build\tesseract-setup.exe"
      Write-Host "    downloading $TesseractInstallerUrl"
      Invoke-WebRequest -Uri $TesseractInstallerUrl -OutFile $setup -UseBasicParsing
      # NSIS: /S = silent, /D=<dir> must be the last argument and unquoted.
      $p = Start-Process -FilePath $setup -ArgumentList @("/S", "/D=$stage") -Wait -PassThru
      if ($p.ExitCode -ne 0) { throw "Tesseract installer failed ($($p.ExitCode))" }
    }
    $src = $stage
  }
  if (-not (Test-Path (Join-Path $src "tesseract.exe"))) { throw "tesseract.exe not found in $src" }
  Write-Host "    from $src"

  $dest = Join-Path $AppDir "tesseract"
  New-Item -ItemType Directory -Force -Path $dest | Out-Null
  # Binaries + DLLs only (skip the vendor uninstaller, docs and training tools).
  Get-ChildItem -Path $src -File | Where-Object {
    ($_.Extension -in ".exe", ".dll") -and ($_.Name -notmatch '^(uninstall|winpath)') -and
    ($_.Name -notmatch '^(lstm|text2image|unicharset|combine_|classifier_|cntraining|mftraining|shapeclustering|ambiguous_words|dawg2wordlist|wordlist2dawg|merge_unicharsets|set_unicharset)')
  } | Copy-Item -Destination $dest
  $td = Join-Path $dest "tessdata"
  New-Item -ItemType Directory -Force -Path $td | Out-Null
  foreach ($lang in $Languages) {
    $f = Join-Path $src "tessdata\$lang.traineddata"
    if (Test-Path $f) { Copy-Item $f $td } else { Write-Warning "tessdata for '$lang' missing in $src" }
  }
  if (Test-Path (Join-Path $src "tessdata\configs")) {
    Copy-Item -Recurse (Join-Path $src "tessdata\configs") $td
  }
  & (Join-Path $dest "tesseract.exe") --version
  if ($LASTEXITCODE -ne 0) { throw "bundled tesseract.exe does not run" }
}

# ---------------------------------------------------------------- smoke test
Write-Host "==> Smoke test"
& (Join-Path $AppDir "quarry-cli.exe") --version
if ($LASTEXITCODE -ne 0) { throw "quarry-cli.exe --version failed" }
& (Join-Path $AppDir "quarry-cli.exe") doctor
if ($LASTEXITCODE -ne 0) { Write-Warning "quarry-cli doctor returned $LASTEXITCODE" }

# ---------------------------------------------------------------- code signing (placeholder)
# if ($env:WINDOWS_CERT_PFX) {
#   signtool sign /f $env:WINDOWS_CERT_PFX /p $env:WINDOWS_CERT_PASSWORD /fd sha256 `
#     /tr http://timestamp.digicert.com /td sha256 "$AppDir\Quarry.exe" "$AppDir\quarry-cli.exe"
# }

# ---------------------------------------------------------------- Inno Setup
if (-not $NoInstaller) {
  Write-Host "==> Inno Setup"
  if (-not $Iscc) {
    $cands = @(
      (Get-Command "iscc.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
      "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
      "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
      "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path $_) }
    if (-not $cands) { throw "ISCC.exe not found (choco install innosetup, or pass -Iscc)" }
    $Iscc = @($cands)[0]
  }
  Invoke-Checked $Iscc @("/Qp", "/DAppVersion=$Version", "/DAppSourceDir=$AppDir",
    "/DAppOutputDir=$(Join-Path $Root 'dist')", (Join-Path $Root "packaging\windows\quarry.iss"))
  $installer = Join-Path $Root "dist\Quarry-Windows-Setup.exe"
  if (-not (Test-Path $installer)) { throw "installer not produced: $installer" }
  "{0}  {1:N1} MB" -f $installer, ((Get-Item $installer).Length / 1MB) | Write-Host
}

$size = (Get-ChildItem -Recurse -File $AppDir | Measure-Object -Sum Length).Sum / 1MB
"{0}  {1:N1} MB" -f $AppDir, $size | Write-Host
Write-Host "==> Done"
