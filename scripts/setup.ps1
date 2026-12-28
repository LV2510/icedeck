<#
.SYNOPSIS
  Installs IceDeck: a Python environment for the agent and, when npm is present, the web app.
.PARAMETER VenvDir
  Where to create the Python environment. Default: agent\.venv
.PARAMETER SkipWeb
  Do not build the web app.
#>
param(
    [string]$VenvDir,
    [switch]$SkipWeb
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$agent = Join-Path $repo 'agent'
$web = Join-Path $repo 'web'
if (-not $VenvDir) { $VenvDir = Join-Path $agent '.venv' }
$VenvDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($VenvDir)
$python = Join-Path $VenvDir 'Scripts\python.exe'

function Invoke-Checked([string]$What, [string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

# Windows limits paths to 260 characters unless long paths are turned on, and pip needs about 140.
$long = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem').LongPathsEnabled
if ($long -ne 1 -and $VenvDir.Length -gt 120) {
    throw "The folder '$VenvDir' is too deep for Windows. Move IceDeck to a shorter path such as C:\icedeck, or pass -VenvDir with a short folder."
}

if (-not (Test-Path -LiteralPath $python)) {
    $launcher = $null
    foreach ($try in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $try[0] -ErrorAction SilentlyContinue)) { continue }
        $rest = @($try | Select-Object -Skip 1)
        & $try[0] @rest -c 'import sys; sys.exit(sys.version_info < (3, 12))'
        if ($LASTEXITCODE -eq 0) { $launcher = $try; break }
    }
    if (-not $launcher) { throw 'Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/ and run this again.' }
    Write-Host 'Creating the Python environment...'
    $rest = @($launcher | Select-Object -Skip 1)
    Invoke-Checked 'Creating the Python environment' $launcher[0] ($rest + @('-m', 'venv', $VenvDir))
}
Write-Host 'Installing the agent...'
Invoke-Checked 'Installing the agent' $python @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '-e', $agent)

if ($SkipWeb) {
    Write-Host 'Skipping the web app.'
} elseif (-not (Test-Path -LiteralPath (Join-Path $web 'package.json'))) {
    Write-Warning 'web\package.json is missing, so the web app was not built.'
} elseif (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    Write-Warning 'npm was not found, so the web app was not built. Install Node.js and run this again.'
} else {
    Write-Host 'Building the web app...'
    Push-Location -LiteralPath $web
    try {
        Invoke-Checked 'npm ci' 'npm.cmd' @('ci')
        Invoke-Checked 'npm run build' 'npm.cmd' @('run', 'build')
    } finally {
        Pop-Location
    }
}
Write-Host 'Done. Start IceDeck with scripts\run.ps1'
