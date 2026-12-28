from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ...compartido import render

router = APIRouter()
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def excels(estado) -> dict[str, Path]:
    """Solo los Excel que usan las BD: no se puede pedir otro archivo."""
    rutas = {"incidentes": estado.config.excel} if estado.config is not None else {}
    rutas |= {clave: m.auto.bd for clave, m in estado.modulos.items() if m.auto is not None}
    return {clave: ruta for clave, ruta in rutas.items() if ruta.is_file()}


@router.get("/descargas", name="descargas")
def ver(request: Request):
    return render(request, "descargas.html", seccion="descargas", archivos=excels(request.app.state))


@router.get("/descargas/{clave}", name="descargar_excel")
def bajar(request: Request, clave: str):
    ruta = excels(request.app.state).get(clave)
    if ruta is None:
        raise HTTPException(404, "No hay un Excel para descargar.")
    return FileResponse(ruta, media_type=XLSX, filename=ruta.name, headers={"Cache-Control": "no-store"})
