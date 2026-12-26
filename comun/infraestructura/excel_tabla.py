"""Agrega filas al final de una tabla de Excel sin tocar el resto del libro (gráficos, tablas dinámicas...).

Se edita el XML, como en incidentes-rss: openpyxl perdería partes del libro al guardar. Una hoja oculta anota
lo ya escrito, así repetir un llenado no duplica filas.
"""
import datetime as dt
import os
import posixpath
import re
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from lxml import etree
from openpyxl.formula.translate import Translator
from openpyxl.utils import column_index_from_string, get_column_letter

from ..dominio.errores import ExcelOcupado

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PAQUETE = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENIDOS = "http://schemas.openxmlformats.org/package/2006/content-types"
LIBRO, RELS, TIPOS = "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "[Content_Types].xml"
CONTROL, PARTE_CONTROL = "_exportados_automatizacion", "xl/worksheets/exportados_automatizacion.xml"


class Calculada:
    """Resultado de una columna con fórmula. Se guarda junto a la fórmula para no forzar un recálculo del libro:
    recalcular TEXT(fecha,"yyyy") en un Excel en español cambiaría también las filas antiguas.
    'valor' puede ser una función que recibe el número de fila. 'formula' (sin "=") solo se usa si la tabla no
    declara la suya, cuando la escribieron celda por celda."""

    def __init__(self, valor, formula=None):
        self.valor, self.formula = valor, formula


def _e(nombre):
    return f"{{{NS}}}{nombre}"


def _xml(raiz) -> bytes:
    return etree.tostring(raiz, encoding="UTF-8", xml_declaration=True, standalone=True)


def _columna(referencia):
    return referencia.rstrip("0123456789")


class _Libro:
    def __init__(self, zip_, hoja: str, tabla: str):
        self.zip = zip_
        self.libro, self.rels = self.leer(LIBRO), self.leer(RELS)
        self.hojas = self.libro.find(_e("sheets"))
        self.parte = self.parte_hoja(hoja)
        if not self.parte:
            raise ValueError(f"No existe la hoja {hoja}")
        self.hoja = self.leer(self.parte)
        self.datos = self.hoja.find(_e("sheetData"))
        for nodo in self.hoja.find(_e("tableParts")) if self.hoja.find(_e("tableParts")) is not None else []:
            ruta = self.destino(self.parte, nodo.get(f"{{{REL}}}id"))
            candidata = self.leer(ruta)
            if candidata.get("name") == tabla:
                self.tabla, self.parte_tabla = candidata, ruta
                break
        else:
            raise ValueError(f"No existe la tabla {tabla} en la hoja {hoja}")
        rango = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", self.tabla.get("ref", ""))
        if not rango or self.tabla.get("totalsRowCount", "0") != "0":
            raise ValueError("La tabla debe no tener fila de totales")
        self.primera, self.cabecera, self.ultima, self.final = rango[1], int(rango[2]), rango[3], int(rango[4])
        inicio = column_index_from_string(self.primera)
        self.columnas = {}   # nombre sin espacios sobrantes -> (letra, fórmula calculada)
        for i, columna in enumerate(self.tabla.find(_e("tableColumns"))):
            self.columnas[columna.get("name").strip()] = (get_column_letter(inicio + i),
                                                          columna.findtext(_e("calculatedColumnFormula")))

    def leer(self, parte):
        return etree.fromstring(self.zip.read(parte), etree.XMLParser(resolve_entities=False, no_network=True))

    def destino(self, parte, id_):
        carpeta, archivo = posixpath.split(parte)
        nodos = self.rels if parte == LIBRO else self.leer(posixpath.join(carpeta, "_rels", archivo + ".rels"))
        destino = next(n for n in nodos if n.get("Id") == id_).get("Target")
        return destino.lstrip("/") if destino.startswith("/") else posixpath.normpath(posixpath.join(carpeta, destino))

    def parte_hoja(self, nombre):
        return next((self.destino(LIBRO, h.get(f"{{{REL}}}id")) for h in self.hojas if h.get("name") == nombre), None)

    def control(self):
        """(parte, xml, cambios al libro) de la hoja oculta; la crea si no existe."""
        parte = self.parte_hoja(CONTROL)
        if parte:
            return parte, self.leer(parte), {}
        ids = {n.get("Id") for n in self.rels}
        indice = next(i for i in range(1, 10_000) if f"rId{i}" not in ids)
        etree.SubElement(self.rels, f"{{{PAQUETE}}}Relationship", Id=f"rId{indice}", Type=f"{REL}/worksheet",
                         Target=posixpath.relpath(PARTE_CONTROL, "xl"))
        nueva = etree.SubElement(self.hojas, _e("sheet"), name=CONTROL, state="veryHidden",
                                 sheetId=str(max(int(h.get("sheetId")) for h in self.hojas) + 1))
        nueva.set(f"{{{REL}}}id", f"rId{indice}")
        tipos = self.leer(TIPOS)
        etree.SubElement(tipos, f"{{{CONTENIDOS}}}Override", PartName="/" + PARTE_CONTROL,
                         ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        raiz = etree.Element(_e("worksheet"), nsmap={None: NS})
        etree.SubElement(raiz, _e("sheetData"))
        return PARTE_CONTROL, raiz, {RELS: _xml(self.rels), TIPOS: _xml(tipos)}

    def estilos(self):
        """Estilo de la última fila con datos, y el de la última celda numérica de cada columna."""
        general, numerico = {}, {}
        for fila in reversed(self.datos):
            if not self.cabecera < int(fila.get("r")) <= self.final:
                continue
            if not general and any(c.find(_e("v")) is not None for c in fila):
                general = {_columna(c.get("r")): c.get("s") for c in fila}
            for c in fila:
                if c.get("t") is None and c.find(_e("v")) is not None and c.find(_e("f")) is None:
                    numerico.setdefault(_columna(c.get("r")), c.get("s"))
        return general, numerico

    def ultimo_resultado(self, letra):
        """Resultado guardado en la última fila de la tabla para esa columna."""
        for fila in reversed(self.datos):
            if self.cabecera < int(fila.get("r")) <= self.final:
                for c in fila:
                    if _columna(c.get("r")) == letra and c.find(_e("f")) is not None and c.findtext(_e("v")):
                        return c.findtext(_e("v"))
        return ""

    def agregar(self, filas: list[tuple[str, dict]]) -> dict[str, bytes]:
        parte_control, control, cambios = self.control()
        registro = control.find(_e("sheetData"))
        hechos = {"".join(f.itertext()) for f in registro}
        pendientes = [(i, v) for i, v in filas if i not in hechos]
        if not pendientes:
            return {}
        desconocidas = {k for _, v in pendientes for k in v} - set(self.columnas)
        if desconocidas:
            raise ValueError(f"La tabla no tiene las columnas: {', '.join(sorted(desconocidas))}")
        propiedades = self.libro.find(_e("workbookPr"))
        origen = dt.date(1904, 1, 1) if propiedades is not None and propiedades.get("date1904") in ("1", "true") \
            else dt.date(1899, 12, 30)
        general, numerico = self.estilos()
        por_numero = {int(f.get("r")): f for f in self.datos}
        for identificador, valores in pendientes:
            self.final += 1
            fila = por_numero.get(self.final)
            if fila is None:
                fila = etree.Element(_e("row"), r=str(self.final))
                siguiente = next((n for n in self.datos if int(n.get("r")) > self.final), None)
                self.datos.append(fila) if siguiente is None else siguiente.addprevious(fila)
            anteriores = {_columna(c.get("r")): c for c in fila}
            for nombre, (letra, formula) in self.columnas.items():
                referencia = f"{letra}{self.final}"
                previa = anteriores.get(letra)
                if previa is not None:
                    if len(previa):
                        raise ValueError(f"Ya hay datos debajo de la tabla, en {referencia}")
                    fila.remove(previa)
                valor = valores.get(nombre)
                resultado = None
                if isinstance(valor, Calculada):
                    resultado = valor.valor(self.final) if callable(valor.valor) else valor.valor
                    formula = formula or valor.formula
                    valor = None
                elif nombre not in valores and formula:
                    resultado = self.ultimo_resultado(letra)
                celda = etree.SubElement(fila, _e("c"), r=referencia)
                es_numero = isinstance(valor, (int, float, dt.date, dt.time))
                estilo = (numerico.get(letra) if es_numero else None) or general.get(letra)
                if estilo is not None:
                    celda.set("s", estilo)
                if formula and (nombre not in valores or resultado is not None):
                    primera = f"{letra}{self.cabecera + 1}"
                    etree.SubElement(celda, _e("f")).text = \
                        Translator("=" + formula, origin=primera).translate_formula(referencia)[1:]
                    if isinstance(resultado, str) and resultado:
                        celda.set("t", "str")
                    if resultado not in (None, ""):
                        etree.SubElement(celda, _e("v")).text = str(resultado)
                elif isinstance(valor, dt.date):
                    etree.SubElement(celda, _e("v")).text = str((dt.date(valor.year, valor.month, valor.day) - origen).days)
                elif isinstance(valor, dt.time):
                    etree.SubElement(celda, _e("v")).text = str((valor.hour * 60 + valor.minute) / 1440)
                elif isinstance(valor, (int, float)):
                    etree.SubElement(celda, _e("v")).text = str(valor)
                elif valor:
                    celda.set("t", "inlineStr")
                    texto = etree.SubElement(etree.SubElement(celda, _e("is")), _e("t"))
                    texto.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    texto.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(valor))[:32767]
            fila[:] = sorted(fila, key=lambda c: column_index_from_string(_columna(c.get("r"))))
            self._filtrar(fila, valores)
            anotada = etree.SubElement(registro, _e("row"), r=str(len(registro) + 1))
            celda = etree.SubElement(anotada, _e("c"), r=f"A{len(registro)}", t="inlineStr")
            etree.SubElement(etree.SubElement(celda, _e("is")), _e("t")).text = identificador

        rango = f"{self.primera}{self.cabecera}:{self.ultima}{self.final}"
        self.tabla.set("ref", rango)
        filtro = self.tabla.find(_e("autoFilter"))
        if filtro is not None:
            filtro.set("ref", rango)
        dimension = self.hoja.find(_e("dimension"))
        if dimension is not None:
            borde = re.fullmatch(r"([A-Z]+\d+):([A-Z]+)(\d+)", dimension.get("ref", ""))
            if borde and int(borde[3]) < self.final:
                dimension.set("ref", f"{borde[1]}:{borde[2]}{self.final}")
        cambios.update({LIBRO: _xml(self.libro), self.parte: _xml(self.hoja), self.parte_tabla: _xml(self.tabla),
                        parte_control: _xml(control)})
        return cambios

    def _filtrar(self, fila, valores):
        """Si la tabla tiene un filtro puesto, la fila nueva lo respeta (queda oculta si no cumple)."""
        filtro = self.tabla.find(_e("autoFilter"))
        nombres = list(self.columnas)
        for columna in filtro.findall(_e("filterColumn")) if filtro is not None else []:
            opciones = columna.find(_e("filters"))
            if opciones is None:
                continue
            permitidos = {o.get("val", "").casefold() for o in opciones.findall(_e("filter"))}
            valor = str(valores.get(nombres[int(columna.get("colId"))], "")).casefold()
            if permitidos and valor not in permitidos:
                fila.set("hidden", "1")
                return
        fila.attrib.pop("hidden", None)


def abierto_en_excel(ruta: Path) -> bool:
    return Path(ruta).with_name("~$" + Path(ruta).name).exists()


def agregar_filas(ruta: Path, hoja: str, tabla: str, filas: list[tuple[str, dict]]) -> None:
    """filas: [(identificador único, {columna: valor})]. Escribe en un temporal y reemplaza al final."""
    ruta, temporal = Path(ruta), None
    if abierto_en_excel(ruta):
        raise ExcelOcupado(f"Cierra {ruta.name} en Excel y vuelve a intentarlo")
    version = ruta.stat()
    try:
        with ZipFile(ruta) as origen:
            cambios = _Libro(origen, hoja, tabla).agregar(filas)
            if not cambios:
                return
            with NamedTemporaryFile(dir=ruta.parent, suffix=".tmp", delete=False) as archivo:
                temporal = Path(archivo.name)
                with ZipFile(archivo, "w") as destino:
                    for entrada in origen.infolist():
                        contenido = cambios.pop(entrada.filename, None)
                        destino.writestr(entrada, origen.read(entrada) if contenido is None else contenido)
                    for parte, contenido in cambios.items():
                        destino.writestr(parte, contenido, compress_type=8)
        with ZipFile(temporal) as resultado:
            if resultado.testzip() is not None:
                raise ExcelOcupado("El archivo temporal salió dañado; no se cambió nada")
        actual = ruta.stat()
        if abierto_en_excel(ruta) or (version.st_mtime_ns, version.st_size) != (actual.st_mtime_ns, actual.st_size):
            raise ExcelOcupado("El Excel cambió mientras se escribía; vuelve a intentarlo")
        os.replace(temporal, ruta)
    except PermissionError as error:
        raise ExcelOcupado(f"{ruta.name} no se puede escribir; ciérralo") from error
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def agregar_con_respaldo(ruta: Path, hoja: str, tabla: str, filas, respaldos: Path) -> None:
    respaldos.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ruta, respaldos / f"{ruta.stem}_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    agregar_filas(ruta, hoja, tabla, filas)
