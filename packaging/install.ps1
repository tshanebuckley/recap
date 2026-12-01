# recap @VERSION@: offline installer for Windows. Started by "Install recap.exe" (packaging/installer.cs).
#   install.ps1 [folder]     default: %LOCALAPPDATA%\recap\@VERSION@
# Set RECAP_NO_ICON=1 to skip the desktop icon.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = if ($args.Count -gt 0) { $args[0] } else { Join-Path $env:LOCALAPPDATA 'recap\@VERSION@' }
Write-Host "Installing recap @VERSION@ into $target (a few minutes)..."
New-Item -ItemType Directory -Force -Path $target | Out-Null
# pixi-unpack reads the pack from disk (a self-extracting script this size does not fit in PowerShell)
& (Join-Path $here 'pixi-unpack.exe') (Join-Path $here 'recap-env.tar') -o $target -s cmd -q
if ($LASTEXITCODE) { throw "unpacking failed ($LASTEXITCODE)" }

# the pretrained StarDist model, so the first run needs no internet (kept if already there)
$keras = Join-Path $env:USERPROFILE '.keras\models'
if (Test-Path (Join-Path $keras 'StarDist2D\2D_versatile_fluo')) {
    Write-Host "StarDist model already in $keras (kept)"
} else {
    New-Item -ItemType Directory -Force -Path $keras | Out-Null
    Copy-Item -Recurse -Force (Join-Path $here 'stardist-models\StarDist2D') $keras
}

# the assistant's built-in model, if this bundle carries it (built with --with-ai-model)
$aiSrc = Join-Path $here 'ai-models'
if (Test-Path $aiSrc) {
    $aiDest = Join-Path $env:LOCALAPPDATA 'recap\ai-models'
    New-Item -ItemType Directory -Force -Path $aiDest | Out-Null
    Get-ChildItem $aiSrc -Filter *.gguf | ForEach-Object {
        if (Test-Path (Join-Path $aiDest $_.Name)) { Write-Host "AI model $($_.Name) already installed (kept)" }
        else { Write-Host "Copying the AI model (about 3 GB)..."; Copy-Item $_.FullName $aiDest }
    }
}

# ... or the release's parts of it (downloaded next to the bundle's zip, or put in this folder)
$aiPart = @($here, (Split-Path -Parent $here)) | ForEach-Object {
    Get-ChildItem $_ -Filter '*.gguf.part1of*' -File -ErrorAction SilentlyContinue
} | Select-Object -First 1

$launcher = Join-Path $target 'recap.bat'
@'
@echo off
rem recap launcher: activates the installed environment and runs recap.
setlocal
if exist "%~dp0activate.bat" (
    call "%~dp0activate.bat"
) else (
    set "PATH=%~dp0env;%~dp0env\Library\mingw-w64\bin;%~dp0env\Library\usr\bin;%~dp0env\Library\bin;%~dp0env\Scripts;%PATH%"
)
set "RECAP_LAUNCHER=%~f0"
"%~dp0env\python.exe" -m recap %*
'@ | Set-Content -Encoding ASCII $launcher
& $launcher --version
if ($aiPart) {
    if (& $launcher ai model status | Select-String '^file: [A-Za-z]:') { Write-Host "AI model already installed (kept)" }
    else {
        Write-Host "Installing the AI model from $($aiPart.DirectoryName) (about 3 GB)..."
        & $launcher ai model install $aiPart.FullName
        if ($LASTEXITCODE) { Write-Host "The AI model was not installed (see above); recap works without it." }
    }
}
Write-Host "Checking the assistant's built-in AI (a minute or two when the model is installed)..."
& $launcher ai model check
if ($LASTEXITCODE) { Write-Host "WARNING: the assistant's built-in AI does not work on this computer (see above)." }
if ($env:RECAP_NO_ICON -ne '1') { & $launcher desktop-icon }
Write-Host ""
Write-Host "Done. Open recap from its desktop icon, or run:  `"$launcher`" --help"
Write-Host "Fiji is not included: install it from https://fiji.sc, then run:  `"$launcher`" fiji set <Fiji folder>"
