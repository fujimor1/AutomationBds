import re
import sqlite3
import sys
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timezone
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from incidentes_rss.aplicacion.puertos import Coordenadas
from incidentes_rss.dominio.incidente import Incidente, Motivo, Publicacion, Ubicacion
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO.parents[1]))   # donde está front/


@unittest.skipUnless(find_spec("fastapi") and (find_spec("httpx") or find_spec("httpx2")),
                     "Requiere los extras web y pruebas-web")
class PanelTests(unittest.TestCase):
    def test_unir_incidentes_traslada_fuentes_a_un_registro_exportado(self):
        from fastapi.testclient import TestClient

        from front.app import crear_app

        fecha = date(2026, 11, 27)
        principal = Incidente("principal", Motivo.ACCIDENTE, fecha,
                              Ubicacion("021014", "Ancash", "Huari", "San Marcos"),
                              "Choque en San Marcos", "https://prueba.example/principal", {})
        repetido = replace(principal, id="repetido", enlace="https://prueba.example/repetido",
                           titulo="Otra cobertura del choque")
        adicional = "https://prueba.example/adicional"
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            ruta, base = Path(carpeta) / "config.toml", Path(carpeta) / "bandeja.sqlite3"
            config = (PROYECTO / "config/automatizacion.toml").read_text(encoding="utf-8")
            ruta.write_text(config.replace("../data/incidentes.sqlite3", base.name)
                            .replace("../../../bds/BD_Incidentes.xlsx", "prueba.xlsx"), encoding="utf-8")
            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                repo.recibir([Publicacion(enlace, "Choque", "Texto", fecha.isoformat(), "Medio")
                              for enlace in (principal.enlace, repetido.enlace, adicional)])
                repo.registrar_incidente(principal, {}, None)
                repo.registrar_incidente(repetido, {}, None)
                repo.adjuntar(adicional, repetido.id)
                repo.confirmar_exportacion([principal.id])

            detalle = "/incidentes/repetido"
            with TestClient(crear_app(ruta), base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as cliente:
                self.assertIn(f'href="{detalle}"', cliente.get("/").text)
                ficha = cliente.get(detalle).text
                self.assertIn("Unir con otro incidente", ficha)
                self.assertIn('value="principal"', ficha)
                self.assertNotIn('value="repetido"', ficha)
                csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', ficha)[1]
                version = re.search(r'name="version" value="([0-9]+)"', ficha)[1]
                datos = {"csrf": csrf, "version": version, "revisor": "Ana"}
                self.assertEqual(422, cliente.post(detalle + "/unir", data=datos | {"destino": "repetido"}).status_code)
                self.assertEqual(422, cliente.post(detalle + "/unir", data=datos | {
                    "destino": "principal", "version": str(int(version) + 1),
                }).status_code)
                respuesta = cliente.post(detalle + "/unir", data=datos | {"destino": "principal"},
                                         follow_redirects=False)
                self.assertEqual(303, respuesta.status_code)
                self.assertEqual("/incidentes/principal?aviso=unido", respuesta.headers["location"])
                self.assertIn("3 fuentes", cliente.get(respuesta.headers["location"]).text)
                self.assertNotIn(f'href="{detalle}"', cliente.get("/").text)
                self.assertEqual(422, cliente.post(detalle + "/unir", data=datos | {"destino": "principal"}).status_code)

            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                origen = repo.caso_revision(repetido.id)
                destino = repo.caso_revision(principal.id)
                self.assertEqual("descartado", origen["estado"])
                self.assertEqual("Ana", origen["historial"][0]["revisor"])
                self.assertFalse(origen["fuentes"])
                self.assertEqual("subido", destino["estado"])
                self.assertEqual(principal, destino["incidente"])
                self.assertEqual({principal.enlace, repetido.enlace, adicional},
                                 {fuente["enlace"] for fuente in destino["fuentes"]})

    def test_panel_aplica_revision_y_consulta_el_agente_sobre_la_misma_fila(self):
        from fastapi.testclient import TestClient

        from front.app import crear_app

        sitio = "https://prueba.example/primera"
        otra = "https://prueba.example/segunda"
        fecha = date(2026, 11, 27)
        incidente = Incidente("caso-uno", Motivo.ACCIDENTE, fecha,
                              Ubicacion("021014", "Ancash", "Huari", "San Marcos"),
                              "Incidente en el Puente Inicial", sitio, {"lugar": "Puente Inicial"})
        publicacion = Publicacion(sitio, "Parte inicial", "El accidente ocurrió en el Puente de Prueba.",
                                  fecha.isoformat(), "Medio de prueba")
        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            ruta = Path(carpeta) / "config.toml"
            base = Path(carpeta) / "bandeja.sqlite3"
            config = (PROYECTO / "config/automatizacion.toml").read_text(encoding="utf-8")
            ruta.write_text(config.replace("../data/incidentes.sqlite3", base.name)
                            .replace("../../../bds/BD_Incidentes.xlsx", "prueba.xlsx"), encoding="utf-8")
            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                inicio = datetime(2026, 11, 27, 19, 11, tzinfo=timezone.utc)
                with repo.ciclo_rss(inicio) as ciclo:
                    repo.recibir([publicacion, replace(publicacion, enlace=otra)])
                    repo.registrar_incidente(incidente, {}, None)
                    captura = repo.caso_revision(incidente.id)["capturado_en"]
                    self.assertEqual(repo.listar_bandeja("", "", 1, 15)[0][0]["actualizado_en"], captura)
                    repo.vincular(replace(incidente, enlace=otra), {}, incidente, None)
                    vinculada = repo.caso_revision(incidente.id)["actividad"][0]["fecha"]
                    self.assertEqual(repo.listar_bandeja("", "", 1, 15)[0][0]["actualizado_en"], vinculada)
                    ciclo["completo"] = True
                with repo.ciclo_rss(inicio.replace(minute=26)) as ciclo:
                    repo.recibir([publicacion])
                    repo.completar_coordenadas(incidente.id, Coordenadas(-9.72, -77.16, "Mapa de prueba", "referencia"))
                    actualizacion = repo.caso_revision(incidente.id)["actividad"][0]["fecha"]
                    repo.registrar_contraste(incidente.id, "2026-11-27T14:15:00-05:00", 0)
                    ciclo["completo"] = True
                caso_guardado = repo.caso_revision(incidente.id)
                self.assertEqual(caso_guardado["capturado_en"], captura)
                self.assertEqual(caso_guardado["actividad"][1]["cambios"]["coordenadas"]["despues"]["latitud"], -9.72)
                self.assertEqual(repo.listar_bandeja("", "", 1, 15)[0][0]["actualizado_en"], actualizacion)
                self.assertEqual(sum(e["evento"] == "Publicación detectada en RSS"
                                     for e in caso_guardado["actividad"]), 2)
                dudosa = replace(publicacion, enlace="https://prueba.example/dudosa", titulo="Choque por ubicar")
                ajena = replace(publicacion, enlace="https://prueba.example/ajena", titulo="Protesta por aclarar")
                indefinida = replace(publicacion, enlace="https://prueba.example/indefinida", titulo="Noticia sin clasificar")
                repo.recibir([dudosa, ajena, indefinida])
                repo.finalizar(dudosa.enlace, "revision", "Cobertura sin confirmar",
                               {"decision": "incluir", "motivo": Motivo.ACCIDENTE})
                anterior = replace(dudosa, enlace="https://prueba.example/antigua", titulo="Choque anterior",
                                   fecha_publicacion="2026-11-26T04:59:59Z")
                repo.recibir([anterior])
                repo.finalizar(anterior.enlace, "revision", "Cobertura sin confirmar",
                               {"decision": "incluir", "motivo": Motivo.ACCIDENTE})
                antiguo = replace(incidente, id="caso-antiguo", fecha=date(2026, 11, 25),
                                  enlace="https://prueba.example/exportado", titulo="Accidente antiguo exportado")
                repo.recibir([replace(publicacion, enlace=antiguo.enlace)])
                repo.registrar_incidente(antiguo, {}, None)
                repo.guardar_revision(antiguo, None, 0, "aprobado", "Ana", "", {}, [])
                repo.confirmar_exportacion([antiguo.id])
                repo.finalizar(ajena.enlace, "revision", "Pendiente de revisión",
                               {"decision": "revisar", "motivo": Motivo.PROTESTA})
                repo.finalizar(indefinida.enlace, "revision", "Faltan datos", {"decision": "revisar", "motivo": ""})
                previo = replace(incidente, id="caso-previo", fecha=date(2026, 11, 26),
                                 enlace="https://prueba.example/previo", titulo="Accidente del jueves")
                repo.recibir([replace(publicacion, enlace=previo.enlace)])
                repo.registrar_incidente(previo, {}, None)
                with db:
                    db.execute("UPDATE incidentes SET capturado_en=NULL WHERE id=?", (previo.id,))
                repo.guardar_revision(previo, None, 0, "requiere_correccion", "Ana", "", {}, [])
                repo.registrar_contraste(previo.id, "2026-11-27T14:15:00-05:00", 0)
                revision_previa = repo.caso_revision(previo.id)["actividad"][0]["fecha"]
            agente = Mock()
            agente.sugerir.return_value = {
                "estado": "correccion", "valor_sugerido": "Puente de Prueba", "enlace": sitio,
                "evidencia": "El accidente ocurrió en el Puente de Prueba.", "motivo": "Lugar que confirma el artículo",
            }
            agente.proponer.side_effect = lambda ejemplos: {
                "area": "clasificacion", "campo": "lugar", "hallazgo": "Lugar de ocurrencia",
                "cambio_propuesto": "Revisar extracción de lugares", "prueba_sugerida": "Comparar casos revisados",
                "ejemplos": [ejemplos[0]["id"]],
            }
            with patch.dict("os.environ", {"INCIDENTES_WEB_USUARIO": "Ana", "INCIDENTES_WEB_CLAVE": "clave-prueba"}), \
                    patch("front.features.agente.rutas.crear_agente", return_value=agente), \
                    TestClient(crear_app(ruta)) as cliente:
                acceso = ("/incidentes/caso-uno", ("Ana", "clave-prueba"))
                detalle, auth = acceso
                self.assertEqual(cliente.get("/").status_code, 401)
                portada = cliente.get("/", auth=auth)
                self.assertIn("Centro de revisión", portada.text)
                self.assertIn("Último ciclo RSS", portada.text)
                self.assertIn("14:26", portada.text)
                self.assertIn('title="Hora de Lima">Última actualización', portada.text)
                self.assertIn(f'<time datetime="{actualizacion}">', portada.text)
                self.assertIn(f'<time datetime="{revision_previa}">', portada.text)
                self.assertIn("Última revisión", portada.text)
                self.assertLess(portada.text.index('href="/incidentes/caso-previo"'),
                                portada.text.index('href="/incidentes/caso-uno"'))
                self.assertNotIn("Incorporada", portada.text)
                self.assertEqual(portada.text.count('href="/incidentes/caso-uno"'), 1)
                self.assertIn("1 noticia por aclarar", portada.text)
                self.assertNotIn("Accidente antiguo exportado", portada.text)
                self.assertNotIn("Accidente antiguo exportado", cliente.get("/historial", auth=auth).text)
                self.assertEqual(cliente.get("/incidentes/caso-antiguo", auth=auth).status_code, 404)
                por_aclarar = cliente.get("/?estado=por_aclarar", auth=auth)
                self.assertIn("Choque por ubicar", por_aclarar.text)
                self.assertIn("Cobertura sin confirmar", por_aclarar.text)
                self.assertIn("Ver evolución", por_aclarar.text)
                self.assertIn('title="Hora de Lima">Última actualización', por_aclarar.text)
                self.assertNotIn("Choque anterior", por_aclarar.text)
                self.assertNotIn("Protesta por aclarar", por_aclarar.text)
                self.assertNotIn("Noticia sin clasificar", por_aclarar.text)
                filtrado = cliente.get("/?q=prueba-inexistente", auth=auth, headers={"HX-Request": "true"})
                self.assertIn("Sin resultados", filtrado.text)
                self.assertNotIn("<!DOCTYPE", filtrado.text)
                caso = cliente.get(detalle, auth=auth)
                self.assertIn("2 fuentes", caso.text)
                self.assertIn("Fuentes vinculadas", caso.text)
                self.assertIn("Evolución de la noticia", caso.text)
                self.assertIn("Sin fuentes nuevas que pudieran analizarse.", caso.text)
                self.assertIn("Ciclo iniciado", caso.text)
                self.assertIn("Ahora: -9.720000, -77.160000", caso.text)
                self.assertIn("Días y hora de llenado pendientes de confirmación", caso.text)
                self.assertNotIn('id="campo-ruta_km"', caso.text)
                self.assertNotIn('id="campo-referencia"', caso.text)
                csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', caso.text).group(1)
                version_inicial = re.search(r'name="version" value="([0-9]+)"', caso.text).group(1)
                self.assertEqual(cliente.post(detalle + "/decision", auth=auth, data={"accion": "aprobar"}).status_code, 403)
                datos = {"csrf": csrf, "version": version_inicial}
                propuesta = cliente.post(detalle + "/sugerencias/lugar", auth=auth, data=datos,
                                          headers={"HX-Request": "true"})
                self.assertIn("Puente de Prueba", propuesta.text)
                corregido = cliente.post(detalle + "/campos/lugar", auth=auth, follow_redirects=False,
                                          data=datos | {"motivo": "No es el lugar del hecho", "modo": "valor",
                                                        "valor": "Puente de Prueba", "enlace": sitio,
                                                        "evidencia": "El accidente ocurrió en el Puente de Prueba."})
                self.assertEqual(corregido.status_code, 303)
                with closing(sqlite3.connect(base)) as db:
                    repo = RepositorioSQLite(db, inicializar=False)
                    correccion = repo.caso_revision(incidente.id)["historial"][0]["fecha"]
                    filas, _ = repo.listar_bandeja("", "", 1, 15)
                    fila_corregida = next(fila for fila in filas if fila["id"] == incidente.id)
                    self.assertEqual(fila_corregida["actualizado_en"], correccion)
                decision = detalle + "/decision"
                self.assertEqual(cliente.post(decision, auth=auth, data=datos | {"accion": "aprobar"}).status_code, 422)
                nuevo = cliente.get(detalle, auth=auth)
                self.assertIn("En Excel: Incidente en el Puente Inicial (Puente de Prueba)", nuevo.text)
                version = re.search(r'name="version" value="([0-9]+)"', nuevo.text).group(1)
                aprobado = cliente.post(decision, auth=auth, follow_redirects=False,
                                        data=datos | {"version": version, "accion": "aprobar"})
                self.assertEqual(aprobado.status_code, 303)
                self.assertIn("Puente Inicial", cliente.get("/historial", auth=auth).text)
                mejora = cliente.post("/agente/propuestas", auth=auth, data={"csrf": csrf},
                                      headers={"HX-Request": "true"})
                self.assertIn("Comparar casos revisados", mejora.text)
            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                filas = repo.por_exportar()
                self.assertEqual(len(filas), 1)
                caso = repo.caso_revision(filas[0]["id"])
                self.assertEqual(len(caso["fuentes"]), 2)
                self.assertEqual(caso["historial"][1]["cambios"]["lugar"]["posterior"], "Puente de Prueba")
                self.assertEqual(caso["historial"][0]["revisor"], "Ana")
