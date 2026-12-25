import json
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, time, timezone
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

from incidentes_rss.__main__ import buscar_fuentes_pendientes, consultar_en_ventana, main
from incidentes_rss.aplicacion.cargar_hallazgos import cargar_hallazgos
from incidentes_rss.aplicacion.ejecutar_ciclo import ejecutar_ciclo, sincronizar
from incidentes_rss.aplicacion.procesar_publicacion import ProcesarPublicacion
from incidentes_rss.aplicacion.puertos import ErrorTemporal, RespuestaInvalida
from incidentes_rss.aplicacion.revision_manual import RevisarIncidente, datos_revision, sugerir_correccion
from incidentes_rss.infraestructura.agente_revision_openai import AgenteRevisionOpenAI
from incidentes_rss.dominio.incidente import Publicacion
from incidentes_rss.dominio.ventana_busqueda import VentanaBusqueda
from incidentes_rss.infraestructura.busqueda_noticias import BuscadorNoticias
from incidentes_rss.infraestructura.clasificador_openai import PROPIEDADES, validar_respuesta
from incidentes_rss.infraestructura.configuracion import Configuracion
from incidentes_rss.infraestructura.exportador_excel import ExportadorExcel, Libro
from incidentes_rss.infraestructura.geografia import CatalogoReferencias, CatalogoUbigeo
from incidentes_rss.infraestructura.repositorio_sqlite import (
    EjecucionActiva, RepositorioSQLite, ejecucion_exclusiva,
)
from incidentes_rss.infraestructura.rss_app import PaginaOriginal, desde_xml, enlace_canonico

PROYECTO = Path(__file__).resolve().parents[1]
LIBRO_REAL = PROYECTO.parents[1] / "bds" / "BD_Incidentes.xlsx"


class ClasificadorSimulado:
    def __init__(self):
        self.llamadas = 0

    def clasificar(self, publicacion):
        self.llamadas += 1
        return {
            **dict.fromkeys(PROPIEDADES, ""),
            "decision": "incluir",
            "motivo": "ACCIDENTE VEHICULAR",
            "fecha_hecho": "2026-11-19",
            "departamento": "Ancash",
            "provincia": "Huari",
            "distrito": "San Marcos",
            "lugar": "Puente de Prueba",
            "placa": "ABC-123",
            "precision_geografica": "puntual",
            "etapa": "ocurrido",
            "evidencia_hecho": "volcó la camioneta ABC-123",
            "evidencia_ubicacion": "Puente de Prueba en San Marcos",
            "evidencia_fecha": "Hoy",
            "titulo": "Vuelco de camioneta en San Marcos",
        }


class FlujoTests(unittest.TestCase):
    def setUp(self):
        self.catalogo = CatalogoUbigeo(PROYECTO / "data/ubigeo.csv")
        self.fuentes = [
            Publicacion(f"https://{medio}.example/accidente", "Incidente vial",
                        "Hoy volcó la camioneta ABC-123 en el Puente de Prueba en San Marcos",
                        "2026-11-19", medio)
            for medio in ("uno", "dos")
        ]

    def aprobar(self, repositorio):
        caso, = repositorio.bandeja_revision()
        revision = RevisarIncidente(repositorio, self.catalogo, ("02",))
        return revision.guardar(caso["id"], caso["version_revision"], "aprobar", "Operador de prueba", {})

    def test_captura_independiente_conserva_noticias_mientras_se_procesa(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            base = Path(carpeta) / "incidentes.sqlite3"
            primera, segunda = self.fuentes
            inicio = "2026-11-27T12:00:00+00:00"
            with ejecucion_exclusiva(base), closing(sqlite3.connect(base)) as db:
                repositorio = RepositorioSQLite(db)
                with closing(sqlite3.connect(base)) as otra_conexion:
                    captura = RepositorioSQLite(otra_conexion, inicializar=False)
                    captura.guardar_captura_rss([primera], inicio)
                    captura.guardar_captura_rss([segunda], "2026-11-27T12:03:00+00:00")
                self.assertEqual(repositorio.incorporar_capturas_rss(), 2)
                self.assertEqual(repositorio.incorporar_capturas_rss(), 0)
                self.assertEqual([p for p, _ in repositorio.pendientes()], [primera, segunda])
                self.assertEqual(db.execute(
                    "SELECT capturado_en FROM publicaciones WHERE enlace=?", (primera.enlace,),
                ).fetchone()[0], inicio)

    def test_hallazgo_multifuente_espera_confirmacion_de_fecha_y_no_duplica(self):
        hallazgo = {
            "titulo": "Choque en el Puente de Prueba", "departamento": "Áncash", "provincia": "Huari",
            "distrito": "San Marcos", "lugar": "Puente de Prueba",
            "fuentes": [
                {"enlace": fuente.enlace, "titulo": fuente.titulo, "descripcion": fuente.descripcion,
                 "fecha_publicacion": fuente.fecha_publicacion, "fuente": fuente.fuente}
                for fuente in self.fuentes
            ],
        }
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            repo.recibir(self.fuentes[:1])
            repo.finalizar(self.fuentes[0].enlace, "revision", "Fecha del hecho sin confirmar", {})
            resultado, = cargar_hallazgos([hallazgo], repo, self.catalogo, ("02",))
            repetido, = cargar_hallazgos([hallazgo], repo, self.catalogo, ("02",))
            self.assertTrue(resultado["nuevo"])
            self.assertFalse(repetido["nuevo"])
            self.assertEqual(resultado["id"], repetido["id"])
            fila, = repo.bandeja_revision()
            self.assertEqual(fila["fuentes"], 2)
            caso = datos_revision(repo.caso_revision(fila["id"]))
            self.assertIsNone(caso["valores"]["fecha"])
            self.assertEqual(caso["fecha_publicacion_provisional"], "2026-11-19")
            revision = RevisarIncidente(repo, self.catalogo, ("02",))
            with self.assertRaisesRegex(ValueError, "Quedan campos por resolver: fecha"):
                revision.guardar(fila["id"], caso["version"], "aprobar", "Operador de prueba", {})
            self.assertFalse(repo.por_exportar())
            correccion = {"fecha": {"motivo": "Fecha del hecho indicada por la fuente", "valor": "2026-11-18"}}
            version = revision.guardar(fila["id"], caso["version"], "corregir", "Operador de prueba", correccion)
            self.assertFalse(repo.por_exportar())
            revision.guardar(fila["id"], version, "aprobar", "Operador de prueba", {})
            exportable, = repo.por_exportar()
            self.assertEqual(exportable["fecha"], "2026-11-18")

    def test_rss_mantiene_en_correccion_hasta_encontrar_la_fecha_del_hecho(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            datos = ClasificadorSimulado().clasificar(self.fuentes[0])
            datos.update(fecha_hecho="", evidencia_fecha="")
            clasificador = Mock()
            clasificador.clasificar.return_value = datos
            flujo = ProcesarPublicacion(clasificador, self.catalogo, Mock(buscar=Mock(return_value=None)),
                                        repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, flujo, [lambda: self.fuentes]))
            fila, = repo.bandeja_revision()
            self.assertEqual(fila["fuentes"], 2)
            self.assertEqual(fila["estado_revision"], "requiere_correccion")
            self.assertEqual(repo.resumen_bandeja(), {"requiere_correccion": 1})
            self.assertEqual(repo.listar_bandeja("requiere_correccion", "", 1, 15)[1], 1)
            self.assertEqual(repo.caso_revision(fila["id"])["campos_pendientes"], ["fecha"])
            self.assertEqual(repo.cantidad_noticias_por_aclarar(), 0)
            self.assertFalse(repo.por_exportar())

            fuente = self.fuentes[0]
            actualizada = replace(fuente, descripcion=fuente.descripcion + ". Tránsito restablecido.")
            self.assertTrue(ejecutar_ciclo(repo, flujo, [lambda: [actualizada]]))
            self.assertEqual(repo.caso_revision(fila["id"])["estado"], "requiere_correccion")

            clasificador.clasificar.return_value = ClasificadorSimulado().clasificar(fuente)
            corroborada = replace(actualizada, descripcion=actualizada.descripcion + " Ocurrió el 19 de noviembre.")
            self.assertTrue(ejecutar_ciclo(repo, flujo, [lambda: [corroborada]]))
            caso = repo.caso_revision(fila["id"])
            self.assertEqual(caso["estado"], "pendiente")
            self.assertEqual(caso["campos_pendientes"], [])

    def test_limpieza_conserva_exportados_y_no_recupera_las_fuentes_retiradas(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            flujo = ProcesarPublicacion(ClasificadorSimulado(), self.catalogo, Mock(buscar=Mock(return_value=None)),
                                        repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, flujo, [lambda: self.fuentes[:1]]))
            publicado, = repo.bandeja_revision()
            repo.confirmar_exportacion([publicado["id"]])
            hallazgos = [{
                "titulo": "Otro accidente", "departamento": "Áncash", "provincia": "Huari", "distrito": "San Marcos",
                "fuentes": [{"enlace": self.fuentes[1].enlace, "titulo": "Otro accidente", "descripcion": "",
                             "fecha_publicacion": "2026-11-20", "fuente": "Prueba"}],
            }]
            cargar_hallazgos(hallazgos, repo, self.catalogo, ("02",))
            suelta = replace(self.fuentes[1], enlace="https://prueba.example/suelta")
            repo.recibir([suelta])
            self.assertEqual(repo.limpiar_recopilacion(), (1, 2))
            self.assertTrue(repo.caso_revision(publicado["id"])["exportado"])
            self.assertFalse(repo.bandeja_revision())
            nueva = replace(suelta, enlace="https://prueba.example/nueva")
            repo.recibir([suelta, self.fuentes[1], nueva])
            self.assertEqual([fuente.enlace for fuente, _ in repo.pendientes()], [nueva.enlace])
            self.assertFalse(repo.necesita_fuente_seguimiento(suelta.enlace, publicado["id"]))

    def test_revision_por_campo_habilita_exportacion_y_alimenta_agente(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            revision = RevisarIncidente(repo, self.catalogo, ("02",))
            clasificador = ClasificadorSimulado()
            app = ProcesarPublicacion(clasificador, self.catalogo, Mock(buscar=Mock(return_value=None)),
                                       repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes]))
            entrada, = repo.bandeja_revision()
            identificador = entrada["id"]
            version = entrada["version_revision"]
            self.assertEqual(entrada["fuentes"], 2)
            self.assertFalse(repo.por_exportar())
            reportado = {"lugar": {"motivo": "Se confundió el tramo"}}
            version = revision.guardar(identificador, version, "corregir", "Ana", reportado)
            self.assertEqual(repo.caso_revision(identificador)["campos_pendientes"], ["lugar"])
            with self.assertRaisesRegex(ValueError, "campos por resolver"):
                revision.guardar(identificador, version, "aprobar", "Ana", {})
            self.assertFalse(repo.ejemplos_revision("lugar"))

            caso = datos_revision(repo.caso_revision(identificador)) | {"campo": "lugar"}
            respuesta = {"estado": "correccion", "valor_sugerido": "Puente de Prueba en San Marcos",
                         "motivo": "Identificar el lugar completo", "enlace": self.fuentes[0].enlace,
                         "evidencia": "Puente de Prueba en San Marcos"}
            agente = AgenteRevisionOpenAI("prueba", "modelo", "medium", ())
            with patch("incidentes_rss.infraestructura.agente_revision_openai.leer_json") as consultar:
                consultar.return_value = {"output": [{"content": [
                    {"type": "output_text", "text": json.dumps(respuesta)},
                ]}]}
                propuesta = sugerir_correccion(agente, caso, "lugar", [])
                repo.guardar_sugerencia(propuesta)
                self.assertEqual(repo.caso_revision(identificador)["sugerencias"]["lugar"], propuesta)
                respuesta["evidencia"] = "Una cita inventada"
                consultar.return_value["output"][0]["content"][0]["text"] = json.dumps(respuesta)
                with self.assertRaisesRegex(RespuestaInvalida, "cita"):
                    sugerir_correccion(agente, caso, "lugar", [])

            campos = {"lugar": {"motivo": "Se confundió el tramo", "valor": propuesta["valor_sugerido"],
                                 "enlace": propuesta["enlace"], "evidencia": propuesta["evidencia"]}}
            revision.guardar(identificador, version, "aprobar", "Ana", campos)
            with self.assertRaisesRegex(ValueError, "ya cambió"):
                revision.guardar(identificador, version, "aprobar", "Otra persona", {})
            exportable, = repo.por_exportar()
            self.assertEqual(exportable["id"], identificador)
            ejemplo, = repo.ejemplos_revision("lugar")
            self.assertEqual(ejemplo["cambio"]["anterior"], "Puente de Prueba")
            self.assertEqual(ejemplo["cambio"]["sugerencia"], propuesta)
            simulado = Mock()
            simulado.sugerir.return_value = {"estado": "sin_evidencia"}
            sugerir_correccion(simulado, caso, "lugar", [ejemplo])
            self.assertEqual(simulado.sugerir.call_args.args[0]["ejemplos_confirmados"], [])
            sugerir_correccion(simulado, {**caso, "incidente": "otro"}, "lugar", [ejemplo])
            self.assertEqual(simulado.sugerir.call_args.args[0]["ejemplos_confirmados"], [ejemplo])

            db.execute("UPDATE incidentes SET titulo=? WHERE id=?", ("Versión enriquecida", identificador))
            db.commit()
            self.assertFalse(repo.por_exportar())
            self.assertEqual(repo.caso_revision(identificador)["estado"], "pendiente")

    @unittest.skipUnless(LIBRO_REAL.exists(), "Requiere la plantilla de la oficina")
    def test_reanuda_exportacion_sin_duplicar_y_conserva_planillas(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta, closing(sqlite3.connect(":memory:")) as db:
            excel_prueba = Path(carpeta) / LIBRO_REAL.name
            # Excel puede tener abierto el libro original. Se abre la copia de prueba.
            copyfile(LIBRO_REAL, excel_prueba)
            with ZipFile(excel_prueba) as zip_:
                libro = Libro(zip_, "INCIDENTES", "Tabla1")
                fila_original = libro.final
                partes = {ruta: zip_.read(ruta) for ruta in zip_.namelist()
                          if "/charts" in ruta or "webextensions" in ruta or "customXml" in ruta}
            csv = Path(carpeta) / "puntos.csv"
            csv.write_text("tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n"
                           "lugar,Puente de Prueba,021014,-9.61,-77.01,prueba,\n", encoding="utf-8")
            geo = CatalogoReferencias(csv)
            repo = RepositorioSQLite(db)
            modelo = ClasificadorSimulado()
            app = ProcesarPublicacion(modelo, self.catalogo, geo, repo, PaginaOriginal(()), ("02",))
            excel = ExportadorExcel(excel_prueba, "INCIDENTES", "Tabla1")
            bloqueo = excel_prueba.with_name("~$" + excel_prueba.name)
            bloqueo.touch()
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes], excel.guardar))
            self.assertEqual(modelo.llamadas, 2)
            self.assertFalse(repo.por_exportar())
            self.aprobar(repo)
            self.assertEqual(len(repo.por_exportar()), 1)
            self.assertFalse(sincronizar(repo, excel.guardar))
            self.assertEqual(db.execute("SELECT count(*) FROM publicaciones WHERE incidente_id IS NOT NULL")
                             .fetchone()[0], 2)
            bloqueo.unlink()
            pendientes = repo.por_exportar()
            excel.guardar(pendientes)
            self.assertTrue(sincronizar(repo, excel.guardar))
            self.assertFalse(repo.por_exportar())
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes], excel.guardar))
            self.assertEqual(modelo.llamadas, 2)
            with ZipFile(excel_prueba) as zip_:
                self.assertIsNone(zip_.testzip())
                self.assertEqual(partes, {ruta: zip_.read(ruta) for ruta in partes})
                libro = Libro(zip_, "INCIDENTES", "Tabla1")
                self.assertEqual(libro.final, fila_original + 1)
                filas = [fila for fila in libro.datos if int(fila.get("r")) == libro.final]
                self.assertEqual(libro.valor(filas[0][6]), "-9.61")
                self.assertEqual(libro.valor(filas[0][9]), "1")

    @unittest.skipUnless(LIBRO_REAL.exists(), "Requiere la plantilla de la oficina")
    def test_segunda_fuente_completa_pendiente_y_tercera_respeta_fila_subida(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta, closing(sqlite3.connect(":memory:")) as db:
            ruta = Path(carpeta) / LIBRO_REAL.name
            copyfile(LIBRO_REAL, ruta)
            excel = ExportadorExcel(ruta, "INCIDENTES", "Tabla1")
            repo = RepositorioSQLite(db)
            csv = Path(carpeta) / "puntos.csv"
            csv.write_text("tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n", encoding="utf-8")
            app = ProcesarPublicacion(ClasificadorSimulado(), self.catalogo, CatalogoReferencias(csv),
                                       repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes[:1]]))
            self.assertEqual(repo.estados_incidentes(), {"Pendiente de subir": 1, "Subido": 0})
            with ZipFile(ruta) as zip_:
                numero = Libro(zip_, "INCIDENTES", "Tabla1").final
            with csv.open("a", encoding="utf-8") as archivo:
                archivo.write("lugar,Puente de Prueba,021014,-9.61,-77.01,prueba,\n")
            app.geocodificador = CatalogoReferencias(csv)
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes[1:]]))
            self.assertEqual(repo.sin_exportar()[0]["latitud"], -9.61)
            self.aprobar(repo)
            self.assertTrue(sincronizar(repo, excel.guardar))
            self.assertEqual(repo.estados_incidentes(), {"Pendiente de subir": 0, "Subido": 1})
            tercera = replace(self.fuentes[0], enlace="https://tres.example/accidente")
            libro_exportado = ruta.read_bytes()
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [tercera]], excel.guardar))
            self.assertEqual(ruta.read_bytes(), libro_exportado)
            with ZipFile(ruta) as zip_:
                libro = Libro(zip_, "INCIDENTES", "Tabla1")
                self.assertEqual(libro.final, numero + 1)
                fila = next(f for f in libro.datos if int(f.get("r")) == libro.final)
                self.assertEqual(libro.valor(fila[6]), "-9.61")

    def test_homicidio_enriquecido_por_un_enlace_actualizado_y_revisa_discrepancia(self):
        base = Publicacion("https://uno.example/casma", "Homicidio en Casma",
                           "Hoy mataron a Juan Perez en Casma", "2026-11-19", "Uno")
        modelo = ClasificadorSimulado()

        def clasificar(publicacion):
            modelo.llamadas += 1
            lugar = next((l for l in ("avenida Primera", "avenida Segunda") if l in publicacion.texto), "")
            return {
                **dict.fromkeys(PROPIEDADES, ""), "decision": "incluir", "motivo": "HOMICIDIO",
                "titulo": "Homicidio en Casma", "fecha_hecho": "2026-11-19", "etapa": "ocurrido",
                "departamento": "Ancash", "provincia": "Casma",
                "distrito": "Casma" if lugar else "", "lugar": lugar or "Casma", "persona": "Juan Perez",
                "precision_geografica": "puntual" if lugar else "administrativa",
                "evidencia_hecho": "mataron a Juan Perez", "evidencia_ubicacion": "en Casma",
                "evidencia_fecha": "Hoy",
            }

        modelo.clasificar = clasificar
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            geo = CatalogoReferencias(PROYECTO / "data/referencias.csv")
            app = ProcesarPublicacion(modelo, self.catalogo, geo, repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [base]]))
            anterior = repo.incidente_vinculado(base.enlace)
            self.assertNotIn("lugar", anterior.detalles)

            repo.actualizar_original(base.enlace, base.descripcion + ", en la avenida Primera")
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [base]]))
            actualizado = repo.incidente_vinculado(base.enlace)
            self.assertEqual(actualizado.id, anterior.id)
            self.assertEqual(actualizado.detalles["lugar"], "avenida Primera")
            self.assertEqual(actualizado.ubicacion.distrito, "Casma")
            repo.actualizar_original(base.enlace, base.descripcion + ", en la avenida Primera")
            self.assertFalse(repo.pendientes())

            otra = replace(base, enlace="https://dos.example/casma",
                           descripcion=base.descripcion + ", en la avenida Segunda")
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [otra]]))
            self.assertEqual(len(repo.sin_exportar()), 1)
            self.assertNotIn("lugar", repo.incidente_vinculado(base.enlace).detalles)
            self.assertIn("discrepancia", repo.revision()[0]["motivo"])
            self.assertEqual(db.execute("SELECT count(*) FROM observaciones").fetchone()[0], 3)

            self.assertFalse(repo.bandeja_revision())
            revision = RevisarIncidente(repo, self.catalogo, ("02",))
            version = repo.caso_revision(anterior.id)["version"]
            with self.assertRaisesRegex(ValueError, "solo aprueba accidentes vehiculares"):
                revision.guardar(anterior.id, version, "aprobar", "Operador de prueba", {})
            repo.confirmar_exportacion([anterior.id])
            self.assertFalse(repo.fuentes_pendientes())
            llamadas = modelo.llamadas
            cambiado = replace(base, descripcion=base.descripcion + " Actualización después de exportar")
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [cambiado]]))
            self.assertEqual(modelo.llamadas, llamadas)

    def test_llenado_solo_en_dia_y_hora_de_lima(self):
        config = Configuracion.cargar(PROYECTO / "config/automatizacion.toml")
        config = replace(config, dias_llenado=frozenset({4}), hora_llenado=time(8, 30))
        self.assertIsNone(config.fecha_llenado(datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)))
        config = replace(config, fecha_exportacion_autorizada=date(2026, 11, 20))
        self.assertIsNone(config.fecha_llenado(datetime(2026, 11, 20, 13, 29, tzinfo=timezone.utc)))
        self.assertEqual(config.fecha_llenado(datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)),
                         "2026-11-20")
        self.assertIsNone(config.fecha_llenado(datetime(2026, 11, 21, 13, 30, tzinfo=timezone.utc)))
        self.assertIsNone(config.fecha_llenado(datetime(2026, 11, 27, 13, 30, tzinfo=timezone.utc)))

    def test_ventana_filtra_publicaciones_y_hechos_por_fecha_en_lima(self):
        ventana = VentanaBusqueda(date(2026, 11, 26), date(2026, 12, 3))
        anterior, inicio, final, posterior = (
            replace(self.fuentes[0], fecha_publicacion=fecha)
            for fecha in ("2026-11-26T04:59:00Z", "2026-11-26T05:00:00Z",
                          "2026-12-04T04:59:00Z", "2026-12-04T05:00:00Z")
        )
        self.assertEqual(list(consultar_en_ventana(lambda: (anterior, inicio, final, posterior), ventana)),
                         [inicio, final])
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            clasificador = ClasificadorSimulado()
            flujo = ProcesarPublicacion(clasificador, self.catalogo, Mock(), repo, PaginaOriginal(()),
                                        ("02",), ventana_busqueda=ventana)
            self.assertTrue(ejecutar_ciclo(repo, flujo, [lambda: [inicio]]))
            motivo, = db.execute("SELECT motivo FROM publicaciones").fetchone()
            self.assertEqual(motivo, "Accidente fuera de las fechas de búsqueda")
            self.assertFalse(repo.bandeja_revision())

    @unittest.skipUnless(LIBRO_REAL.exists(), "Requiere la plantilla de la oficina")
    def test_llenado_programado_reintenta_y_exporta_solo_una_vez_en_el_dia(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            directorio = Path(carpeta)
            ruta = directorio / LIBRO_REAL.name
            copyfile(LIBRO_REAL, ruta)
            configuracion = directorio / "automatizacion.toml"
            texto = (PROYECTO / "config/automatizacion.toml").read_text(encoding="utf-8")
            texto = texto.split("[llenado]")[0].replace("../data/incidentes.sqlite3", "prueba.sqlite3")
            texto = texto.replace("../../../bds/BD_Incidentes.xlsx", LIBRO_REAL.name)
            definicion = '[llenado]\ndias = ["viernes"]\nhora = "08:30"\n'
            configuracion.write_text(texto + definicion + 'fecha_autorizada = "2026-11-20"\n',
                                     encoding="utf-8")
            config = Configuracion.cargar(configuracion)
            with closing(sqlite3.connect(config.base)) as db:
                repo = RepositorioSQLite(db)
                app = ProcesarPublicacion(ClasificadorSimulado(), self.catalogo,
                                           CatalogoReferencias(config.referencias), repo,
                                           PaginaOriginal(()), ("02",))
                self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes[:1]]))
            bloqueo = ruta.with_name("~$" + ruta.name)
            bloqueo.touch()
            with patch("sys.argv", ["incidentes_rss", "--exportar-programado", "--config", str(configuracion)]), \
                    patch("incidentes_rss.__main__.datetime") as reloj:
                reloj.now.return_value = datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)
                self.assertEqual(main(), 0)
                with closing(sqlite3.connect(config.base)) as db:
                    repo = RepositorioSQLite(db)
                    self.assertIsNone(repo.estado("ultimo_llenado_programado"))
                    self.aprobar(repo)
                contenido_previo = ruta.read_bytes()
                sin_agenda = directorio / "sin_agenda.toml"
                sin_agenda.write_text(texto + '[llenado]\ndias = []\nhora = ""\n', encoding="utf-8")
                sin_autorizacion = directorio / "sin_autorizacion.toml"
                sin_autorizacion.write_text(texto + definicion, encoding="utf-8")
                for manual, momento in (
                    (sin_agenda, datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)),
                    (sin_autorizacion, datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)),
                    (configuracion, datetime(2026, 11, 20, 13, 29, tzinfo=timezone.utc)),
                    (configuracion, datetime(2026, 11, 21, 13, 30, tzinfo=timezone.utc)),
                ):
                    reloj.now.return_value = momento
                    with patch("sys.argv", ["incidentes_rss", "--solo-exportar", "--config", str(manual)]):
                        self.assertEqual(main(), 0)
                    with patch("sys.argv", ["incidentes_rss", "--exportar-programado", "--config", str(manual)]):
                        self.assertEqual(main(), 0)
                    self.assertEqual(ruta.read_bytes(), contenido_previo)
                reloj.now.return_value = datetime(2026, 11, 20, 13, 30, tzinfo=timezone.utc)
                self.assertEqual(main(), 2)
                bloqueo.unlink()
                self.assertEqual(main(), 0)
                with closing(sqlite3.connect(config.base)) as db:
                    repo = RepositorioSQLite(db)
                    self.assertEqual(repo.estados_incidentes(), {"Pendiente de subir": 0, "Subido": 1})
                    otra = replace(self.fuentes[0], enlace="https://otro.example/accidente",
                                   fecha_publicacion="2026-11-20",
                                   descripcion=self.fuentes[0].descripcion.replace("ABC-123", "XYZ-111"))
                    modelo = ClasificadorSimulado()

                    def clasificar(publicacion):
                        datos = ClasificadorSimulado().clasificar(publicacion)
                        return {**datos, "fecha_hecho": "2026-11-20", "placa": "XYZ-111",
                                "evidencia_hecho": "volcó la camioneta XYZ-111"}

                    modelo.clasificar = clasificar
                    app = ProcesarPublicacion(modelo, self.catalogo, CatalogoReferencias(config.referencias),
                                               repo, PaginaOriginal(()), ("02",))
                    self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [otra]]))
                    self.assertEqual(repo.estados_incidentes(), {"Pendiente de subir": 1, "Subido": 1})
                    self.aprobar(repo)
                with patch("sys.argv", ["incidentes_rss", "--solo-exportar", "--config", str(configuracion)]):
                    self.assertEqual(main(), 0)
            with closing(sqlite3.connect(config.base)) as db:
                self.assertEqual(RepositorioSQLite(db).estados_incidentes(),
                                 {"Pendiente de subir": 1, "Subido": 1})

    def test_error_temporal_conserva_publicacion(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db)
            modelo = ClasificadorSimulado()

            def falla(_):
                raise ErrorTemporal("Prueba de red")

            modelo.clasificar = falla
            app = ProcesarPublicacion(modelo, self.catalogo, None, repo, PaginaOriginal(()), ("02",))
            self.assertFalse(ejecutar_ciclo(repo, app, [lambda: self.fuentes[:1]], lambda _: []))
            fila = db.execute("SELECT estado, intentos FROM publicaciones").fetchone()
            self.assertEqual(tuple(fila), ("pendiente", 1))
            self.assertFalse(repo.pendientes())

    def test_rss_y_ubicaciones(self):
        rss = ('<rss><channel><item><title>Incidente</title>'
               '<description><![CDATA[<p>Vecinos tomaron el local</p>]]></description>'
               '<link>https://ejemplo.com/incidente?utm_source=rss</link></item></channel></rss>')
        publicacion, = desde_xml(rss.encode(), "RSS")
        self.assertEqual(publicacion.descripcion, "Vecinos tomaron el local")
        self.assertEqual(publicacion.enlace, "https://ejemplo.com/incidente")
        self.assertEqual(self.catalogo.resolver("Áncash", "Huari", "San Marcos").ubigeo, "021014")
        self.assertIn("v=123", enlace_canonico("https://m.facebook.com/watch?v=123&ref=app"))
        with self.assertRaises(ErrorTemporal):
            list(desde_xml(b"<html/>", "RSS"))
        with self.assertRaises(RespuestaInvalida):
            validar_respuesta({"output": [{"content": [{"type": "output_text", "text": "{}"}]}]})

    def test_kilometraje_distingue_tramo_de_punto_exacto(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            csv = Path(carpeta) / "puntos.csv"
            csv.write_text("tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n"
                           "ruta,PE-14,021014,-9.61,-77.01,prueba,42+500\n", encoding="utf-8")
            resolver = CatalogoReferencias(csv)
            ubicacion = self.catalogo.resolver("Áncash", "Huari", "San Marcos")
            pistas = {"ruta": "PE 14", "kilometro": "42.5", "precision_geografica": "tramo"}
            self.assertEqual(resolver.buscar(ubicacion, pistas).precision, "referencia")
            pistas["precision_geografica"] = "puntual"
            self.assertEqual(resolver.buscar(ubicacion, pistas).latitud, -9.61)
            self.assertEqual(resolver.buscar(ubicacion, pistas).precision, "exacta")

    def test_coordenadas_pasan_de_administrativas_a_referencia_y_punto_exacto(self):
        con_ubicacion = ClasificadorSimulado()
        datos = con_ubicacion.clasificar(self.fuentes[0])
        with TemporaryDirectory(dir=PROYECTO) as carpeta, closing(sqlite3.connect(":memory:")) as db:
            csv = Path(carpeta) / "referencias.csv"
            csv.write_text("tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n"
                           "administrativo,San Marcos,021014,-9.6,-77.01,prueba,\n"
                           "lugar,Parque de Prueba,021014,-9.61,-77.01,prueba,\n"
                           "lugar,Jirón de Prueba 123,021014,-9.62,-77.01,prueba,\n", encoding="utf-8")
            repo = RepositorioSQLite(db)
            modelo = ClasificadorSimulado()
            modelo.clasificar = lambda _: datos.copy()
            geo = CatalogoReferencias(csv)
            procesar = ProcesarPublicacion(modelo, self.catalogo, geo, repo, PaginaOriginal(()), ("02",))
            ubicacion = self.catalogo.resolver("Áncash", "Huari", "San Marcos")
            punto = geo.buscar(ubicacion, {"lugar": "Jirón sin verificar", "referencia": "Parque de Prueba",
                                          "precision_geografica": "puntual"})
            self.assertEqual((punto.latitud, punto.precision), (-9.61, "referencia"))
            casos = (
                ("uno", "", "administrativa", "administrativa", -9.6),
                ("dos", "Parque de Prueba", "tramo", "referencia", -9.61),
                ("tres", "Jirón de Prueba 123", "puntual", "exacta", -9.62),
            )
            for medio, lugar, precision_lugar, precision, latitud in casos:
                datos.update(lugar=lugar, precision_geografica=precision_lugar)
                texto = self.fuentes[0].descripcion + f". {lugar}"
                fuente = replace(self.fuentes[0], enlace=f"https://{medio}.example/nota", descripcion=texto)
                self.assertTrue(ejecutar_ciclo(repo, procesar, [lambda: [fuente]]))
                fila, = repo.sin_exportar()
                self.assertEqual((fila["latitud"], json.loads(fila["detalles"])["precision_coordenadas"]),
                                 (latitud, precision))
            self.assertFalse(repo.fuentes_pendientes())
            buscador = Mock()
            ahora = datetime.combine(repo.hoy, time(13), tzinfo=timezone.utc)
            self.assertEqual(buscar_fuentes_pendientes(repo, buscador, PaginaOriginal(()), ahora),
                             (False, True))
            buscador.buscar.assert_not_called()

    def test_seguimiento_diario_enlaza_la_nota_y_descarta_otro_hecho(self):
        primera = self.fuentes[0]
        nueva = replace(primera, enlace="https://medio.example/misma-nota")
        ajena = replace(primera, enlace="https://medio.example/otro-hecho", fecha_publicacion="2026-11-22")
        modelo = ClasificadorSimulado()

        def clasificar(publicacion):
            datos = ClasificadorSimulado().clasificar(publicacion)
            if publicacion.enlace == ajena.enlace:
                datos["fecha_hecho"] = "2026-11-22"
            return datos

        modelo.clasificar = clasificar
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db, hoy=date(2026, 11, 23))
            original = PaginaOriginal(())
            geo = CatalogoReferencias(PROYECTO / "data/referencias.csv")
            procesar = ProcesarPublicacion(modelo, self.catalogo, geo, repo, original, ("02",))
            self.assertTrue(ejecutar_ciclo(repo, procesar, [lambda: [primera]]))
            buscador = BuscadorNoticias("prueba", "gpt-5-mini", ("medio.example",))
            respuesta = {"status": "completed", "output": [
                {"type": "web_search_call", "status": "completed"},
                {"type": "message", "content": [{"type": "output_text", "annotations": [
                    {"type": "url_citation", "url": fuente.enlace, "title": fuente.titulo}
                    for fuente in (nueva, ajena)
                ]}]},
            ]}
            with patch("incidentes_rss.infraestructura.busqueda_noticias.leer_json", return_value=respuesta) as api, \
                 patch.object(original, "publicacion", side_effect={nueva.enlace: nueva, ajena.enlace: ajena}.get):
                inicio = datetime(2026, 11, 23, 13, 0, tzinfo=timezone.utc)
                self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio), (True, True))
                self.assertTrue(ejecutar_ciclo(repo, procesar, ()))
                incidente, = repo.incidentes_pendientes()
                self.assertEqual(repo.incidente_vinculado(nueva.enlace).id, incidente.id)
                self.assertIsNone(repo.incidente_vinculado(ajena.enlace))
                self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio.replace(minute=10)), (False, True))
                self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio.replace(minute=15)), (False, True))
                repo.confirmar_exportacion([incidente.id])
                self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio.replace(day=25)), (False, True))
                self.assertEqual(api.call_count, 2)
                cuerpo = json.loads(api.call_args.args[0].data)
                self.assertEqual(cuerpo["tools"][0]["type"], "web_search")

    def test_seguimiento_vence_a_los_siete_dias_y_conserva_registro_pendiente(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta, closing(sqlite3.connect(":memory:")) as db:
            csv = Path(carpeta) / "referencias.csv"
            encabezados = "tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro\n"
            csv.write_text(encabezados, encoding="utf-8")
            original = PaginaOriginal(())
            modelo = ClasificadorSimulado()
            repo = RepositorioSQLite(db, hoy=date(2026, 11, 23))
            app = ProcesarPublicacion(modelo, self.catalogo, CatalogoReferencias(csv), repo, original, ("02",))
            primera, segunda = self.fuentes
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [primera]]))
            fila, = repo.sin_exportar()
            self.assertEqual(fila["seguimiento_desde"], "2026-11-23")
            buscador = Mock()
            buscador.buscar.return_value = []
            inicio = datetime(2026, 11, 29, 13, 0, tzinfo=timezone.utc)
            self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio), (False, True))
            self.assertEqual(buscar_fuentes_pendientes(repo, buscador, original, inicio.replace(day=30)), (False, True))
            self.assertEqual(buscador.buscar.call_count, 1)

            repo = RepositorioSQLite(db, hoy=date(2026, 11, 30))
            csv.write_text(encabezados + "lugar,Puente de Prueba,021014,-9.61,-77.01,prueba,\n",
                           encoding="utf-8")
            app = ProcesarPublicacion(modelo, self.catalogo, CatalogoReferencias(csv), repo, original, ("02",))
            self.assertFalse(repo.fuentes_pendientes())
            repo.actualizar_original(primera.enlace, "Texto actualizado después de vencer")
            actualizada = replace(primera, descripcion=primera.descripcion + ". Texto nuevo en RSS.")
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: [actualizada, segunda]]))
            self.assertEqual(modelo.llamadas, 2)
            self.assertEqual(repo.sin_exportar(), [fila])
            self.assertEqual(repo.incidente_vinculado(segunda.enlace).id, fila["id"])

    def test_migracion_conserva_la_fecha_conocida_y_no_reinicia_la_ventana(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db, hoy=date(2026, 11, 18))
            app = ProcesarPublicacion(ClasificadorSimulado(), self.catalogo,
                                       CatalogoReferencias(PROYECTO / "data/referencias.csv"),
                                       repo, PaginaOriginal(()), ("02",))
            self.assertTrue(ejecutar_ciclo(repo, app, [lambda: self.fuentes[:1]]))
            fila, = repo.sin_exportar()
            repo.guardar_estado(f"seguimiento:{fila['id']}", "2026-11-19")
            db.execute("ALTER TABLE incidentes DROP COLUMN seguimiento_desde")
            for hoy in (date(2026, 11, 26), date(2026, 11, 27)):
                repo = RepositorioSQLite(db, hoy=hoy)
                self.assertEqual(repo.sin_exportar()[0]["seguimiento_desde"], "2026-11-19")
                self.assertFalse(repo.seguimiento_abierto(fila["id"]))

    def test_bloqueo_entre_procesos(self):
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            base = Path(carpeta) / "test.sqlite3"
            with ejecucion_exclusiva(base):
                with self.assertRaises(EjecucionActiva), ejecucion_exclusiva(base):
                    self.fail("Se inició una segunda ejecución")
            with ejecucion_exclusiva(base):
                self.assertTrue(base.with_suffix(".lock").exists())


if __name__ == "__main__":
    unittest.main()
