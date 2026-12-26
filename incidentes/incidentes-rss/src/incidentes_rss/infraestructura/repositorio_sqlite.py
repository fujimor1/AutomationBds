import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from ..aplicacion.puertos import Coordenadas
from ..aplicacion.procesar_publicacion import fecha_local
from ..aplicacion.revision_manual import valores_revision
from ..dominio.deduplicacion import discrepan_en_lugar, lugar_mas_preciso, fecha_flexible
from ..dominio.incidente import PISTAS_EXTRA, Incidente, Motivo, Publicacion, Ubicacion, normalizar
from ..dominio.ventana_busqueda import VentanaBusqueda
from .configuracion import LIMA

ESQUEMA = """
CREATE TABLE IF NOT EXISTS incidentes (
    id TEXT PRIMARY KEY,
    motivo TEXT NOT NULL,
    fecha TEXT NOT NULL,
    fecha_publicacion INTEGER NOT NULL,
    ubigeo TEXT NOT NULL,
    departamento TEXT NOT NULL,
    provincia TEXT NOT NULL,
    distrito TEXT NOT NULL,
    titulo TEXT NOT NULL,
    enlace TEXT NOT NULL,
    detalles TEXT NOT NULL,
    latitud REAL,
    longitud REAL,
    fuente_coordenadas TEXT,
    exportado INTEGER NOT NULL DEFAULT 0,
    seguimiento_desde TEXT
);
CREATE INDEX IF NOT EXISTS incidentes_busqueda ON incidentes(motivo, fecha);
CREATE TABLE IF NOT EXISTS publicaciones (
    enlace TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    fecha_publicacion TEXT NOT NULL,
    fuente TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente',
    motivo TEXT NOT NULL DEFAULT '',
    candidato TEXT NOT NULL DEFAULT '{}',
    incidente_id TEXT REFERENCES incidentes(id),
    intentos INTEGER NOT NULL DEFAULT 0,
    reintentar_desde REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS publicaciones_estado ON publicaciones(estado, reintentar_desde);
CREATE TABLE IF NOT EXISTS estado_local (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observaciones (
    incidente_id TEXT NOT NULL REFERENCES incidentes(id),
    enlace TEXT NOT NULL REFERENCES publicaciones(enlace),
    candidato TEXT NOT NULL,
    PRIMARY KEY (incidente_id, enlace, candidato)
);
CREATE TABLE IF NOT EXISTS textos_originales (
    enlace TEXT PRIMARY KEY REFERENCES publicaciones(enlace),
    descripcion TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fuentes_seguimiento (
    enlace TEXT NOT NULL REFERENCES publicaciones(enlace),
    incidente_id TEXT NOT NULL REFERENCES incidentes(id),
    PRIMARY KEY (enlace, incidente_id)
);
CREATE TABLE IF NOT EXISTS historial_revision (
    id INTEGER PRIMARY KEY,
    incidente_id TEXT NOT NULL REFERENCES incidentes(id),
    version INTEGER NOT NULL,
    fecha TEXT NOT NULL,
    revisor TEXT NOT NULL,
    estado TEXT NOT NULL,
    motivo TEXT NOT NULL,
    cambios TEXT NOT NULL,
    UNIQUE (incidente_id, version)
);
CREATE TABLE IF NOT EXISTS sugerencias_revision (
    incidente_id TEXT NOT NULL REFERENCES incidentes(id),
    version INTEGER NOT NULL,
    campo TEXT NOT NULL,
    fecha TEXT NOT NULL,
    resultado TEXT NOT NULL,
    PRIMARY KEY (incidente_id, version, campo)
);
CREATE TABLE IF NOT EXISTS fuentes_retiradas (
    huella BLOB PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS ciclos_rss (
    id INTEGER PRIMARY KEY,
    inicio TEXT NOT NULL,
    fin TEXT,
    estado TEXT NOT NULL DEFAULT 'en_curso'
);
CREATE TABLE IF NOT EXISTS actividad_noticias (
    id INTEGER PRIMARY KEY,
    ciclo_id INTEGER REFERENCES ciclos_rss(id),
    incidente_id TEXT REFERENCES incidentes(id) ON DELETE CASCADE,
    enlace TEXT REFERENCES publicaciones(enlace) ON DELETE CASCADE,
    fecha TEXT NOT NULL,
    evento TEXT NOT NULL,
    detalle TEXT NOT NULL,
    cambios TEXT NOT NULL,
    CHECK (incidente_id IS NOT NULL OR enlace IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS actividad_por_incidente ON actividad_noticias(incidente_id);
CREATE INDEX IF NOT EXISTS actividad_por_fuente ON actividad_noticias(enlace);
"""

COLA_RSS = """
CREATE TABLE IF NOT EXISTS capturas_rss (
    id INTEGER PRIMARY KEY,
    fecha TEXT NOT NULL,
    publicaciones TEXT NOT NULL
)
"""

INVALIDAR_REVISION = """
CREATE TRIGGER IF NOT EXISTS invalidar_revision
AFTER UPDATE OF motivo,fecha,fecha_publicacion,ubigeo,departamento,provincia,distrito,titulo,
                detalles,latitud,longitud,fuente_coordenadas ON incidentes
WHEN OLD.exportado=0 AND NEW.version_revision=OLD.version_revision AND (
    NEW.motivo IS NOT OLD.motivo OR NEW.fecha IS NOT OLD.fecha
    OR NEW.fecha_publicacion IS NOT OLD.fecha_publicacion OR NEW.ubigeo IS NOT OLD.ubigeo
    OR NEW.departamento IS NOT OLD.departamento OR NEW.provincia IS NOT OLD.provincia
    OR NEW.distrito IS NOT OLD.distrito OR NEW.titulo IS NOT OLD.titulo
    OR NEW.detalles IS NOT OLD.detalles OR NEW.latitud IS NOT OLD.latitud
    OR NEW.longitud IS NOT OLD.longitud OR NEW.fuente_coordenadas IS NOT OLD.fuente_coordenadas
) BEGIN
    UPDATE incidentes SET version_revision=version_revision+1,
           estado_revision=CASE estado_revision WHEN 'aprobado' THEN 'pendiente' ELSE estado_revision END
    WHERE id=NEW.id;
END;
"""

PRECISION = {"administrativa": 1, "referencia": 2, "exacta": 3}
NOTICIAS_POR_ACLARAR = """
    p.estado='revision' AND p.incidente_id IS NULL
    AND json_extract(p.candidato, '$.decision') IN ('incluir','revisar')
    AND json_extract(p.candidato, '$.motivo')=:accidente
"""
# Noticias de accidente que esperan a una persona.
NOTICIAS_EN_DUDA = """
    (p.estado='revision' OR p.motivo='Accidente fuera de las fechas de búsqueda') AND p.incidente_id IS NULL
    AND json_extract(p.candidato, '$.motivo')=:accidente
    AND json_extract(p.candidato, '$.origen')='local'
"""
INCIDENTE_EN_VENTANA = "(:desde IS NULL OR i.fecha BETWEEN :desde AND :hasta)"
PUBLICACION_EN_VENTANA = "(:desde IS NULL OR fecha_publicada_lima(p.fecha_publicacion) BETWEEN :desde AND :hasta)"
# Homicidios y protestas que llegaron aprobados de su propia BD (aplicacion/recibir_de_modulo.py).
DE_MODULO = "json_extract(i.detalles, '$.modulo') IS NOT NULL"
ESTADO_REVISION = """
    CASE WHEN i.exportado=1 THEN 'subido'
         WHEN i.estado_revision='pendiente' AND i.fecha_publicacion=1 THEN 'requiere_correccion'
         ELSE i.estado_revision END
"""
DIAS_SEGUIMIENTO = 7
SEGUIMIENTO_ABIERTO = """
    i.exportado=0 AND i.estado_revision IN ('pendiente', 'requiere_correccion', 'aprobado') AND i.seguimiento_desde <= :hoy
    AND i.seguimiento_desde > date(:hoy, :ventana)
    AND (
        i.fecha_publicacion=1 OR i.distrito='' OR i.latitud IS NULL OR i.longitud IS NULL
        OR (json_extract(i.detalles, '$.lugar') IS NULL AND json_extract(i.detalles, '$.ruta_km') IS NULL)
        OR COALESCE(json_extract(i.detalles, '$.precision_coordenadas'), 'exacta') != 'exacta'
        OR json_extract(i.detalles, '$.ubicacion_en_revision') IS NOT NULL
    )
"""


class EjecucionActiva(Exception):
    pass


@contextmanager
def ejecucion_exclusiva(base: Path):
    base.parent.mkdir(parents=True, exist_ok=True)
    bloqueo = base.with_suffix(".lock")
    with bloqueo.open("a+b") as archivo:
        if os.name == "nt":
            import msvcrt

            if not archivo.tell():
                archivo.write(b"0")
                archivo.flush()
            archivo.seek(0)
            try:
                msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise EjecucionActiva("Otra ejecución está usando esta base") from error
        else:
            import fcntl

            try:
                fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise EjecucionActiva("Otra ejecución está usando esta base") from error
        yield


def como_incidente(fila: sqlite3.Row) -> Incidente:
    return Incidente(fila["id"], Motivo(fila["motivo"]), date.fromisoformat(fila["fecha"]),
                     Ubicacion(fila["ubigeo"], fila["departamento"], fila["provincia"], fila["distrito"]),
                     fila["titulo"], fila["enlace"], json.loads(fila["detalles"]),
                     bool(fila["fecha_publicacion"]))


def como_punto(fila: sqlite3.Row, incidente: Incidente) -> Coordenadas | None:
    if fila["latitud"] is None or fila["longitud"] is None:
        return None
    return Coordenadas(fila["latitud"], fila["longitud"], fila["fuente_coordenadas"] or "Sin fuente",
                       incidente.detalles.get("precision_coordenadas", "exacta"))


def huella_enlace(enlace: str) -> bytes:
    return sha256(enlace.encode("utf-8")).digest()


def limites_busqueda(ventana: VentanaBusqueda | None) -> dict:
    return {"desde": ventana.desde.isoformat() if ventana else None,
            "hasta": ventana.hasta.isoformat() if ventana else None}


def fecha_publicada_lima(texto: str) -> str | None:
    fecha = fecha_local(texto)
    return fecha.isoformat() if fecha else None


class RepositorioSQLite:
    def __init__(self, conexion: sqlite3.Connection, *, hoy: date | None = None, inicializar: bool = True):
        self.db = conexion
        self._ciclo_id = None
        self.hoy = hoy or datetime.now(LIMA).date()
        self._ventana = {"hoy": self.hoy.isoformat(), "ventana": f"-{DIAS_SEGUIMIENTO} days"}
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if not inicializar:
            return
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(ESQUEMA)
        with self.db:
            self.db.execute(COLA_RSS)
            columnas = {fila["name"] for fila in self.db.execute("PRAGMA table_info(incidentes)")}
            if "seguimiento_desde" not in columnas:
                self.db.execute("ALTER TABLE incidentes ADD COLUMN seguimiento_desde TEXT")
            if "estado_revision" not in columnas:
                self.db.execute("ALTER TABLE incidentes ADD COLUMN estado_revision TEXT NOT NULL DEFAULT 'pendiente'")
            if "version_revision" not in columnas:
                self.db.execute("ALTER TABLE incidentes ADD COLUMN version_revision INTEGER NOT NULL DEFAULT 0")
            if "campos_pendientes" not in columnas:
                self.db.execute("ALTER TABLE incidentes ADD COLUMN campos_pendientes TEXT NOT NULL DEFAULT '[]'")
            if "capturado_en" not in columnas:
                self.db.execute("ALTER TABLE incidentes ADD COLUMN capturado_en TEXT")
            columnas_fuentes = {fila["name"] for fila in self.db.execute("PRAGMA table_info(publicaciones)")}
            if "capturado_en" not in columnas_fuentes:
                self.db.execute("ALTER TABLE publicaciones ADD COLUMN capturado_en TEXT")
            self.db.execute(INVALIDAR_REVISION)
            self.db.execute(
                """UPDATE incidentes SET seguimiento_desde=COALESCE(
                       (SELECT MIN(date(valor), :hoy) FROM estado_local
                        WHERE clave='seguimiento:' || incidentes.id), :hoy
                   ) WHERE exportado=0 AND seguimiento_desde IS NULL""",
                self._ventana,
            )

    @contextmanager
    def ciclo_rss(self, inicio: datetime):
        with self.db:
            self.db.execute("UPDATE ciclos_rss SET estado='interrumpido' WHERE estado='en_curso'")
            cursor = self.db.execute("INSERT INTO ciclos_rss(inicio) VALUES (?)", (inicio.isoformat(),))
            self._ciclo_id = cursor.lastrowid
        resultado = {"completo": False}
        try:
            yield resultado
        finally:
            with self.db:
                self.db.execute("UPDATE ciclos_rss SET fin=?, estado=? WHERE id=?",
                                (datetime.now(timezone.utc).isoformat(),
                                 "completo" if resultado["completo"] else "incompleto", self._ciclo_id))
            self._ciclo_id = None

    def registrar_actividad(self, incidente_id: str, evento: str, detalle: str) -> None:
        with self.db:
            self._actividad(evento, detalle, incidente_id=incidente_id)

    def registrar_contraste(self, incidente_id: str, turno: str, fuentes: int) -> None:
        detalle = (f"Fuentes nuevas enviadas a revisión automática: {fuentes}." if fuentes
                   else "Sin fuentes nuevas que pudieran analizarse.")
        with self.db:
            self.db.execute(
                """INSERT INTO estado_local(clave,valor) VALUES (?,?)
                   ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor""",
                (f"seguimiento:{incidente_id}", turno),
            )
            self._actividad("Contraste de fuentes", detalle, incidente_id=incidente_id)

    def _actividad(self, evento, detalle="", *, incidente_id=None, enlace=None, cambios=None, fecha=None) -> None:
        self.db.execute(
            """INSERT INTO actividad_noticias(ciclo_id,incidente_id,enlace,fecha,evento,detalle,cambios)
               VALUES (?,?,?,?,?,?,?)""",
            (self._ciclo_id, incidente_id, enlace, fecha or datetime.now(timezone.utc).isoformat(), evento, detalle,
             json.dumps(cambios or {}, ensure_ascii=False)),
        )

    def _datos_evolucion(self, incidente_id: str) -> dict:
        fila = self.db.execute("SELECT * FROM incidentes WHERE id=?", (incidente_id,)).fetchone()
        if fila is None:
            return {}
        incidente = como_incidente(fila)
        valores = valores_revision(incidente, como_punto(fila, incidente))
        if incidente.fecha_publicacion:
            valores["fecha"] = f"{incidente.fecha.isoformat()} (publicación)"
        if incidente.detalles.get("ubicacion_en_revision"):
            valores["lugar"] = "Por revisar: las fuentes discrepan sobre el lugar"
        return valores

    def _cambios_automaticos(self, incidente_id: str, antes: dict, *, enlace=None) -> None:
        despues = self._datos_evolucion(incidente_id)
        cambios = {campo: {"antes": antes.get(campo), "despues": valor}
                   for campo, valor in despues.items() if antes.get(campo) != valor}
        if cambios:
            self._actividad("Datos actualizados", incidente_id=incidente_id, enlace=enlace, cambios=cambios)

    def guardar_captura_rss(self, publicaciones: list[Publicacion], fecha: str) -> None:
        with self.db:
            self.db.execute(COLA_RSS)
            self.db.execute("INSERT INTO capturas_rss(fecha,publicaciones) VALUES (?,?)",
                            (fecha, json.dumps([asdict(p) for p in publicaciones], ensure_ascii=False)))

    def hay_capturas_rss(self) -> bool:
        return self.db.execute("SELECT 1 FROM capturas_rss LIMIT 1").fetchone() is not None

    def incorporar_capturas_rss(self) -> int:
        capturas = self.db.execute("SELECT id,fecha,publicaciones FROM capturas_rss ORDER BY id").fetchall()
        for captura in capturas:
            publicaciones = [Publicacion(**datos) for datos in json.loads(captura["publicaciones"])]
            self.recibir(publicaciones, capturado_en=captura["fecha"])
            with self.db:
                self.db.execute("DELETE FROM capturas_rss WHERE id=?", (captura["id"],))
        return len(capturas)

    def recibir(self, publicaciones, *, capturado_en: str | None = None) -> None:
        self.db.create_function("texto_comparable", 1, normalizar, deterministic=True)
        with self.db:
            publicaciones = [publicacion for publicacion in publicaciones
                              if not self._fuente_retirada(publicacion.enlace)]
            self.db.executemany(
                """UPDATE publicaciones SET estado='pendiente', intentos=0, reintentar_desde=0
                   WHERE enlace=? AND incidente_id IS NULL AND estado IN ('revision','descartado')
                   AND enlace IN (SELECT enlace FROM fuentes_seguimiento)""",
                ((p.enlace,) for p in publicaciones),
            )
            self.db.executemany("DELETE FROM fuentes_seguimiento WHERE enlace=?",
                                ((p.enlace,) for p in publicaciones))
            for publicacion in publicaciones:
                previa = self.db.execute("SELECT 1 FROM publicaciones WHERE enlace=?",
                                         (publicacion.enlace,)).fetchone()
                cursor = self.db.execute(
                    f"""INSERT INTO publicaciones(enlace,titulo,descripcion,fecha_publicacion,fuente,capturado_en)
                       VALUES (:enlace,:titulo,:descripcion,:fecha_publicacion,:fuente,:capturado_en)
                       ON CONFLICT(enlace) DO UPDATE SET
                           titulo=excluded.titulo, descripcion=excluded.descripcion,
                           fecha_publicacion=COALESCE(NULLIF(excluded.fecha_publicacion,''),
                                                      publicaciones.fecha_publicacion),
                           fuente=excluded.fuente,
                           estado='pendiente', intentos=0, reintentar_desde=0
                       WHERE (publicaciones.incidente_id IS NULL OR EXISTS (
                           SELECT 1 FROM incidentes i WHERE i.id=publicaciones.incidente_id
                           AND ({SEGUIMIENTO_ABIERTO})
                       )) AND (
                           texto_comparable(publicaciones.titulo) != texto_comparable(excluded.titulo)
                           OR texto_comparable(publicaciones.descripcion)
                               != texto_comparable(excluded.descripcion)
                           OR (excluded.fecha_publicacion != '' AND
                               publicaciones.fecha_publicacion != excluded.fecha_publicacion)
                       )""",
                    {**asdict(publicacion), **self._ventana,
                     "capturado_en": capturado_en or datetime.now(timezone.utc).isoformat()},
                )
                if cursor.rowcount:
                    self._actividad("Publicación actualizada en RSS" if previa else "Publicación detectada en RSS",
                                    enlace=publicacion.enlace, fecha=capturado_en)

    def incidentes_pendientes(self) -> list[Incidente]:
        return [como_incidente(fila) for fila in self.sin_exportar()]

    def incidentes_en_seguimiento(self, fecha: str) -> list[Incidente]:
        filas = self.db.execute(
            f"SELECT i.* FROM incidentes i WHERE i.motivo=:motivo AND ({SEGUIMIENTO_ABIERTO}) ORDER BY i.rowid",
            {**self._ventana, "hoy": fecha, "motivo": Motivo.ACCIDENTE},
        )
        return [como_incidente(fila) for fila in filas]

    def necesita_fuente_seguimiento(self, enlace: str, incidente_id: str) -> bool:
        if self._fuente_retirada(enlace):
            return False
        fila = self.db.execute(
            """SELECT p.incidente_id, s.incidente_id AS objetivo FROM publicaciones p
               LEFT JOIN fuentes_seguimiento s ON s.enlace=p.enlace
               WHERE p.enlace=?""", (enlace,),
        ).fetchall()
        return not fila or all(f["incidente_id"] is None and f["objetivo"]
                               and f["objetivo"] != incidente_id for f in fila)

    def recibir_seguimiento(self, publicacion: Publicacion, incidente_id: str) -> None:
        with self.db:
            self.db.execute(
                """INSERT OR IGNORE INTO publicaciones(enlace,titulo,descripcion,fecha_publicacion,fuente,capturado_en)
                   VALUES (:enlace,:titulo,:descripcion,:fecha_publicacion,:fuente,:capturado_en)""",
                {**asdict(publicacion), "capturado_en": datetime.now(timezone.utc).isoformat()},
            )
            self.db.execute("INSERT OR IGNORE INTO fuentes_seguimiento VALUES (?,?)",
                            (publicacion.enlace, incidente_id))
            self._actividad("Fuente candidata encontrada", incidente_id=incidente_id,
                            enlace=publicacion.enlace)
            self.db.execute(
                """UPDATE publicaciones SET estado='pendiente'
                   WHERE enlace=? AND incidente_id IS NULL AND estado IN ('revision', 'descartado')""",
                (publicacion.enlace,),
            )

    def objetivos_seguimiento(self, enlace: str) -> set[str]:
        return {fila[0] for fila in self.db.execute(
            "SELECT incidente_id FROM fuentes_seguimiento WHERE enlace=?", (enlace,),
        )}

    def pendientes(self) -> list[tuple[Publicacion, int]]:
        filas = self.db.execute(
            """SELECT p.*, o.descripcion AS texto_original FROM publicaciones p
               LEFT JOIN textos_originales o USING(enlace)
               WHERE estado='pendiente' AND reintentar_desde <= unixepoch() ORDER BY p.rowid"""
        )
        return [(Publicacion(f["enlace"], f["titulo"], "\n\n".join(
                                texto for texto in (f["descripcion"], f["texto_original"]) if texto),
                             f["fecha_publicacion"], f["fuente"]), f["intentos"]) for f in filas]

    def fuentes_pendientes(self) -> list[Publicacion]:
        filas = self.db.execute(
            f"""SELECT p.* FROM publicaciones p JOIN incidentes i ON i.id=p.incidente_id
                WHERE ({SEGUIMIENTO_ABIERTO})
                AND p.estado IN ('registrado','vinculado','revision','pendiente')""",
            self._ventana,
        )
        return [Publicacion(f["enlace"], f["titulo"], f["descripcion"],
                            f["fecha_publicacion"], f["fuente"]) for f in filas]

    def actualizar_original(self, enlace: str, descripcion: str) -> None:
        with self.db:
            if not self.db.execute(
                f"""SELECT 1 FROM publicaciones p JOIN incidentes i ON i.id=p.incidente_id
                    WHERE p.enlace=:enlace AND ({SEGUIMIENTO_ABIERTO})""",
                {**self._ventana, "enlace": enlace},
            ).fetchone():
                return
            cambio = self.db.execute(
                """INSERT INTO textos_originales VALUES (?,?)
                   ON CONFLICT(enlace) DO UPDATE SET descripcion=excluded.descripcion
                   WHERE textos_originales.descripcion != excluded.descripcion""",
                (enlace, descripcion),
            )
            if cambio.rowcount:
                self._actividad("Texto original actualizado", enlace=enlace)
                self.db.execute(
                    """UPDATE publicaciones SET estado='pendiente', intentos=0, reintentar_desde=0
                       WHERE enlace=?""", (enlace,)
                )

    def guardar_texto_original(self, enlace: str, descripcion: str) -> None:
        with self.db:
            self.db.execute(
                """INSERT INTO textos_originales VALUES (?,?)
                   ON CONFLICT(enlace) DO UPDATE SET descripcion=excluded.descripcion""",
                (enlace, descripcion),
            )

    def aplazar(self, enlace: str, intentos: int, motivo: str) -> None:
        demora = min(3600, 60 * 2 ** min(intentos, 6))
        with self.db:
            if intentos >= 8:
                self._finalizar(enlace, "revision", "Reintentos agotados: " + motivo, {}, None)
                return
            self.db.execute(
                """UPDATE publicaciones SET intentos=?, motivo=?, reintentar_desde=unixepoch()+?
                   WHERE enlace=? AND estado='pendiente'""",
                (intentos, motivo, demora, enlace),
            )
            self._actividad("Procesamiento aplazado", motivo, enlace=enlace)

    def finalizar(self, enlace: str, estado: str, motivo: str, candidato: dict,
                  incidente_id: str | None = None) -> None:
        with self.db:
            self._finalizar(enlace, estado, motivo, candidato, incidente_id)

    def _finalizar(self, enlace, estado, motivo, candidato, incidente_id) -> None:
        previa = self.db.execute("SELECT incidente_id FROM publicaciones WHERE enlace=?", (enlace,)).fetchone()
        cursor = self.db.execute(
            """UPDATE publicaciones SET estado=?, motivo=?, candidato=?,
                   incidente_id=COALESCE(?, incidente_id)
               WHERE enlace=? AND estado='pendiente'""",
            (estado, motivo, json.dumps(candidato, ensure_ascii=False), incidente_id, enlace),
        )
        if cursor.rowcount != 1:
            raise ValueError("El enlace ya no está pendiente")
        if estado == "registrado":
            evento = "Noticia incorporada"
        elif estado == "vinculado":
            evento = "Fuente contrastada" if previa["incidente_id"] else "Fuente vinculada"
        elif estado == "revision":
            evento = "Por revisar"
        else:
            evento = "Fuente descartada"
        self._actividad(evento, motivo, incidente_id=incidente_id, enlace=enlace)

    def candidatos(self, incidente: Incidente, *, incluir_descartados: bool = True) -> list[Incidente]:
        ventana = timedelta(days=1)
        # En accidentes se mira todo el departamento: una zona mal leída no debe ocultar un repetido.
        zona = incidente.ubicacion.ubigeo
        if incidente.motivo == Motivo.ACCIDENTE:
            zona = zona[:2]
        filas = self.db.execute(
            """SELECT * FROM incidentes WHERE motivo=? AND fecha BETWEEN ? AND ?
               AND (ubigeo LIKE ? OR ? LIKE ubigeo || '%') AND (? OR estado_revision!='descartado')""",
            (incidente.motivo, (incidente.fecha - ventana).isoformat(),
             (incidente.fecha + ventana).isoformat(), zona + "%", zona, incluir_descartados),
        )
        return [replace(como_incidente(fila), textos=self._textos(fila["id"])) for fila in filas]

    def _textos(self, incidente_id: str) -> tuple[str, ...]:
        return tuple(f"{titulo}\n{descripcion}" for titulo, descripcion in self.db.execute(
            "SELECT titulo, descripcion FROM publicaciones WHERE incidente_id=? ORDER BY rowid LIMIT 40",
            (incidente_id,),
        ))

    def registrar_incidente(self, incidente: Incidente, candidato: dict,
                            coordenadas: Coordenadas | None) -> None:
        with self.db:
            self._guardar_incidente(incidente, coordenadas, exportado=False)
            self._observar(incidente.id, incidente.enlace, candidato)
            self._finalizar(incidente.enlace, "registrado", "", candidato, incidente.id)

    def registrar_hallazgo(self, incidente: Incidente, publicaciones: list[Publicacion]) -> tuple[str, bool]:
        enlaces = [publicacion.enlace for publicacion in publicaciones]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            conocidos = {fila[0] for fila in self.db.execute(
                f"""SELECT DISTINCT incidente_id FROM publicaciones WHERE incidente_id IS NOT NULL
                    AND enlace IN ({','.join('?' for _ in enlaces)})""", enlaces,
            )}
            if not conocidos:
                conocidos = {anterior.id for anterior in self.candidatos(incidente)
                             if normalizar(anterior.titulo) == normalizar(incidente.titulo)
                             and (anterior.ubicacion.ubigeo.startswith(incidente.ubicacion.ubigeo)
                                  or incidente.ubicacion.ubigeo.startswith(anterior.ubicacion.ubigeo))}
            if len(conocidos) > 1:
                raise ValueError("Las fuentes del hallazgo ya están asociadas a distintos incidentes")
            existente = next(iter(conocidos), None)
            identificador = existente or incidente.id
            if not existente:
                self._guardar_incidente(incidente, None, exportado=False)
                self._actividad("Noticia incorporada", incidente_id=identificador)
            for publicacion in publicaciones:
                cursor = self.db.execute(
                    """INSERT INTO publicaciones(enlace,titulo,descripcion,fecha_publicacion,fuente,estado,
                                                 incidente_id,capturado_en)
                       VALUES (:enlace,:titulo,:descripcion,:fecha_publicacion,:fuente,'vinculado',:incidente_id,
                               :capturado_en)
                       ON CONFLICT(enlace) DO UPDATE SET incidente_id=excluded.incidente_id,estado='vinculado',
                           intentos=0,reintentar_desde=0
                       WHERE publicaciones.incidente_id IS NULL""",
                    {**asdict(publicacion), "incidente_id": identificador,
                     "capturado_en": datetime.now(timezone.utc).isoformat()},
                )
                if cursor.rowcount:
                    self._actividad("Fuente vinculada", incidente_id=identificador, enlace=publicacion.enlace)
            return identificador, existente is None

    # --- Reagrupación de noticias repetidas ---

    def incidentes_agrupables(self, desde: date) -> list[dict]:
        filas = self.db.execute(
            """SELECT id, fecha, ubigeo, exportado, estado_revision FROM incidentes
               WHERE motivo=? AND fecha>=? AND id NOT LIKE 'historico-%'
               AND estado_revision!='descartado'""", (Motivo.ACCIDENTE, desde.isoformat()),
        ).fetchall()
        return [{"id": f["id"], "fecha": date.fromisoformat(f["fecha"]), "ubigeo": f["ubigeo"],
                 "cerrado": bool(f["exportado"]) or f["estado_revision"] == "aprobado",
                 "textos": textos} for f in filas if (textos := self._textos(f["id"]))]

    def noticias_agrupables(self) -> list[dict]:
        filas = self.db.execute(f"SELECT p.* FROM publicaciones p WHERE {NOTICIAS_EN_DUDA}",
                                {"accidente": Motivo.ACCIDENTE})
        return [{"antigua": f["estado"] == "descartado", "publicacion": Publicacion(f["enlace"], f["titulo"], f["descripcion"],
                                            f["fecha_publicacion"], f["fuente"]),
                 "candidato": json.loads(f["candidato"])} for f in filas]

    def _mover(self, enlace: str, incidente_id: str, motivo: str) -> None:
        candidato = self.db.execute("SELECT candidato FROM publicaciones WHERE enlace=?",
                                    (enlace,)).fetchone()["candidato"]
        self.db.execute("UPDATE publicaciones SET estado='vinculado', incidente_id=?, motivo=? WHERE enlace=?",
                        (incidente_id, motivo, enlace))
        self._observar(incidente_id, enlace, json.loads(candidato))
        self._actividad("Fuente vinculada", motivo, incidente_id=incidente_id, enlace=enlace)

    def fijar_fecha(self, incidente_id: str, fecha: date) -> None:
        """Una de sus noticias dice cuándo ocurrió: reemplaza la fecha tomada de la publicación."""
        with self.db:
            antes = self._datos_evolucion(incidente_id)
            self.db.execute(
                """UPDATE incidentes SET fecha=?, fecha_publicacion=0,
                       detalles=json_remove(detalles, '$.fecha_asumida')
                   WHERE id=? AND exportado=0""", (fecha.isoformat(), incidente_id))
            self._cambios_automaticos(incidente_id, antes)

    def dudar_de_la_fecha(self, incidente_id: str, motivo: str) -> None:
        with self.db:
            cambiada = self.db.execute(
                """UPDATE incidentes SET fecha_publicacion=1 WHERE id=? AND exportado=0
                   AND json_extract(detalles, '$.fecha_asumida') IS NOT NULL""", (incidente_id,))
            if cambiada.rowcount:
                self._actividad("Fecha por confirmar", motivo, incidente_id=incidente_id)

    def adjuntar(self, enlace: str, incidente_id: str, razon: str = "") -> None:
        with self.db:
            self._mover(enlace, incidente_id, "Repetida agrupada por el sistema" + (f": {razon}" if razon else ""))

    def fusionar(self, origen: str, destino: str, razon: str = "") -> None:
        with self.db:
            motivo = "Incidente repetido unido a este" + (f": {razon}" if razon else "")
            self._trasladar_fuentes(origen, destino, motivo)
            self.db.execute("UPDATE incidentes SET estado_revision='descartado' WHERE id=?", (origen,))
            self._actividad("Incidente repetido", f"Unido al incidente {destino}", incidente_id=origen)

    def _trasladar_fuentes(self, origen: str, destino: str, motivo: str) -> None:
        enlaces = self.db.execute("SELECT enlace FROM publicaciones WHERE incidente_id=?", (origen,)).fetchall()
        for fila in enlaces:
            self._mover(fila["enlace"], destino, motivo)

    def destinos_union(self, origen: str, ventana: VentanaBusqueda | None = None) -> list[dict]:
        return [dict(fila) for fila in self.db.execute(
            f"""SELECT i.id,i.titulo,i.fecha,i.provincia,i.distrito,i.exportado FROM incidentes i
                WHERE i.id!=:origen AND i.id NOT LIKE 'historico-%' AND i.motivo=:accidente
                AND i.estado_revision!='descartado' AND {INCIDENTE_EN_VENTANA}
                ORDER BY i.fecha DESC, i.rowid DESC""",
            {"origen": origen, "accidente": Motivo.ACCIDENTE, **limites_busqueda(ventana)})]

    def unir_por_persona(self, origen: str, destino: str, version: int, revisor: str,
                         ventana: VentanaBusqueda | None = None) -> None:
        parametros = {"origen": origen, "destino": destino, "version": version,
                      "accidente": Motivo.ACCIDENTE, **limites_busqueda(ventana)}
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            principal = self.db.execute(
                f"""SELECT i.titulo FROM incidentes i WHERE i.id=:destino AND i.id!=:origen
                    AND i.id NOT LIKE 'historico-%' AND i.motivo=:accidente
                    AND i.estado_revision!='descartado' AND {INCIDENTE_EN_VENTANA}""", parametros).fetchone()
            if principal is None:
                raise ValueError("Elige otro incidente disponible para conservar.")
            repetido = self.db.execute(
                f"""UPDATE incidentes AS i SET estado_revision='descartado',version_revision=version_revision+1
                    WHERE i.id=:origen AND i.id NOT LIKE 'historico-%' AND i.motivo=:accidente
                    AND i.exportado=0 AND i.estado_revision!='descartado' AND i.version_revision=:version
                    AND {INCIDENTE_EN_VENTANA} RETURNING titulo""", parametros).fetchone()
            if repetido is None:
                raise ValueError("El incidente repetido cambió o ya no se puede unir. Recarga la ficha.")
            motivo = f"Incidente repetido unido a «{principal['titulo']}» ({destino})"
            self._trasladar_fuentes(origen, destino, f"Unido por {revisor} desde «{repetido['titulo']}»")
            self.db.execute(
                """INSERT INTO historial_revision(incidente_id,version,fecha,revisor,estado,motivo,cambios)
                   VALUES (?,?,?,?,'descartado',?,'{}')""",
                (origen, version + 1, datetime.now(timezone.utc).isoformat(), revisor, motivo),
            )
            self._actividad("Incidente repetido", motivo, incidente_id=origen)
            self._actividad("Incidentes unidos", f"{revisor} unió «{repetido['titulo']}» ({origen}) a este incidente.",
                            incidente_id=destino)

    def crear_desde_revision(self, incidente: Incidente, candidato: dict, coordenadas: Coordenadas | None,
                             motivo: str = "Varias noticias coinciden: se creó el incidente") -> None:
        with self.db:
            self._guardar_incidente(incidente, coordenadas, exportado=False)
            self._mover(incidente.enlace, incidente.id, motivo)

    # --- Decisiones de una persona sobre "Por aclarar" ---

    def noticia_por_aclarar(self, enlace: str) -> tuple[Publicacion, dict] | None:
        f = self.db.execute(f"SELECT p.* FROM publicaciones p WHERE p.enlace=:enlace AND {NOTICIAS_POR_ACLARAR}",
                            {"enlace": enlace, "accidente": Motivo.ACCIDENTE}).fetchone()
        if f is None:
            return None
        return (Publicacion(f["enlace"], f["titulo"], f["descripcion"], f["fecha_publicacion"], f["fuente"]),
                json.loads(f["candidato"]))

    def incidentes_abiertos(self, ventana: VentanaBusqueda | None = None) -> list[dict]:
        """A cuáles se puede sumar una noticia."""
        return [dict(f) for f in self.db.execute(
            f"""SELECT i.id,i.titulo,i.fecha,i.provincia,i.distrito FROM incidentes i
                WHERE i.id NOT LIKE 'historico-%' AND i.motivo=:motivo AND i.exportado=0
                AND i.estado_revision!='descartado' AND {INCIDENTE_EN_VENTANA}
                ORDER BY i.fecha DESC, i.rowid DESC""",
            {"motivo": Motivo.ACCIDENTE, **limites_busqueda(ventana)})]

    def incidente_abierto(self, incidente_id: str) -> Incidente | None:
        f = self.db.execute("""SELECT * FROM incidentes WHERE id=? AND exportado=0
                               AND estado_revision!='descartado' AND id NOT LIKE 'historico-%'""",
                            (incidente_id,)).fetchone()
        return como_incidente(f) if f else None

    def descartar_noticia(self, enlace: str, revisor: str) -> None:
        with self.db:
            motivo = f"Una persona: no es accidente vehicular ({revisor})"
            self.db.execute("UPDATE publicaciones SET estado='descartado', motivo=? WHERE enlace=?",
                            (motivo, enlace))
            self._actividad("Fuente descartada", motivo, enlace=enlace)

    def vincular_por_persona(self, enlace: str, incidente_id: str, revisor: str) -> None:
        with self.db:
            self._mover(enlace, incidente_id, f"Una persona: es el mismo hecho ({revisor})")

    def marcar_repetida(self, enlace: str, representante: str) -> None:
        with self.db:
            motivo = "Repetida de otra noticia en revisión: " + representante
            self.db.execute("UPDATE publicaciones SET estado='descartado', motivo=? WHERE enlace=?",
                            (motivo, enlace))
            self._actividad("Fuente descartada", motivo, enlace=enlace)

    def incidente_y_precision(self, incidente_id: str) -> tuple[Incidente, str, str]:
        fila = self.db.execute("SELECT * FROM incidentes WHERE id=?", (incidente_id,)).fetchone()
        incidente = como_incidente(fila)
        return (incidente, incidente.detalles.get("precision_coordenadas", "administrativa"),
                incidente.detalles.get("lugar", ""))

    def mejorar_punto(self, incidente_id: str, lugar: str, punto: Coordenadas) -> None:
        with self.db:
            antes = self._datos_evolucion(incidente_id)
            self.db.execute(
                """UPDATE incidentes SET latitud=?, longitud=?, fuente_coordenadas=?,
                       detalles=json_set(detalles, '$.lugar', ?, '$.precision_coordenadas', ?)
                   WHERE id=? AND exportado=0""",
                (punto.latitud, punto.longitud, punto.fuente, lugar, punto.precision, incidente_id))
            self._cambios_automaticos(incidente_id, antes)

    def candidatos_de(self, incidente_id: str) -> list[tuple[str, dict]]:
        """Lo que se leyó de cada una de sus fuentes, de la más antigua a la más nueva."""
        return [(f["enlace"], json.loads(f["candidato"] or "{}")) for f in self.db.execute(
            "SELECT enlace,candidato FROM publicaciones WHERE incidente_id=? ORDER BY fecha_publicacion,rowid", (incidente_id,))]

    def para_alimentar(self, incidente_id: str) -> tuple[Incidente, Coordenadas | None, set[str]] | None:
        """El incidente, su punto y los campos que ya corrigió una persona. None si está cerrado o aprobado."""
        fila = self.db.execute(
            """SELECT * FROM incidentes WHERE id=? AND exportado=0
               AND estado_revision IN ('pendiente','requiere_correccion')""", (incidente_id,)).fetchone()
        if fila is None:
            return None
        tocados = {campo for h in self.db.execute("SELECT cambios FROM historial_revision WHERE incidente_id=?", (incidente_id,))
                   for campo in json.loads(h["cambios"])}
        incidente = como_incidente(fila)
        return incidente, como_punto(fila, incidente), tocados

    def aplicar_fuente(self, incidente: Incidente, punto: Coordenadas | None, enlace: str) -> None:
        detalles, lugar = dict(incidente.detalles), incidente.ubicacion
        if punto:
            detalles["precision_coordenadas"] = punto.precision
        with self.db:
            antes = self._datos_evolucion(incidente.id)
            self.db.execute(
                """UPDATE incidentes SET detalles=?,ubigeo=?,departamento=?,provincia=?,distrito=?,fecha=?,fecha_publicacion=?
                   WHERE id=? AND exportado=0""",
                (json.dumps(detalles, ensure_ascii=False), lugar.ubigeo, lugar.departamento, lugar.provincia,
                 lugar.distrito, incidente.fecha.isoformat(), incidente.fecha_publicacion, incidente.id))
            if punto:
                self.db.execute("UPDATE incidentes SET latitud=?,longitud=?,fuente_coordenadas=? WHERE id=?",
                                (punto.latitud, punto.longitud, punto.fuente, incidente.id))
            self._cambios_automaticos(incidente.id, antes, enlace=enlace)

    def anotar_diferencia(self, incidente_id: str, enlace: str, detalle: str) -> None:
        """Una sola vez por noticia y dato."""
        with self.db:
            if not self.db.execute("SELECT 1 FROM actividad_noticias WHERE incidente_id=? AND enlace=? AND detalle=?",
                                   (incidente_id, enlace, detalle)).fetchone():
                self._actividad("Dato distinto en otra fuente", detalle, incidente_id=incidente_id, enlace=enlace)

    def de_modulo(self, clave: str) -> dict[str, dict]:
        return {f["id"]: dict(f) for f in self.db.execute(
            f"SELECT * FROM incidentes i WHERE {DE_MODULO} AND json_extract(i.detalles, '$.modulo')=?", (clave,))}

    def historicos(self, motivo: Motivo) -> list[Incidente]:
        """Lo que ya estaba escrito en el Excel de Incidentes."""
        return [como_incidente(f) for f in self.db.execute(
            "SELECT * FROM incidentes WHERE motivo=? AND id LIKE 'historico-%'", (motivo,))]

    def guardar_de_modulo(self, incidente: Incidente, detalles: dict, punto: Coordenadas | None, estado: str) -> bool:
        lugar = incidente.ubicacion
        valores = dict(motivo=incidente.motivo.value, fecha=incidente.fecha.isoformat(), fecha_publicacion=0, ubigeo=lugar.ubigeo,
                       departamento=lugar.departamento, provincia=lugar.provincia, distrito=lugar.distrito,
                       titulo=incidente.titulo, enlace=incidente.enlace, detalles=json.dumps(detalles, ensure_ascii=False),
                       latitud=punto.latitud if punto else None, longitud=punto.longitud if punto else None,
                       fuente_coordenadas=punto.fuente if punto else None, estado_revision=estado)
        with self.db:
            previo = self.db.execute("SELECT * FROM incidentes WHERE id=?", (incidente.id,)).fetchone()
            if previo is None:
                valores |= dict(id=incidente.id, campos_pendientes="[]", capturado_en=datetime.now(timezone.utc).isoformat())
                self.db.execute(f"INSERT INTO incidentes({','.join(valores)}) VALUES ({','.join('?' * len(valores))})",
                                tuple(valores.values()))
                self._actividad("Recibido de su BD", detalles["modulo"], incidente_id=incidente.id)
                return True
            if previo["exportado"] or all(previo[k] == v for k, v in valores.items()):
                return False
            antes = self._datos_evolucion(incidente.id)
            self.db.execute(f"UPDATE incidentes SET {','.join(k + '=?' for k in valores)},version_revision=version_revision+1 WHERE id=?",
                            (*valores.values(), incidente.id))
            self._cambios_automaticos(incidente.id, antes)
            return True

    def estado_de_modulo(self, incidente_id: str, estado: str) -> None:
        with self.db:
            self.db.execute("UPDATE incidentes SET estado_revision=?,version_revision=version_revision+1 WHERE id=? AND exportado=0",
                            (estado, incidente_id))

    def decidir_de_modulo(self, incidente_id: str, decision: str, estado: str) -> None:
        with self.db:
            self.db.execute("""UPDATE incidentes SET detalles=json_set(detalles, '$.decision', ?), estado_revision=?,
                               version_revision=version_revision+1 WHERE id=? AND exportado=0""", (decision, estado, incidente_id))

    def incidente_vinculado(self, enlace: str) -> Incidente | None:
        fila = self.db.execute(
            """SELECT i.* FROM incidentes i JOIN publicaciones p ON p.incidente_id=i.id
               WHERE p.enlace=?""", (enlace,)
        ).fetchone()
        return como_incidente(fila) if fila else None

    def seguimiento_abierto(self, incidente_id: str) -> bool:
        return self.db.execute(
            f"SELECT 1 FROM incidentes i WHERE i.id=:id AND ({SEGUIMIENTO_ABIERTO})",
            {**self._ventana, "id": incidente_id},
        ).fetchone() is not None

    def _observar(self, incidente_id: str, enlace: str, datos: dict) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO observaciones VALUES (?,?,?)",
            (incidente_id, enlace, json.dumps(datos, ensure_ascii=False, sort_keys=True)),
        )

    def vincular(self, incidente: Incidente, candidato: dict, anterior: Incidente,
                 coordenadas: Coordenadas | None) -> None:
        with self.db:
            self._observar(anterior.id, incidente.enlace, candidato)
            if self.seguimiento_abierto(anterior.id):
                antes = self._datos_evolucion(anterior.id)
                motivo = self._enriquecer(incidente, anterior, coordenadas)
                self._cambios_automaticos(anterior.id, antes, enlace=incidente.enlace)
            else:
                motivo = "Mismo incidente"
            self._finalizar(incidente.enlace, "vinculado", motivo, candidato, anterior.id)

    def _enriquecer(self, nuevo: Incidente, anterior: Incidente,
                    coordenadas: Coordenadas | None) -> str:
        detalles = anterior.detalles.copy()
        actualizar_lugar = lugar_mas_preciso(nuevo, anterior)
        for campo, valor in nuevo.detalles.items():
            if campo in ("etapa", "precision_lugar", "fecha_asumida", *PISTAS_EXTRA):
                continue
            previo = detalles.get(campo)
            if campo in ("lugar", "ruta_km") and discrepan_en_lugar(nuevo, anterior, campo):
                detalles.pop(campo)
                detalles["ubicacion_en_revision"] = "1"
            elif campo in ("lugar", "ruta_km") and actualizar_lugar:
                if campo == "lugar" and previo:
                    detalles.setdefault("referencia", previo)
                detalles[campo] = valor
            elif not previo:
                detalles[campo] = valor
        if nuevo.detalles.get("precision_lugar") and (actualizar_lugar or "precision_lugar" not in detalles):
            detalles["precision_lugar"] = nuevo.detalles["precision_lugar"]
        # Las pistas se toman en bloque de una sola fuente para no cruzar datos.
        nuevas = {c: v for c, v in nuevo.detalles.items() if c in PISTAS_EXTRA}
        if actualizar_lugar or not any(c in detalles for c in PISTAS_EXTRA if c != "contexto_ubicacion"):
            if nuevas:
                for campo in PISTAS_EXTRA:
                    detalles.pop(campo, None)
                detalles.update(nuevas)
        conflicto = "ubicacion_en_revision" in detalles
        if conflicto:
            for campo in PISTAS_EXTRA:
                detalles.pop(campo, None)
            detalles.pop("lugar", None)
            detalles.pop("ruta_km", None)
            if coordenadas and coordenadas.precision != "administrativa":
                coordenadas = None
        ubicacion = max((anterior.ubicacion, nuevo.ubicacion), key=lambda u: len(u.ubigeo))
        corroborada = fecha_flexible(anterior) and not fecha_flexible(nuevo)
        if corroborada:
            detalles.pop("fecha_asumida", None)
        fecha = nuevo.fecha if corroborada else anterior.fecha
        coordenadas_previas = self.db.execute(
            "SELECT latitud, longitud, fuente_coordenadas FROM incidentes WHERE id=?", (anterior.id,),
        ).fetchone()
        previa = detalles.get("precision_coordenadas", "exacta")
        conservar = coordenadas_previas["latitud"] is not None and (
            not conflicto or previa == "administrativa"
        )
        reemplazar = coordenadas and (
            not conservar or PRECISION[coordenadas.precision] > PRECISION[previa]
            or (coordenadas.precision == previa == "administrativa" and ubicacion != anterior.ubicacion)
        )
        if reemplazar:
            lat, lon, fuente = coordenadas.latitud, coordenadas.longitud, coordenadas.fuente
            detalles["precision_coordenadas"] = coordenadas.precision
        elif conservar:
            lat, lon, fuente = coordenadas_previas
        else:
            lat = lon = fuente = None
            detalles.pop("precision_coordenadas", None)
        self.db.execute(
            """UPDATE incidentes SET detalles=?, ubigeo=?, departamento=?, provincia=?, distrito=?,
                   fecha=?, fecha_publicacion=?,
                   latitud=?, longitud=?, fuente_coordenadas=?
               WHERE id=? AND exportado=0""",
            (json.dumps(detalles, ensure_ascii=False), ubicacion.ubigeo, ubicacion.departamento,
             ubicacion.provincia, ubicacion.distrito, fecha.isoformat(),
             anterior.fecha_publicacion and not corroborada,
             lat, lon, fuente, anterior.id),
        )
        return "Ubicación puntual en revisión por discrepancia" if conflicto else "Mismo incidente"

    def importar_historico(self, registros) -> None:
        with self.db:
            for incidente in registros:
                existe = self.db.execute(
                    "SELECT incidente_id FROM publicaciones WHERE enlace=?", (incidente.enlace,)
                ).fetchone()
                if existe is not None and existe["incidente_id"]:
                    continue
                self._guardar_incidente(incidente, None, exportado=True)
                self.db.execute(
                    """INSERT INTO publicaciones(enlace,titulo,descripcion,fecha_publicacion,fuente,estado,incidente_id)
                       VALUES (?,?,'','','Excel','historico',?)
                       ON CONFLICT(enlace) DO UPDATE SET estado='historico', incidente_id=excluded.incidente_id
                       WHERE publicaciones.incidente_id IS NULL""",
                    (incidente.enlace, incidente.titulo, incidente.id),
                )
            self.db.execute(
                "INSERT OR REPLACE INTO estado_local(clave,valor) VALUES ('historico_importado','1')"
            )

    def historico_importado(self) -> bool:
        return self.estado("historico_importado") is not None

    def estado(self, clave: str) -> str | None:
        fila = self.db.execute("SELECT valor FROM estado_local WHERE clave=?", (clave,)).fetchone()
        return fila["valor"] if fila else None

    def guardar_estado(self, clave: str, valor: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO estado_local VALUES (?,?)", (clave, valor))

    def reprocesar(self, enlace: str) -> bool:
        with self.db:
            fila = self.db.execute(
                """UPDATE publicaciones SET estado='pendiente', intentos=0, reintentar_desde=0
                   WHERE enlace=? AND estado IN ('revision','descartado')""", (enlace,)
            )
            return fila.rowcount == 1

    def _guardar_incidente(self, incidente: Incidente, coordenadas: Coordenadas | None,
                          *, exportado: bool) -> None:
        lugar = incidente.ubicacion
        detalles = incidente.detalles.copy()
        if coordenadas:
            detalles["precision_coordenadas"] = coordenadas.precision
        self.db.execute(
            """INSERT INTO incidentes (
                   id,motivo,fecha,fecha_publicacion,ubigeo,departamento,provincia,distrito,
                   titulo,enlace,detalles,latitud,longitud,fuente_coordenadas,exportado,seguimiento_desde,
                   campos_pendientes,capturado_en
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (incidente.id, incidente.motivo, incidente.fecha.isoformat(), incidente.fecha_publicacion,
             lugar.ubigeo, lugar.departamento, lugar.provincia, lugar.distrito, incidente.titulo,
             incidente.enlace, json.dumps(detalles, ensure_ascii=False),
             coordenadas.latitud if coordenadas else None, coordenadas.longitud if coordenadas else None,
             coordenadas.fuente if coordenadas else None, exportado,
             None if exportado else self.hoy.isoformat(),
             json.dumps(["fecha"] if incidente.fecha_publicacion and not exportado else []),
             None if exportado else datetime.now(timezone.utc).isoformat()),
        )

    def completar_coordenadas(self, incidente_id: str, coordenadas: Coordenadas) -> None:
        with self.db:
            antes = self._datos_evolucion(incidente_id)
            cursor = self.db.execute(
                f"""UPDATE incidentes AS i SET latitud=:latitud, longitud=:longitud,
                       fuente_coordenadas=:fuente, detalles=json_set(detalles, '$.precision_coordenadas', :precision)
                   WHERE i.id=:id AND (
                       i.latitud IS NULL OR i.longitud IS NULL OR
                       :nivel > CASE json_extract(i.detalles, '$.precision_coordenadas')
                           WHEN 'administrativa' THEN 1 WHEN 'referencia' THEN 2 ELSE 3 END
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM historial_revision h WHERE h.incidente_id=i.id
                       AND json_type(h.cambios, '$.coordenadas') IS NOT NULL
                   ) AND ({SEGUIMIENTO_ABIERTO})""",
                {**self._ventana, "latitud": coordenadas.latitud, "longitud": coordenadas.longitud,
                 "fuente": coordenadas.fuente, "precision": coordenadas.precision,
                 "nivel": PRECISION[coordenadas.precision], "id": incidente_id},
            )
            if cursor.rowcount:
                self._cambios_automaticos(incidente_id, antes)

    def por_exportar(self) -> list[dict]:
        return [dict(fila) for fila in self.db.execute(
            f"""SELECT * FROM incidentes i WHERE exportado=0 AND estado_revision='aprobado' AND (motivo=? OR {DE_MODULO})
               ORDER BY rowid""", (Motivo.ACCIDENTE,),
        )]

    def sin_exportar(self) -> list[dict]:
        return [dict(fila) for fila in self.db.execute(
            "SELECT * FROM incidentes WHERE exportado=0 AND estado_revision!='descartado' ORDER BY rowid"
        )]

    def bandeja_revision(self) -> list[dict]:
        return [dict(fila) for fila in self.db.execute(
            f"""SELECT i.id,i.titulo,i.motivo,i.fecha,({ESTADO_REVISION}) AS estado_revision,i.version_revision,
                      (SELECT count(*) FROM publicaciones p WHERE p.incidente_id=i.id) AS fuentes
               FROM incidentes i WHERE i.exportado=0 AND i.motivo=?
               AND i.estado_revision IN ('pendiente','requiere_correccion') ORDER BY i.rowid""", (Motivo.ACCIDENTE,),
        )]

    def resumen_bandeja(self, ventana: VentanaBusqueda | None = None) -> dict[str, int]:
        filas = self.db.execute(
            f"""SELECT ({ESTADO_REVISION}) AS estado,
                       count(*) AS total FROM incidentes i
                WHERE id NOT LIKE 'historico-%' AND (motivo=:motivo_operativo OR {DE_MODULO}) AND {INCIDENTE_EN_VENTANA}
                GROUP BY 1""", {"motivo_operativo": Motivo.ACCIDENTE, **limites_busqueda(ventana)},
        )
        return {fila["estado"]: fila["total"] for fila in filas}

    def listar_bandeja(self, estado: str, busqueda: str, pagina: int, tamano: int,
                       ventana: VentanaBusqueda | None = None, *,
                       motivo: str = "") -> tuple[list[dict], int]:
        self.db.create_function("normalizar_busqueda", 1, normalizar, deterministic=True)
        base = f"""
            SELECT i.id,i.titulo,i.motivo,i.fecha,i.fecha_publicacion,i.departamento,i.provincia,i.distrito,
                   i.rowid AS orden_captura,i.capturado_en,
                   json_extract(i.detalles, '$.modulo') AS modulo, json_extract(i.detalles, '$.caso') AS caso,
                   json_extract(i.detalles, '$.fuentes') AS fuentes_modulo,
                   ({ESTADO_REVISION}) AS estado
            FROM incidentes i WHERE i.id NOT LIKE 'historico-%' AND (i.motivo=:motivo_operativo OR {DE_MODULO})
                AND (:motivo='' OR i.motivo=:motivo)
                AND {INCIDENTE_EN_VENTANA}
        """
        filtros = """
            FROM casos WHERE ((:estado='' AND estado!='descartado') OR estado=:estado)
            AND (:busqueda='' OR instr(normalizar_busqueda(
                  titulo || ' ' || departamento || ' ' || provincia || ' ' || distrito || ' ' || motivo
            ), :busqueda)>0)
        """
        parametros = {"estado": estado, "busqueda": normalizar(busqueda),
                      "motivo_operativo": Motivo.ACCIDENTE, "motivo": motivo,
                      "limite": tamano, "salto": (pagina - 1) * tamano, **limites_busqueda(ventana)}
        total = self.db.execute(f"WITH casos AS ({base}) SELECT count(*) {filtros}", parametros).fetchone()[0]
        filas = self.db.execute(
            f"""WITH casos AS ({base})
                SELECT casos.*, coalesce(casos.fuentes_modulo,
                           (SELECT count(*) FROM publicaciones p WHERE p.incidente_id=casos.id)) AS fuentes,
                       (SELECT max(fecha) FROM (
                           SELECT casos.capturado_en AS fecha
                           UNION ALL
                           SELECT a.fecha FROM actividad_noticias a
                           WHERE a.incidente_id=casos.id AND a.evento IN ('Datos actualizados', 'Fuente vinculada')
                           UNION ALL
                           SELECT h.fecha FROM historial_revision h WHERE h.incidente_id=casos.id
                           AND EXISTS (
                               SELECT 1 FROM json_each(h.cambios) c
                               WHERE json_extract(c.value, '$.anterior') IS NOT json_extract(c.value, '$.posterior')
                           )
                       )) AS actualizado_en,
                       (SELECT max(a.fecha) FROM actividad_noticias a
                        WHERE a.incidente_id=casos.id AND a.evento='Contraste de fuentes') AS revisado_en
                {filtros} ORDER BY casos.fecha ASC, casos.orden_captura ASC
                LIMIT :limite OFFSET :salto""", parametros,
        )
        return [dict(fila) for fila in filas], total

    def cantidad_noticias_por_aclarar(self, ventana: VentanaBusqueda | None = None) -> int:
        self.db.create_function("fecha_publicada_lima", 1, fecha_publicada_lima, deterministic=True)
        return self.db.execute(
            f"SELECT count(*) FROM publicaciones p WHERE {NOTICIAS_POR_ACLARAR} AND {PUBLICACION_EN_VENTANA}",
            {"accidente": Motivo.ACCIDENTE, **limites_busqueda(ventana)},
        ).fetchone()[0]

    def listar_noticias_por_aclarar(self, busqueda: str, pagina: int, tamano: int,
                                  ventana: VentanaBusqueda | None = None) -> tuple[list[dict], int]:
        self.db.create_function("normalizar_busqueda", 1, normalizar, deterministic=True)
        self.db.create_function("fecha_publicada_lima", 1, fecha_publicada_lima, deterministic=True)
        filtros = f"""FROM publicaciones p WHERE {NOTICIAS_POR_ACLARAR}
                       AND {PUBLICACION_EN_VENTANA}
                       AND (:busqueda='' OR instr(normalizar_busqueda(p.titulo || ' ' || p.fuente), :busqueda)>0)"""
        parametros = {"accidente": Motivo.ACCIDENTE, "busqueda": normalizar(busqueda),
                      "limite": tamano, "salto": (pagina - 1) * tamano, **limites_busqueda(ventana)}
        total = self.db.execute(f"SELECT count(*) {filtros}", parametros).fetchone()[0]
        filas = self.db.execute(
            f"""SELECT titulo,enlace,fuente,fecha_publicacion,motivo,candidato,
                       COALESCE((SELECT max(a.fecha) FROM actividad_noticias a
                                 WHERE a.enlace=p.enlace AND a.evento='Publicación actualizada en RSS'),
                                p.capturado_en) AS actualizado_en,
                       (SELECT max(a.fecha) FROM actividad_noticias a
                        WHERE a.enlace=p.enlace AND a.evento='Por revisar') AS revisado_en
                {filtros}
                ORDER BY fecha_publicada_lima(p.fecha_publicacion) ASC NULLS LAST,
                         julianday(p.fecha_publicacion) ASC NULLS LAST, p.rowid ASC
                LIMIT :limite OFFSET :salto""", parametros,
        )
        return [dict(fila) | {"posibles_duplicados": json.loads(fila["candidato"]).get("posibles_duplicados", []),
                              "actividad": self._evolucion(enlace=fila["enlace"])}
                for fila in filas], total

    def ultimo_ciclo_rss(self) -> dict | None:
        fila = self.db.execute("SELECT inicio,fin,estado FROM ciclos_rss ORDER BY id DESC LIMIT 1").fetchone()
        return dict(fila) if fila else None

    def situacion_rss(self) -> dict:
        """Última consulta, última completa y noticias en cola, para la página de estado del front."""
        ultimo = self.ultimo_ciclo_rss()
        correcto = self.db.execute("SELECT inicio FROM ciclos_rss WHERE estado='completo' ORDER BY id DESC LIMIT 1").fetchone()
        pendientes = [dict(f) for f in self.db.execute(
            "SELECT enlace,titulo,fuente,intentos,COALESCE(motivo,'') AS error FROM publicaciones "
            "WHERE estado='pendiente' ORDER BY rowid DESC")]
        return dict(ultimo=ultimo and ultimo | {"fallos": []}, correcto=correcto["inicio"] if correcto else "",
                    pendientes=len(pendientes), fallidas=0,
                    con_fallo=[p | {"estado": "pendiente", "clase": "temporal"} for p in pendientes if p["intentos"]][:100])

    def _evolucion(self, *, incidente_id=None, enlace=None) -> list[dict]:
        filas = self.db.execute(
            """SELECT a.fecha,a.evento,a.detalle,a.cambios,c.inicio AS ciclo,
                      p.fuente,p.titulo AS titulo_fuente
               FROM actividad_noticias a LEFT JOIN ciclos_rss c ON c.id=a.ciclo_id
               LEFT JOIN publicaciones p ON p.enlace=a.enlace
               WHERE a.enlace=:enlace OR a.incidente_id=:id OR (
                   a.incidente_id IS NULL AND a.enlace IN (
                       SELECT enlace FROM publicaciones WHERE incidente_id=:id
                       UNION SELECT enlace FROM fuentes_seguimiento WHERE incidente_id=:id
                   )
               ) ORDER BY a.id DESC""",
            {"id": incidente_id, "enlace": enlace},
        )
        return [dict(fila) | {"cambios": json.loads(fila["cambios"])} for fila in filas]

    def historial_reciente(self, pagina: int, tamano: int,
                          ventana: VentanaBusqueda | None = None) -> tuple[list[dict], int]:
        datos = {"limite": tamano, "salto": (pagina - 1) * tamano, "accidente": Motivo.ACCIDENTE,
                 **limites_busqueda(ventana)}
        alcance = f"""FROM historial_revision h JOIN incidentes i ON i.id=h.incidente_id
                      WHERE i.motivo=:accidente AND {INCIDENTE_EN_VENTANA}"""
        total = self.db.execute(f"SELECT count(*) {alcance}", datos).fetchone()[0]
        filas = self.db.execute(
            f"""SELECT h.id,h.incidente_id,h.fecha,h.revisor,h.estado,h.motivo,h.cambios,i.titulo {alcance}
                ORDER BY h.id DESC LIMIT :limite OFFSET :salto""", datos,
        )
        return [dict(fila) | {"cambios": json.loads(fila["cambios"])} for fila in filas], total

    def caso_revision(self, incidente_id: str) -> dict:
        fila = self.db.execute(
            f"SELECT i.*, ({ESTADO_REVISION}) AS estado FROM incidentes i WHERE i.id=?", (incidente_id,),
        ).fetchone()
        if fila is None:
            raise ValueError("No existe ese incidente")
        incidente = como_incidente(fila)
        punto = como_punto(fila, incidente)
        fuentes = []
        for fuente in self.db.execute(
            """SELECT p.enlace,p.titulo,p.descripcion,p.fecha_publicacion,p.capturado_en,p.fuente,
                      o.descripcion AS original
               FROM publicaciones p LEFT JOIN textos_originales o USING(enlace)
               WHERE p.incidente_id=? ORDER BY p.enlace!=?,p.rowid""", (incidente_id, incidente.enlace),
        ):
            texto = "\n\n".join(dict.fromkeys(
                parte for parte in (fuente["titulo"], fuente["descripcion"], fuente["original"]) if parte
            ))
            fuentes.append({clave: fuente[clave]
                            for clave in ("enlace", "titulo", "fuente", "fecha_publicacion", "capturado_en")}
                           | {"texto": texto})
        historial = [
            dict(evento) | {"cambios": json.loads(evento["cambios"])}
            for evento in self.db.execute(
                """SELECT id,version,fecha,revisor,estado,motivo,cambios FROM historial_revision
                   WHERE incidente_id=? ORDER BY version DESC""", (incidente_id,),
            )
        ]
        sugerencias = {
            sugerencia["campo"]: json.loads(sugerencia["resultado"])
            for sugerencia in self.db.execute(
                "SELECT campo,resultado FROM sugerencias_revision WHERE incidente_id=? AND version=?",
                (incidente_id, fila["version_revision"]),
            )
        }
        pendientes = set(json.loads(fila["campos_pendientes"]))
        if incidente.fecha_publicacion and not fila["exportado"]:
            pendientes.add("fecha")
        elif "fecha" in pendientes:
            ultima_fecha = next((evento["cambios"]["fecha"] for evento in historial
                                 if "fecha" in evento["cambios"]), {})
            if ultima_fecha.get("resuelto") is not False:
                pendientes.discard("fecha")
        return {"incidente": incidente, "coordenadas": punto, "version": fila["version_revision"],
                "estado": fila["estado"],
                "exportado": bool(fila["exportado"]), "fuentes": fuentes, "historial": historial,
                "capturado_en": fila["capturado_en"], "actividad": self._evolucion(incidente_id=incidente_id),
                "sugerencias": sugerencias,
                "campos_pendientes": sorted(pendientes)}

    def guardar_sugerencia(self, sugerencia: dict) -> None:
        with self.db:
            cursor = self.db.execute(
                """INSERT INTO sugerencias_revision(incidente_id,version,campo,fecha,resultado)
                   SELECT id,version_revision,?,?,? FROM incidentes
                   WHERE id=? AND version_revision=? AND exportado=0 AND estado_revision!='descartado'
                   ON CONFLICT(incidente_id,version,campo) DO UPDATE SET
                       fecha=excluded.fecha, resultado=excluded.resultado""",
                (sugerencia["campo"], datetime.now(timezone.utc).isoformat(),
                 json.dumps(sugerencia, ensure_ascii=False), sugerencia["incidente"], sugerencia["version"]),
            )
            if cursor.rowcount != 1:
                raise ValueError("El incidente cambió durante la consulta. Carga su estado actual")

    def guardar_revision(self, incidente: Incidente, punto: Coordenadas | None, version: int,
                         estado: str, revisor: str, motivo: str, cambios: dict, pendientes: list[str]) -> int:
        detalles = incidente.detalles.copy()
        if punto:
            detalles["precision_coordenadas"] = punto.precision
        else:
            detalles.pop("precision_coordenadas", None)
        lugar = incidente.ubicacion
        with self.db:
            cursor = self.db.execute(
                """UPDATE incidentes SET motivo=?,fecha=?,fecha_publicacion=?,ubigeo=?,departamento=?,
                       provincia=?,distrito=?,titulo=?,detalles=?,latitud=?,longitud=?,fuente_coordenadas=?,
                       estado_revision=?,campos_pendientes=?,version_revision=version_revision+1
                   WHERE id=? AND exportado=0 AND estado_revision!='descartado' AND version_revision=?""",
                (incidente.motivo, incidente.fecha.isoformat(), incidente.fecha_publicacion,
                 lugar.ubigeo, lugar.departamento, lugar.provincia, lugar.distrito, incidente.titulo,
                 json.dumps(detalles, ensure_ascii=False), punto.latitud if punto else None,
                 punto.longitud if punto else None, punto.fuente if punto else None,
                 estado, json.dumps(pendientes), incidente.id, version),
            )
            if cursor.rowcount != 1:
                raise ValueError("El incidente cambió durante la revisión. Carga su estado actual")
            self.db.execute(
                """INSERT INTO historial_revision(incidente_id,version,fecha,revisor,estado,motivo,cambios)
                   VALUES (?,?,?,?,?,?,?)""",
                (incidente.id, version + 1, datetime.now(timezone.utc).isoformat(), revisor, estado, motivo,
                 json.dumps(cambios, ensure_ascii=False)),
            )
        return version + 1

    def ejemplos_revision(self, campo: str | None = None, ventana: VentanaBusqueda | None = None) -> list[dict]:
        filas = self.db.execute(
            f"""WITH cambios AS (
                   SELECT h.id,h.incidente_id,i.motivo,i.distrito,i.titulo,j.key AS campo,j.value AS cambio,
                          row_number() OVER (PARTITION BY h.incidente_id,j.key ORDER BY h.version DESC) AS orden
                   FROM historial_revision h JOIN incidentes i ON i.id=h.incidente_id, json_each(h.cambios) j
                   WHERE i.estado_revision='aprobado' AND i.motivo=:motivo AND (:campo IS NULL OR j.key=:campo)
                       AND {INCIDENTE_EN_VENTANA}
               )
               SELECT id,incidente_id,motivo,distrito,titulo,campo,cambio FROM cambios
               WHERE orden=1 AND json_extract(cambio, '$.resuelto')=1
               AND COALESCE(json_extract(cambio, '$.derivado'), 0)=0
               ORDER BY id DESC LIMIT 60""", {"campo": campo, "motivo": Motivo.ACCIDENTE, **limites_busqueda(ventana)},
        )
        ejemplos = []
        valores = {}
        for fila in filas:
            identificador = fila["incidente_id"]
            if identificador not in valores:
                registro = self.db.execute("SELECT * FROM incidentes WHERE id=?", (identificador,)).fetchone()
                incidente = como_incidente(registro)
                valores[identificador] = valores_revision(incidente, como_punto(registro, incidente))
            cambio = json.loads(fila["cambio"])
            if cambio["posterior"] == valores[identificador][fila["campo"]]:
                ejemplos.append(dict(fila) | {"cambio": cambio})
        return ejemplos

    def confirmar_exportacion(self, identificadores) -> None:
        with self.db:
            self.db.executemany("UPDATE incidentes SET exportado=1 WHERE id=?",
                                ((identificador,) for identificador in identificadores))

    def _fuente_retirada(self, enlace: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM fuentes_retiradas WHERE huella=?", (huella_enlace(enlace),),
        ).fetchone() is not None

    def limpiar_recopilacion(self) -> tuple[int, int]:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.estado("exportacion_en_curso") == "1":
                raise ValueError("Hay que reconciliar el último llenado antes de limpiar la recopilación")
            self.db.execute("CREATE TEMP TABLE limpiar_incidentes AS SELECT id FROM incidentes WHERE exportado=0")
            self.db.execute(
                """CREATE TEMP TABLE limpiar_publicaciones AS SELECT enlace FROM publicaciones
                   WHERE incidente_id IS NULL OR incidente_id IN (SELECT id FROM limpiar_incidentes)"""
            )
            enlaces = [fila[0] for fila in self.db.execute("SELECT enlace FROM limpiar_publicaciones")]
            self.db.executemany("INSERT OR IGNORE INTO fuentes_retiradas VALUES (?)",
                                ((huella_enlace(enlace),) for enlace in enlaces))
            for tabla in ("observaciones", "fuentes_seguimiento"):
                self.db.execute(
                    f"""DELETE FROM {tabla}
                        WHERE incidente_id IN (SELECT id FROM limpiar_incidentes)
                        OR enlace IN (SELECT enlace FROM limpiar_publicaciones)"""
                )
            for tabla in ("historial_revision", "sugerencias_revision"):
                self.db.execute(f"DELETE FROM {tabla} WHERE incidente_id IN (SELECT id FROM limpiar_incidentes)")
            self.db.execute("DELETE FROM textos_originales WHERE enlace IN (SELECT enlace FROM limpiar_publicaciones)")
            self.db.execute("DELETE FROM estado_local WHERE clave IN (SELECT 'seguimiento:' || id FROM limpiar_incidentes)")
            publicaciones = self.db.execute(
                "DELETE FROM publicaciones WHERE enlace IN (SELECT enlace FROM limpiar_publicaciones)"
            ).rowcount
            incidentes = self.db.execute("DELETE FROM incidentes WHERE id IN (SELECT id FROM limpiar_incidentes)").rowcount
            self.db.execute("DROP TABLE limpiar_publicaciones")
            self.db.execute("DROP TABLE limpiar_incidentes")
            return incidentes, publicaciones

    def revision(self) -> list[dict]:
        return [dict(fila) for fila in self.db.execute(
            """SELECT enlace,titulo,motivo,candidato FROM publicaciones
               WHERE estado='revision' OR motivo='Ubicación puntual en revisión por discrepancia'
               ORDER BY rowid"""
        )]

    def estados_incidentes(self) -> dict[str, int]:
        estados = {"Pendiente de subir": 0, "Subido": 0}
        for fila in self.db.execute(
            """SELECT exportado, count(*) AS total FROM incidentes
               WHERE id NOT LIKE 'historico-%' AND estado_revision!='descartado' AND motivo=?
               GROUP BY exportado""", (Motivo.ACCIDENTE,),
        ):
            estados["Subido" if fila["exportado"] else "Pendiente de subir"] = fila["total"]
        return estados
