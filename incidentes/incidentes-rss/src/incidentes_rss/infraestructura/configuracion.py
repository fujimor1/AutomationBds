import os
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from ..dominio.ventana_busqueda import VentanaBusqueda

DIAS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
LIMA = timezone(timedelta(hours=-5))


@dataclass(frozen=True)
class Configuracion:
    feeds: tuple[str, ...]
    bundles: tuple[str, ...]
    dominios_original: tuple[str, ...]
    modelo: str
    esfuerzo: str
    zonas: tuple[str, ...]
    base: Path
    ubigeo: Path
    referencias: Path
    excel: Path
    hoja: str
    tabla: str
    usar_fecha_publicacion: bool
    consultar_ign: bool
    dias_llenado: frozenset[int] = frozenset()
    hora_llenado: time | None = None
    modelo_seguimiento: str = ""
    reglas_revision: tuple[str, ...] = ()
    fecha_exportacion_autorizada: date | None = None
    ventana_busqueda: VentanaBusqueda | None = None
    consultar_osm: bool = False
    url_nominatim: str = "https://nominatim.openstreetmap.org/search"
    url_overpass: str = "https://overpass-api.de/api/interpreter"
    intervalo_osm: float = 15.0
    selector_modelo: bool = True
    espera_minutos: int = 5
    api_url: str = ""
    modelo_local: Path | None = None
    lugares: Path | None = None

    @classmethod
    def cargar(cls, ruta: Path):
        ruta = ruta.resolve()
        with ruta.open("rb") as archivo:
            datos = tomllib.load(archivo)
        archivos = datos["archivos"]
        zonas = tuple(datos["cobertura"]["ubigeos"])
        if not zonas or not all(isinstance(zona, str) for zona in zonas):
            raise ValueError("Configura al menos un UBIGEO como cadena para la cobertura")
        excel = (ruta.parent / archivos["excel"]).resolve()
        if excel.suffix.lower() != ".xlsx":
            raise ValueError("La salida debe ser un archivo .xlsx")
        rss = datos["rss"]
        busqueda = datos.get("busqueda", {})
        ventana = None
        if busqueda:
            fechas = tuple(busqueda.get(campo) for campo in ("desde", "hasta"))
            if not all(isinstance(fecha, str) for fecha in fechas):
                raise ValueError("Configura desde y hasta de búsqueda en formato AAAA-MM-DD")
            desde, hasta = (date.fromisoformat(fecha) for fecha in fechas)
            if (desde.isoformat(), hasta.isoformat()) != fechas:
                raise ValueError("Configura desde y hasta de búsqueda en formato AAAA-MM-DD")
            ventana = VentanaBusqueda(desde, hasta)
        llenado = datos.get("llenado", {})
        dias_configurados = llenado.get("dias", [])
        if not isinstance(dias_configurados, list) or not all(isinstance(dia, str) for dia in dias_configurados):
            raise ValueError("Los días de llenado deben configurarse como una lista")
        dias = [dia.strip().lower().replace("é", "e").replace("á", "a") for dia in dias_configurados]
        if any(dia not in DIAS for dia in dias):
            raise ValueError("Los días de llenado deben ser nombres de días de la semana")
        hora = llenado.get("hora", "")
        if dias:
            if not isinstance(hora, str) or len(hora) != 5 or hora[2] != ":":
                raise ValueError("Configura la hora del llenado en formato HH:MM")
            hora = time.fromisoformat(hora)
        else:
            hora = None
        fecha_autorizada = llenado.get("fecha_autorizada", "")
        if not isinstance(fecha_autorizada, str):
            raise ValueError('Configura fecha_autorizada como cadena AAAA-MM-DD o ""')
        fecha_autorizacion = date.fromisoformat(fecha_autorizada) if fecha_autorizada else None
        if fecha_autorizacion is not None and fecha_autorizacion.isoformat() != fecha_autorizada:
            raise ValueError("Configura fecha_autorizada en formato AAAA-MM-DD")
        reglas = datos.get("revision", {}).get("reglas", [])
        if not isinstance(reglas, list) or not all(isinstance(regla, str) and regla.strip() for regla in reglas):
            raise ValueError("Configura las reglas de revisión como una lista de textos")
        geo = datos.get("geocodificacion", {})
        opciones = {campo: geo[campo] for campo in (
            "consultar_osm", "url_nominatim", "url_overpass", "intervalo_osm", "selector_modelo",
        ) if campo in geo}
        if opciones.get("intervalo_osm", 15) < 1:
            raise ValueError("intervalo_osm debe ser de al menos 1 segundo")
        espera = datos.get("ciclo", {}).get("espera_minutos", 5)
        if type(espera) is not int or espera < 1:
            raise ValueError("espera_minutos debe ser un número entero de al menos 1")
        return cls(tuple(rss["feeds"]), tuple(rss["bundles"]),
                   tuple(d.lower() for d in rss["dominios_original"]),
                   datos["modelo"]["nombre"], datos["modelo"]["esfuerzo"], zonas,
                   (ruta.parent / archivos["base"]).resolve(),
                   (ruta.parent / archivos["ubigeo"]).resolve(),
                   (ruta.parent / archivos["referencias"]).resolve(),
                   excel, archivos["hoja"], archivos["tabla"],
                   datos["fechas"]["usar_publicacion_si_falta_fecha_del_hecho"],
                   datos.get("geocodificacion", {}).get("consultar_ign", True),
                   frozenset(DIAS.index(dia) for dia in dias), hora,
                   datos.get("seguimiento", {}).get("modelo", ""), tuple(reglas), fecha_autorizacion, ventana,
                   espera_minutos=espera, api_url=datos.get("api", {}).get("url", ""),
                   modelo_local=(ruta.parent / archivos.get("modelo", "../data/modelo_accidentes.joblib")).resolve(),
                   lugares=(ruta.parent / archivos.get("lugares", "../data/lugares_ancash.csv")).resolve(),
                   **opciones)

    def fecha_llenado(self, ahora: datetime) -> str | None:
        local = ahora.astimezone(LIMA)
        if (self.fecha_exportacion_autorizada == local.date()
                and self.hora_llenado is not None and local.weekday() in self.dias_llenado
                and local.time() >= self.hora_llenado):
            return local.date().isoformat()
        return None

    def comprobar_conexion(self) -> None:
        if not (self.feeds or self.bundles or self.api_url):
            raise ValueError("Configura al menos un feed o paquete de RSS.app")
        credenciales = [] if self.modelo == "local" else ["OPENAI_API_KEY"]
        if self.api_url:
            credenciales.append("ALERTAS_API_TOKEN")
        if self.bundles:
            credenciales.extend(("RSS_API_KEY", "RSS_API_SECRET"))
        faltan = [variable for variable in credenciales if not os.getenv(variable)]
        if faltan:
            raise ValueError("Variables de entorno ausentes: " + ", ".join(faltan))
