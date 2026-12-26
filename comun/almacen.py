"""Casos en SQLite (un caso = una noticia candidata). Cada hilo o petición abre el suyo."""
import datetime as dt
import json
import sqlite3
from pathlib import Path

ESQUEMA = """
create table if not exists casos(
  id integer primary key autoincrement, enlace text unique, titulo text, descripcion text, publicada text, fuente text,
  probabilidad real, decision text, estado text default 'por_revisar', duplicado_de integer, nota text,
  datos text default '{}', creado text default (datetime('now')));
create index if not exists ix_estado on casos(estado);
create table if not exists historial(
  id integer primary key autoincrement, caso integer, fecha text, revisor text default '', estado text, motivo text,
  cambios text default '{}');
create table if not exists distintos(caso integer, otro integer, primary key(caso, otro));
create table if not exists ciclos(id integer primary key autoincrement, inicio text, estado text);
"""
ESTADOS = ("por_revisar", "aprobado", "duplicado", "rechazado", "exportado")


def ahora() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sin_sufijo(enlace: str) -> str:
    return (enlace or "").split("#victima-")[0]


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

    def vincular(self, id_, destino):
        """El caso, con sus fuentes, pasa a ser fuente de 'destino'. Sin destino, vuelve a ser un caso por revisar."""
        if destino:
            self.db.execute("update casos set duplicado_de=? where duplicado_de=?", (destino, id_))
        self.db.execute("update casos set duplicado_de=?, estado=? where id=?",
                        (destino, "duplicado" if destino else "por_revisar", id_))
        self.db.commit()

    def fuentes(self, id_) -> list:
        """(enlace, medio, datos) de las noticias vinculadas, de la más antigua a la más nueva."""
        return [(f["enlace"], f["fuente"], json.loads(f["datos"])) for f in
                self.db.execute("select * from casos where duplicado_de=? order by publicada, id", (id_,))]

    def otra_victima(self, id_, datos, nota) -> int:
        """Otro caso con la misma noticia: el enlace lleva un sufijo que no llega al Excel."""
        c = self.uno(id_)
        base = sin_sufijo(c["enlace"])
        hermanos = [r[0] for r in self.db.execute("select id from casos where enlace=? or enlace like ? || '#victima-%'", (base, base))]
        nuevo = self.db.execute(
            "insert into casos(enlace,titulo,descripcion,publicada,fuente,probabilidad,decision,nota,datos) values(?,?,?,?,?,?,?,?,?)",
            (f"{base}#victima-{len(hermanos) + 1}", c["titulo"], c["descripcion"], c["publicada"], c["fuente"], c["probabilidad"],
             c["decision"], nota, json.dumps(datos, ensure_ascii=False))).lastrowid
        self.db.commit()
        for otro in {id_, *hermanos}:
            self.separar(nuevo, otro)
        return nuevo

    def separar(self, a, b):
        """Una persona confirmó que son hechos distintos: no se vuelve a preguntar."""
        self.db.execute("insert or ignore into distintos values(?,?)", (min(a, b), max(a, b)))
        self.db.commit()

    def distintos(self) -> set:
        return {tuple(r) for r in self.db.execute("select caso, otro from distintos")}

    def anotar(self, caso, revisor, estado, motivo="", cambios=None):
        """Lo que decidió una persona; sin revisor, lo que cambió la automatización."""
        self.db.execute("insert into historial(caso,fecha,revisor,estado,motivo,cambios) values(?,?,?,?,?,?)",
                        (caso, ahora(), revisor, estado, motivo, json.dumps(cambios or {}, ensure_ascii=False)))
        self.db.commit()

    def historial(self, caso=None):
        q, a = ("select * from historial where caso=?", (caso,)) if caso else ("select * from historial", ())
        return [dict(r) | {"cambios": json.loads(r["cambios"] or "{}")} for r in self.db.execute(q + " order by id desc", a)]

    def iniciar_ciclo(self) -> int:
        self.db.execute("update ciclos set estado='interrumpido' where estado='en_curso'")
        c = self.db.execute("insert into ciclos(inicio,estado) values(?,'en_curso')", (ahora(),))
        self.db.commit()
        return c.lastrowid

    def terminar_ciclo(self, id_, estado):
        self.db.execute("update ciclos set estado=? where id=?", (estado, id_))
        self.db.commit()

    def ultimo_ciclo(self):
        r = self.db.execute("select inicio, estado from ciclos order by id desc limit 1").fetchone()
        return dict(r) if r else None
