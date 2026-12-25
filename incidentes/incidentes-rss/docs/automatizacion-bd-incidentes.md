# Automatización de la BD de incidentes

## Estado de la instalación

El 21 de noviembre de 2026 se registraron y verificaron las tareas **ABD Incidentes RSS** y **ABD Incidentes Llenado** en Windows, bajo la cuenta `OPERADOR01\Operador_05`. La primera consulta automática arrancó y terminó con código `2` porque esa cuenta no tenía disponibles `OPENAI_API_KEY`, `RSS_API_KEY` y `RSS_API_SECRET`. La consulta en vivo sigue pendiente de esas credenciales.

El llenado programado espera que se definan los días y la hora de Lima en [automatizacion.toml](../config/automatizacion.toml). Al documentar la instalación, la lista de días estaba vacía. Las nueve pruebas automatizadas pasaron con fuentes simuladas y copias del Excel. El archivo original quedó intacto.

## Qué ocurre en cada tarea

| Tarea de Windows | Cuándo se ejecuta | Qué hace |
| --- | --- | --- |
| **ABD Incidentes RSS** | Ciclo continuo desde el inicio de sesión, con 5 minutos de descanso entre vueltas. | Consulta RSS.app, clasifica las publicaciones y guarda los incidentes y sus fuentes en SQLite. |
| **ABD Incidentes Llenado** | Comprueba la agenda cada 5 minutos. En un día habilitado, puede llenar desde la hora configurada. | Escribe los incidentes pendientes en Excel y confirma la subida. Al completar el llenado programado, lo da por realizado para ese día. |

El modo registrado funciona con la sesión de Windows abierta, incluso si la pantalla está bloqueada. Si la PC estuvo apagada a la hora del llenado y se inicia sesión más tarde el mismo día habilitado, la tarea puede ejecutarlo ese día. Los incidentes acumulados durante días sin llenado quedan para la siguiente fecha habilitada. Para ejecutar desde el arranque de Windows antes de iniciar sesión, el [script de registro](../registrar_tareas.ps1) admite el parámetro `-Credencial`.

## Consulta, coincidencias y actualizaciones

1. La consulta recoge publicaciones del paquete RSS.app configurado. La cobertura actual es Áncash, UBIGEO `02`, y las categorías son accidentes vehiculares, homicidios y protestas.
2. El clasificador extrae el tipo de incidente, la fecha del hecho, la ubicación y los detalles que ayudan a identificarlo. Cuando falta contexto, puede consultar el artículo original en los dominios configurados. Los casos sin fecha del hecho confirmada quedan para revisión. El uso de la fecha de publicación como respaldo está desactivado.
3. El sistema compara cada reporte con los incidentes existentes. Considera el tipo, la fecha, la ubicación y señales como el nombre de la víctima, la placa o la combinación de hora y lugar. Si la coincidencia es clara, asocia el enlace al mismo incidente. Si hay dudas sobre el vínculo, deja la publicación para revisión.
4. El ciclo de consulta busca cobertura adicional una vez por día de Lima para los incidentes incompletos durante siete días como máximo, contando el día en que quedaron **Pendientes de subir**. El registro se considera completo cuando tiene fecha del hecho, distrito y coordenadas exactas verificadas y la ubicación está libre de discrepancias. Dentro del plazo, el programa contrasta las noticias nuevas y vuelve a clasificar las notas conocidas si cambia su contenido. El seguimiento termina cuando se completa el registro, vence el plazo o se confirma la subida. Si aún está pendiente, el incidente espera la carga según la agenda. SQLite conserva los enlaces y las observaciones de las fuentes.
5. Las coordenadas se obtienen del punto exacto, de una referencia cercana o de un punto representativo de la jurisdicción confirmada, en ese orden. Si las fuentes vinculadas discrepan sobre el lugar puntual, el sistema usa el respaldo administrativo cuando está disponible y deja la discrepancia para revisión. Una noticia posterior a la exportación puede vincularse al registro existente como duplicado.

Por ejemplo, una nota informa de un homicidio en Casma y deja la avenida sin precisar. Si otro medio informa una avenida y el reporte coincide en el nombre completo de la víctima, la fecha y la zona, el sistema incorpora la avenida al mismo incidente pendiente. Dos titulares sobre homicidios en Casma aportan una ubicación común, pero hacen falta detalles identificadores para confirmar que describen el mismo hecho.

## Estados y llenado de Excel

| Estado | Significado |
| --- | --- |
| **Pendiente de subir** | El incidente pasó las validaciones, está guardado en SQLite y todavía admite datos de otras fuentes. |
| **Subido** | Se confirmó la escritura de su fila en Excel. |
| **En revisión** | Una publicación requiere evaluación por datos faltantes o una coincidencia dudosa. Una discrepancia puntual puede quedar en revisión mientras el incidente general permanece apto para exportar. |

La BD operativa es `data/incidentes.sqlite3`. El archivo de salida es [BD_Incidentes.xlsx](../../BD_Incidentes.xlsx), en la hoja `INCIDENTES` y la tabla `Tabla1`. Cada incidente se exporta en una sola fila. Cuando hay un lugar preciso respaldado por una fuente, se incluye en el título de la fila. El programa importa el histórico de Excel a SQLite para ayudar a detectar duplicados.

Si Excel mantiene bloqueado el archivo, las filas siguen pendientes y la tarea reintenta cada cinco minutos durante el día habilitado. Tras el primer llenado completado del día, los incidentes nuevos esperan al siguiente llenado. El libro guarda los identificadores exportados en una hoja de control oculta. Si ocurre un corte después de escribir el Excel, esos identificadores permiten confirmar la subida y evitar filas duplicadas.

## Configurar la agenda y las credenciales

En [automatizacion.toml](../config/automatizacion.toml), completa `[llenado]` con los días autorizados y la hora local de Lima en formato de 24 horas. Este ejemplo es ilustrativo.

```toml
[llenado]
dias = ["lunes", "miércoles", "viernes"]
hora = "08:30"
```

La agenda se lee en cada comprobación. Editar el TOML basta para cambiarla. La consulta requiere que `OPENAI_API_KEY`, `RSS_API_KEY` y `RSS_API_SECRET` estén disponibles como variables de entorno para la cuenta que ejecuta las tareas. Guarda los valores fuera del proyecto y verifica su disponibilidad desde esa cuenta.

## Operación y diagnóstico

Ejecuta estos comandos desde la carpeta `incidentes-rss`.

| Acción | Comando |
| --- | --- |
| Verificar la configuración local, el Excel y la presencia de credenciales | `.\.venv\Scripts\python.exe -m incidentes_rss --verificar` |
| Probar los servicios RSS y OpenAI sin guardar datos | `.\.venv\Scripts\python.exe -m incidentes_rss --verificar-conexion` |
| Ejecutar una consulta RSS | `.\.venv\Scripts\python.exe -m incidentes_rss --consultar` |
| Ver el conteo de incidentes pendientes y subidos | `.\.venv\Scripts\python.exe -m incidentes_rss --estado` |
| Ver publicaciones y discrepancias en revisión | `.\.venv\Scripts\python.exe -m incidentes_rss --revision` |
| Devolver a la cola una publicación en revisión o descartada | `.\.venv\Scripts\python.exe -m incidentes_rss --reprocesar "<enlace>"` |
| Comprobar y ejecutar el llenado si corresponde según la agenda | `.\.venv\Scripts\python.exe -m incidentes_rss --exportar-programado` |
| Solicitar el llenado de incidentes aprobados dentro de la agenda | `.\.venv\Scripts\python.exe -m incidentes_rss --solo-exportar` |
| Ejecutar las pruebas | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |

El Programador de tareas muestra el próximo inicio y el resultado de la última ejecución. Los archivos de diagnóstico son `logs/rss.log` y `logs/llenado.log`. El comando `--verificar` revisa la presencia de credenciales. Una consulta exitosa confirma el acceso a los servicios.

Para reinstalar las tareas, ejecuta `.\registrar_tareas.ps1` desde una sesión de PowerShell con permiso para registrarlas. Para activarlas antes del inicio de sesión, usa `.\registrar_tareas.ps1 -Credencial (Get-Credential)` con una cuenta que tenga acceso al proyecto, al Excel y a las variables de entorno.
