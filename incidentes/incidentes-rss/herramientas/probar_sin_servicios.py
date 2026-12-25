"""Corre las pruebas sin internet y omitiendo las del antiguo servicio de IA."""
import inspect
import socket
import sys
import unittest
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROYECTO / "src"), str(PROYECTO / "tests")]
_conectar = socket.socket.connect


def solo_local(conexion, destino):
    if isinstance(destino, tuple) and destino[0] not in ("127.0.0.1", "::1"):
        raise OSError("Las pruebas no salen a internet")
    return _conectar(conexion, destino)


socket.socket.connect = solo_local


def casos(grupo):
    for elemento in grupo:
        yield from casos(elemento) if isinstance(elemento, unittest.TestSuite) else [elemento]


todas = list(casos(unittest.defaultTestLoader.discover(str(PROYECTO / "tests"))))


def del_servicio(caso):
    metodo = getattr(caso, caso._testMethodName, None)
    try:
        return "openai" in inspect.getsource(metodo).lower()
    except (TypeError, OSError):
        return False


elegidas = [c for c in todas if not del_servicio(c)]
print(f"pruebas: {len(elegidas)} | omitidas: {len(todas) - len(elegidas)}")
resultado = unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(elegidas))
raise SystemExit(not resultado.wasSuccessful())
