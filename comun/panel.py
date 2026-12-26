"""Panel local y API JSON para el front. Solo escucha en 127.0.0.1.

API:
  GET  /api/resumen                  cuántos casos hay por estado
  GET  /api/estado                   última consulta, pendientes y noticias con fallo
  GET  /api/campos                   campos editables
  GET  /api/casos?estado=por_revisar
  GET  /api/casos/{id}
  POST /api/casos/{id}               {"datos": {...}, "estado": "aprobado" | "rechazado" | "por_revisar"}
  GET  /api/llenado                  aprobados y "huella"
  POST /api/llenado                  {"huella": "...", "revisor": "..."}
  POST /api/consultar                revisa las fuentes ahora
"""
import html
import json
import logging
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .dominio.casos import ESTADOS
from .dominio.errores import ErrorAutomatizacion, ExcelOcupado

LOG = logging.getLogger(__name__)
NOMBRES = dict(zip(ESTADOS, ("Por revisar", "Aprobados", "Repetidos", "Rechazados", "Escritos en la BD")))
CSS = ("body{font:15px system-ui;margin:24px;max-width:1100px}table{border-collapse:collapse;width:100%}"
       "td,th{border:1px solid #ccc;padding:6px;text-align:left}a.b,button{background:#1a5;color:#fff;border:0;"
       "padding:7px 12px;border-radius:5px;text-decoration:none;cursor:pointer;font-size:14px}button.n{background:#b33}"
       "button.s{background:#888}input,select{width:100%;padding:5px}label{display:block;margin-top:8px;font-size:13px;"
       "color:#555}.nota{background:#fff3cd;padding:8px;border-radius:5px}.g{display:grid;grid-template-columns:1fr 1fr;"
       "gap:0 18px}")


def _h(valor):
    return html.escape("" if valor is None else str(valor))


def crear_manejador(auto, puerto: int):
    origenes = set(auto.cfg.get("web", {}).get("origenes", []))
    propios = {f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}"}

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _permitido(self):
            """Evita que otra página abierta en el navegador dé órdenes a este panel."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            origen = self.headers.get("Origin")
            return host in ("127.0.0.1", "localhost") and (not origen or origen in propios | origenes)

        def _enviar(self, cuerpo: bytes, tipo: str, codigo=200):
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if (origen := self.headers.get("Origin")) in origenes:
                self.send_header("Access-Control-Allow-Origin", origen)
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, datos, codigo=200):
            self._enviar(json.dumps(datos, ensure_ascii=False).encode(), "application/json", codigo)

        def _pagina(self, cuerpo, codigo=200):
            titulo = _h(auto.adaptador.titulo)
            self._enviar(f"<!doctype html><meta charset=utf-8><title>{titulo}</title><style>{CSS}</style>"
                         f"<h1>{titulo}</h1>{cuerpo}".encode(), "text/html", codigo)

        def do_OPTIONS(self):
            self._enviar(b"", "text/plain", 204 if self._permitido() else 403)

        def do_GET(self):
            if not self._permitido():
                return self._enviar(b"No permitido", "text/plain", 403)
            url = urllib.parse.urlparse(self.path)
            partes = url.path.strip("/").split("/")
            consulta = urllib.parse.parse_qs(url.query)
            estado = consulta.get("estado", ["por_revisar"])[0]
            if partes[0] == "api":
                return self._api_get(partes[1:], estado)
            if partes == ["llenado"]:
                return self._llenado()
            if len(partes) == 2 and partes[0] == "caso" and partes[1].isdigit():
                return self._caso(int(partes[1]))
            if url.path != "/":
                return self._pagina("No existe", 404)
            columnas = auto.adaptador.columnas_lista
            with auto.almacen() as a:
                casos = a.lista(estado)
            resumen = auto.resumen()
            pestanas = " ".join(f"<a class=b {'style=background:#333' if e == estado else ''} href='/?estado={e}'>"
                                f"{t} ({resumen[e]})</a>" for e, t in NOMBRES.items())
            filas = "".join(
                f"<tr><td>{c['id']}</td>" + "".join(f"<td>{_h(c['datos'].get(k))}</td>" for k, _ in columnas)
                + f"<td><a class=b href='/caso/{c['id']}'>Abrir</a></td></tr>" for c in casos)
            self._pagina(f"<p>{pestanas} &nbsp; <a class=b style=background:#05a href='/llenado'>Llenar la BD</a></p>"
                         f"<table><tr><th>#</th>{''.join(f'<th>{t}</th>' for _, t in columnas)}<th></th></tr>{filas}</table>"
                         f"<p>{len(casos)} caso(s).</p>")

        def _api_get(self, partes, estado):
            if partes == ["resumen"]:
                return self._json(auto.resumen())
            if partes == ["estado"]:
                return self._json(auto.situacion())
            if partes == ["campos"]:
                return self._json([dict(clave=k, etiqueta=t, opciones=o) for k, t, o in auto.adaptador.campos])
            if partes == ["llenado"]:
                casos, huella = auto.pendientes()
                return self._json(dict(casos=casos, huella=huella, destino=auto.bd.name))
            with auto.almacen() as a:
                if partes == ["casos"]:
                    return self._json(a.lista(estado))
                if len(partes) == 2 and partes[0] == "casos" and partes[1].isdigit() and (caso := a.uno(int(partes[1]))):
                    return self._json(caso)
            self._json(dict(error="No existe"), 404)

        def _caso(self, id_, error=""):
            with auto.almacen() as a:
                c = a.uno(id_)
            if not c:
                return self._pagina("No existe", 404)
            campos = ""
            for clave, etiqueta, opciones in auto.adaptador.campos:
                valor = c["datos"].get(clave)
                if opciones:
                    lista = "".join(f"<option {'selected' if o == valor else ''}>{_h(o)}</option>" for o in opciones)
                    campos += f"<label>{etiqueta}<select name='{clave}'>{lista}</select></label>"
                else:
                    campos += f"<label>{etiqueta}<input name='{clave}' value='{_h(valor)}'></label>"
            aviso = f"<p class=nota style=background:#f8d7da>{_h(error)}</p>" if error else ""
            aviso += f"<p class=nota>{_h(c['nota'])}</p>" if c["nota"] else ""
            enlace = _h(c["enlace"])
            botones = "" if c["estado"] == "exportado" else (
                "<br><button name=accion value=aprobado>Guardar y aprobar</button> "
                "<button name=accion value=guardar>Guardar</button> "
                "<button class=n name=accion value=rechazado>Rechazar</button> "
                "<button class=s name=accion value=por_revisar>Volver a por revisar</button>")
            self._pagina(f"<p><a href='/'>← Volver</a></p><h2>Caso #{id_} · {NOMBRES[c['estado']]}</h2>{aviso}"
                         f"<p><b>{_h(c['titulo'])}</b><br>{_h(c['descripcion'][:1500])}<br>"
                         f"<a href='{enlace}' target=_blank rel=noreferrer>{enlace[:110]}</a></p>"
                         f"<form method=post action='/caso/{id_}'><div class=g>{campos}</div>{botones}</form>")

        def _llenado(self, error="", hechos=0):
            casos, huella = auto.pendientes()
            aviso = f"<p class=nota style=background:#f8d7da>{_h(error)}</p>" if error else ""
            aviso += f"<p class=nota style=background:#d1e7dd>{hechos} fila(s) escritas en la BD.</p>" if hechos else ""
            filas = "".join("<tr>" + "".join(f"<td>{_h(c['datos'].get(k))}</td>" for k, _ in auto.adaptador.columnas_lista)
                            + "</tr>" for c in casos)
            formulario = (f"<form method=post action='/llenado'><input type=hidden name=huella value='{huella}'>"
                          "<label>Quién confirma<input name=revisor required></label><br>"
                          "<button>Escribir en la BD</button></form>") if casos else "<p>No hay aprobados pendientes.</p>"
            self._pagina(f"<p><a href='/'>← Volver</a></p><h2>Llenar {_h(auto.bd.name)}</h2>{aviso}"
                         f"<table>{filas}</table>{formulario}", 422 if error else 200)

        def do_POST(self):
            if not self._permitido():
                return self._enviar(b"No permitido", "text/plain", 403)
            largo = int(self.headers.get("Content-Length") or 0)
            if largo > 1_000_000:
                return self._enviar(b"Demasiado grande", "text/plain", 413)
            cuerpo = self.rfile.read(largo).decode("utf-8", "replace")
            partes = self.path.strip("/").split("/")
            if partes[0] == "api":
                return self._api_post(partes[1:], cuerpo)
            forma = {k: v[0] for k, v in urllib.parse.parse_qs(cuerpo, keep_blank_values=True).items()}
            if partes == ["llenado"]:
                try:
                    return self._llenado(hechos=auto.llenar(forma.get("huella"), forma.get("revisor")))
                except (ValueError, ExcelOcupado, OSError) as error:
                    return self._llenado(error=str(error))
            if len(partes) == 2 and partes[0] == "caso" and partes[1].isdigit():
                accion = forma.pop("accion", "guardar")
                cambios = forma if accion in ("guardar", "aprobado") else {}
                error = auto.guardar(int(partes[1]), cambios, "" if accion == "guardar" else accion)
                return self._caso(int(partes[1]), error)
            self._pagina("No existe", 404)

        def _api_post(self, partes, cuerpo):
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json(dict(error="Envía Content-Type: application/json"), 415)
            try:
                datos = json.loads(cuerpo or "{}")
                if partes == ["llenado"]:
                    return self._json(dict(escritas=auto.llenar(datos.get("huella"), datos.get("revisor"))))
                if partes == ["consultar"]:
                    return self._json(auto.consultar())
                if len(partes) == 2 and partes[0] == "casos" and partes[1].isdigit():
                    error = auto.guardar(int(partes[1]), datos.get("datos") or {}, datos.get("estado") or "")
                    return self._json(dict(error=error), 422) if error else self._json(dict(ok=True))
            except ExcelOcupado as error:
                return self._json(dict(error=str(error)), 409)
            except (ErrorAutomatizacion, ValueError, AttributeError, OSError) as error:
                return self._json(dict(error=str(error)), 422)
            self._json(dict(error="No existe"), 404)

    return Manejador


def servir(auto, puerto: int):
    print(f"Panel en http://127.0.0.1:{puerto}  (Ctrl+C para cerrar)")
    ThreadingHTTPServer(("127.0.0.1", puerto), crear_manejador(auto, puerto)).serve_forever()
