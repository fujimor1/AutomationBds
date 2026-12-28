"""Arranque en el servidor: deja los datos en el volume y enciende el panel y el lector en el mismo servicio.

    python -m railway.iniciar
"""
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# Carpetas que cambian mientras funciona: Excel, modelos, bases y respaldos.
CARPETAS = ("bds", "homicidios-rss/data", "detenciones-rss/data", "protestas-rss/data",
            "incidentes/incidentes-rss/data", "lector/data")


def enlazar(raiz: Path, datos: Path, carpetas=CARPETAS):
    """Cada carpeta pasa a ser un enlace al volume. Lo que trae la imagen (catálogos) se actualiza allí;
    lo que solo está en el volume (Excel, modelos, bases) no se toca."""
    for nombre in carpetas:
        origen, destino = raiz / nombre, datos / nombre
        destino.mkdir(parents=True, exist_ok=True)
        if origen.is_symlink():
            continue
        if origen.exists():
            shutil.copytree(origen, destino, dirs_exist_ok=True)
            shutil.rmtree(origen)
        origen.parent.mkdir(parents=True, exist_ok=True)
        origen.symlink_to(destino, target_is_directory=True)


def main() -> int:
    datos = os.environ.get("DATOS") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if datos:
        enlazar(RAIZ, Path(datos))
    else:
        print("AVISO: no hay volume. Los Excel y las marcas se perderán al volver a desplegar.", flush=True)
    python = [sys.executable, "-X", "utf8", "-m"]
    ordenes = [
        python + ["uvicorn", "front.app:app", "--host", "0.0.0.0", "--port", os.environ.get("PORT", "8000"),
                  "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"],
        python + ["lector"],
    ]
    procesos = [subprocess.Popen(o, cwd=RAIZ) for o in ordenes]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while all(p.poll() is None for p in procesos):
            time.sleep(5)
        return 1   # uno se cayó: se termina para que Railway reinicie los dos
    finally:
        for p in procesos:
            p.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
