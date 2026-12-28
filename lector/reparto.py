"""Cada noticia pasa por todos los filtros. El fallo de uno no detiene a los demás."""
import logging

LOG = logging.getLogger("lector")


def repartir(registro, filtros: dict, publicaciones: list, fallos: list, fuentes: int) -> dict:
    """filtros: {nombre: objeto con entregar(publicaciones, fallos, fuentes) y marcas(enlaces)}."""
    unicas = list({p.enlace: p for p in publicaciones if p.enlace}.values())
    nuevas = registro.guardar(unicas)
    actuales = {p.enlace for p in unicas}
    for nombre, filtro in filtros.items():
        atrasadas = [p for p in registro.sin_marca(nombre) if p.enlace not in actuales]
        try:
            filtro.entregar(unicas + atrasadas, fallos, fuentes)
        except Exception:
            LOG.exception("El filtro de %s falló; se intentará de nuevo", nombre)
        try:   # aun si falló, se anota lo que alcanzó a hacer
            registro.marcar(nombre, filtro.marcas(registro.enlaces()))
        except Exception:
            LOG.exception("No se pudieron anotar las marcas de %s", nombre)
    return dict(leidas=len(unicas), nuevas=nuevas)
