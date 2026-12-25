"""Comandos:  encender | consultar | continuo | panel | llenar | resumen   (ver README)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ.parent))        # AutomatizacionBDs, donde está comun/

from comun import cli  # noqa: E402

from .adaptador import Detenciones  # noqa: E402

cli.principal(RAIZ, Detenciones(RAIZ, cli.configuracion(RAIZ)))
