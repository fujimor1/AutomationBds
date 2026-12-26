"""Revisión de casos para el front, con las mismas reglas y los mismos datos que muestra incidentes.

Un caso en la BD de trabajo está 'por_revisar', 'aprobado', 'duplicado', 'rechazado' o 'exportado'. El front lo ve así:
  pendiente            por revisar, nadie lo ha tocado
  requiere_correccion  por revisar, con correcciones de una persona
  por_aclarar          el modelo duda, o parece un hecho que ya está en el Excel
  aprobado / subido / descartado
Un duplicado de otro caso no aparece solo: es una fuente vinculada de ese caso.
"""
import collections
import copy
import datetime as dt
import json
import re

from ..dominio.alimentar import contrastes, vacio
from ..dominio.casos import sin_sufijo

COORDENADAS = "coordenadas"
FALTANTES = (None, "", "PENDIENTE")
MOTIVOS = {
    "fecha": ("Se tomó la fecha de publicación", "Se interpretó mal una fecha relativa", "La fuente no la precisa"),
    "provincia": ("Se eligió otra jurisdicción", "La fuente no la precisa"),
    "distrito": ("Se eligió otro distrito mencionado", "Se confundieron dos lugares del mismo nombre"),
    "lugar": ("No es el lugar del hecho", "La fuente no lo confirma"),
    COORDENADAS: ("El punto corresponde a otro lugar", "El punto es aproximado", "El punto no se puede verificar"),
}
MOTIVOS_GENERALES = ("Se interpretó mal la noticia", "La noticia no lo decía", "Incluye un dato incorrecto")


def en_utc(valor: str) -> str:
    """SQLite guarda 'AAAA-MM-DD HH:MM:SS' en UTC, sin decirlo."""
    return valor if not valor or "T" in valor else valor.replace(" ", "T") + "+00:00"


def _junto(texto) -> str:
    return " ".join(str(texto or "").split()).lower()


class Revision:
    def __init__(self, auto):
        self.auto, self.adaptador = auto, auto.adaptador
        claves = [k for k, _, _ in self.adaptador.campos]
        self.etiquetas = {k: re.sub(r"\s*\(.*\)$", "", t) for k, t, _ in self.adaptador.campos
                          if k not in ("latitud", "longitud")}
        if "latitud" in claves:
            self.etiquetas[COORDENADAS] = "Coordenadas"
        self.opciones = {k: [(o, o) for o in op if o not in FALTANTES] for k, _, op in self.adaptador.campos if op}
        self.motivos = {k: MOTIVOS.get(k, MOTIVOS_GENERALES) for k in self.etiquetas}
        self.obligatorios = set(getattr(self.adaptador, "obligatorios", {"fecha"}))

    # --- lectura -------------------------------------------------------------------------------------------------

    def _todo(self):
        with self.auto.almacen() as almacen:
            casos = {c["id"]: c for c in almacen.lista()}
            eventos = collections.defaultdict(list)   # del más nuevo al más antiguo
            for e in almacen.historial():
                eventos[e["caso"]].append(e)
            self._distintos = almacen.distintos()
        fuentes = collections.defaultdict(list)
        for c in casos.values():
            if c["estado"] == "duplicado" and c["duplicado_de"]:
                fuentes[c["duplicado_de"]].append(c)
        return casos, eventos, fuentes

    @staticmethod
    def _personas(eventos):
        return [e for e in eventos if e["revisor"]]

    def _estado(self, c, eventos) -> str:
        if c["estado"] in ("aprobado", "exportado", "rechazado"):
            return {"exportado": "subido", "rechazado": "descartado"}.get(c["estado"], "aprobado")
        if c["estado"] == "duplicado":
            return "fuente" if c["duplicado_de"] else "por_aclarar"
        personas = self._personas(eventos)
        if any(e["cambios"] for e in personas):
            return "requiere_correccion"
        return "por_aclarar" if c["decision"] == "revisar" and not personas else "pendiente"

    def _titulo(self, c) -> str:
        titulo = c["datos"].get(getattr(self.adaptador, "campo_titulo", "")) or c["titulo"] or ""
        if re.search(r"(\.{3}|…)$", titulo) and c["descripcion"]:   # RSS.app recorta los titulares
            titulo = c["descripcion"].split("\n")[0]
            titulo = titulo if len(titulo) <= 160 else titulo[:160].rsplit(" ", 1)[0] + "…"
        return titulo or f"Caso {c['id']}"

    def _tipo(self, datos) -> str:
        claves = getattr(self.adaptador, "campos_tipo", ())
        return " · ".join(str(datos[k]) for k in claves if datos.get(k) not in FALTANTES)

    def _fila(self, c, eventos, fuentes) -> dict:
        d = c["datos"]
        lugar = {k: "" if d.get(k) in FALTANTES else d[k] for k in ("provincia", "distrito")}
        return dict(id=c["id"], titulo=self._titulo(c), tipo=self._tipo(d), fecha=d.get("fecha", ""),
                    departamento="Áncash", **lugar, fuente=c["fuente"], enlace=c["enlace"],
                    estado=self._estado(c, eventos), fuentes=1 + len(fuentes), exportado=c["estado"] == "exportado",
                    actualizado_en=max([en_utc(c["creado"]), *(e["fecha"] for e in eventos),
                                        *(en_utc(f["creado"]) for f in fuentes)]))

    def _repetidas(self, c, casos, eventos) -> list[int]:
        """Otros casos que podrían ser el mismo hecho y que nadie ha confirmado como distintos."""
        dudosa = getattr(self.adaptador, "posible_repetida", lambda a, b: False)
        return [o["id"] for o in casos.values()
                if o["id"] != c["id"] and self._estado(o, eventos[o["id"]]) not in ("descartado", "fuente", "por_aclarar")
                and (min(c["id"], o["id"]), max(c["id"], o["id"])) not in self._distintos
                and (self.adaptador.mismo_hecho(c["datos"], o["datos"]) or dudosa(c["datos"], o["datos"]))]

    def _principal(self, a, b) -> dict:
        """De dos casos repetidos, el que se conserva: el más avanzado; si no, el que tiene más datos."""
        def orden(c):
            vacios = sum(v is None or str(v) == "Desconocido" for v in self._valores(c).values())
            return ("exportado", "aprobado").index(c["estado"]) if c["estado"] in ("exportado", "aprobado") else 2, vacios, c["id"]
        return min(a, b, key=orden)

    def bandeja(self, estado: str, busqueda: str = "") -> tuple[list[dict], dict]:
        """(filas, cuántos hay por estado). Sin estado: todos menos los descartados y los que faltan aclarar."""
        casos, eventos, fuentes = self._todo()
        filas, conteos = [], collections.Counter()
        for c in casos.values():
            fila = self._fila(c, eventos[c["id"]], fuentes[c["id"]])
            conteos[fila["estado"]] += 1
            if fila["estado"] != estado and (estado or fila["estado"] in ("descartado", "por_aclarar", "fuente")):
                continue
            if busqueda and _junto(busqueda) not in _junto(" ".join(
                    str(v) for v in (fila["titulo"], c["descripcion"], *c["datos"].values()))):
                continue
            if fila["estado"] == "por_aclarar":
                fila.update(publicada=(c["publicada"] or "")[:10], motivo=c["nota"], en_bd=c["estado"] == "duplicado",
                            posibles_duplicados=self._repetidas(c, casos, eventos),
                            actividad=self._actividad(c, eventos[c["id"]], fuentes[c["id"]]))
            elif fila["estado"] not in ("subido", "descartado"):
                fila["repetidas"] = self._repetidas(c, casos, eventos)
            filas.append(fila)
        return sorted(filas, key=lambda f: (str(f["fecha"]), f["id"])), dict(conteos)

    def destinos(self, id_: int = 0, *, exportados=True) -> list[dict]:
        """Los casos a los que se puede sumar otro."""
        casos, eventos, fuentes = self._todo()
        filas = [self._fila(c, eventos[c["id"]], fuentes[c["id"]]) for c in casos.values() if c["id"] != id_]
        return sorted((f for f in filas if f["estado"] not in ("descartado", "por_aclarar", "fuente")
                       and (exportados or not f["exportado"])), key=lambda f: str(f["fecha"]), reverse=True)

    def _actividad(self, c, eventos, fuentes) -> list[dict]:
        hechos = [dict(evento="Publicación detectada en RSS" if f is c else "Fuente vinculada", fecha=en_utc(f["creado"]),
                       titulo_fuente=f["titulo"], fuente=f["fuente"], detalle=f["nota"] if f is c else "", cambios={})
                  for f in (c, *fuentes)]
        hechos += [dict(evento=e["motivo"], fecha=e["fecha"], cambios=e["cambios"]) for e in eventos if not e["revisor"]]
        return sorted(hechos, key=lambda e: e["fecha"], reverse=True)

    def _valores(self, c) -> dict:
        d = c["datos"]
        valores = {k: None if d.get(k) in FALTANTES else d[k] for k in self.etiquetas if k != COORDENADAS}
        if COORDENADAS in self.etiquetas:
            punto = d.get("latitud"), d.get("longitud")
            valores[COORDENADAS] = None if None in punto else dict(
                latitud=float(punto[0]), longitud=float(punto[1]), precision="",
                fuente=d.get("origen") or d.get("precision_coordenadas") or "")
        return valores

    def _tomados(self, datos) -> dict[str, str]:
        """{campo: medio} de lo que aportó otra fuente."""
        return {k: dato["fuente"] or "otra fuente" for campo, dato in (datos.get("de_fuentes") or {}).items()
                for k in (campo, *dato["antes"]) if k in self.etiquetas}

    def _nota(self, c) -> str:
        """La nota del modelo, sin lo que ya resolvieron otras fuentes o una persona."""
        partes = (c["nota"] or "").split(" | ")
        if not vacio(c["datos"].get("distrito")):
            partes = [p for p in partes if not p.startswith("No se reconoce el lugar")]
        nota = " | ".join(partes)
        return getattr(self.adaptador, "nota_vigente", lambda datos, nota: nota)(c["datos"], nota)

    def _pendientes(self, valores, personas) -> list[str]:
        """Obligatorios sin dato y los que una persona dejó por resolver."""
        ultimo = {}
        for e in personas:
            for campo, cambio in e["cambios"].items():
                ultimo.setdefault(campo, cambio)
        return [k for k in self.etiquetas if (k in self.obligatorios and valores[k] is None)
                or not ultimo.get(k, {"resuelto": True})["resuelto"]]

    def caso(self, id_: int) -> dict | None:
        """La ficha. None si no existe o si es una fuente de otro caso."""
        casos, eventos, fuentes = self._todo()
        c = casos.get(id_)
        if c is None:
            return None
        propios, personas = eventos[id_], self._personas(eventos[id_])
        fila = self._fila(c, propios, fuentes[id_])
        valores = self._valores(c)
        tocados = {k for e in personas for k in e["cambios"]}
        nota = self._nota(c)
        provisionales = {}
        if fila["estado"] not in ("subido", "descartado"):
            avisos = getattr(self.adaptador, "provisionales", lambda datos, nota: {})(c["datos"], nota)
            punto = valores.get(COORDENADAS)
            if punto and re.search(r"centro|distrito|provincia", punto["fuente"]):
                avisos.setdefault(COORDENADAS, "Punto aproximado")
            avisos |= contrastes(self.adaptador, c["datos"],
                                 [(f["enlace"], f["fuente"], f["datos"]) for f in fuentes[id_]], tocados)
            provisionales = {k: v for k, v in avisos.items() if k in self.etiquetas and k not in tocados}
        repetidas = []
        if fila["estado"] in ("pendiente", "requiere_correccion", "aprobado"):
            repetidas = [self._fila(casos[o], eventos[o], fuentes[o]) | dict(se_conserva=self._principal(c, casos[o])["id"])
                         for o in self._repetidas(c, casos, eventos)]
        return dict(
            repetidas=repetidas, incidente=id_, estado=fila["estado"], exportado=fila["exportado"], version=len(personas), tipo=fila["tipo"],
            valores={"departamento": "Áncash", "provincia": None, "distrito": None, "fecha": None, **valores,
                     "titulo": fila["titulo"]},
            titulo_excel=fila["titulo"], fecha_publicacion_provisional=None, capturado_en=en_utc(c["creado"]),
            nota=nota, tomados={k: v for k, v in self._tomados(c["datos"]).items() if k not in tocados}, duplicado_de=c["duplicado_de"], provisionales=provisionales, sugerencias={},
            campos_pendientes=self._pendientes(valores, personas), motivos_por_campo=self.motivos,
            historial=[e for e in personas], actividad=self._actividad(c, propios, fuentes[id_]),
            fuentes=[dict(id=f["id"], enlace=f["enlace"], fuente=f["fuente"], titulo=f["titulo"], texto=f["descripcion"],
                          fecha_publicacion=f["publicada"], capturado_en=en_utc(f["creado"]), vinculada=f is not c)
                     for f in (c, *fuentes[id_])])

    def historial(self) -> list[dict]:
        casos, eventos, fuentes = self._todo()
        return sorted((e | dict(incidente_id=id_, titulo=self._titulo(casos[id_])) for id_, propios in eventos.items()
                       if id_ in casos for e in self._personas(propios)), key=lambda e: e["id"], reverse=True)

    def ultimo_ciclo(self):
        with self.auto.almacen() as almacen:
            return almacen.ultimo_ciclo()

    def ultimo_llenado(self) -> str:
        return next((dt.datetime.fromisoformat(e["fecha"]).astimezone().date().isoformat() for e in self.historial()
                     if e["estado"] == "subido"), "")

    def por_exportar(self) -> tuple[list[dict], str]:
        casos, huella = self.auto.pendientes()
        return [self._fila(c, [], []) for c in casos], huella

    # --- decisiones de una persona -------------------------------------------------------------------------------

    def _abierto(self, id_, version) -> dict:
        caso = self.caso(id_)
        if (caso is None or caso["version"] != version or caso["estado"] in ("subido", "descartado", "fuente")):
            raise ValueError("El caso ya cambió o está cerrado. Recarga la página para ver su estado actual.")
        return caso

    def corregir(self, id_: int, version: int, revisor: str, campo: str, cambio: dict) -> None:
        """cambio: motivo, enlace y evidencia; y 'valor' (None = dejar sin dato). Sin 'valor' queda por resolver."""
        caso = self._abierto(id_, version)
        if campo not in self.etiquetas:
            raise ValueError("El campo solicitado no existe.")
        if not cambio.get("motivo"):
            raise ValueError("Indica el motivo de la corrección.")
        enlace, evidencia = cambio.get("enlace", ""), cambio.get("evidencia", "")
        fuente = next((f for f in caso["fuentes"] if f["enlace"] == enlace), None)
        if (enlace and not fuente) or (evidencia and (
                not fuente or _junto(evidencia) not in _junto(f"{fuente['titulo']} {fuente['texto']}"))):
            raise ValueError("La evidencia debe figurar en una fuente vinculada.")
        with self.auto.almacen() as almacen:
            fila = almacen.uno(id_)
            datos = copy.deepcopy(fila["datos"])
            antes = self._valores(fila)
            if "valor" in cambio:
                self._poner(datos, campo, cambio["valor"])
            despues = self._valores(fila | {"datos": datos})
            if "valor" in cambio and cambio["valor"] is not None and despues[campo] is None:
                raise ValueError(f"El valor de {self.etiquetas[campo].lower()} no es válido.")
            cambios = {campo: dict(motivo=cambio["motivo"], enlace=enlace, evidencia=evidencia, resuelto="valor" in cambio,
                                   anterior=antes[campo], posterior=despues[campo])}
            if campo in ("provincia", "distrito") and antes[campo] != despues[campo] and antes.get(COORDENADAS):
                cambios[COORDENADAS] = dict(motivo="La ubicación cambió: confirma el punto", enlace="", evidencia="",
                                            resuelto=False, anterior=antes[COORDENADAS], posterior=antes[COORDENADAS])
            almacen.guardar_datos(id_, datos)
            almacen.estado(id_, "por_revisar")
            almacen.anotar(id_, revisor, "requiere_correccion", "", cambios)

    def _poner(self, datos, campo, valor):
        if valor is None and campo in self.obligatorios:
            raise ValueError(f"{self.etiquetas[campo]} necesita un valor.")
        if campo == COORDENADAS:
            lat, lon = (valor["latitud"], valor["longitud"]) if valor else (None, None)
            if valor and not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Indica una latitud y longitud válidas.")
            self.adaptador.corregir(datos, dict(latitud=lat, longitud=lon))
            datos["precision_coordenadas" if "precision_coordenadas" in datos else "origen"] = \
                (valor.get("fuente") or "corregido por una persona") if valor else ""
            return
        if valor is not None and not str(valor).strip():
            raise ValueError("Escribe el valor corregido.")
        if campo == "fecha":
            try:
                dt.date.fromisoformat(valor)
            except ValueError:
                raise ValueError("Indica una fecha válida.") from None
        if valor is not None and campo in self.opciones and valor not in dict(self.opciones[campo]):
            raise ValueError("Elige una de las opciones.")
        self.adaptador.corregir(datos, {campo: "" if valor is None else valor})

    def aprobar(self, id_: int, version: int, revisor: str) -> None:
        caso = self._abierto(id_, version)
        if caso["campos_pendientes"]:
            raise ValueError("Quedan campos por resolver: " + ", ".join(
                self.etiquetas[k].lower() for k in caso["campos_pendientes"]))
        if caso["repetidas"]:
            raise ValueError("Antes confirma si es repetida del caso " + ", ".join(f"#{o['id']}" for o in caso["repetidas"]))
        if error := self.auto.guardar(id_, {}, "aprobado"):
            raise ValueError(error)
        self._anotar(id_, revisor, "aprobado")

    def descartar(self, id_: int, version: int, revisor: str, motivo: str) -> None:
        self._abierto(id_, version)
        if not motivo:
            raise ValueError("Indica el motivo del descarte.")
        self._cambiar(id_, "rechazado")
        self._anotar(id_, revisor, "descartado", motivo)

    def unir(self, id_: int, destino: int, version: int, revisor: str) -> None:
        """Las noticias del caso pasan a ser fuentes de 'destino'."""
        self._abierto(id_, version)
        elegido = next((d for d in self.destinos(id_) if d["id"] == destino), None)
        if elegido is None:
            raise ValueError("Elige otro caso que siga abierto.")
        with self.auto.almacen() as almacen:
            almacen.vincular(id_, destino)
            almacen.anotar(id_, revisor, "descartado", f"Unido al caso #{destino}")
            almacen.anotar(destino, revisor, elegido["estado"], f"Se le unió el caso #{id_}")
            self.auto.alimentar(almacen, destino)

    def resolver_repetida(self, id_: int, otro: int, misma: bool, version: int, revisor: str) -> int:
        """La persona dice si es la misma. Devuelve el caso que queda."""
        caso = self._abierto(id_, version)
        repetida = next((o for o in caso["repetidas"] if o["id"] == otro), None)
        if repetida is None:
            raise ValueError("Esa coincidencia ya se resolvió.")
        if misma:
            queda = repetida["se_conserva"]
            sobra = otro if queda == id_ else id_
            self.unir(sobra, queda, self.caso(sobra)["version"], revisor)
            return queda
        with self.auto.almacen() as almacen:
            almacen.separar(id_, otro)
        self._anotar(id_, revisor, caso["estado"], f"Confirmó que no es la misma que el caso #{otro}")
        return id_

    def agregar_victima(self, id_: int, version: int, revisor: str) -> int:
        """La misma noticia habla de otra víctima: cada una es una fila. Devuelve el caso nuevo."""
        caso = self.caso(id_)
        if caso is None or caso["version"] != version or not hasattr(self.adaptador, "otra_victima"):
            raise ValueError("El caso ya cambió. Recarga la página para ver su estado actual.")
        with self.auto.almacen() as almacen:
            datos = self.adaptador.otra_victima(copy.deepcopy(almacen.uno(id_)["datos"]))
            nuevo = almacen.otra_victima(id_, datos, f"Otra víctima del hecho del caso #{id_}: completa sus datos")
            almacen.anotar(nuevo, revisor, "pendiente", f"Agregada como otra víctima del caso #{id_}")
            almacen.anotar(id_, revisor, caso["estado"], f"Se agregó otra víctima: caso #{nuevo}")
        return nuevo

    def anotar_incidentes(self, id_: int, revisor: str, misma: bool) -> None:
        self._anotar(id_, revisor, self.caso(id_)["estado"],
                     "Ya estaba en el Excel de Incidentes" if misma else "No estaba en el Excel de Incidentes: se agrega")

    def para_incidentes(self) -> list[dict]:
        """Lo que Incidentes necesita de cada caso (front/conglomerado.py)."""
        casos, _, fuentes = self._todo()
        resumir = getattr(self.adaptador, "para_incidentes", lambda datos, titulo: dict(titulo=titulo))
        return [dict(id=c["id"], estado=c["estado"], enlace=sin_sufijo(c["enlace"]), fuentes=1 + len(fuentes[c["id"]]),
                     **{k: c["datos"].get(k) for k in ("fecha", "provincia", "distrito", "latitud", "longitud")},
                     **resumir(c["datos"], self._titulo(c))) for c in sorted(casos.values(), key=lambda c: c["id"])]

    def separar(self, id_: int, fuente: int, version: int, revisor: str) -> None:
        """La noticia no era del mismo hecho: vuelve a ser un caso."""
        caso = self._abierto(id_, version)
        if not any(f["id"] == fuente and f["vinculada"] for f in caso["fuentes"]):
            raise ValueError("Esa noticia no está vinculada a este caso.")
        with self.auto.almacen() as almacen:
            enlace = almacen.uno(fuente)["enlace"]
            almacen.vincular(fuente, None)
            almacen.separar(id_, fuente)
            almacen.anotar(fuente, revisor, "pendiente", f"Separado del caso #{id_}")
            almacen.anotar(id_, revisor, caso["estado"], f"Se separó la noticia #{fuente}")
            self.auto.alimentar(almacen, id_, quitar={enlace})

    def aclarar(self, id_: int, accion: str, revisor: str, destino: int = 0) -> None:
        caso = self.caso(id_)
        if caso is None or caso["estado"] != "por_aclarar":
            raise ValueError("Esa noticia ya se resolvió.")
        if accion == "ya_registrada":
            return self.unir(id_, destino, caso["version"], revisor)
        if accion == "registrar":
            self._cambiar(id_, "por_revisar")
            return self._anotar(id_, revisor, "pendiente", "Confirmó que es un caso nuevo")
        motivos = {"no_es": "No corresponde a esta base", "ya_en_excel": "Ya está en el Excel"}
        if accion not in motivos:
            raise ValueError("Selecciona una decisión válida.")
        self._cambiar(id_, "rechazado")
        self._anotar(id_, revisor, "descartado", motivos[accion])

    def _cambiar(self, id_, estado):
        with self.auto.almacen() as almacen:
            almacen.estado(id_, estado)

    def _anotar(self, id_, revisor, estado, motivo=""):
        with self.auto.almacen() as almacen:
            almacen.anotar(id_, revisor, estado, motivo)
