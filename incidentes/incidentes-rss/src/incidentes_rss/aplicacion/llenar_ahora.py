"""Llenado inmediato del Excel, confirmado por una persona."""
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from .ejecutar_ciclo import sincronizar

EN_CURSO = "exportacion_en_curso"


def huella_de(pendientes: list[dict]) -> str:
    """Cambia si la lista o sus datos cambian entre que se muestra y se confirma."""
    texto = "|".join(f"{i['id']}:{i['version_revision']}" for i in pendientes)
    return hashlib.sha256(texto.encode()).hexdigest()


def llenar_ahora(repositorio, excel, ruta: Path, carpeta_respaldos: Path, huella: str, revisor: str) -> int:
    if repositorio.estado(EN_CURSO) == "1":
        repositorio.confirmar_exportacion(excel.ids_exportados())
        repositorio.guardar_estado(EN_CURSO, "0")
    pendientes = repositorio.por_exportar()
    if not pendientes:
        raise ValueError("No hay incidentes aprobados por exportar.")
    if huella_de(pendientes) != huella:
        raise ValueError("La lista cambió. Revísala y confirma de nuevo.")
    if not ruta.exists():
        raise ValueError(f"No existe el Excel de destino: {ruta.name}")
    carpeta_respaldos.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ruta, carpeta_respaldos / f"{ruta.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx")
    repositorio.guardar_estado(EN_CURSO, "1")
    if not sincronizar(repositorio, excel.guardar):
        raise ValueError("No se pudo escribir. Cierra el Excel y vuelve a intentarlo.")
    repositorio.guardar_estado(EN_CURSO, "0")
    repositorio.guardar_estado("ultimo_llenado_programado", datetime.now().date().isoformat())
    repositorio.guardar_estado("ultimo_llenado_por", revisor)
    return len(pendientes)
