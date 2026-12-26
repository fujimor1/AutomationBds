# Arquitectura

Homicidios, detenciones, protestas y `comun/` tienen las mismas capas que incidentes. `comun/tests/test_arquitectura.py`
falla si una regla depende de SQLite, Excel o RSS, o si un módulo importa a otro.

```
dominio/          reglas; no conoce Excel, SQLite ni RSS
aplicacion/       casos de uso y puertos.py: lo que necesitan de fuera
infraestructura/  modelo, Excel, SQLite, RSS y web
adaptador.py      (en cada módulo) conecta las piezas con comun/
componer.py       (en comun/) une el flujo con SQLite, las fuentes y el Excel
```

Incidentes es independiente: no usa `comun/`, porque también se empaqueta solo para otra PC. Por eso conserva su copia de
algunas reglas de lugares.

## Qué pasa si algo falla

| Fallo | Qué hace el sistema |
|---|---|
| Se cae el RSS | 3 intentos cortos; luego la consulta queda "No pudo consultar" y se repite en 5 minutos |
| Falla solo una fuente de varias | Se usan las demás; la consulta queda incompleta |
| Clave rechazada, falta el modelo o el Excel | Se avisa qué falta; las noticias recibidas esperan en la cola |
| Falla una noticia | Se guarda y se reintenta a los 2, 4, 8... minutos, hasta una hora entre intentos |
| Falla 8 veces, o es ilegible | Queda en la página Estado con un botón para reintentar |
| Se corta al crear un caso o al llenar el Excel | Al repetir no se duplica nada |
| Se corta con el Excel bloqueado para llenar | El bloqueo se suelta solo |
| Incidentes no carga | Sus páginas dicen por qué; las otras BD siguen. Al arreglarlo, reinicia el front |

Esto vale para lo que usa `comun/`. Incidentes ya tenía sus propios reintentos.

- Estado de todo: http://127.0.0.1:8000/estado. "Búsqueda apagada" quiere decir que nadie consulta esa BD desde hace 20 minutos.
- Las noticias descartadas se recuerdan y no se procesan otra vez. Si cambias el modelo o las reglas, desde la carpeta del
  módulo: `set PYTHONPATH=src` y `python -X utf8 -m protestas_rss reprocesar`.
- `reintentar`, igual que `reprocesar`, devuelve a la cola las que fallaron.
