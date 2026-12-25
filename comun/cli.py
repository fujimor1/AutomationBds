"""Comandos comunes: encender | consultar | continuo | panel | llenar | resumen."""
import argparse
import logging
import threading
import time
import tomllib
from pathlib import Path

from . import fuentes, panel
from .servicio import Automatizacion

LOG = logging.getLogger("automatizacion")


def configuracion(raiz: Path) -> dict:
    return tomllib.loads((Path(raiz) / "config" / "config.toml").read_text(encoding="utf-8"))


def continuo(auto, dormir=time.sleep):
    """Consulta, descansa y repite. Un fallo no detiene el ciclo."""
    while True:
        try:
            LOG.info("Consulta: %s", auto.consultar())
        except Exception:
            LOG.exception("La consulta falló; se intentará de nuevo")
        dormir(auto.cfg.get("ciclo", {}).get("espera_minutos", 5) * 60)


def principal(raiz: Path, adaptador, argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["encender", "consultar", "continuo", "panel", "llenar", "resumen"])
    ap.add_argument("--csv", help="(consultar) usar una exportación CSV de RSS.app en vez de las fuentes")
    ap.add_argument("--revisor", help="(llenar) quién confirma")
    ap.add_argument("--puerto", type=int)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    auto = Automatizacion(raiz, configuracion(raiz), adaptador)
    puerto = a.puerto or auto.cfg["puerto"]
    try:
        if a.comando == "consultar":
            print(auto.consultar(fuentes.desde_csv(a.csv) if a.csv else None))
        elif a.comando == "continuo":
            continuo(auto)
        elif a.comando == "panel":
            panel.servir(auto, puerto)
        elif a.comando == "encender":
            threading.Thread(target=continuo, args=(auto,), daemon=True).start()
            panel.servir(auto, puerto)
        elif a.comando == "resumen":
            for estado, n in auto.resumen().items():
                print(f"{estado:12} {n}")
        else:
            casos, huella = auto.pendientes()
            print(f"{auto.llenar(huella, a.revisor)} fila(s) escritas en {auto.bd}" if casos
                  else "No hay casos aprobados.")
    except KeyboardInterrupt:
        pass
