"""Consultas a OpenStreetMap con caché local y un intervalo mínimo entre peticiones.

Política del servidor público: https://operations.osmfoundation.org/policies/nominatim/
Datos © colaboradores de OpenStreetMap, licencia ODbL.
"""
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..aplicacion.puertos import ErrorTemporal
from .texto_geografico import nucleo

AGENTE = "IncidentesRSS/0.1"
VIGENCIA = 30 * 24 * 3600
_ACENTOS = {"a": "(a|á|A|Á)", "e": "(e|é|E|É)", "i": "(i|í|I|Í)", "o": "(o|ó|O|Ó)",
            "u": "(u|ú|ü|U|Ú|Ü)", "n": "(n|ñ|N|Ñ)"}


def patron_via(nombre: str) -> str:
    return ".*".join("".join(_ACENTOS.get(letra, letra) for letra in palabra) for palabra in nucleo(nombre))


class ClienteOSM:
    def __init__(self, cache: Path, url_nominatim: str, url_overpass: str,
                 intervalo: float = 15.0, abrir=urlopen, dormir=time.sleep, reloj=time.time):
        self.cache = cache
        self.url_nominatim = url_nominatim
        self.url_overpass = url_overpass
        self.intervalo = intervalo
        self.abrir, self.dormir, self.reloj = abrir, dormir, reloj

    def _conectar(self):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.cache, timeout=30)
        db.execute("CREATE TABLE IF NOT EXISTS respuestas(clave TEXT PRIMARY KEY, momento REAL, datos TEXT)")
        return db

    def _pedir(self, url: str, cuerpo: bytes | None = None):
        clave = url + (cuerpo or b"").decode()
        with closing(self._conectar()) as db:
            fila = db.execute("SELECT momento, datos FROM respuestas WHERE clave=?", (clave,)).fetchone()
            if fila and self.reloj() - fila[0] < VIGENCIA:
                return json.loads(fila[1])
            ultima = db.execute("SELECT momento FROM respuestas WHERE clave='ultima'").fetchone()
            if ultima and (espera := self.intervalo - (self.reloj() - ultima[0])) > 0:
                self.dormir(min(espera, self.intervalo))
            with db:
                db.execute("INSERT OR REPLACE INTO respuestas VALUES ('ultima', ?, '')", (self.reloj(),))
            # Un solo intento: repetir enseguida incumpliría el límite del servicio.
            try:
                peticion = Request(url, data=cuerpo, headers={"User-Agent": AGENTE})
                with self.abrir(peticion, timeout=40) as respuesta:
                    datos = json.loads(respuesta.read(4_000_000))
            except (URLError, TimeoutError, ConnectionError, ValueError) as error:
                raise ErrorTemporal(f"OpenStreetMap no respondió: {error}") from None
            if isinstance(datos, dict) and "remark" in datos:
                raise ErrorTemporal("Overpass no completó la consulta")
            with db:
                db.execute("INSERT OR REPLACE INTO respuestas VALUES (?,?,?)",
                           (clave, self.reloj(), json.dumps(datos, ensure_ascii=False)))
            return datos

    def buscar(self, nombre: str, extension: tuple[float, float, float, float]) -> list[dict]:
        oeste, sur, este, norte = extension
        parametros = {"q": nombre, "format": "jsonv2", "countrycodes": "pe", "limit": 10,
                      "viewbox": f"{oeste},{norte},{este},{sur}", "bounded": 1}
        datos = self._pedir(f"{self.url_nominatim}?{urlencode(parametros)}")
        if not isinstance(datos, list):
            raise ErrorTemporal("Nominatim devolvió una respuesta inesperada")
        return datos

    def cruce(self, via: str, otra: str, extension: tuple[float, float, float, float]) -> list[dict]:
        """Nodos compartidos por dos calles dentro del recuadro."""
        a, b = patron_via(via), patron_via(otra)
        if not a or not b:
            return []
        oeste, sur, este, norte = extension
        caja = f"{sur},{oeste},{norte},{este}"
        consulta = (f'[out:json][timeout:25];way["highway"]["name"~"{a}",i]({caja})->.a;'
                    f'way["highway"]["name"~"{b}",i]({caja})->.b;node(w.a)(w.b);out;')
        datos = self._pedir(self.url_overpass, urlencode({"data": consulta}).encode())
        return datos.get("elements", []) if isinstance(datos, dict) else []
