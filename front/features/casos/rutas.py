"""Las páginas de incidentes para toda BD que use comun/. Las plantillas están en ../bandeja y ../revision."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.datastructures import FormData
from starlette.responses import RedirectResponse, StreamingResponse

from ... import conglomerado
from postgres.subir import subir_sin_fallar

from ...compartido import (
    ESTADOS, POR_ACLARAR, TAMANO, correccion_formulario, es_htmx, eventos_bandeja, formulario, paginacion, render,
    revisor, texto,
)

router = APIRouter()


def modulo_de(request: Request, modulo: str):
    elegido = request.app.state.modulos.get(modulo)
    if elegido is None:
        raise HTTPException(404, "La página no existe.")
    if elegido.auto is None:
        raise HTTPException(503, f"{elegido.nombre} no está disponible. {elegido.error}")
    return elegido


Elegido = Annotated[object, Depends(modulo_de)]
Formulario = Annotated[FormData, Depends(formulario)]


def avisos(m) -> dict:
    s = m.singular
    return {
        "aprobado": f"{s.capitalize()} {m.aprobado}. Falta confirmar el llenado del Excel.",
        "corregido": "Corrección guardada en el historial.",
        "descartado": f"{s.capitalize()} {m.descartado}.",
        "unido": "Fichas unidas. Revisa las publicaciones en Fuentes vinculadas.",
        "separado": "La noticia volvió a la bandeja como un caso aparte.",
        "victima": "Se creó otro caso con la misma noticia. Completa los datos de esta víctima.",
        "incidentes": "Anotado. Incidentes ya está al día.",
        "distinta": "Anotado: son hechos distintos. No se volverá a preguntar.",
        "llenado": "Excel llenado. Los registros enviados aparecen en Exportados.",
        "no_es": "Noticia descartada: no corresponde a esta base.",
        "ya_en_excel": "Noticia descartada: ya está en el Excel.",
        "ya_registrada": f"La noticia quedó como fuente {m.del_} {s} {m.elegido}.",
        "registrar": "Registro creado. Aparece en Pendientes para revisarlo.",
    }


def pagina(request, nombre, m, *, seccion="bandeja", status=200, **datos):
    return render(request, nombre, seccion=seccion, modulo=m, status=status,
                  etiquetas_campos=m.revision.etiquetas, **datos)


def numero(datos: FormData, clave: str) -> int:
    try:
        return int(texto(datos, clave))
    except ValueError:
        raise ValueError("Selecciona un caso." if clave == "destino" else "Recarga la página y vuelve a intentarlo.") from None


def volver(request, m, id_, aviso, ancla=""):
    conglomerado.actualizar(request.app)   # lo aprobado o corregido se refleja en Incidentes
    return RedirectResponse(f"/{m.clave}/casos/{id_}?aviso={aviso}{ancla}", status_code=303)


def mostrar_bandeja(request, m, estado, q, p, *, aviso="", error="", status=200):
    estado = estado if estado in ESTADOS or estado == POR_ACLARAR else ""
    q = q.strip()
    todas, conteos = m.revision.bandeja(estado, q)
    paginas = paginacion(p, len(todas), TAMANO)
    if p > paginas["ultima"]:
        paginas = paginacion(paginas["ultima"], len(todas), TAMANO)
    inicio = (paginas["pagina"] - 1) * TAMANO
    url = request.url_for("casos:bandeja", modulo=m.clave)
    desde, hasta = m.auto.ventana()

    def enlace(*, filtro=estado, numero=1):
        valores = {"estado": filtro, "q": q, "p": numero if numero > 1 else ""}
        destino = url.include_query_params(**{k: v for k, v in valores.items() if v})
        return destino.path + ("?" + destino.query if destino.query else "")

    fragmento = es_htmx(request) and request.method == "GET"
    return pagina(request, "bandeja_resultados.html" if fragmento else "bandeja.html", m, conteos=conteos,
                  filas=todas[inicio:inicio + TAMANO], estado=estado, q=q, cobertura="Áncash", enlace=enlace,
                  paginas=paginas, fragmento=fragmento, ultimo_llenado=m.revision.ultimo_llenado(),
                  ultimo_ciclo=m.revision.ultimo_ciclo(), cantidad_por_aclarar=conteos.get(POR_ACLARAR, 0),
                  ventana_busqueda={"desde": desde, "hasta": hasta},
                  abiertos=m.revision.destinos(exportados=False) if estado == POR_ACLARAR else [],
                  aviso=aviso, error=error, status=status)


@router.get("/{modulo}", name="casos:bandeja")
def bandeja(request: Request, m: Elegido, estado: str = "", q: Annotated[str, Query(max_length=120)] = "",
            p: Annotated[int, Query(ge=1, le=1_000_000)] = 1, aviso: str = ""):
    return mostrar_bandeja(request, m, estado, q, p, aviso=avisos(m).get(aviso, ""))


@router.get("/{modulo}/eventos", name="casos:eventos_bandeja")
def eventos(m: Elegido):
    with m.auto.almacen():   # crea la base si aún no existe
        pass
    return StreamingResponse(eventos_bandeja(m.auto.base), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{modulo}/por-aclarar", name="casos:resolver_noticia")
def resolver(request: Request, m: Elegido, datos: Formulario):
    accion = texto(datos, "accion")
    try:
        m.revision.aclarar(numero(datos, "caso"), accion, revisor(request, datos),
                           numero(datos, "incidente") if accion == "ya_registrada" else 0)
    except ValueError as error:
        return mostrar_bandeja(request, m, POR_ACLARAR, "", 1, error=str(error), status=422)
    conglomerado.actualizar(request.app)
    return RedirectResponse(f"/{m.clave}?estado={POR_ACLARAR}&aviso={accion}", status_code=303)


@router.get("/{modulo}/historial", name="casos:historial")
def historial(request: Request, m: Elegido, p: Annotated[int, Query(ge=1, le=1_000_000)] = 1):
    eventos = m.revision.historial()
    paginas = paginacion(min(p, paginacion(1, len(eventos), TAMANO)["ultima"]), len(eventos), TAMANO)
    inicio = (paginas["pagina"] - 1) * TAMANO
    return pagina(request, "historial.html", m, seccion="historial", eventos=eventos[inicio:inicio + TAMANO],
                  paginas=paginas)


def pagina_llenado(request, m, *, error="", status=200):
    pendientes, huella = m.revision.por_exportar()
    return pagina(request, "llenado.html", m, pendientes=pendientes, huella=huella, error=error,
                  destino=str(m.auto.bd), status=status)


@router.get("/{modulo}/llenado", name="casos:confirmar_llenado")
def confirmar(request: Request, m: Elegido):
    return pagina_llenado(request, m)


@router.post("/{modulo}/llenado", name="casos:ejecutar_llenado")
def llenar(request: Request, m: Elegido, datos: Formulario):
    from comun.dominio.errores import ExcelOcupado

    try:
        m.auto.llenar(texto(datos, "huella"), revisor(request, datos))
        subir_sin_fallar()
    except ValueError as error:
        return pagina_llenado(request, m, error=str(error), status=422)
    except (ExcelOcupado, OSError) as error:
        return pagina_llenado(request, m, error=str(error), status=409)
    return RedirectResponse(f"/{m.clave}?aviso=llenado", status_code=303)


def mostrar_caso(request, m, id_, *, aviso="", error="", campo="", entrada=None, status=200, union_abierta=False):
    caso = m.revision.caso(id_)
    if caso is None:
        raise HTTPException(404, "El caso no existe.")
    if caso["estado"] == "fuente":   # la noticia se ve dentro de la ficha a la que está vinculada
        return RedirectResponse(f"/{m.clave}/casos/{caso['duplicado_de']}", status_code=303)
    caso["en_incidentes"] = conglomerado.situacion(request.app, m.clave, id_)
    caso["otra_victima"] = hasattr(m.auto.adaptador, "otra_victima")
    abierto = not caso["exportado"] and caso["estado"] != "descartado"
    return pagina(request, "revision.html", m, caso=caso, opciones_campo=m.revision.opciones,
                  campos_largos=getattr(m.auto.adaptador, "campos_largos", ()), aviso=avisos(m).get(aviso), error=error,
                  campo_abierto=campo, entrada=entrada or {}, campos_obligatorios=m.revision.obligatorios,
                  agenda_definida=True, destinos_union=m.revision.destinos(id_) if abierto else [],
                  union_abierta=union_abierta, status=status)


@router.get("/{modulo}/casos/{identificador}", name="casos:ver_incidente")
def ver(request: Request, m: Elegido, identificador: int, aviso: str = ""):
    return mostrar_caso(request, m, identificador, aviso=aviso)


@router.post("/{modulo}/casos/{identificador}/decision", name="casos:decision_incidente")
def decision(request: Request, m: Elegido, identificador: int, datos: Formulario):
    accion = texto(datos, "accion")
    try:
        nombre, version = revisor(request, datos), numero(datos, "version")
        if accion == "aprobar":
            m.revision.aprobar(identificador, version, nombre)
        elif accion == "descartar":
            m.revision.descartar(identificador, version, nombre, texto(datos, "motivo"))
        else:
            raise ValueError("Selecciona una decisión válida.")
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), entrada=dict(datos), status=422)
    return volver(request, m, identificador, "aprobado" if accion == "aprobar" else "descartado")


@router.post("/{modulo}/casos/{identificador}/unir", name="casos:unir_incidente")
def unir(request: Request, m: Elegido, identificador: int, datos: Formulario):
    try:
        destino = numero(datos, "destino")
        m.revision.unir(identificador, destino, numero(datos, "version"), revisor(request, datos))
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), entrada=dict(datos), union_abierta=True, status=422)
    return volver(request, m, destino, "unido")


@router.post("/{modulo}/casos/{identificador}/repetida", name="casos:resolver_repetida")
def repetida(request: Request, m: Elegido, identificador: int, datos: Formulario):
    accion = texto(datos, "accion")
    try:
        if accion not in ("misma", "otra"):
            raise ValueError("Indica si es la misma o es otra.")
        queda = m.revision.resolver_repetida(identificador, numero(datos, "otro"), accion == "misma",
                                             numero(datos, "version"), revisor(request, datos))
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), status=422)
    return volver(request, m, queda, "unido" if accion == "misma" else "distinta")


@router.post("/{modulo}/casos/{identificador}/victima", name="casos:otra_victima")
def otra_victima(request: Request, m: Elegido, identificador: int, datos: Formulario):
    try:
        nuevo = m.revision.agregar_victima(identificador, numero(datos, "version"), revisor(request, datos))
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), status=422)
    return volver(request, m, nuevo, "victima")


@router.post("/{modulo}/casos/{identificador}/incidentes", name="casos:en_incidentes")
def en_incidentes(request: Request, m: Elegido, identificador: int, datos: Formulario):
    accion = texto(datos, "accion")
    try:
        nombre = revisor(request, datos)
        conglomerado.decidir(request.app, m.clave, identificador, accion)
        m.revision.anotar_incidentes(identificador, nombre, accion == "misma")
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), status=422)
    return volver(request, m, identificador, "incidentes")


@router.post("/{modulo}/casos/{identificador}/separar", name="casos:separar_fuente")
def separar(request: Request, m: Elegido, identificador: int, datos: Formulario):
    try:
        m.revision.separar(identificador, numero(datos, "fuente"), numero(datos, "version"), revisor(request, datos))
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), status=422)
    return volver(request, m, identificador, "separado")


@router.post("/{modulo}/casos/{identificador}/campos/{campo}", name="casos:corregir_campo")
def corregir(request: Request, m: Elegido, identificador: int, campo: str, datos: Formulario):
    if campo not in m.revision.etiquetas:
        return mostrar_caso(request, m, identificador, error="El campo solicitado no existe.", status=404)
    try:
        cambio = correccion_formulario(campo, datos, m.revision.obligatorios)
        m.revision.corregir(identificador, numero(datos, "version"), revisor(request, datos), campo, cambio)
    except ValueError as error:
        return mostrar_caso(request, m, identificador, error=str(error), campo=campo, entrada=dict(datos), status=422)
    return volver(request, m, identificador, "corregido", f"#campo-{campo}")
