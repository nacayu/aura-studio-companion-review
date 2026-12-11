param()

$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$repoRoot = Split-Path -Parent $PSScriptRoot
$uv = Get-Command uv -ErrorAction Stop
$nsisPath = $null
$nsisCommand = Get-Command makensis.exe -ErrorAction SilentlyContinue
if ($nsisCommand) {
    $nsisPath = $nsisCommand.Source
} else {
    $programFilesX86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $candidatePaths = @(
        (Join-Path $env:ProgramFiles 'NSIS\makensis.exe'),
        (Join-Path $programFilesX86 'NSIS\makensis.exe')
    )
    $nsisPath = $candidatePaths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $nsisPath) {
    throw 'NSIS was not found. Install it from https://nsis.sourceforge.io/Download'
}

$iconFile = Join-Path $repoRoot 'assets\aura-studio-companion.ico'
$iconPng = (Join-Path $repoRoot 'assets\aura-studio-companion.png') + ';assets'

Push-Location $repoRoot
try {
    $pyinstallerArgs = @(
        'run', '--python', '3.11', '--extra', 'build',
        'python', '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onefile', '--windowed',
        '--name', 'AuraStudioCompanionAI',
        '--icon', $iconFile,
        '--add-data', $iconPng,
        '--hidden-import', 'winsdk.windows.media.control',
        '--distpath', 'dist',
        '--workpath', 'build\pyinstaller',
        '--specpath', 'build\spec',
        'main.py'
    )
    & $uv.Source @pyinstallerArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    & $nsisPath '/V3' 'installer\aura-studio-companion.nsi'
    if ($LASTEXITCODE -ne 0) { throw 'NSIS compilation failed.' }

    $installer = Join-Path $repoRoot 'dist\AuraStudioCompanion-Setup-0.3.1-preview-x64.exe'
    if (-not (Test-Path -LiteralPath $installer)) { throw 'Expected installer was not produced.' }
    Write-Output ('Installer: ' + $installer)
    Write-Output ('Size: ' + [math]::Round((Get-Item -LiteralPath $installer).Length / 1MB, 1) + ' MiB')
} finally {
    Pop-Location
}
