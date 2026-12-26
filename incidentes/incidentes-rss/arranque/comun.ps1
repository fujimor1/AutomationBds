$ErrorActionPreference = 'Stop'
$proyecto = Split-Path -Parent $PSScriptRoot
$raiz = Split-Path -Parent $proyecto
$pythonBase = Join-Path $raiz 'python\python.exe'
$python = Join-Path $proyecto '.venv-local\Scripts\python.exe'
$archivoToken = Join-Path $proyecto 'data\token_api.dat'
# Carpeta que contiene front\: la del proyecto completo o, en el paquete para otra PC, la misma raiz.
$raizFront = @((Split-Path -Parent $raiz), $raiz) | Where-Object { $_ -and (Test-Path (Join-Path $_ 'front\app.py')) } | Select-Object -First 1
