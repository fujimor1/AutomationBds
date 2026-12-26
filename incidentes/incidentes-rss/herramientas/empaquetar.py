"""Arma el paquete para llevar el sistema a otra PC con Windows de 64 bits."""
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
RAIZ = PROYECTO.parent
SALIDA = RAIZ / "paquete_otra_pc"
PYTHON = RAIZ / ".incident-tools/python/cpython-3.13.18-windows-x86_64-none"
PAQUETES = ["lxml", "fastapi", "jinja2", "python-multipart", "uvicorn", "scikit-learn==1.9.1", "joblib"]
CARPETAS_FUERA = {".venv", ".venv-local", ".herramientas", "logs", "__pycache__", "respaldos", "respaldos_excel"}
ARCHIVOS_FUERA = (
    "*.pyc", "*.lock", "*.sqlite3*", "token_api.dat", "vista_previa*", "BD_Incidentes*.xlsx",
    "etiquetas_repetidas.csv", "evaluacion_*.csv", "hallazgos_*.csv", "accidentes_desde_*.csv",
    "registrar_*.ps1", "ejecutar_segundo_plano.ps1",
)


def main():
    SALIDA.mkdir(exist_ok=True)
    ruedas = SALIDA / "ruedas"
    subprocess.run([sys.executable, "-I", "-m", "pip", "download", "--quiet", "--only-binary=:all:",
                    "--dest", str(ruedas), *PAQUETES], check=True)
    copia = SALIDA / "incidentes.sqlite3"
    copia.unlink(missing_ok=True)
    origen = (PROYECTO / "data/incidentes.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(origen, uri=True)) as db, closing(sqlite3.connect(copia)) as destino:
        db.backup(destino)
        destino.execute("PRAGMA journal_mode=DELETE")
    destino_zip = SALIDA / f"ABD_incidentes_{datetime.now():%Y-%m-%d_%H%M}.zip"
    with zipfile.ZipFile(destino_zip, "w", zipfile.ZIP_DEFLATED) as z:
        def agregar(ruta: Path, nombre: str):
            z.write(ruta, "ABD_incidentes/" + nombre)

        for ruta in PROYECTO.rglob("*"):
            relativa = ruta.relative_to(PROYECTO)
            if (ruta.is_file() and not CARPETAS_FUERA & set(relativa.parts)
                    and not any(fnmatch(ruta.name, p) for p in ARCHIVOS_FUERA)
                    and not relativa.parts[-1].endswith(".egg-info")):
                agregar(ruta, "incidentes-rss/" + relativa.as_posix())
        for ruta in (RAIZ.parent / "front").rglob("*"):
            if ruta.is_file() and not {"__pycache__", "tests"} & set(ruta.parts):
                agregar(ruta, "front/" + ruta.relative_to(RAIZ.parent / "front").as_posix())
        agregar(copia, "incidentes-rss/data/incidentes.sqlite3")
        agregar(RAIZ / "BD_Incidentes.xlsx", "BD_Incidentes.xlsx")
        for ruta in PYTHON.rglob("*"):
            if ruta.is_file() and "__pycache__" not in ruta.parts:
                agregar(ruta, "python/" + ruta.relative_to(PYTHON).as_posix())
        for ruta in ruedas.glob("*.whl"):
            agregar(ruta, "paquetes/" + ruta.name)
        for ruta in (PROYECTO / "arranque/bat").glob("*.bat"):
            agregar(ruta, ruta.name)
        agregar(PROYECTO / "arranque/LEEME_PRIMERO.txt", "LEEME_PRIMERO.txt")
    copia.unlink()
    print(destino_zip, f"{destino_zip.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
