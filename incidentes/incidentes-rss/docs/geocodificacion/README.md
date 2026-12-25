# Geocodificación de incidentes

Documentación del trabajo para mejorar cómo se entiende el lugar de una noticia
y cómo se obtienen sus coordenadas. Estado al 28 de noviembre de 2026.

## Objetivo y alcance

- Solo **accidentes vehiculares en Áncash**. Otras regiones y tipos de incidente
  esperan a que este caso funcione bien.
- Precisión buscada: punto exacto o unas cuadras (referencia de trabajo: 300 m).
- Volumen a mano: alrededor de 50 por semana, y siempre se escapan algunos.

## Estado en breve

| Tema | Estado |
|---|---|
| Correcciones de búsqueda y de contexto | Implementadas |
| Pruebas automáticas | 34 pasan |
| Postes de la PE-1N en Áncash | 214 cargados como `referencia` |
| Otras rutas de Áncash | Faltan sus documentos |
| Clasificador y selector con GPT | Sin probar con el modelo real |
| OpenStreetMap | Integrado y desactivado |
| Mejora en los 11 incidentes pendientes | Ninguna hasta ahora |

## Documentos

- [Avance](avance.md): diagnóstico, cambios y mediciones.
- [Cómo funciona](como-funciona.md): orden de búsqueda, configuración y comandos.
- [Fuentes de datos](fuentes-de-datos.md): qué se usa, de dónde sale y sus límites.
- [Pendientes](pendientes.md): lo que falta.
