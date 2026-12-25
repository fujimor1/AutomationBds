import csv
import logging
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request

from ..aplicacion.puertos import Coordenadas, ErrorServicio, ErrorTemporal
from ..dominio.incidente import Ubicacion, normalizar
from .calles import Calles, es_calle
from .http import leer_json
from .lugares_descargados import LugaresDescargados
from .texto_geografico import (
    VIAS_URBANAS, agrupar, central, nombre_compatible, palabras, variantes_nombre,
)

LOG = logging.getLogger(__name__)
IGN = "https://www.idep.gob.pe/geoportal/rest/services/SERVICIOS_IGN/TOPONIMIA_25K/MapServer/0"
LIMITES = ("https://gisem.osinergmin.gob.pe/serverosih/rest/services/"
           "Cartografia/LIMITES_DISTRITALES/MapServer/0")


def consultar_mapa(servicio: str, parametros: dict) -> list:
    datos = leer_json(Request(f"{servicio}/query?{urlencode({**parametros, 'f': 'json'})}"), timeout=8)
    if "error" in datos or not isinstance(datos.get("features"), list):
        raise ErrorTemporal("La fuente geográfica no devolvió una consulta válida")
    if datos.get("exceededTransferLimit"):
        return []
    return datos["features"]


@dataclass(frozen=True)
class Candidato:
    latitud: float
    longitud: float
    fuente: str
    descripcion: str


def en_peru(lat: float, lon: float) -> bool:
    return -20 <= lat <= 1 and -82 <= lon <= -67


def extension_administrativa(ubicacion: Ubicacion) -> tuple[float, float, float, float] | None:
    """Recuadro (oeste, sur, este, norte) de la jurisdicción."""
    codigo = ubicacion.ubigeo
    where = f"UBIGEO = '{codigo}'" if len(codigo) == 6 else f"UBIGEO LIKE '{codigo}%'"
    parametros = urlencode({"where": where, "outSR": 4326, "returnExtentOnly": "true", "f": "json"})
    datos = leer_json(Request(f"{LIMITES}/query?{parametros}"), timeout=8)
    if "error" in datos:
        raise ErrorTemporal("La fuente cartográfica no devolvió la extensión administrativa")
    limites = datos.get("extent") or {}
    valores = tuple(limites.get(k) for k in ("xmin", "ymin", "xmax", "ymax"))
    if not all(isinstance(valor, (int, float)) for valor in valores):
        return None
    return valores


def punto_unico(coincidencias: list[Coordenadas]) -> Coordenadas | None:
    if len({(c.latitud, c.longitud) for c in coincidencias}) == 1:
        return min(coincidencias, key=lambda c: c.fuente)
    return None


class CatalogoUbigeo:
    def __init__(self, ruta: Path):
        self.distritos = []
        self._nombres = []
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            lector = csv.DictReader(archivo)
            if not {"ubigeo", "departamento", "provincia", "distrito"}.issubset(lector.fieldnames or []):
                raise ValueError("El catálogo UBIGEO requiere ubigeo, departamento, provincia y distrito")
            for fila in lector:
                if re.fullmatch(r"[0-9]{6}", fila["ubigeo"]):
                    ubicacion = Ubicacion(fila["ubigeo"], fila["departamento"],
                                         fila["provincia"], fila["distrito"])
                    self.distritos.append(ubicacion)
                    self._nombres.append((*map(normalizar, (ubicacion.departamento,
                                                            ubicacion.provincia, ubicacion.distrito)),
                                          ubicacion))
        if not self.distritos:
            raise ValueError("El catálogo UBIGEO no contiene distritos")

    def validar_zonas(self, zonas: tuple[str, ...]) -> None:
        for zona in zonas:
            if len(zona) not in (2, 4, 6) or not any(d.ubigeo.startswith(zona) for d in self.distritos):
                raise ValueError(f"UBIGEO de cobertura desconocido: {zona}")

    @lru_cache(maxsize=4096)
    def resolver(self, departamento: str, provincia: str, distrito: str) -> Ubicacion:
        d, p, di = (normalizar(texto) for texto in (departamento, provincia, distrito))
        candidatos = [
            lugar for nd, np, ndi, lugar in self._nombres
            if (not d or nd == d) and (not p or np == p) and (not di or ndi == di)
        ]
        if not candidatos:
            return Ubicacion("", "")
        primero = candidatos[0]
        if di and len(candidatos) == 1:
            return primero
        if (p or di) and len({lugar.ubigeo[:4] for lugar in candidatos}) == 1:
            return Ubicacion(primero.ubigeo[:4], primero.departamento, primero.provincia)
        if (d or p or di) and len({lugar.ubigeo[:2] for lugar in candidatos}) == 1:
            return Ubicacion(primero.ubigeo[:2], primero.departamento)
        return Ubicacion("", "")


def kilometraje(valor: str) -> float | None:
    limpio = valor.strip().lower().removeprefix("km").strip().replace(",", ".")
    progresiva = re.fullmatch(r"(\d+)\s*\+\s*(\d{1,3})", limpio)
    if progresiva:
        return int(progresiva[1]) + int(progresiva[2]) / 1000
    return float(limpio) if re.fullmatch(r"\d+(\.\d+)?", limpio) else None


# Nombres con los que las noticias mencionan una ruta. Solo se aplican dentro de la
# jurisdicción del incidente, porque los hitos se filtran por UBIGEO.
ALIAS_RUTA = {"panamericananorte": "pe1n", "carreterapanamericananorte": "pe1n"}


def codigo_ruta(nombre: str) -> str:
    clave = normalizar(nombre).replace(" ", "")
    return ALIAS_RUTA.get(clave, clave)


def ruta_y_kilometro(pistas: dict[str, str]) -> tuple[str, float | None]:
    ruta = codigo_ruta(pistas.get("ruta", ""))
    km = kilometraje(pistas.get("kilometro", ""))
    if ruta and km is not None:
        return ruta, km
    # Los incidentes antiguos solo conservan la frase completa.
    frase = pistas.get("ruta_km", "")
    marca = re.search(r"(?i)\b(?:km|kil[oó]metro)\.?\s*(\d+(?:\s*\+\s*\d{1,3}|[.,]\d+)?)", frase)
    nombre = re.search(r"(?i)panamericana\s+norte|\bPE[- ]?1N(?![A-Za-z0-9])", frase)
    if marca and nombre:
        return codigo_ruta(nombre[0]), kilometraje(marca[1])
    return "", None


class CatalogoReferencias:
    def __init__(self, ruta: Path, consultar_ign: bool = False, osm=None, selector=None,
                 lugares: Path | None = None):
        self.consultar_ign = consultar_ign
        self.osm = osm
        self.selector = selector
        self.version = sha256(Path(ruta).read_bytes()).hexdigest()
        self._administrativos: dict[Ubicacion, Coordenadas] = {}
        self._extensiones: dict[str, tuple] = {}
        self._distritos: dict[tuple, str] = {}
        self.puntos: list[tuple[dict, Coordenadas]] = []
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            lector = csv.DictReader(archivo)
            campos = {"tipo", "nombre", "ubigeo", "latitud", "longitud", "fuente", "kilometro"}
            if not campos.issubset(lector.fieldnames or []):
                raise ValueError("El catálogo de referencias tiene columnas incompatibles")
            for fila in lector:
                lat, lon = float(fila["latitud"]), float(fila["longitud"])
                if not (-20 <= lat <= 1 and -82 <= lon <= -67):
                    raise ValueError("Coordenadas fuera de los límites de Perú en el catálogo")
                longitudes = (2, 4, 6) if fila["tipo"] == "administrativo" else (6,)
                if (not fila["ubigeo"].isascii() or not fila["ubigeo"].isdigit()
                        or len(fila["ubigeo"]) not in longitudes or not fila["fuente"].strip()):
                    raise ValueError("La referencia geográfica necesita UBIGEO válido y fuente")
                self.puntos.append((fila, Coordenadas(lat, lon, fila["fuente"])))
        self.descargados = LugaresDescargados(lugares)
        trazado = lugares.with_name("calles_ancash.json") if lugares else None
        self.calles = Calles(trazado)
        if trazado and trazado.exists():
            self.version += f"-calles{trazado.stat().st_size}"
        self._agregar_postes()
        if lugares and lugares.exists():
            self.version += sha256(lugares.read_bytes()).hexdigest()[:16]

    def _agregar_postes(self) -> None:
        """Postes extraídos de los PDF: completan los kilómetros que el catálogo verificado no tiene."""
        conocidos = {(codigo_ruta(f["nombre"]), kilometraje(f["kilometro"]))
                     for f, _ in self.puntos if f["tipo"] == "ruta"}
        for fila in self.descargados.postes:
            clave = codigo_ruta(fila["nombre"]), kilometraje(fila["kilometro"])
            lat, lon = float(fila["latitud"]), float(fila["longitud"])
            if clave not in conocidos and en_peru(lat, lon):
                conocidos.add(clave)
                self.puntos.append(({**fila, "precision": "referencia"},
                                    Coordenadas(lat, lon, fila["fuente"])))

    def _candidatos_descargados(self, ubicacion: Ubicacion, nombre: str) -> list[tuple[Candidato, str]]:
        variantes = [nombre, *variantes_nombre(nombre, self._jurisdicciones(ubicacion))]
        return [(Candidato(float(f["latitud"]), float(f["longitud"]), f["fuente"],
                           f"{f['nombre']} [{f['clase']}]"), f["ubigeo"])
                for f in self.descargados.buscar(ubicacion.ubigeo, variantes)]

    def buscar(self, ubicacion: Ubicacion, pistas: dict[str, str]) -> Coordenadas | None:
        """Prueba las pistas de la más precisa a la más general."""
        puntual = pistas.get("precision_geografica") == "puntual"
        lugar = pistas.get("lugar", "")
        referencia = pistas.get("referencia", "")
        if punto := self._publicadas(ubicacion, pistas, puntual):
            return punto
        if punto := self._kilometro(ubicacion, pistas, puntual):
            return punto
        # Un punto verificado del catálogo local tiene prioridad sobre las fuentes externas.
        if lugar and (punto := self._local(ubicacion, lugar)):
            return replace(punto, precision="exacta" if puntual else "referencia")
        if punto := self._interseccion(ubicacion, pistas):
            return punto
        via = pistas.get("via", "")
        nombres = [lugar, referencia, pistas.get("tramo_desde", ""), pistas.get("tramo_hasta", ""),
                   pistas.get("centro_poblado", "")]
        # Una carretera completa no ubica el hecho; una calle urbana sí aporta una referencia.
        if set(palabras(via)[:1]) & VIAS_URBANAS:
            nombres.append(via)
        revisados = set()
        for nombre in nombres:
            if not nombre or normalizar(nombre) in revisados:
                continue
            revisados.add(normalizar(nombre))
            if punto := self._resolver_lugar(ubicacion, nombre, pistas.get("contexto", "")):
                return replace(punto, precision="referencia")
        return self.respaldo_administrativo(ubicacion)

    def _publicadas(self, ubicacion: Ubicacion, pistas: dict, puntual: bool) -> Coordenadas | None:
        par = re.search(r"(-\d{1,2}\.\d+)\s*[,;/ ]\s*(-\d{2}\.\d+)", pistas.get("coordenadas_texto", ""))
        if not (par and puntual and self.consultar_ign):
            return None
        lat, lon = map(float, par.groups())
        try:
            if en_peru(lat, lon) and self._coincide_ubigeo(lat, lon, ubicacion):
                return Coordenadas(lat, lon, pistas.get("fuente_publicacion") or "Publicación")
        except (ErrorServicio, ErrorTemporal) as error:
            LOG.warning("No se pudo validar el punto publicado: %s", error)
        return None

    def _kilometro(self, ubicacion: Ubicacion, pistas: dict, puntual: bool) -> Coordenadas | None:
        ruta, km = ruta_y_kilometro(pistas)
        if not ruta or km is None:
            return None
        hitos = [
            (kilometraje(fila["kilometro"]), coordenadas, fila) for fila, coordenadas in self.puntos
            if fila["tipo"] == "ruta" and codigo_ruta(fila["nombre"]) == ruta
            and kilometraje(fila["kilometro"]) is not None
        ]
        dentro = lambda fila: fila["ubigeo"].startswith(ubicacion.ubigeo)
        exactos = [(coordenadas, fila) for hito, coordenadas, fila in hitos if hito == km and dentro(fila)]
        if exactos:
            punto = punto_unico([coordenadas for coordenadas, _ in exactos])
            # La columna opcional "precision" limita los hitos que aún no se verifican.
            limitado = any(fila.get("precision") == "referencia" for _, fila in exactos)
            return punto and replace(punto, precision="exacta" if puntual and not limitado else "referencia")
        # Entre dos hitos próximos se estima el punto en proporción al kilometraje.
        antes = max((h for h in hitos if h[0] < km), key=lambda h: h[0], default=None)
        despues = min((h for h in hitos if h[0] > km), key=lambda h: h[0], default=None)
        # Uno de los dos puede estar en el distrito vecino.
        if (not antes or not despues or despues[0] - antes[0] > 5
                or not (dentro(antes[2]) or dentro(despues[2]))):
            return None
        parte = (km - antes[0]) / (despues[0] - antes[0])
        a, b = antes[1], despues[1]
        return Coordenadas(a.latitud + (b.latitud - a.latitud) * parte,
                           a.longitud + (b.longitud - a.longitud) * parte,
                           f"{a.fuente} (interpolado)", "referencia")

    def _extension(self, ubicacion: Ubicacion) -> tuple | None:
        if ubicacion.ubigeo not in self._extensiones:
            extension = extension_administrativa(ubicacion)
            if extension is None:
                return None
            self._extensiones[ubicacion.ubigeo] = extension
        return self._extensiones[ubicacion.ubigeo]

    def _interseccion(self, ubicacion: Ubicacion, pistas: dict) -> Coordenadas | None:
        via, cruce = pistas.get("via", ""), pistas.get("cruce", "")
        if via and cruce and (hallado := self.calles.cruce(ubicacion.ubigeo, via, cruce)):
            return Coordenadas(*hallado, "referencia")
        # En todo un departamento se repiten demasiados nombres de calles.
        if not (self.osm and via and cruce) or len(ubicacion.ubigeo) < 4:
            return None
        try:
            extension = self._extension(ubicacion)
            if not extension:
                return None
            nodos = [
                Candidato(n["lat"], n["lon"], f"https://www.openstreetmap.org/node/{n['id']}", "")
                for n in self.osm.cruce(via, cruce, extension)
                if n.get("type") == "node" and en_peru(n.get("lat", 99), n.get("lon", 99))
            ][:20]
            nodos = [n for n in nodos if self._coincide_ubigeo(n.latitud, n.longitud, ubicacion)]
        except (ErrorServicio, ErrorTemporal) as error:
            LOG.warning("No se pudo buscar la intersección: %s", error)
            return None
        grupos = agrupar(nodos, 150)
        if len(grupos) != 1:
            return None
        punto = central(grupos[0])
        return Coordenadas(punto.latitud, punto.longitud, punto.fuente, "referencia")

    def _local(self, ubicacion: Ubicacion, nombre: str) -> Coordenadas | None:
        buscados = {normalizar(v) for v in variantes_nombre(nombre, self._jurisdicciones(ubicacion))}
        buscados.add(normalizar(nombre))
        return punto_unico([
            coordenadas for fila, coordenadas in self.puntos
            if fila["tipo"] == "lugar" and fila["ubigeo"].startswith(ubicacion.ubigeo)
            and normalizar(fila["nombre"]) in buscados
        ])

    @staticmethod
    def _jurisdicciones(ubicacion: Ubicacion) -> set[str]:
        return {normalizar(n) for n in (ubicacion.departamento, ubicacion.provincia, ubicacion.distrito) if n}

    def _resolver_lugar(self, ubicacion: Ubicacion, nombre: str, contexto: str = "") -> Coordenadas | None:
        if punto := self._local(ubicacion, nombre):
            return punto
        if es_calle(nombre) and (hallada := self.calles.calle(ubicacion.ubigeo, nombre)):
            return Coordenadas(*hallada, "referencia")
        if hallados := self._candidatos_descargados(ubicacion, nombre):
            candidatos = [c for c, _ in hallados]
            # Homónimos separados: no se elige uno al azar.
            if len(agrupar(candidatos, 1500)) > 1:
                return self._elegir(ubicacion, nombre, contexto, candidatos)
            punto = central(candidatos)
            return Coordenadas(punto.latitud, punto.longitud, punto.fuente, "referencia")
        variantes = variantes_nombre(nombre, self._jurisdicciones(ubicacion))
        fuentes = []
        if self.consultar_ign:
            fuentes.append(("IGN", self._candidatos_ign))
        if self.osm:
            fuentes.append(("OpenStreetMap", self._candidatos_osm))
        # Primero se agota el nombre completo y después sus formas simplificadas.
        for variante in variantes:
            for etiqueta, consultar in fuentes:
                try:
                    candidatos = consultar(ubicacion, variante)
                except (ErrorServicio, ErrorTemporal) as error:
                    LOG.warning("No se pudo consultar el lugar en %s: %s", etiqueta, error)
                    continue
                if candidatos:
                    # Si hay ambigüedad no se prueba un nombre más vago.
                    return self._elegir(ubicacion, variante, contexto, candidatos)
        return None

    def _elegir(self, ubicacion: Ubicacion, nombre: str, contexto: str,
                candidatos: list[Candidato]) -> Coordenadas | None:
        opciones = [central(grupo) for grupo in agrupar(candidatos, 600)]
        if len(opciones) > 1:
            if not (self.selector and contexto) or len(opciones) > 8:
                LOG.info("Lugar ambiguo (%s): %d puntos posibles", nombre, len(opciones))
                return None
            try:
                indice = self.selector.elegir(
                    contexto, nombre,
                    ", ".join(filter(None, (ubicacion.distrito, ubicacion.provincia, ubicacion.departamento))),
                    [f"{c.descripcion} ({c.latitud:.5f}, {c.longitud:.5f})" for c in opciones],
                )
            except (ErrorServicio, ErrorTemporal) as error:
                LOG.warning("No se pudo elegir entre los candidatos: %s", error)
                return None
            if indice is None:
                return None
            opciones = [opciones[indice]]
        elegido = opciones[0]
        return Coordenadas(elegido.latitud, elegido.longitud, elegido.fuente, "referencia")

    def _candidatos_ign(self, ubicacion: Ubicacion, nombre: str) -> list[Candidato]:
        extension = self._extension(ubicacion)
        return self._buscar_ign(ubicacion, nombre, extension) if extension else []

    def _candidatos_osm(self, ubicacion: Ubicacion, nombre: str) -> list[Candidato]:
        extension = self._extension(ubicacion)
        if not extension:
            return []
        candidatos = []
        for item in self.osm.buscar(nombre, extension):
            if item.get("addresstype") in ("country", "state", "region", "county") or (
                    item.get("type") == "administrative"):
                continue
            try:
                lat, lon = float(item["lat"]), float(item["lon"])
                enlace = f"https://www.openstreetmap.org/{item['osm_type']}/{item['osm_id']}"
            except (KeyError, TypeError, ValueError):
                continue
            encontrado = item.get("name") or str(item.get("display_name", "")).split(",")[0]
            if (en_peru(lat, lon) and nombre_compatible(nombre, encontrado)
                    and self._coincide_ubigeo(lat, lon, ubicacion)):
                descripcion = f"{item.get('display_name', encontrado)} [{item.get('type', '')}]"
                candidatos.append(Candidato(lat, lon, enlace, descripcion))
        return candidatos

    def distrito_de(self, ubicacion: Ubicacion, nombre: str) -> str:
        """UBIGEO del distrito si el nombre señala un único punto en la jurisdicción; si no, ""."""
        clave = (ubicacion.ubigeo, normalizar(nombre))
        if clave in self._distritos:
            return self._distritos[clave]
        if hallados := self._candidatos_descargados(ubicacion, nombre):
            unico = len(agrupar([c for c, _ in hallados], 1500)) == 1
            codigos = {codigo for _, codigo in hallados}
            return codigos.pop() if unico and len(codigos) == 1 else ""
        try:
            punto = self._local(ubicacion, nombre)
            if not punto and self.consultar_ign:
                grupos = agrupar(self._candidatos_ign(ubicacion, nombre), 600)
                punto = central(grupos[0]) if len(grupos) == 1 else None
            codigos = set()
            if punto:
                limites = consultar_mapa(LIMITES, {
                    "geometry": f"{punto.longitud},{punto.latitud}", "geometryType": "esriGeometryPoint",
                    "inSR": 4326, "outFields": "UBIGEO", "returnGeometry": "false",
                })
                codigos = {str(i.get("attributes", {}).get("UBIGEO") or "").zfill(6) for i in limites}
        except (ErrorServicio, ErrorTemporal) as error:
            LOG.warning("No se pudo ubicar el distrito: %s", error)
            return ""
        codigo = codigos.pop() if len(codigos) == 1 else ""
        self._distritos[clave] = codigo
        return codigo

    def respaldo_administrativo(self, ubicacion: Ubicacion) -> Coordenadas | None:
        if len(ubicacion.ubigeo) not in (2, 4, 6):
            return None
        punto = punto_unico([
            coordenadas for fila, coordenadas in self.puntos
            if fila["tipo"] == "administrativo" and fila["ubigeo"] == ubicacion.ubigeo
        ])
        if punto:
            return replace(punto, precision="administrativa")
        if ubicacion in self._administrativos:
            return self._administrativos[ubicacion]
        if self.consultar_ign:
            try:
                # Solo se guardan los aciertos: un fallo se vuelve a intentar.
                if punto := self._centro_administrativo(ubicacion):
                    self._administrativos[ubicacion] = punto
                return punto
            except (ErrorServicio, ErrorTemporal) as error:
                LOG.warning("No se pudo consultar la ubicación administrativa: %s", error)
        return None

    def _centro_administrativo(self, ubicacion: Ubicacion) -> Coordenadas | None:
        nombre = ubicacion.distrito or ubicacion.provincia or ubicacion.departamento
        extension = self._extension(ubicacion)
        if not extension:
            return None
        if len(ubicacion.ubigeo) > 2:
            try:
                grupos = agrupar(self._buscar_ign(ubicacion, nombre, extension), 600)
                if len(grupos) == 1:
                    capital = central(grupos[0])
                    return Coordenadas(capital.latitud, capital.longitud, capital.fuente, "administrativa")
            except (ErrorServicio, ErrorTemporal):
                pass
        oeste, sur, este, norte = extension
        lat, lon = (sur + norte) / 2, (oeste + este) / 2
        if en_peru(lat, lon) and self._coincide_ubigeo(lat, lon, ubicacion):
            return Coordenadas(lat, lon, LIMITES, "administrativa")
        return None

    def _buscar_ign(self, ubicacion: Ubicacion, nombre: str, extension: tuple) -> list[Candidato]:
        variantes = {nombre.upper(), normalizar(nombre).upper()}
        literal = ", ".join("'" + variante.replace("'", "''") + "'" for variante in sorted(variantes))
        resultados = consultar_mapa(IGN, {
            "where": f"UPPER(RefName) IN ({literal})",
            # El recuadro evita traer homónimos de otras jurisdicciones.
            "geometry": ",".join(map(str, extension)), "geometryType": "esriGeometryEnvelope",
            "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
            "outFields": "DEPARTAMENTO,RefName",
            "outSR": 4326,
            "returnGeometry": "true",
            "resultRecordCount": 30,
        })
        candidatos = {}
        for resultado in resultados:
            atributos = resultado.get("attributes", {})
            if normalizar(atributos.get("DEPARTAMENTO") or "") != normalizar(ubicacion.departamento):
                continue
            geometria = resultado.get("geometry") or {}
            lat, lon = geometria.get("y"), geometria.get("x")
            if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and en_peru(lat, lon)):
                continue
            # La jurisdicción se comprueba antes de decidir si el nombre es único.
            if len(ubicacion.ubigeo) > 2 and not self._coincide_ubigeo(lat, lon, ubicacion):
                continue
            candidatos[(lat, lon)] = Candidato(
                lat, lon, IGN, f"{atributos.get('RefName', nombre)} [nomenclátor IGN]")
        return list(candidatos.values())

    @staticmethod
    def _coincide_ubigeo(lat: float, lon: float, ubicacion: Ubicacion) -> bool:
        limites = consultar_mapa(LIMITES, {
            "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint",
            "inSR": 4326, "outFields": "UBIGEO", "returnGeometry": "false",
        })
        codigos = {str(item.get("attributes", {}).get("UBIGEO") or "").zfill(6)
                   for item in limites}
        return bool(codigos) and all(codigo.startswith(ubicacion.ubigeo) for codigo in codigos)
