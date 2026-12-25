$ErrorActionPreference = 'Stop'
$proyecto = Split-Path -Parent $PSScriptRoot
$raiz = Split-Path -Parent $proyecto
$pythonBase = Join-Path $raiz 'python\python.exe'
$python = Join-Path $proyecto '.venv-local\Scripts\python.exe'
$archivoToken = Join-Path $proyecto 'data\token_api.dat'
