"""Comandos comunes: encender | consultar | continuo | panel | llenar | resumen | reintentar | reprocesar."""
import argparse
import logging
import threading
import time
import tomllib
from pathlib import Path

from . import componer, panel
from .dominio.errores import ErrorAutomatizacion
from .infraestructura import fuentes

LOG = logging.getLogger("automatizacion")


def configuracion(raiz: Path) -> dict:
    return tomllib.loads((Path(raiz) / "config" / "config.toml").read_text(encoding="utf-8"))


def continuo(auto, dormir=time.sleep):
    """Consulta, descansa y repite. Un fallo no detiene el ciclo."""
    while True:
        try:
            LOG.info("Consulta: %s", auto.consultar())
        except ErrorAutomatizacion as error:   # se sabe qué pasó: basta el mensaje
            LOG.error("La consulta falló (%s): %s. Se intentará de nuevo", error.clase, error)
        except Exception:
            LOG.exception("La consulta falló; se intentará de nuevo")
        dormir(auto.espera_minutos * 60)


def principal(raiz: Path, adaptador, argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["encender", "consultar", "continuo", "panel", "llenar", "resumen",
                                        "reintentar", "reprocesar"],
                    help="reintentar: las noticias que fallaron; reprocesar: las descartadas, si cambió el modelo")
    ap.add_argument("--csv", help="(consultar) usar una exportación CSV de RSS.app en vez de las fuentes")
    ap.add_argument("--revisor", help="(llenar) quién confirma")
    ap.add_argument("--puerto", type=int)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    auto = componer.crear(raiz, configuracion(raiz), adaptador)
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
        elif a.comando in ("reintentar", "reprocesar"):
            n = auto.reintentar("fallida" if a.comando == "reintentar" else "descartada")
            print(f"{n} noticia(s) vuelven a la cola; se procesan en la siguiente consulta")
        elif a.comando == "resumen":
            for estado, n in auto.resumen().items():
                print(f"{estado:12} {n}")
        else:
            casos, huella = auto.pendientes()
            print(f"{auto.llenar(huella, a.revisor)} fila(s) escritas en {auto.bd}" if casos
                  else "No hay casos aprobados.")
    except KeyboardInterrupt:
        pass
