param([ValidateRange(1, 65535)][int]$Puerto = 8080, [switch]$Detener)

$ErrorActionPreference = 'Stop'
$proyecto = Join-Path $PSScriptRoot 'incidentes-rss'
$logs = Join-Path $proyecto 'logs'
$nombre = 'ABD-' + $proyecto.ToLowerInvariant().Replace('\', '_').Replace(':', '_')
$nombreEvento = "$nombre-detener"

if ($Detener) {
    $evento = $null
    if ([System.Threading.EventWaitHandle]::TryOpenExisting($nombreEvento, [ref]$evento)) {
        try { [void]$evento.Set() } finally { $evento.Dispose() }
    }
    return
}

. (Join-Path $proyecto 'arranque\comun.ps1')
# El interprete del paquete permite supervisar el PID real de cada servicio.
$dependencias = Join-Path $proyecto '.venv-local\Lib\site-packages'
if (-not (Test-Path (Join-Path $dependencias 'uvicorn'))) {
    throw 'Faltan los paquetes de Python. Ejecuta INSTALAR.bat.'
}
$env:PYTHONPATH = (Join-Path $proyecto 'src') + ';' + $raizFront + ';' + $dependencias
$env:PYTHONNOUSERSITE = '1'
Get-ChildItem Env: | Where-Object { $_.Name -match 'API_?(KEY|SECRET)' } |
    ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" }

New-Item -ItemType Directory -Force -Path $logs | Out-Null
function Escribir-Registro([string]$Mensaje) {
    Add-Content -LiteralPath (Join-Path $logs 'supervisor.log') -Encoding UTF8 -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Mensaje"
}

$mutex = [System.Threading.Mutex]::new($false, "$nombre-supervisor")
$evento = $null
$adquirido = $false
$procesos = @{}
try {
    try { $adquirido = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $adquirido = $true }
    if (-not $adquirido) { return }

    $evento = [System.Threading.EventWaitHandle]::new($false, 'ManualReset', $nombreEvento)
    if (Test-Path -LiteralPath $archivoToken) {
        try {
            $seguro = Get-Content -LiteralPath $archivoToken | ConvertTo-SecureString
            $env:ALERTAS_API_TOKEN = [System.Net.NetworkCredential]::new('', $seguro).Password
        } catch {
            Escribir-Registro 'No se pudo leer el token guardado del API de alertas.'
        }
    }
    if (-not $env:ALERTAS_API_TOKEN) {
        Escribir-Registro 'API de alertas sin token. El panel y el ciclo RSS pueden iniciarse.'
    }

    Add-Type -Namespace ABD -Name Energia -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint estado);'
    [void][ABD.Energia]::SetThreadExecutionState([uint32]0x80000001L)

    $servicios = @{
        ciclo = @('-B', '-X', 'utf8', '-m', 'incidentes_rss', '--config', 'config/automatizacion.toml', '--continuo', '--log', 'logs/rss.log')
        panel = @('-B', '-X', 'utf8', '-m', 'uvicorn', 'front.app:app', '--host', '127.0.0.1', '--port', "$Puerto", '--no-access-log')
    }
    Escribir-Registro "Supervisor iniciado (PID $PID). Panel en el puerto $Puerto."
    do {
        foreach ($servicio in $servicios.Keys) {
            $proceso = $procesos[$servicio]
            if ($proceso -and -not $proceso.HasExited) { continue }
            if ($proceso) {
                Escribir-Registro "$servicio finalizo con codigo $($proceso.ExitCode). Reiniciando."
                $proceso.Dispose()
                $procesos.Remove($servicio)
            }
            try {
                $opciones = @{
                    FilePath = $pythonBase
                    ArgumentList = $servicios[$servicio]
                    WorkingDirectory = $proyecto
                    WindowStyle = 'Hidden'
                    PassThru = $true
                    RedirectStandardOutput = Join-Path $logs "$servicio.supervisor.salida.log"
                    RedirectStandardError = Join-Path $logs "$servicio.supervisor.errores.log"
                }
                $procesos[$servicio] = Start-Process @opciones
                Escribir-Registro "$servicio iniciado (PID $($procesos[$servicio].Id))."
            } catch {
                Escribir-Registro "No se pudo iniciar $($servicio): $($_.Exception.Message)"
            }
        }
    } while (-not $evento.WaitOne(5000))
} finally {
    foreach ($proceso in $procesos.Values) {
        if (-not $proceso.HasExited) { Stop-Process -InputObject $proceso -ErrorAction SilentlyContinue }
        $proceso.Dispose()
    }
    if ($evento) {
        $evento.Dispose()
        if ('ABD.Energia' -as [type]) { [void][ABD.Energia]::SetThreadExecutionState([uint32]0x80000000L) }
        Escribir-Registro 'Supervisor detenido.'
    }
    if ($adquirido) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
