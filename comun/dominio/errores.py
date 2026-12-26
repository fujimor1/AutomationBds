"""Los fallos, según qué hay que hacer con ellos.

  temporal       la red, un servicio caído, un archivo en uso: se reintenta solo
  configuracion  falta una clave, un modelo o un Excel: lo arregla una persona
  datos          lo recibido no se puede leer: repetirlo no sirve
  inesperado     cualquier otro: se registra completo y se reintenta
"""


class ErrorAutomatizacion(Exception):
    clase = "inesperado"


class ErrorTemporal(ErrorAutomatizacion):
    clase = "temporal"


class ErrorConfiguracion(ErrorAutomatizacion):
    clase = "configuracion"


class ErrorDatos(ErrorAutomatizacion):
    clase = "datos"


class ExcelOcupado(ErrorTemporal):
    pass


def clase_de(error: Exception) -> str:
    if isinstance(error, ErrorAutomatizacion):
        return error.clase
    if isinstance(error, FileNotFoundError):
        return "configuracion"
    return "temporal" if isinstance(error, OSError) else "inesperado"


def mensaje_de(error: Exception) -> str:
    if isinstance(error, ErrorAutomatizacion):
        return str(error)
    if isinstance(error, FileNotFoundError):
        return f"No se encuentra el archivo {error.filename}"
    return f"{type(error).__name__}: {error}"
