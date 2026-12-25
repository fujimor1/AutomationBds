param([switch]$CambiarToken)
. (Join-Path $PSScriptRoot 'comun.ps1')
if (-not (Test-Path $pythonBase)) { throw "No se encuentra $pythonBase. Copia la carpeta completa del paquete." }

if (-not $CambiarToken) {
    Write-Host '1/3 Creando el entorno de Python...'
    & $pythonBase -I -m venv --clear (Join-Path $proyecto '.venv-local')
    if ($LASTEXITCODE) { throw 'No se pudo crear el entorno.' }
    Write-Host '2/3 Instalando paquetes (sin internet)...'
    & $python -I -m pip install --quiet --no-index --find-links (Join-Path $raiz 'paquetes') `
        lxml fastapi jinja2 python-multipart uvicorn scikit-learn==1.9.1 joblib
    if ($LASTEXITCODE) { throw 'No se pudieron instalar los paquetes.' }
}

Write-Host '3/3 Token del API de alertas'
if ($env:ALERTAS_API_TOKEN) {
    $seguro = ConvertTo-SecureString $env:ALERTAS_API_TOKEN -AsPlainText -Force
} elseif ($CambiarToken -or -not (Test-Path $archivoToken)) {
    $seguro = Read-Host 'Pega el token (no se muestra) y presiona Enter' -AsSecureString
} else { $seguro = $null; Write-Host 'Se conserva el token ya guardado.' }
if ($seguro) {
    if ($seguro.Length -eq 0) { throw 'El token esta vacio.' }
    # Cifrado para este usuario de Windows en este equipo.
    ConvertFrom-SecureString $seguro | Set-Content -Path $archivoToken -Encoding ascii
}

Push-Location $proyecto
try {
    & $python -B -X utf8 -c "import sys; sys.path.insert(0,'src'); from pathlib import Path; from incidentes_rss.infraestructura.configuracion import Configuracion; from incidentes_rss.__main__ import crear_clasificador; c=Configuracion.cargar(Path('config/automatizacion.toml')); crear_clasificador(c); assert c.modelo=='local'; print('Clasificador local listo')"
    if ($LASTEXITCODE) { throw 'La comprobacion fallo.' }
} finally { Pop-Location }
Write-Host 'Instalacion terminada. Ahora ejecuta ENCENDER.bat' -ForegroundColor Green
