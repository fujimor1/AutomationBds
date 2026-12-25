"""Casos en SQLite (un caso = una noticia candidata). Cada hilo o petición abre el suyo."""
import json
import sqlite3
from pathlib import Path

ESQUEMA = """
create table if not exists casos(
  id integer primary key autoincrement, enlace text unique, titulo text, descripcion text, publicada text, fuente text,
  probabilidad real, decision text, estado text default 'por_revisar', duplicado_de integer, nota text,
  datos text default '{}', creado text default (datetime('now')));
create index if not exists ix_estado on casos(estado);
"""
ESTADOS = ("por_revisar", "aprobado", "duplicado", "rechazado", "exportado")


class Almacen:
    def __init__(self, ruta: Path):
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(ruta, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(ESQUEMA)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def existe(self, enlace):
        return self.db.execute("select 1 from casos where enlace=?", (enlace,)).fetchone() is not None

    def agregar(self, p, probabilidad, decision, datos, estado="por_revisar", duplicado_de=None, nota=""):
        c = self.db.execute(
            "insert or ignore into casos(enlace,titulo,descripcion,publicada,fuente,probabilidad,decision,estado,"
            "duplicado_de,nota,datos) values(?,?,?,?,?,?,?,?,?,?,?)",
            (p.enlace, p.titulo, p.descripcion, p.fecha, p.fuente, probabilidad, decision, estado, duplicado_de, nota,
             json.dumps(datos, ensure_ascii=False)))
        self.db.commit()
        return c.lastrowid

    def lista(self, estado=None):
        q, a = "select * from casos", ()
        if estado:
            q, a = q + " where estado=?", (estado,)
        return [self._fila(r) for r in self.db.execute(q + " order by json_extract(datos,'$.fecha') desc, id desc", a)]

    def uno(self, id_):
        r = self.db.execute("select * from casos where id=?", (id_,)).fetchone()
        return self._fila(r) if r else None

    @staticmethod
    def _fila(r):
        d = dict(r)
        d["datos"] = json.loads(d["datos"] or "{}")
        return d

    def guardar_datos(self, id_, datos, nota=None):
        self.db.execute("update casos set datos=?, nota=coalesce(?,nota) where id=?",
                        (json.dumps(datos, ensure_ascii=False), nota, id_))
        self.db.commit()

    def estado(self, id_, estado):
        self.db.execute("update casos set estado=? where id=?", (estado, id_))
        self.db.commit()
