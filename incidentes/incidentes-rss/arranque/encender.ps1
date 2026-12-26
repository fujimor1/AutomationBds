param([int]$Puerto = 8000, [int]$Segundos = 0, [switch]$SinNavegador)
. (Join-Path $PSScriptRoot 'comun.ps1')
if (-not (Test-Path $python)) { throw 'Primero ejecuta INSTALAR.bat' }
if (-not (Test-Path $archivoToken)) { throw 'Falta el token. Ejecuta INSTALAR.bat' }

$unico = New-Object System.Threading.Mutex($false, "ABD-Incidentes-$Puerto")
if (-not $unico.WaitOne(0)) { Write-Host 'El sistema ya esta encendido.'; exit 0 }

# No se usa ningun servicio de IA: ninguna clave de ese tipo llega a los procesos.
Get-ChildItem env: | Where-Object { $_.Name -match 'API_?(KEY|SECRET)' } | ForEach-Object { Remove-Item "env:$($_.Name)" }
$seguro = Get-Content $archivoToken | ConvertTo-SecureString
$env:ALERTAS_API_TOKEN = (New-Object System.Net.NetworkCredential('', $seguro)).Password
$env:PYTHONPATH = (Join-Path $proyecto 'src') + ';' + $raizFront

# Evita que el equipo se suspenda mientras esta ventana siga abierta (la pantalla si puede apagarse).
Add-Type -Namespace ABD -Name Energia -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint estado);'
[void][ABD.Energia]::SetThreadExecutionState([uint32]'0x80000001')

$logs = Join-Path $proyecto 'logs'
New-Item -ItemType Directory -Force $logs | Out-Null
function Start-Servicio($nombre, $argumentos) {
    Start-Process -FilePath $python -ArgumentList $argumentos -WorkingDirectory $proyecto -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $logs "$nombre.salida.log") -RedirectStandardError (Join-Path $logs "$nombre.errores.log")
}
$servicios = @{
    ciclo = @('-B', '-X', 'utf8', '-m', 'incidentes_rss', '--config', 'config/automatizacion.toml', '--continuo', '--log', 'logs/rss.log')
    panel = @('-B', '-X', 'utf8', '-m', 'uvicorn', 'front.app:app', '--host', '127.0.0.1', '--port', "$Puerto", '--no-access-log')
}
$procesos = @{}
try {
    foreach ($nombre in $servicios.Keys) { $procesos[$nombre] = Start-Servicio $nombre $servicios[$nombre] }
    Write-Host "Sistema ENCENDIDO. Panel: http://127.0.0.1:$Puerto" -ForegroundColor Green
    Write-Host 'Consulta el RSS y el API, procesa y espera 5 minutos. Para apagar, cierra esta ventana.'
    if (-not $SinNavegador) { Start-Sleep -Seconds 4; Start-Process "http://127.0.0.1:$Puerto" }
    $inicio = Get-Date
    $ultima = ''
    while ($Segundos -eq 0 -or ((Get-Date) - $inicio).TotalSeconds -lt $Segundos) {
        Start-Sleep -Seconds 10
        foreach ($nombre in @($servicios.Keys)) {
            if ($procesos[$nombre].HasExited) {
                Write-Host "$(Get-Date -Format 'dd/MM HH:mm') El servicio '$nombre' se detuvo; se reinicia. Detalle en logs\$nombre.errores.log" -ForegroundColor Yellow
                Start-Sleep -Seconds 20
                $procesos[$nombre] = Start-Servicio $nombre $servicios[$nombre]
            }
        }
        $registro = Join-Path $logs 'rss.log'
        if (Test-Path $registro) {
            $linea = Get-Content $registro -Tail 40 -Encoding UTF8 | Where-Object { $_ -match 'Fin del ciclo|ERROR|WARNING' } | Select-Object -Last 1
            if ($linea -and $linea -ne $ultima) { Write-Host $linea; $ultima = $linea }
        }
    }
} finally {
    foreach ($p in $procesos.Values) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } }
    [void][ABD.Energia]::SetThreadExecutionState([uint32]'0x80000000')
    $unico.ReleaseMutex()
}
