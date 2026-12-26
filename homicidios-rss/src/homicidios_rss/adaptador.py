"""Lo propio de homicidios; el resto del flujo está en comun/."""
import datetime as dt
import re
from pathlib import Path

from comun import pagina_web
from comun.excel_tabla import Calculada

from .aplicacion import duplicados
from .dominio import extraccion
from .infraestructura import excel
from .infraestructura.clasificador import ClasificadorHomicidios
from .infraestructura.geocodificar import Geocodificador

DESC = "Desconocido"
VARIAS = re.compile(r"\b(doble|triple) (homicidio|asesinato|crimen)|\b(dos|tres|cuatro|cinco|[2-9]) (personas |hombres |mujeres |jovenes |sujetos )?"
                    r"(muert[oa]s|fallecid[oa]s|asesinad[oa]s|acribillad[oa]s|baleados y muertos)|"
                    r"\b(asesinan?|matan?|acribillan?|mataron|asesinaron) a (dos|tres|cuatro|cinco|[2-9])\b")


class Homicidios:
    titulo = "Homicidios Áncash"
    hoja, tabla = excel.HOJA, excel.TABLA
    campos_tipo = ("nombre_com",)   # lo que el front muestra debajo del título
    campos = [(k, t, o) for k, t, o in (
        ("fecha", "Fecha (AAAA-MM-DD)", None), ("hora", "Hora (HH:MM)", None), ("horario", "Horario", None),
        ("nombre_com", "Nombre completo", None), ("nombre", "Nombre", None), ("apellido", "Apellido", None),
        ("sexo", "Sexo (M/F)", None), ("edad", "Edad", None), ("grupo_etario", "Grupo etario", None),
        ("nacionalidad", "Nacionalidad", None), ("provincia", "Provincia", None), ("distrito", "Distrito", None),
        ("lugar", "Lugar", None), ("movil", "Móvil", None), ("latitud", "Latitud", None), ("longitud", "Longitud", None))]
    columnas_lista = [("fecha", "Fecha"), ("nombre_com", "Víctima"), ("edad", "Edad"), ("distrito", "Distrito"),
                      ("movil", "Móvil")]

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg, self.sin_internet = raiz, cfg, sin_internet
        self.clasificador = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None

    def preparar(self, bd: Path):
        from comun.fuentes import enlace_canonico

        if self.clasificador is None:
            self.clasificador = ClasificadorHomicidios(self.raiz / self.cfg["modelo"])
        if self._leida == bd.stat().st_mtime_ns:
            return
        filas = list(excel.filas(bd))
        self.enlaces_bd = {enlace_canonico(f["LINK"]) for f in filas} - {""}
        ancash = [f for f in filas if excel.es_ancash(f)]
        self.hechos_bd = [d for f in ancash if (d := excel.como_datos(f))]
        lugares = extraccion.cargar_lugares(
            (f["ID_PROVINCIA"], f["DISTRITO"], f["LATITUD"], f["LONGITUD"]) for f in ancash)
        self.lugares = lugares
        self.geo = Geocodificador(self.raiz / "data" / "cache_coordenadas.json",
                                  {k: v for k, v in lugares.items() if v}, en_linea=not self.sin_internet)
        self._leida = bd.stat().st_mtime_ns

    def procesar(self, p, publicada):
        veredicto = self.clasificador.clasificar(p.titulo, p.descripcion)
        if veredicto["decision"] == "no":
            return "no_es_homicidio"
        texto = p.texto
        if not self.sin_internet and not pagina_web.es_red_social(p.enlace):
            try:   # el artículo completo trae la hora y detalles que el RSS recorta
                texto += " " + pagina_web.descargar(p.enlace).texto[:6000]
            except Exception:
                pass
        zona = extraccion.en_ancash(texto)
        if zona == "no":
            return "fuera_de_ancash"
        datos = extraccion.extraer(texto, publicada, self.lugares)
        lat, lon, precision = self.geo.buscar(datos["lugar"], datos["distrito"], datos["provincia"])
        datos.update(latitud=lat, longitud=lon, precision_coordenadas=precision)
        notas = []
        if veredicto["decision"] == "revisar":
            notas.append("El modelo duda: confirma que sea homicidio")
        if zona != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        if VARIAS.search(extraccion.sin_tildes(p.texto).lower()):
            notas.append("La noticia habla de más de una víctima: agrega las otras, una por fila")
        return dict(datos=datos, probabilidad=veredicto["probabilidad"], decision=veredicto["decision"],
                    nota=" | ".join(notas))

    def mismo_hecho(self, a, b):
        return duplicados.mismo_hecho(a, b)

    # Lo que otra fuente del mismo hecho puede aportar (comun/alimentar.py).
    bloques = {"fecha": ("fecha", "nota_fecha"), "nombre_com": ("nombre_com", "nombre", "apellido"), "sexo": ("sexo",),
               "edad": ("edad", "grupo_etario"), "hora": ("hora", "hora_fuente", "horario"), "horario": ("horario",),
               "nacionalidad": ("nacionalidad",), "movil": ("movil",)}
    contrastar = ("nombre_com", "sexo", "edad", "hora", "movil", "distrito")

    def mejora(self, campo, datos, otro) -> bool:
        if campo == "fecha":   # una fecha dicha en la nota frente a la del día de publicación
            asumida = "deducida: día de publicación"
            return datos.get("nota_fecha") == asumida and otro.get("nota_fecha") not in (None, "", asumida)
        if campo == "nombre_com":   # "Luis" frente a "Luis Paz Soto"
            return duplicados.nombre_incompleto(datos[campo], otro[campo])
        return campo == "nacionalidad" and datos[campo] == "Perú" != otro[campo]   # "Perú" va cuando no la dice

    def distinto(self, campo, a, b) -> bool:
        if campo == "nombre_com":
            return not duplicados.mismo_nombre(a, b)
        return str(a).strip().lower() != str(b).strip().lower()

    def otra_victima(self, datos) -> dict:
        """Mismo hecho, otra persona: se conservan la fecha, la hora y el lugar."""
        datos.update({k: DESC for k in ("nombre_com", "nombre", "apellido", "sexo", "edad", "grupo_etario", "nacionalidad")})
        datos.pop("de_fuentes", None)
        return datos

    def para_incidentes(self, datos, titulo) -> dict:
        """En Incidentes el título de un homicidio es el nombre de la víctima, si se sabe."""
        nombre = datos.get("nombre_com") or DESC
        return dict(titulo=titulo if nombre == DESC else nombre, persona=nombre)

    def posible_repetida(self, a, b) -> bool:
        return duplicados.posible_repetida(a, b)

    def corregir(self, datos, forma):
        for k, _, _ in self.campos:
            if k not in forma:
                continue
            v = str(forma[k] if forma[k] is not None else "").strip()
            if k in ("latitud", "longitud"):
                datos[k] = float(v) if v not in ("", "None") else None
            elif k == "edad" and v.isdigit():
                datos[k] = int(v)
            else:
                datos[k] = v or DESC

    def validar(self, datos) -> str:
        try:
            dt.date.fromisoformat(datos.get("fecha", ""))
            if datos.get("hora") not in (None, DESC):
                dt.datetime.strptime(datos["hora"], "%H:%M")
        except ValueError:
            return "Revisa la fecha (AAAA-MM-DD) y la hora (HH:MM o Desconocido)"
        return ""

    def fila(self, d, enlace) -> dict:
        hora, fecha = d.get("hora"), dt.date.fromisoformat(d["fecha"])
        fila = {
            "ID": Calculada(lambda n: n - 1), "ANIO": Calculada(str(fecha.year)),
            "DÍA": Calculada(extraccion.DIAS[fecha.weekday()]),
            "ID_FECHA": fecha,
            "HORA_MUERTE": dt.datetime.strptime(hora, "%H:%M").time() if hora not in (None, DESC) else DESC,
            "ID_DEPARTAMENTO": "Ancash", "CANT.": 1, "LINK": enlace,
        }
        for columna, campo in (("HORARIO", "horario"), ("NOMBRE_COM", "nombre_com"), ("NOMBRE", "nombre"),
                               ("APELLIDO", "apellido"), ("SEXO", "sexo"), ("EDAD", "edad"),
                               ("GRUPO_ETARIO", "grupo_etario"), ("NACIONALIDAD", "nacionalidad"),
                               ("ID_PROVINCIA", "provincia"), ("DISTRITO", "distrito"), ("LUGAR", "lugar"),
                               ("MOVIL", "movil")):
            fila[columna] = d.get(campo, DESC)
        for columna, campo in (("LATITUD", "latitud"), ("LONGITUD", "longitud")):
            fila[columna] = d[campo] if d.get(campo) is not None else "PENDIENTE"
        return fila
