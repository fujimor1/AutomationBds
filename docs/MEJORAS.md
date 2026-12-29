# Cómo hacerlo más efectivo

Un operario decide cada caso. Por eso el sistema debe **preferir mostrar de más antes que perder un caso**, y cada
decisión debe costar pocos segundos. El riesgo mayor es una noticia válida descartada, porque nadie la ve.

## En este orden

1. **Medir una o dos semanas:** aprobar y rechazar como siempre, anotar qué campos se corrigieron y revisar unas 20
   descartadas al día (`python -X utf8 -m lector marcas`).
2. **Arreglar lo que más se repita** (reglas, repetidas, lugares), cada arreglo con su prueba.
3. **Reentrenar** con las decisiones del operario.
4. **Solo si sigue fallando,** un modelo de lenguaje (local con Ollama o por API), y solo en lo que falle. Antes,
   confirmar que se permite: el proyecto usa modelos propios sin servicios externos.

## Para el panel (pendiente, sin hacer)

- Página de **descartadas** con un botón "esta sí era". Es lo primero.
- Casos seguros primero y dudosos aparte.
- Resaltar los campos que el sistema no sacó.
- Motivo del rechazo con un clic (no es el hecho, fuera de Áncash, repetida).

Metas propuestas, no medidas: que se escape menos de 1 de cada 20 casos válidos y que revisar uno tome menos de un minuto.

## Visto hasta ahora

- **Corregido (incidentes):** un velorio y el accidente del que hablaba quedaban como dos casos. Ahora se unen si
  coinciden suceso, vehículo y calle, y vale la fecha escrita. Una noticia del entierro sí cuenta si trae los datos.
- **Sin corregir (detenciones):** entró a revisión una noticia sobre pérdidas por minería ilegal, que no parece una
  detención.
- **Homicidios:** en una prueba inventada no sacó nombre, sexo ni distrito.
