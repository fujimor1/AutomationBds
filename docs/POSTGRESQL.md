# La automatización y la base PostgreSQL

El sistema se adapta al esquema de monitoreo (`01_esquema.sql` y `02_catalogos.sql`, que **no están en este
repositorio**). El Excel se sigue llenando a la par.

## Cómo funciona

- Sube solo lo que una persona aprobó y ya se escribió en el Excel: al pulsar **Llenar la BD** y en cada lectura.
- Repetir la subida no duplica ni modifica lo que ya está. El histórico de los Excel no se vuelve a subir.
- La dirección va en `BD_SQL_URL` o en `postgres/.env.bd` (no se sube a git):
  `BD_SQL_URL=postgresql://USUARIO:CLAVE@localhost:5433/monitoreo`. Sin ella no hace nada.
- La base local se llama `monitoreo` y se levanta con el `docker-compose.yml` que acompaña a los SQL.
- Subir a mano: `python -X utf8 -m postgres`. Código: `postgres/`.

## ¿Se adapta el esquema?

Sí. Cada caso es un `incidentes` con su tabla de detalle, admite varias víctimas por homicidio, y los móviles,
delitos y motivos de protesta que produce el sistema existen en sus catálogos. Cuatro opciones de protestas se
escriben distinto y se emparejan en `postgres/conversion.py` (`MÁS DE 10000` se guarda como `MÁS DE 1000`).

## Diferencias por conversar

| Tema | Qué pasa hoy |
|---|---|
| Quién protesta (`ENTE`) | Es texto libre; el esquema pide sector y organización de un catálogo. **No se sube** |
| Varias noticias del mismo hecho | El esquema admite un enlace por incidente: sube el principal |
| Validación | Sube como `aprobado`. Si se valida en el portal, habría que subir como `pendiente` |
| Noticias descartadas | No van a la base; quedan en la del lector |

Preguntar al autor del esquema: ¿los registros llegan ya aprobados o como pendientes? ¿Se necesita quién protesta?

## Qué está probado y qué falta

- Probado en local con noticias inventadas: homicidios, detenciones y protestas, y que repetir no duplica.
- **Accidentes está conectado pero no probado de punta a punta.**
- No se probó con casos reales.
- En Railway todavía no hay PostgreSQL: habría que crearlo, cargar los dos SQL y definir `BD_SQL_URL`.
- Lo que el extractor no reconoce queda vacío (en la prueba de homicidios no sacó nombre, sexo ni distrito).
