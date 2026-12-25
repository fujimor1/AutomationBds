from enum import StrEnum


class Cobertura(StrEnum):
    DENTRO = "dentro"
    FUERA = "fuera"
    INSUFICIENTE = "insuficiente"


def evaluar_zona(ubigeo: str, zonas: tuple[str, ...]) -> Cobertura:
    if ubigeo and any(ubigeo.startswith(zona) for zona in zonas):
        return Cobertura.DENTRO
    if any(zona.startswith(ubigeo) for zona in zonas):
        return Cobertura.INSUFICIENTE
    return Cobertura.FUERA
