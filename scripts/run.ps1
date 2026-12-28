<#
.SYNOPSIS
  Starts the IceDeck agent. Extra arguments go to the agent, for example: run.ps1 --open-pair
  If setup.ps1 was given -VenvDir, set the environment variable ICEDECK_VENV to the same folder.
#>
$ErrorActionPreference = 'Stop'
$venv = $env:ICEDECK_VENV
if (-not $venv) { $venv = Join-Path (Split-Path -Parent $PSScriptRoot) 'agent\.venv' }
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "IceDeck is not installed yet. Run scripts\setup.ps1 first (looked in $venv)."
}
& $python -P -m icedeck @args
exit $LASTEXITCODE
