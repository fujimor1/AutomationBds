"""Posibles repetidas: lo que se sabe de dos casos coincide, pero falta un dato para unirlos solos."""


def coinciden(*pares, minimo=2) -> bool:
    """Cada par es un dato visto en los dos casos; None es que la noticia no lo dice, y eso no es una diferencia."""
    vistos = [(a, b) for a, b in pares if a is not None and b is not None]
    return len(vistos) >= minimo and all(a == b for a, b in vistos)
