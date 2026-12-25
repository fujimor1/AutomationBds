param([switch]$Quitar)
. (Join-Path $PSScriptRoot 'comun.ps1')
$acceso = Join-Path ([Environment]::GetFolderPath('Startup')) 'ABD Incidentes.lnk'
if ($Quitar) { Remove-Item $acceso -ErrorAction SilentlyContinue; Write-Host 'Ya no se enciende solo.'; return }
$atajo = (New-Object -ComObject WScript.Shell).CreateShortcut($acceso)
$atajo.TargetPath = Join-Path $raiz 'ENCENDER.bat'
$atajo.WorkingDirectory = $raiz
$atajo.WindowStyle = 7
$atajo.Save()
Write-Host 'Listo: se encendera al iniciar sesion en Windows.'
