"""Lo propio de detenciones; el resto del flujo está en comun/."""
import datetime as dt
from pathlib import Path

import openpyxl

from comun import pagina_web
from comun.excel_tabla import Calculada
from comun.fuentes import enlace_canonico
from comun.repetidas import coinciden

from .dominio import extraccion
from .dominio.delitos import ACTIVOS, PENDIENTE, categorias
from .dominio.lugares import clave
from .infraestructura.bd import historial_ancash
from .infraestructura.clasificador import ClasificadorDelitos
from .infraestructura.ubicar import Ubicador, unidad_de

DESC = extraccion.DESC
# Columnas 1/0 por delito de la tabla (su fórmula compara DELITO con el nombre en mayúsculas).
MARCAS = ("Homicidio", "Extorsión", "Hurto", "Robo", "Contrabando", "Receptación", "TIAF", "TID", "Usurpación",
          "Minería ilegal", "Estafa", "Secuestro")


class Detenciones:
    titulo = "Detenciones Áncash"
    hoja, tabla = "DETENCIONES", "Tabla1"
    # Para el front: qué exige aprobar y qué va debajo del título.
    obligatorios = {"fecha", "delito", "detenidos", "hombres", "mujeres"}
    campos_tipo, campos_largos = ("delito",), {"descripcion"}
    campos = [("fecha", "Fecha (AAAA-MM-DD)", None), ("delito", "Delito", [PENDIENTE, *ACTIVOS]),
              ("provincia", "Provincia", None), ("distrito", "Distrito", None), ("banda", "Banda", None),
              ("detenidos", "Detenidos", None), ("hombres", "Hombres", None), ("mujeres", "Mujeres", None),
              ("autoridad", "Autoridad", None), ("palabras", "Palabras claves", None),
              ("latitud", "Latitud", None), ("longitud", "Longitud", None), ("descripcion", "Descripción", None)]
    columnas_lista = [("fecha", "Fecha"), ("delito", "Delito"), ("distrito", "Distrito"), ("banda", "Banda"),
                      ("detenidos", "Det."), ("autoridad", "Autoridad"), ("origen", "Coordenada de")]

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg, self.sin_internet = raiz, cfg, sin_internet
        self.clasificador = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None

    def preparar(self, bd: Path):
        if self.clasificador is None:
            self.clasificador = ClasificadorDelitos(self.raiz / self.cfg["modelo"])
        if self._leida == bd.stat().st_mtime_ns:
            return
        libro = openpyxl.load_workbook(bd, read_only=True, data_only=True)
        filas = libro[self.hoja].iter_rows(values_only=True)
        ix = {str(n).strip(): i for i, n in enumerate(next(filas))}
        self.enlaces_bd, self.hechos_bd = set(), []
        for f in filas:
            if enlace := enlace_canonico(f[ix["LINK"]]):
                self.enlaces_bd.add(enlace)
            if clave(str(f[ix["ID_DEPARTAMENTO"]] or "")) == "ancash" and isinstance(f[ix["ID_FECHA"]], dt.datetime):
                self.hechos_bd += [dict(fecha=f[ix["ID_FECHA"]].date().isoformat(), delito=d,
                                        distrito=f[ix["DISTRITO"]], detenidos=f[ix["DETENIDOS"]])
                                   for d in categorias(f[ix["DELITO"]])]
        libro.close()
        self.ubicador = Ubicador(self.raiz / "data", [h[:4] for h in historial_ancash(bd, self.hoja)])
        self._leida = bd.stat().st_mtime_ns

    def procesar(self, p, publicada):
        if not extraccion.es_detencion(p.texto):
            return "no_es_detencion"
        texto = p.texto
        if not self.sin_internet and not pagina_web.es_red_social(p.enlace):
            try:
                texto += " " + pagina_web.descargar(p.enlace).texto[:4000]
            except Exception:
                pass
        lugar = self.ubicador.ubicar(texto)
        if lugar["en_ancash"] == "no":
            return "fuera_de_ancash"
        delitos = self.clasificador.clasificar(p.texto)
        delito, probabilidad = delitos[0]
        total, hombres, mujeres = extraccion.detenidos(p.texto)
        fecha = extraccion.fecha_hecho(p.texto, publicada)
        datos = dict(
            fecha=fecha.isoformat(), delito=delito, provincia=lugar["provincia"] or PENDIENTE,
            distrito=lugar["distrito"] or PENDIENTE, banda=extraccion.banda(texto), detenidos=total,
            hombres=hombres, mujeres=mujeres, autoridad=extraccion.autoridad(unidad_de(texto)[0]),
            palabras="" if delito == PENDIENTE else extraccion.palabras_clave(delito, lugar["distrito"]),
            latitud=lugar["latitud"], longitud=lugar["longitud"], origen=lugar["origen"], descripcion=p.texto[:1500])
        notas = []
        if delito == PENDIENTE:
            notas.append("No es uno de los seis delitos o no está claro: elígelo o rechaza")
        if len(delitos) > 1:
            notas.append("También podría ser: " + ", ".join(d for d, _ in delitos[1:]))
        if lugar["en_ancash"] != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        return dict(datos=datos, probabilidad=round(probabilidad, 3),
                    decision="revisar" if delito == PENDIENTE else "detencion", nota=" | ".join(notas))

    def mismo_hecho(self, a, b):
        """Mismo delito, distrito y número de detenidos con un día de diferencia como mucho."""
        try:
            dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
        except (KeyError, ValueError):
            return False
        return (dias <= 1 and a.get("delito") == b.get("delito") != PENDIENTE
                and clave(str(a.get("distrito"))) == clave(str(b.get("distrito"))) != clave(PENDIENTE)
                and str(a.get("detenidos")) == str(b.get("detenidos")))

    # Lo que otra fuente del mismo hecho puede aportar (comun/alimentar.py).
    bloques = {"delito": ("delito", "palabras"), "detenidos": ("detenidos", "hombres", "mujeres"), "banda": ("banda",),
               "autoridad": ("autoridad",)}
    contrastar = ("delito", "detenidos", "banda", "distrito")

    def mejora(self, campo, datos, otro) -> bool:
        return campo == "autoridad" and datos[campo] == "PNP" != otro[campo]   # "PNP" va cuando no dice la unidad

    def nota_vigente(self, datos, nota) -> str:
        return " | ".join(p for p in nota.split(" | ") if datos.get("delito") == PENDIENTE or not p.startswith("No es uno de los seis"))

    def posible_repetida(self, a, b) -> bool:
        """Hasta un día de diferencia, y coincide lo que ambas dicen del delito, el distrito y los detenidos."""
        def visto(d):
            return [None if d.get(k) in (None, "", PENDIENTE) else clave(str(d[k])) for k in ("delito", "distrito", "detenidos")]
        try:
            dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
        except (KeyError, ValueError):
            return False
        return dias <= 1 and coinciden(*zip(visto(a), visto(b)))

    def corregir(self, datos, forma):
        for k, _, _ in self.campos:
            if k not in forma:
                continue
            v = str(forma[k] if forma[k] is not None else "").strip()
            if k in ("latitud", "longitud"):
                datos[k] = float(v) if v not in ("", "None") else None
            elif k in ("detenidos", "hombres", "mujeres"):
                datos[k] = int(v) if v.isdigit() else PENDIENTE
            else:
                datos[k] = v or (DESC if k == "banda" else "")

    def validar(self, datos) -> str:
        try:
            dt.date.fromisoformat(datos.get("fecha", ""))
        except ValueError:
            return "Revisa la fecha (AAAA-MM-DD)"
        if datos.get("delito") not in ACTIVOS:
            return "Elige el delito"
        total, h, m = (datos.get(k) for k in ("detenidos", "hombres", "mujeres"))
        if not all(isinstance(n, int) for n in (total, h, m)) or total < 1 or h + m != total:
            return "Completa detenidos, hombres y mujeres (deben sumar)"
        return ""

    def fila(self, d, enlace) -> dict:
        fecha = dt.date.fromisoformat(d["fecha"])
        return {
            "ID_FECHA": fecha, "ID_DEPARTAMENTO": "Áncash", "PROVINCIA": d["provincia"], "DISTRITO": d["distrito"],
            "BANDA": d["banda"], "DETENIDOS": d["detenidos"], "DELITO": d["delito"],
            "DIA": extraccion.DIAS[fecha.weekday()], "AUTORIDAD": d["autoridad"], "M": d["hombres"], "F": d["mujeres"],
            "PALABRAS CLAVES": d["palabras"] or extraccion.palabras_clave(d["delito"], d["distrito"]),
            "LATITUD": d["latitud"] if d.get("latitud") is not None else PENDIENTE,
            "LONGITUD": d["longitud"] if d.get("longitud") is not None else PENDIENTE,
            "LINK": enlace, "DESCRIPCION": d["descripcion"],
            "ID": Calculada(lambda n: n - 1), "CANTIDAD": Calculada(1),
            **{columna: Calculada(int(d["delito"] == columna.upper())) for columna in MARCAS},
        }
