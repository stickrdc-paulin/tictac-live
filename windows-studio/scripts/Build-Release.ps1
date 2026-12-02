#Requires -Version 5.1
<#
.SYNOPSIS
  Build PyInstaller + installateur Inno Setup + signature Authenticode optionnelle.

.DESCRIPTION
  1. Synchronise version_info.txt depuis VERSION
  2. Build Tictac-Studio-Radio.exe (métadonnées FileVersion / ProductVersion)
  3. Signe dist\…exe si TICTAC_CODE_SIGN_* est défini, puis copie vers la racine
     (Lancer-TICTAC-Studio.bat préfère la copie racine)
  4. Compile l'installateur Inno Setup (version visible sur l'écran d'accueil)
  5. Signe le Setup si possible

  Prérequis Windows :
    - Python 3 + pip (requirements.txt)
    - PyInstaller
    - Inno Setup 6 (ISCC.exe) pour le Setup — sinon seul l'exe est produit
    - Windows SDK (signtool) uniquement si signature demandée
#>
[CmdletBinding()]
param(
    [switch]$SkipInstaller,
    [switch]$SkipSign
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

$version = & (Join-Path $PSScriptRoot 'Sync-VersionInfo.ps1') -Root $Root
Write-Host "[build] Tictac Studio Radio $version"

Write-Host '[build] pip install…'
python -m pip install -r requirements.txt -q
if ($LASTEXITCODE -ne 0) { Write-Error 'pip install a échoué' }

Write-Host '[build] PyInstaller…'
python -m PyInstaller --noconfirm Tictac-Studio-Radio.spec
if ($LASTEXITCODE -ne 0) { Write-Error 'PyInstaller a échoué' }

$exe = Join-Path $Root 'dist\Tictac-Studio-Radio.exe'
$exeRoot = Join-Path $Root 'Tictac-Studio-Radio.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    Write-Error "Exe introuvable : $exe"
}

# Signer dist avant la copie racine : Lancer-TICTAC-Studio.bat préfère
# windows-studio\Tictac-Studio-Radio.exe (sinon une copie non signée serait lancée).
if (-not $SkipSign) {
    & (Join-Path $PSScriptRoot 'Sign-Authenticode.ps1') $exe
}
Copy-Item -LiteralPath $exe -Destination $exeRoot -Force

if ($SkipInstaller) {
    Write-Host "[build] Terminé (exe seul) : $exe"
    exit 0
}

function Find-ISCC {
    if ($env:TICTAC_ISCC -and (Test-Path -LiteralPath $env:TICTAC_ISCC)) {
        return $env:TICTAC_ISCC
    }
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c) { return $c }
    }
    return $null
}

$iscc = Find-ISCC
if (-not $iscc) {
    Write-Warning 'Inno Setup 6 (ISCC.exe) introuvable — installateur non produit. Installez https://jrsoftware.org/isinfo.php ou définissez TICTAC_ISCC.'
    Write-Host "[build] Terminé (exe) : $exe"
    exit 0
}

$outDir = Join-Path $Root 'dist\installer'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$iss = Join-Path $Root 'installer\Tictac-Studio-Radio.iss'

Write-Host "[build] Inno Setup → version $version"
& $iscc "/DMyAppVersion=$version" $iss
if ($LASTEXITCODE -ne 0) { Write-Error 'ISCC a échoué' }

$setup = Join-Path $outDir "Tictac-Studio-Radio-Setup-$version.exe"
if (-not (Test-Path -LiteralPath $setup)) {
    Write-Error "Setup introuvable : $setup"
}

if (-not $SkipSign) {
    & (Join-Path $PSScriptRoot 'Sign-Authenticode.ps1') $setup
}

# Miroir téléchargements versionnés (noms stables pour releases / site)
$downloads = Join-Path (Split-Path -Parent $Root) 'downloads'
if (Test-Path -LiteralPath $downloads) {
    $setupName = "Tictac-Studio-Radio-Setup-$version.exe"
    $exeName = "Tictac-Studio-Radio-$version.exe"
    Copy-Item -LiteralPath $setup -Destination (Join-Path $downloads $setupName) -Force
    Copy-Item -LiteralPath $setup -Destination (Join-Path $downloads 'Tictac-Studio-Radio-Setup.exe') -Force
    Copy-Item -LiteralPath $exe -Destination (Join-Path $downloads $exeName) -Force
    Copy-Item -LiteralPath $exe -Destination (Join-Path $downloads 'Tictac-Studio-Radio.exe') -Force
    $indexPath = Join-Path $downloads 'index.json'
    if (Test-Path -LiteralPath $indexPath) {
        try {
            $idx = Get-Content -LiteralPath $indexPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($idx.windows_studio) {
                $idx.windows_studio.version = $version
                $idx.windows_studio.filename = $exeName
                # Binaires uniquement via GitHub Releases (jamais Verpex / tictachebdo.cd).
                $idx.windows_studio.download = "https://github.com/stickrdc-paulin/tictac-live/releases/latest/download/Tictac-Studio-Radio.exe"
                $idx.windows_studio.github_release = "https://github.com/stickrdc-paulin/tictac-live/releases/latest/download/$exeName"
                $idx.windows_studio.setup_github_release = "https://github.com/stickrdc-paulin/tictac-live/releases/latest/download/Tictac-Studio-Radio-Setup.exe"
                $idx.windows_studio.host = "github"
                $idx.windows_studio.update_note = "Source unique : GitHub Releases. Jamais Verpex / tictachebdo.cd / stickrdc.cd."
                ($idx | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $indexPath -Encoding UTF8
                Write-Host "[build] index.json windows_studio → $version / $exeName"
            }
        } catch {
            Write-Warning "index.json non mis à jour : $_"
        }
    }
}

Write-Host "[build] OK"
Write-Host "  App     : $exe"
Write-Host "  Setup   : $setup"
Write-Host "  Version : $version (visible sur l'accueil Inno + propriétés des fichiers)"
