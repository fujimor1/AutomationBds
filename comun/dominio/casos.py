"""Los estados de un caso y de una noticia recibida."""
ESTADOS = ("por_revisar", "aprobado", "duplicado", "rechazado", "exportado")
INTENTOS_MAXIMOS = 8


def sin_sufijo(enlace: str) -> str:
    """Varias víctimas comparten noticia: su enlace lleva un sufijo que no llega al Excel."""
    return (enlace or "").split("#victima-")[0]


def espera_reintento(intentos: int) -> int:
    """Segundos hasta el siguiente intento: 2, 4, 8... minutos, hasta una hora."""
    return min(3600, 60 * 2 ** min(intentos, 6))
