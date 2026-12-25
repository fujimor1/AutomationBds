import json
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from incidentes_rss.aplicacion.puertos import ErrorTemporal
from incidentes_rss.dominio.deduplicacion import Coincidencia, comparar
from incidentes_rss.dominio.incidente import Incidente, Motivo, Ubicacion, pistas_de
from incidentes_rss.infraestructura.geografia import Candidato, CatalogoReferencias
from incidentes_rss.infraestructura.osm import ClienteOSM
from incidentes_rss.infraestructura.selector_openai import SelectorOpenAI
from incidentes_rss.infraestructura.texto_geografico import nombre_compatible, variantes_nombre

MODULO = "incidentes_rss.infraestructura.geografia"
YANAC = Ubicacion("021999", "Ancash", "Corongo", "Distrito de Prueba")
CABECERA = "tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n"


def punto(lat, lon, nombre="punto"):
    return Candidato(lat, lon, "prueba", nombre)


class TextoTests(unittest.TestCase):
    def test_variantes_quitan_relaciones_y_palabras_de_poblado(self):
        self.assertEqual(variantes_nombre("sector de Yanac")[-1], "Yanac")
        self.assertEqual(variantes_nombre("al sur del peaje de Pachacoto")[-1], "Pachacoto")
        self.assertEqual(variantes_nombre("Sector La Yesería, tramo Pomachaca")[-1], "La Yesería")
        self.assertEqual(variantes_nombre("parque Las Américas"), ["parque Las Américas"])
        self.assertEqual(variantes_nombre("sector de Yanac", {"yanac"}), ["sector de Yanac"])

    def test_compatibilidad_exige_nombre_y_tipo(self):
        self.assertTrue(nombre_compatible("av. Raimondi", "Avenida Antonio Raimondi"))
        self.assertFalse(nombre_compatible("parque Las Américas", "Avenida Las Américas"))
        self.assertFalse(nombre_compatible("puente Santa", "Puente Pardo"))


class BusquedaTests(unittest.TestCase):
    def setUp(self):
        carpeta = TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = Path(carpeta.name)

    def catalogo(self, filas="", **opciones):
        ruta = self.carpeta / "referencias.csv"
        ruta.write_text(CABECERA + filas, encoding="utf-8")
        return CatalogoReferencias(ruta, **opciones)

    def test_nombre_simplificado_se_usa_si_el_completo_no_aparece(self):
        geo = self.catalogo(consultar_ign=True)
        consultas = []

        def ign(ubicacion, nombre):
            consultas.append(nombre)
            return [punto(-8.6, -77.8)] if nombre == "Pachacoto" else []

        with patch.object(geo, "_candidatos_ign", side_effect=ign):
            hallado = geo.buscar(YANAC, {"lugar": "peaje de Pachacoto", "precision_geografica": "puntual"})
        self.assertEqual(consultas, ["peaje de Pachacoto", "Pachacoto"])
        self.assertEqual(hallado.precision, "referencia")

    def test_homonimos_se_descartan_por_distrito_antes_de_exigir_unicidad(self):
        geo = self.catalogo()
        respuesta = [{"attributes": {"DEPARTAMENTO": "ANCASH", "RefName": "Yanac"},
                      "geometry": {"y": lat, "x": -77.8}} for lat in (-8.6, -9.9)]
        with patch(f"{MODULO}.consultar_mapa", return_value=respuesta), \
                patch.object(geo, "_coincide_ubigeo", side_effect=lambda lat, *_: lat == -8.6):
            candidatos = geo._buscar_ign(YANAC, "Yanac", (-78, -10, -77, -8))
        self.assertEqual([c.latitud for c in candidatos], [-8.6])

    def test_selector_resuelve_ambiguedad_y_puede_abstenerse(self):
        selector = Mock()
        geo = self.catalogo(selector=selector)
        opciones = [punto(-8.6, -77.8, "uno"), punto(-8.9, -77.8, "dos")]
        selector.elegir.return_value = 1
        self.assertEqual(geo._elegir(YANAC, "Yanac", "contexto", opciones).latitud, -8.9)
        selector.elegir.return_value = None
        self.assertIsNone(geo._elegir(YANAC, "Yanac", "contexto", opciones))
        self.assertIsNone(self.catalogo()._elegir(YANAC, "Yanac", "contexto", opciones))

    def test_interseccion_requiere_un_solo_grupo_de_nodos(self):
        osm = Mock()
        geo = self.catalogo(osm=osm)
        pistas = {"via": "avenida Marginal", "cruce": "Inca Roca"}
        nodo = {"type": "node", "id": 1, "lat": -8.6, "lon": -77.8}
        with patch.object(geo, "_extension", return_value=(-78, -9, -77, -8)), \
                patch.object(geo, "_coincide_ubigeo", return_value=True):
            osm.cruce.return_value = [nodo, {**nodo, "id": 2, "lat": -8.6004}]
            self.assertEqual(geo._interseccion(YANAC, pistas).precision, "referencia")
            osm.cruce.return_value = [nodo, {**nodo, "id": 3, "lat": -8.7}]
            self.assertIsNone(geo._interseccion(YANAC, pistas))

    def test_kilometro_intermedio_se_interpola_entre_hitos_cercanos(self):
        geo = self.catalogo("ruta,PE-1N,021999,-9.0,-78.0,hitos,300\n"
                            "ruta,PE-1N,021999,-9.2,-78.2,hitos,302\n"
                            "ruta,PE-1N,021999,-9.9,-78.9,hitos,350\n")
        hallado = geo.buscar(YANAC, {"ruta": "PE 1N", "kilometro": "301"})
        self.assertAlmostEqual(hallado.latitud, -9.1)
        self.assertEqual(hallado.precision, "referencia")
        self.assertIsNone(geo.buscar(YANAC, {"ruta": "PE 1N", "kilometro": "320"}))

    def test_postes_cargados_reconocen_panamericana_norte(self):
        geo = CatalogoReferencias(Path(__file__).resolve().parents[1] / "data/referencias.csv")
        culebras = Ubicacion("021103", "Ancash", "Huarmey", "Culebras")
        for pistas in ({"ruta": "Panamericana Norte", "kilometro": "317"},
                       {"ruta_km": "kilómetro 317 de la Panamericana Norte"}):
            hallado = geo.buscar(culebras, {**pistas, "precision_geografica": "puntual"})
            self.assertEqual((hallado.latitud, hallado.precision), (-9.900220661, "referencia"))
        self.assertIsNone(geo._kilometro(culebras, {"ruta": "PE-1NB", "kilometro": "317"}, True))
        self.assertIsNone(geo._kilometro(culebras, {"ruta_km": "km 317 de la PE-1NB"}, True))

    def test_interpola_junto_al_limite_distrital(self):
        geo = self.catalogo("ruta,PE-1N,021998,-9.0,-78.0,hitos,300\n"
                            "ruta,PE-1N,021999,-9.2,-78.2,hitos,301\n")
        self.assertIsNotNone(geo._kilometro(YANAC, {"ruta": "PE-1N", "kilometro": "300.5"}, True))

    def test_fallo_administrativo_no_queda_en_cache(self):
        geo = self.catalogo(consultar_ign=True)
        bueno = Mock()
        with patch.object(geo, "_centro_administrativo", side_effect=[ErrorTemporal("red"), bueno]):
            self.assertIsNone(geo.respaldo_administrativo(YANAC))
            self.assertIs(geo.respaldo_administrativo(YANAC), bueno)


class PistasTests(unittest.TestCase):
    def test_los_reintentos_conservan_todas_las_pistas(self):
        detalles = {"lugar": "x", "ruta": "PE-1N", "kilometro": "317", "via": "avenida Uno",
                    "contexto_ubicacion": "cita", "precision_lugar": "puntual"}
        pistas = pistas_de(detalles, "Titular")
        self.assertEqual((pistas["ruta"], pistas["kilometro"], pistas["via"]), ("PE-1N", "317", "avenida Uno"))
        self.assertEqual(pistas["precision_geografica"], "puntual")
        self.assertEqual(pistas["contexto"], "Titular\ncita")

    def test_pistas_compartidas_no_marcan_duplicados(self):
        a, b = (Incidente(i, Motivo.ACCIDENTE, date(2026, 11, 20), Ubicacion(codigo, "Ancash"),
                          titulo, "", {"centro_poblado": "Centro"})
                for i, codigo, titulo in (("a", "02", "Choque uno"), ("b", "0201", "Vuelco dos")))
        self.assertEqual(comparar(a, b), Coincidencia.DISTINTO)


class ServiciosTests(unittest.TestCase):
    def test_osm_usa_cache_y_respeta_el_intervalo(self):
        with TemporaryDirectory() as carpeta:
            abrir = Mock(side_effect=lambda *a, **k: BytesIO(b"[]"))
            dormir = Mock()
            osm = ClienteOSM(Path(carpeta) / "c.sqlite3", "https://n.example", "https://o.example",
                             15, abrir, dormir, reloj=lambda: 1000.0)
            for nombre in ("uno", "uno", "dos"):
                osm.buscar(nombre, (-78, -9, -77, -8))
            self.assertEqual(abrir.call_count, 2)
            dormir.assert_called_once_with(15)

    def test_selector_solo_devuelve_indices_validos(self):
        with patch("incidentes_rss.infraestructura.selector_openai.leer_json") as api:
            for indice, esperado in ((1, 1), (-1, None), (9, None)):
                api.return_value = {"output": [{"content": [
                    {"type": "output_text", "text": json.dumps({"indice": indice})}]}]}
                self.assertEqual(SelectorOpenAI("k", "m", "low").elegir("c", "l", "j", ["a", "b"]), esperado)


if __name__ == "__main__":
    unittest.main()
