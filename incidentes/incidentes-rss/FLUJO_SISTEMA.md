# Flujo General del Sistema — incidentes-rss

**Última actualización:** 30 de noviembre de 2026

Registra accidentes vehiculares de Áncash a partir del RSS y los deja listos para
revisión y carga a Excel. Para ponerlo en marcha, ver [ENCENDER.md](ENCENDER.md).

---

## Diagrama de flujo

```
┌───────────────────────────────────────────────────────────────┐
│                         incidentes-rss                         │
│       RSS.app + modelo local + Dedup + Revisión + Excel       │
└───────────────────────────────────────────────────────────────┘

        INICIO (python -m incidentes_rss --continuo)
                              │
                              ▼
   ┌──────────────────────────────────────────────────┐
   │ Nueva vuelta: relee config/automatizacion.toml    │◄──────────┐
   └──────────────────────────┬───────────────────────┘           │
                              ▼                                   │
   ¿Hoy está dentro de [busqueda] desde/hasta? ── NO ──► espera ──┤
                              │ SÍ                                │
                              ▼                                   │
   ┌──────────────────────────────────────────────────┐           │
   │ Lee cada bundle y feed (RSS.app)                  │           │
   │ Guarda lo nuevo o cambiado en SQLite              │           │
   └──────────────────────────┬───────────────────────┘           │
                              ▼                                   │
   ┌──────────────────────────────────────────────────┐           │
   │ Por cada publicación pendiente (ver abajo)        │           │
   └──────────────────────────┬───────────────────────┘           │
                              ▼                                   │
   Completa coordenadas (solo casos con datos nuevos)             │
                              │                                   │
                              ▼                                   │
   Espera 5 minutos ([ciclo] espera_minutos) ─────────────────────┘
```

Los 5 minutos cuentan desde que termina la vuelta. Si una vuelta falla, se anota
en el log y se intenta de nuevo después de la espera.

---

## Qué pasa con cada publicación

```
Publicación pendiente
   │
   ├─ Fecha de publicación fuera de la ventana ──► descartado   (sin IA)
   ├─ Su incidente ya cerró el seguimiento ──────► vinculado o descartado (sin IA)
   ├─ Sin texto ─────────────────────────────────► revisión     (sin IA)
   ▼
CLASIFICADOR (modelo local)
   │
   ├─ ¿Dudosa, o falta departamento o fecha, o ubicación solo general?
   │     └─ Si el medio está en dominios_original: abre la página,
   │        y si hay texto nuevo vuelve a clasificar (segunda llamada)
   │
   ├─ "descartar" ───────────────────────────────► descartado
   ├─ "revisar" ─────────────────────────────────► revisión
   ▼ "incluir"
Comprobaciones
   ├─ La cita del hecho figura en el texto
   ├─ Hay cita de ubicación (o la hereda del incidente vinculado)
   ├─ Zona: fuera de Áncash ─► descartado · sin confirmar ─► revisión
   ├─ Fecha: posterior a la publicación ─► revisión
   │         fuera de la ventana ─► descartado
   │         ausente ─► usa la de publicación, marcada como respaldo
   ▼
DEDUPLICACIÓN
   ├─ Mismo accidente ───────► vincular y completar
   ├─ Dudoso o varios ───────► revisión (posible duplicado)
   └─ Nuevo ─► buscar coordenadas ─► REGISTRADO
```

La búsqueda web de seguimiento está **en pausa** (`[seguimiento] modelo = ""`).

---

## Cuándo se usa la IA

| Uso | Cuándo ocurre |
|---|---|
| Clasificar | Cada publicación que pasa los filtros sin IA |
| Segunda clasificación | Al ampliar con la página original |
| Reclasificar | Si cambian las palabras del título o del texto, o la fecha |
| Elegir un punto | Si hay de 2 a 8 lugares posibles (`selector_modelo = true`) |
| Agente de revisión | Solo cuando una persona lo pide en el panel o por comando |

El modelo y `store: false` valen para todos. La IA nunca genera coordenadas.

### Control del consumo

- Las coordenadas se buscan una vez por cada conjunto de datos del caso. Si no
  se obtuvo ningún punto, hasta 3 veces. Un dato nuevo o un cambio en el catálogo
  local permiten buscar de nuevo.
- Una respuesta rechazada de la IA pasa a revisión; no se reintenta en las
  vueltas siguientes.
- Las páginas originales se abren al procesar una noticia a la que le faltan
  datos; no se repasan en cada vuelta.
- Los cambios de espacios, mayúsculas, tildes o puntuación en el RSS se ignoran.

---

## Duplicados (accidentes)

Primero, un mismo enlace (normalizado, sin parámetros de rastreo) es una sola
publicación. Después se compara con los incidentes existentes sin usar IA:

| Resultado | Condición |
|---|---|
| Distinto | Fecha diferente (se tolera 1 día si es fecha de respaldo) o zona incompatible |
| Mismo | Coincide la placa, o la hora junto con el lugar o el kilómetro |
| Dudoso | Comparte algún detalle, el título se parece, o es el mismo distrito y día |

---

## Seguimiento y completado

Un incidente admite datos nuevos mientras cumpla todo esto:

- No se ha subido al Excel y no está descartado.
- No pasaron **7 días** desde que empezó su seguimiento.
- Le falta algo: fecha del hecho, distrito, sitio, coordenada exacta, o tiene la
  ubicación en discusión.

Las noticias posteriores del RSS completan lo que falta. Una ubicación más precisa
reemplaza a la general. Las contradicciones quedan para revisión.

---

## Coordenadas

Orden de búsqueda; se detiene en el primer resultado:

1. Coordenadas publicadas en la noticia
2. Ruta y kilómetro
3. Lugar del catálogo local (`data/referencias.csv`)
4. Intersección de vías (requiere OpenStreetMap, hoy desactivado)
5. Lugar, referencia, extremos del tramo y centro poblado
6. Calle urbana
7. Punto de la jurisdicción

El IGN se consulta en internet (`consultar_ign = true`). Detalle en
[docs/geocodificacion](docs/geocodificacion/como-funciona.md).

---

## Estados

| Publicación | Significado |
|---|---|
| `pendiente` | Falta procesarla |
| `registrado` | Creó un incidente |
| `vinculado` | Se sumó a un incidente existente |
| `revision` | Necesita una persona |
| `descartado` | No corresponde |
| `historico` | Importada del Excel |

| Incidente | Significado |
|---|---|
| `pendiente` | Esperando revisión |
| `requiere_correccion` | Pendiente y con la fecha por confirmar |
| `aprobado` | Listo para el llenado |
| `subido` | Escrito en el Excel |

Un cambio de datos en un incidente aprobado lo devuelve a `pendiente`.

---

## Revisión y llenado del Excel

- **Panel:** <http://127.0.0.1:8000>. Sin credenciales solo admite acceso local.
  Para acceso remoto se definen `INCIDENTES_WEB_USUARIO` e
  `INCIDENTES_WEB_CLAVE`.
- Una persona corrige, aprueba o descarta.
- **El ciclo no escribe en el Excel.** El llenado es otra tarea
  (`--exportar-programado`): solo incidentes aprobados, en los `dias` y `hora` de
  `[llenado]`, y con `fecha_autorizada` igual a la fecha del día.
- Destino: `../BD_Incidentes.xlsx`, hoja `INCIDENTES`, tabla `Tabla1`.

---

## Seguridad

| Servicio | Credencial |
|---|---|
| RSS.app | `RSS_API_KEY` y `RSS_API_SECRET` |
| OpenAI | `OPENAI_API_KEY` |

Se leen de variables de entorno; no van en el TOML ni en SQLite.
`registrar_segundo_plano.ps1` las guarda cifradas en
`C:\ProgramData\ABD-Incidentes`.

Solo se abren páginas `https` de los medios en `rss.dominios_original`. Facebook
no está incluido.

---

## Persistencia

SQLite local: `data/incidentes.sqlite3` (modo WAL).

| Tabla | Contenido |
|---|---|
| `publicaciones` | Cada enlace, su texto, estado y respuesta de la IA |
| `incidentes` | Los accidentes registrados |
| `observaciones` | Datos aportados por cada fuente |
| `textos_originales` | Texto obtenido de las páginas |
| `historial_revision`, `sugerencias_revision` | Trabajo de revisión |
| `ciclos_rss`, `actividad_noticias` | Bitácora de vueltas y cambios |
| `estado_local` | Marcas internas |

Un archivo `.lock` impide que dos procesos usen la base a la vez. El ciclo la
libera mientras descansa.

---

## Manejo de errores

| Situación | Qué hace el sistema |
|---|---|
| Límite de uso (429), error 5xx, red o espera agotada | Hasta 3 intentos; luego aplaza la publicación |
| Publicación aplazada | Reintenta con esperas de 2 a 60 minutos; al octavo fallo pasa a revisión |
| Otro rechazo del servicio (por ejemplo, clave inválida) | Detiene la clasificación de esa vuelta |
| Respuesta inválida de la IA | El clasificador reintenta una vez; luego pasa a revisión |
| Falla un bundle | Lo anota y sigue con las demás fuentes |
| Página original no disponible | Sigue con el texto del RSS |
| Base ocupada | Espera a la siguiente vuelta |

Una publicación no se pierde si la IA falla: queda pendiente.

---

## Monitoreo y logs

Con las tareas de Windows se escribe en `logs/rss.log`. A mano, en la ventana.

```
INFO Inicio del ciclo RSS
INFO Consumo OpenAI modelo=... entrada=... cache=... salida=... busquedas=0
INFO Publicación procesada: descartado
WARNING Clasificación pendiente: Servicio temporalmente indisponible (HTTP 429)
INFO Fin del ciclo RSS (completo)
INFO Esperando 5 minutos antes del siguiente ciclo
```

(Ejemplo ilustrativo del formato.)

Revisar a diario:

- **Gasto:** sumar las líneas `Consumo OpenAI` y compararlas con el panel de
  OpenAI, filtrado por clave.
- Avisos de `Clasificación pendiente` y su causa.
- Cuántos casos quedan en revisión.

---

## Checklist antes de producción

- [ ] Fecha `hasta` de `[busqueda]` vigente (hoy: `2026-12-03`)
- [ ] Entorno `.venv` creado en el equipo
- [ ] Las tres claves configuradas
- [ ] `--verificar` sin errores
- [ ] Calidad del modelo local evaluada
- [ ] Un día de prueba con el gasto revisado
- [ ] Una sola forma de registro de tareas

---

## Problemas comunes

| Síntoma | Causa probable | Solución |
|---|---|---|
| No entran noticias | Fecha fuera de la ventana | Ampliar `hasta` |
| El log no avanza | La tarea no arrancó o faltan claves | Revisar `logs/segundo-plano-continuo.log` |
| `HTTP 429` repetido | Límite de uso o saldo | Revisar límites y saldo en OpenAI |
| Muchos casos en revisión | Texto corto o sin datos en el RSS | Revisar qué medios los publican |
| Gasto sube sin noticias nuevas | Publicaciones que cambian en el RSS o reintentos por caídas | Revisar las líneas `Consumo OpenAI` del log |
| `Otra ejecución está usando esta base` | Dos procesos a la vez | Dejar solo uno |

---

## Pendiente

- Registrar los casos incompletos marcando cada campo como **PENDIENTE**.
- Dejar escritas las reglas del sistema y sus pruebas.
