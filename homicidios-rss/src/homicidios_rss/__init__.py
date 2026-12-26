"""Usa comun/, que está al lado de la carpeta del módulo."""
import sys
from pathlib import Path

_RAIZ = str(Path(__file__).resolve().parents[3])
if _RAIZ not in sys.path:
    sys.path.append(_RAIZ)
