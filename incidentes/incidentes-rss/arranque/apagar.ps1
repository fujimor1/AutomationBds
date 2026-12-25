. (Join-Path $PSScriptRoot 'comun.ps1')
$propios = Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'incidentes_rss') -or
    ($_.Name -eq 'powershell.exe' -and $_.CommandLine -match 'encender\.ps1') }
foreach ($p in $propios) { if ($p.ProcessId -ne $PID) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue } }
Write-Host 'Sistema apagado.'
