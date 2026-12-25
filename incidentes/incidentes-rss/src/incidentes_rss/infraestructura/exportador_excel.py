import os
import posixpath
import json
import re
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from lxml import etree

from ..aplicacion.procesar_publicacion import fecha_local
from ..aplicacion.puertos import ErrorTemporal
from ..dominio.incidente import Incidente, Motivo, normalizar, titulo_exportable
from .rss_app import enlace_canonico

ENCABEZADOS = (
    "ID_FECHA", "ID_DEPARTAMENTO", "ID_PROVINCIA", "DISTRITO", "MOTIVO", "TITULO",
    "LATITUD", "LONGITUD", "LINK", "Cantidad",
)
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PAQUETE = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENIDOS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML = "http://www.w3.org/XML/1998/namespace"
LIBRO = "xl/workbook.xml"
RELS = "xl/_rels/workbook.xml.rels"
TIPOS = "[Content_Types].xml"
CONTROL = "_incidentes_exportados"


def etiqueta(nombre: str) -> str:
    return f"{{{NS}}}{nombre}"


def relaciones(parte: str) -> str:
    carpeta, archivo = posixpath.split(parte)
    return posixpath.join(carpeta, "_rels", archivo + ".rels")


def serializar(raiz) -> bytes:
    return etree.tostring(raiz, encoding="UTF-8", xml_declaration=True, standalone=True)


def elemento(raiz, nombre: str, **atributos):
    return etree.SubElement(raiz, etiqueta(nombre), **atributos)


class Libro:
    def __init__(self, zip_: ZipFile, hoja: str, tabla: str):
        self.zip = zip_
        self.libro = self.leer(LIBRO)
        self.relaciones = self.leer(RELS)
        self.hojas = self.libro.find(etiqueta("sheets"))
        parte = self.parte_hoja(hoja)
        if not parte:
            raise ValueError(f"No existe la hoja {hoja}")
        self.parte, self.hoja = parte, self.leer(parte)
        self.datos = self.hoja.find(etiqueta("sheetData"))
        partes_tabla = self.hoja.find(etiqueta("tableParts"))
        if partes_tabla is None:
            raise ValueError(f"La hoja {hoja} necesita la tabla {tabla}")
        for nodo in partes_tabla:
            ruta = self.destino(parte, nodo.get(f"{{{REL}}}id"))
            candidata = self.leer(ruta)
            if candidata.get("name") == tabla:
                self.tabla = candidata
                self.parte_tabla = ruta
                break
        else:
            raise ValueError(f"No existe la tabla {tabla}")
        nombres = tuple(n.get("name") for n in self.tabla.find(etiqueta("tableColumns")))
        if nombres != ENCABEZADOS:
            raise ValueError("La tabla no coincide con los diez encabezados esperados")
        rango = re.fullmatch(r"A(\d+):J(\d+)", self.tabla.get("ref", ""))
        if not rango or self.tabla.get("totalsRowShown") == "1" or self.tabla.get("totalsRowCount", "0") != "0":
            raise ValueError("Se requiere una tabla A:J sin fila de totales activa")
        self.inicio, self.final = map(int, rango.groups())
        if "xl/sharedStrings.xml" in self.zip.namelist():
            self.cadenas = [
                "".join(si.itertext()) for si in self.leer("xl/sharedStrings.xml")
            ]
        else:
            self.cadenas = []
        propiedades = self.libro.find(etiqueta("workbookPr"))
        usa_1904 = (propiedades is not None and propiedades.get("date1904") in {"1", "true"})
        self.origen_fecha = date(1904, 1, 1) if usa_1904 else date(1899, 12, 30)

    def leer(self, parte: str):
        return etree.fromstring(self.zip.read(parte), etree.XMLParser(resolve_entities=False, no_network=True))

    def destino(self, parte: str, id_: str) -> str:
        nodos = self.relaciones if parte == LIBRO else self.leer(relaciones(parte))
        relacion = next(nodo for nodo in nodos if nodo.get("Id") == id_)
        destino = relacion.get("Target")
        if destino.startswith("/"):
            return destino.lstrip("/")
        return posixpath.normpath(posixpath.join(posixpath.dirname(parte), destino))

    def parte_hoja(self, nombre: str) -> str | None:
        return next((self.destino(LIBRO, h.get(f"{{{REL}}}id"))
                     for h in self.hojas if h.get("name") == nombre), None)

    def valor(self, celda) -> str:
        tipo = celda.get("t")
        if tipo == "inlineStr":
            return "".join(celda.find(etiqueta("is")).itertext())
        valor = celda.findtext(etiqueta("v"), "")
        return self.cadenas[int(valor)] if tipo == "s" and valor else valor

    def historico(self, catalogo):
        for fila in self.datos:
            if not self.inicio < int(fila.get("r")) <= self.final:
                continue
            valores = {celda.get("r").rstrip("0123456789"): self.valor(celda) for celda in fila}
            enlace = enlace_canonico(valores.get("I", ""))
            if not enlace:
                continue
            try:
                motivo = Motivo(valores.get("E", "").strip().upper())
            except ValueError:
                continue
            fecha_texto = valores.get("A", "")
            try:
                fecha = self.origen_fecha + timedelta(days=int(float(fecha_texto)))
                if self.origen_fecha.year == 1899 and fecha < date(1900, 3, 1):
                    fecha += timedelta(days=1)
            except (ValueError, OverflowError):
                fecha = fecha_local(fecha_texto)
                if fecha is None:
                    try:
                        dia, mes, ano = map(int, fecha_texto.split("/"))
                        fecha = date(ano, mes, dia)
                    except ValueError:
                        continue
            d, p, di = ("" if valores.get(columna) == "PENDIENTE" else valores.get(columna, "")
                        for columna in "BCD")
            ubicacion = (catalogo.resolver(d, p, di) if di else catalogo.resolver(d, p, ""))
            if not ubicacion.ubigeo and d:
                ubicacion = catalogo.resolver(d, "", "")
            titulo = valores.get("F", "").strip()
            detalles = {}
            palabras = normalizar(titulo).split()
            if motivo == Motivo.HOMICIDIO and 2 <= len(palabras) <= 6:
                detalles["persona"] = titulo
            identificador = "historico-" + sha256(enlace.encode()).hexdigest()
            yield Incidente(identificador, motivo, fecha, ubicacion, titulo, enlace, detalles)

    def _control(self):
        parte = self.parte_hoja(CONTROL)
        if parte:
            raiz = self.leer(parte)
            entradas = raiz.find(etiqueta("sheetData"))
            if not len(entradas) or self.valor(entradas[0][0]) != "incidente_id":
                raise ValueError("La pestaña de control tiene un formato desconocido")
            return parte, raiz, {}
        ids = {nodo.get("Id") for nodo in self.relaciones}
        indice = 1
        while f"rId{indice}" in ids:
            indice += 1
        id_relacion = f"rId{indice}"
        parte = "xl/worksheets/incidentes_exportados.xml"
        if parte in self.zip.namelist():
            raise ValueError("Existe una parte de control sin relación en el libro")
        etree.SubElement(self.relaciones, f"{{{PAQUETE}}}Relationship", Id=id_relacion,
                         Type=f"{REL}/worksheet", Target="worksheets/incidentes_exportados.xml")
        id_hoja = max(int(hoja.get("sheetId")) for hoja in self.hojas) + 1
        hoja_control = elemento(self.hojas, "sheet", name=CONTROL, sheetId=str(id_hoja), state="veryHidden")
        hoja_control.set(f"{{{REL}}}id", id_relacion)
        tipos = self.leer(TIPOS)
        etree.SubElement(tipos, f"{{{CONTENIDOS}}}Override", PartName="/" + parte,
                         ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        raiz = etree.Element(etiqueta("worksheet"), nsmap={None: NS})
        datos = elemento(raiz, "sheetData")
        self._escribir_celda(elemento(datos, "row", r="1"), "A1", "incidente_id")
        return parte, raiz, {LIBRO: serializar(self.libro), RELS: serializar(self.relaciones),
                             TIPOS: serializar(tipos)}

    @staticmethod
    def _escribir_celda(fila, referencia, valor, estilo=None):
        celda = elemento(fila, "c", r=referencia)
        if estilo is not None:
            celda.set("s", estilo)
        if isinstance(valor, (int, float)):
            elemento(celda, "v").text = str(valor)
        elif valor:
            celda.set("t", "inlineStr")
            texto = elemento(elemento(celda, "is"), "t")
            texto.set(f"{{{XML}}}space", "preserve")
            texto.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", valor)[:32767]
        return celda

    def agregar(self, incidentes: list[dict]) -> dict[str, bytes]:
        parte_control, control, cambios = self._control()
        registro = control.find(etiqueta("sheetData"))
        exportados = {self.valor(fila[0]) for fila in registro if len(fila)}
        pendientes = [i for i in incidentes if i["id"] not in exportados]
        if not pendientes:
            return cambios

        filas = {int(fila.get("r")): fila for fila in self.datos}
        estilos = {}
        for numero in range(self.final, self.inicio, -1):
            fila = filas.get(numero)
            if fila is not None and any(celda.find(etiqueta("v")) is not None or
                                      celda.find(etiqueta("is")) is not None for celda in fila):
                estilos = {c.get("r").rstrip("0123456789"): c.get("s") for c in fila}
                break
        if estilos.get("A") is None:
            raise ValueError("No se pudo identificar el estilo de fecha de la tabla")

        filtro = self.tabla.find(etiqueta("autoFilter"))
        nombres_filtrados = {}
        if filtro is not None:
            for columna in filtro.findall(etiqueta("filterColumn")):
                nombres_filtrados[int(columna.get("colId"))] = {
                    normalizar(opcion.get("val", "")): opcion.get("val", "")
                    for opcion in columna.findall(f"{etiqueta('filters')}/{etiqueta('filter')}")
                }
        for i in pendientes:
            self.final += 1
            if self.final > 1_048_576:
                raise ValueError("La hoja llegó al límite de filas de Excel")
            fecha = date.fromisoformat(i["fecha"])
            serial_fecha = (fecha - self.origen_fecha).days
            if self.origen_fecha.year == 1899 and fecha < date(1900, 3, 1):
                serial_fecha -= 1
            departamento = nombres_filtrados.get(1, {}).get(normalizar(i["departamento"]), i["departamento"])
            detalles = json.loads(i["detalles"])
            titulo = titulo_exportable(i["titulo"], i["motivo"], i["distrito"] or i["provincia"] or i["departamento"],
                                       detalles, distrito=i["distrito"], provincia=i["provincia"])
            # Lo que no se sabe se marca; nunca se rellena repitiendo la región.
            punto = [valor if valor is not None else "PENDIENTE" for valor in (i["latitud"], i["longitud"])]
            valores = (serial_fecha, departamento, i["provincia"] or "PENDIENTE", i["distrito"] or "PENDIENTE",
                       i["motivo"], titulo, *punto, i["enlace"], 1)
            fila = filas.get(self.final)
            if fila is None:
                fila = etree.Element(etiqueta("row"), r=str(self.final))
                siguiente = next((n for n in self.datos if int(n.get("r")) > self.final), None)
                if siguiente is None:
                    self.datos.append(fila)
                else:
                    siguiente.addprevious(fila)
            self._aplicar_filtro(fila, filtro, valores)
            anteriores = {celda.get("r"): celda for celda in fila}
            for columna, valor in zip("ABCDEFGHIJ", valores):
                referencia = f"{columna}{self.final}"
                celda_anterior = anteriores.get(referencia)
                if celda_anterior is not None:
                    if len(celda_anterior):
                        raise ValueError(f"La tabla encuentra datos existentes en {referencia}")
                    fila.remove(celda_anterior)
                celda = self._escribir_celda(fila, referencia, valor, estilos.get(columna))
                siguientes = [c for c in fila if c is not celda and (
                    len(c.get("r", "").rstrip("0123456789")), c.get("r", "")
                ) > (1, referencia)]
                if siguientes:
                    siguientes[0].addprevious(celda)
            numero_control = int(registro[-1].get("r")) + 1
            nueva = elemento(registro, "row", r=str(numero_control))
            self._escribir_celda(nueva, f"A{numero_control}", i["id"])

        rango = f"A{self.inicio}:J{self.final}"
        self.tabla.set("ref", rango)
        if filtro is not None:
            filtro.set("ref", rango)
        dimension = self.hoja.find(etiqueta("dimension"))
        if dimension is not None:
            bordes = re.fullmatch(r"([A-Z]+\d+):([A-Z]+)(\d+)", dimension.get("ref", ""))
            if bordes and int(bordes[3]) < self.final:
                dimension.set("ref", f"{bordes[1]}:{bordes[2]}{self.final}")
        cambios.update({self.parte: serializar(self.hoja), self.parte_tabla: serializar(self.tabla),
                        parte_control: serializar(control)})
        return cambios

    def ids_exportados(self) -> set[str]:
        if not any(hoja.get("name") == CONTROL for hoja in self.hojas):
            return set()
        _, control, _ = self._control()
        filas = control.find(etiqueta("sheetData"))
        return {self.valor(fila[0]) for fila in filas[1:] if len(fila)}

    @staticmethod
    def _aplicar_filtro(fila, filtro, valores):
        if filtro is None:
            return
        for columna in filtro.findall(etiqueta("filterColumn")):
            filtros = columna.find(etiqueta("filters"))
            if filtros is None or any(el.tag != etiqueta("filter") for el in filtros):
                continue
            valor = valores[int(columna.get("colId"))]
            if not valor and filtros.get("blank") in {"1", "true"}:
                continue
            if not any(normalizar(el.get("val", "")) == normalizar(str(valor or "")) for el in filtros):
                fila.set("hidden", "1")
                return
        fila.attrib.pop("hidden", None)


class ExportadorExcel:
    def __init__(self, ruta: Path, hoja: str, tabla: str):
        self.ruta, self.hoja, self.tabla = ruta, hoja, tabla

    def inspeccionar(self, catalogo):
        with ZipFile(self.ruta) as archivo:
            return list(Libro(archivo, self.hoja, self.tabla).historico(catalogo))

    def ids_exportados(self) -> set[str]:
        with ZipFile(self.ruta) as archivo:
            return Libro(archivo, self.hoja, self.tabla).ids_exportados()

    def _comprobar_disponible(self) -> None:
        if self.ruta.with_name("~$" + self.ruta.name).exists():
            raise ErrorTemporal("El archivo está abierto en Excel")

    def guardar(self, incidentes: list[dict]) -> list[str]:
        if not incidentes:
            return []
        temporal = None
        try:
            self._comprobar_disponible()
            version = self.ruta.stat()
            with ZipFile(self.ruta) as origen:
                cambios = Libro(origen, self.hoja, self.tabla).agregar(incidentes)
                if not cambios:
                    return [i["id"] for i in incidentes]
                with NamedTemporaryFile(dir=self.ruta.parent, suffix=".xlsx", delete=False) as archivo:
                    temporal = Path(archivo.name)
                    with ZipFile(archivo, "w") as destino:
                        for entrada in origen.infolist():
                            contenido = cambios.pop(entrada.filename, None)
                            destino.writestr(entrada, origen.read(entrada) if contenido is None else contenido)
                        for parte, contenido in cambios.items():
                            destino.writestr(parte, contenido)
                    archivo.flush()
                    os.fsync(archivo.fileno())
            with ZipFile(temporal) as resultado:
                if resultado.testzip() is not None:
                    raise ErrorTemporal("El archivo temporal no se pudo verificar")
            self._comprobar_disponible()
            actual = self.ruta.stat()
            if (version.st_mtime_ns, version.st_size) != (actual.st_mtime_ns, actual.st_size):
                raise ErrorTemporal("El Excel cambió durante la exportación")
            os.replace(temporal, self.ruta)
            return [i["id"] for i in incidentes]
        except PermissionError as error:
            raise ErrorTemporal("El Excel no está disponible para escritura") from error
        except (BadZipFile, etree.XMLSyntaxError) as error:
            raise ErrorTemporal("El Excel no se pudo leer como un libro válido") from error
        finally:
            if temporal is not None:
                temporal.unlink(missing_ok=True)
