"""Lo único que queda encendido: cada 15 minutos abre el lector, que lee y se cierra, y así devuelve su memoria.

No importa nada pesado (modelos, Excel, RSS): eso lo carga cada lectura.
"""
import logging
import subprocess
import sys
import time
from pathlib import Path

LOG = logging.getLogger("lector")
RAIZ = Path(__file__).resolve().parents[1]
ESPERA_MINUTOS = 15
LIMITE_MINUTOS = 30   # una lectura colgada no debe detener a las siguientes


def leer_en_otro_proceso(ejecutar=subprocess.run):
    """Una lectura completa. Si falla, se avisa y se intentará en la siguiente."""
    try:
        r = ejecutar([sys.executable, "-X", "utf8", "-m", "lector", "una"], cwd=RAIZ, timeout=LIMITE_MINUTOS * 60)
        if r.returncode:
            LOG.error("La lectura terminó con error (%s); se intentará de nuevo", r.returncode)
    except (OSError, subprocess.TimeoutExpired) as error:
        LOG.error("No se completó la lectura (%s); se intentará de nuevo", error)


def continuo(dormir=time.sleep):
    while True:
        leer_en_otro_proceso()
        dormir(ESPERA_MINUTOS * 60)
