"""El front de las cuatro BD. Va en la raíz del proyecto, junto a los módulos que muestra."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# En el paquete para otra PC, incidentes-rss queda directamente en la raíz.
INCIDENTES = next((r for r in (RAIZ / "incidentes" / "incidentes-rss", RAIZ / "incidentes-rss") if r.exists()),
                  RAIZ / "incidentes" / "incidentes-rss")

for _ruta in (RAIZ, INCIDENTES / "src", *(RAIZ / f"{m}-rss" / "src" for m in ("homicidios", "detenciones", "protestas"))):
    if _ruta.exists() and str(_ruta) not in sys.path:
        sys.path.append(str(_ruta))
