"""Impide que dos procesos hagan lo mismo a la vez. Lo suelta Windows si el proceso se corta: no hay nada que borrar."""
import os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def cerrojo(ruta: Path, ocupado: Exception):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a+b") as archivo:
        try:
            if os.name == "nt":
                import msvcrt

                archivo.seek(0)
                msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ocupado from None
        yield
