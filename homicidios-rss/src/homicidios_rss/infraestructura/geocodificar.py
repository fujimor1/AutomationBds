"""Coordenadas en cascada: 1) lugar exacto en OpenStreetMap (con caché y 1,5 s entre consultas); 2) centro del distrito según la BD."""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "homicidios-rss/0.1 (uso interno, consultas puntuales)"


class Geocodificador:
    def __init__(self, cache: Path, centros: dict, en_linea=True):
        self.cache_ruta, self.centros, self.en_linea = Path(cache), centros, en_linea
        self.cache = json.loads(self.cache_ruta.read_text(encoding="utf-8")) if self.cache_ruta.exists() else {}
        self.ultimo = 0.0

    def _osm(self, consulta):
        if consulta in self.cache:
            return self.cache[consulta]
        if not self.en_linea:
            return None
        espera = 1.5 - (time.time() - self.ultimo)
        if espera > 0:
            time.sleep(espera)
        res = None
        try:
            url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
                {"q": consulta, "format": "jsonv2", "limit": 1, "countrycodes": "pe"})
            datos = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25))
            if datos:
                res = [float(datos[0]["lat"]), float(datos[0]["lon"])]
        except Exception:
            return None            # fallo de red: no se guarda para reintentar luego
        self.ultimo = time.time()
        self.cache[consulta] = res
        self.cache_ruta.parent.mkdir(parents=True, exist_ok=True)
        self.cache_ruta.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        return res

    def buscar(self, lugar, distrito, provincia):
        """(lat, lon, precision) con precision 'lugar', 'distrito' o ''."""
        if lugar and lugar != "Desconocido" and distrito != "Desconocido":
            r = self._osm(f"{lugar}, {distrito}, {provincia}, Áncash, Perú")
            if r:
                return r[0], r[1], "lugar"
        c = self.centros.get((distrito, provincia))
        if c:
            return c[0], c[1], "distrito"
        return None, None, ""
