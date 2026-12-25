from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class VentanaBusqueda:
    desde: date
    hasta: date

    def __post_init__(self):
        if self.desde > self.hasta:
            raise ValueError("La búsqueda debe terminar el mismo día o después de la fecha inicial")

    def cubre(self, fecha: date | None) -> bool:
        return fecha is not None and self.desde <= fecha <= self.hasta
