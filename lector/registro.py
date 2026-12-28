"""Las noticias leídas y la marca de cada filtro."""
import datetime as dt
import sqlite3
from pathlib import Path

from comun.dominio.publicacion import Publicacion

ESQUEMA = """
create table if not exists noticias(
  enlace text primary key, titulo text, descripcion text, fecha text, fuente text, recibida text);
create table if not exists marcas(
  enlace text, modulo text, estado text, motivo text default '', actualizada text, primary key(enlace, modulo));
"""


def ahora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class Registro:
    def __init__(self, ruta: Path):
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(ruta, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(ESQUEMA)

    def cerrar(self):
        self.db.close()

    def guardar(self, publicaciones) -> int:
        """Guarda las que no se conocían. Devuelve cuántas."""
        antes = self.db.total_changes
        with self.db:
            self.db.executemany("insert or ignore into noticias values(?,?,?,?,?,?)",
                                [(p.enlace, p.titulo, p.descripcion, p.fecha, p.fuente, ahora()) for p in publicaciones])
        return self.db.total_changes - antes

    def sin_marca(self, modulo: str) -> list[Publicacion]:
        """Las que ese filtro todavía no recibió (por ejemplo, porque falló al cargar)."""
        return [Publicacion(f["enlace"], f["titulo"], f["descripcion"], f["fecha"], f["fuente"]) for f in self.db.execute(
            "select n.* from noticias n where not exists("
            "select 1 from marcas m where m.enlace=n.enlace and m.modulo=?) order by n.rowid", (modulo,))]

    def enlaces(self) -> list[str]:
        return [f[0] for f in self.db.execute("select enlace from noticias")]

    def marcar(self, modulo: str, marcas: dict):
        """marcas: {enlace: (estado, motivo)}."""
        with self.db:
            self.db.executemany(
                "insert into marcas values(?,?,?,?,?) on conflict(enlace,modulo) do update set "
                "estado=excluded.estado, motivo=excluded.motivo, actualizada=excluded.actualizada "
                "where estado<>excluded.estado or motivo<>excluded.motivo",
                [(e, modulo, estado, motivo, ahora()) for e, (estado, motivo) in marcas.items()])

    def ultimas(self, cuantas: int = 30) -> list[dict]:
        filas = self.db.execute("select enlace, titulo from noticias order by rowid desc limit ?", (cuantas,)).fetchall()
        return [dict(f) | {"marcas": {m["modulo"]: (m["estado"], m["motivo"]) for m in self.db.execute(
            "select * from marcas where enlace=?", (f["enlace"],))}} for f in filas]
