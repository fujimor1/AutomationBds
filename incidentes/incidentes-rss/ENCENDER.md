# Encender el sistema

En una PC nueva se usa el paquete que genera `herramientas/empaquetar.py`:
`INSTALAR.bat` la primera vez y `ENCENDER.bat` para dejarlo funcionando. Ver
`arranque/LEEME_PRIMERO.txt`.

- Fuentes: feed público de RSS.app y API de alertas; vuelta cada 5 minutos.
- Clasificador propio (`[modelo] nombre = "local"`). No usa servicios de IA.
- Panel: <http://127.0.0.1:8000>. El Excel se llena con el botón, tras confirmar.
- Registro: `logs/rss.log`.
- Reentrenar con lo decidido en el panel: `herramientas/entrenar_clasificador.py`.
- La búsqueda termina en la fecha `[busqueda] hasta`.

`FLUJO_SISTEMA.md` y los scripts `registrar_*.ps1` describen la versión anterior.
