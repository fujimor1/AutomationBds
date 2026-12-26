# front — las páginas de las cuatro BD

Un solo front para incidentes, homicidios, detenciones y protestas. Está al lado de los módulos y usa el código y la base
de cada uno; no guarda datos propios.

`ENCENDER.bat`, o desde la raíz del proyecto `python -X utf8 -m front [--puerto 8000]`.
Necesita `fastapi jinja2 python-multipart uvicorn`, además de lo que pide cada módulo.

| Dirección | Qué muestra | Dónde está |
|---|---|---|
| `/`, `/incidentes/{id}`, `/historial`, `/llenado` | Incidentes, la referencia de diseño | `features/bandeja`, `revision`, `agente` |
| `/homicidios`, `/detenciones`, `/protestas` | Las mismas páginas para cada una | rutas en `features/casos`; plantillas, las de incidentes |
| `/estado` | Última consulta de cada BD, fallos y reintentos | `features/estado` |

- Hay una sola copia de las plantillas: un cambio en la bandeja o la ficha se ve en las cuatro BD.
- Los campos salen del `adaptador.py` de cada módulo, los nombres y textos de `modulos.py`, y las reglas de revisión de
  `comun/aplicacion/revision.py` (correcciones con motivo y revisor, historial, fuentes vinculadas, unir, separar, por aclarar).
- Las fuentes vinculadas completan lo que le falta al caso (`comun/dominio/alimentar.py`; en incidentes, `alimentar_incidente.py`):
  no cambian lo que corrigió una persona ni lo aprobado, y si dos se contradicen se avisa.
- Incidentes reúne también homicidios y protestas (`conglomerado.py`): al aprobarlos en su BD pasan a la de Incidentes ya
  aprobados, una fila por víctima. Se corrigen solo en su BD; mientras se corrigen no se exportan. Si se parecen a una fila
  del Excel de Incidentes, la ficha pregunta antes de agregarlos. Cada Excel se llena por separado, con confirmación.
- Para añadir otra BD que use `comun/`: agrégala en `modulos.py`.
- Si un módulo no carga (falta una librería o su carpeta), su página lo dice y las demás siguen funcionando,
  también si es Incidentes (`incidentes.py` es lo único que lo abre).
- El front no busca noticias: eso lo hace cada módulo (`encender` o `continuo`).

Pruebas, desde la raíz: `python -X utf8 -m unittest discover -s front/tests -t .`
