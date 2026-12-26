from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.datastructures import FormData
from starlette.responses import RedirectResponse

from incidentes_rss.aplicacion.alimentar_incidente import AlimentarIncidente
from incidentes_rss.aplicacion.revision_manual import CAMPOS, OBLIGATORIOS, RevisarIncidente, datos_revision
from incidentes_rss.dominio.incidente import Motivo
from incidentes_rss.infraestructura.exportador_excel import ExportadorExcel
from incidentes_rss.infraestructura.geografia import CatalogoReferencias
from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva
from ... import conglomerado
from ...compartido import abrir_repositorio, cargar_caso, configuracion, formulario, render, revisor, texto

router = APIRouter(prefix="/incidentes")
Formulario = Annotated[FormData, Depends(formulario)]
AVISOS = {
    "aprobado": "Incidente aprobado. Queda en espera de autorización para exportar según la agenda.",
    "corregido": "Corrección guardada en el historial.",
    "descartado": "Incidente descartado.",
    "unido": "Incidentes unidos. Revisa las publicaciones en Fuentes vinculadas.",
}


def mostrar_caso(request, identificador, *, aviso="", error="", campo="", entrada=None, status=200,
                 union_abierta=False):
    config = configuracion(request)
    with abrir_repositorio(request) as repositorio:
        caso = datos_revision(cargar_caso(request, repositorio, identificador))
        destinos = []
        if (not caso["exportado"] and caso["estado"] != "descartado"
                and caso["valores"]["motivo"] == Motivo.ACCIDENTE and not identificador.startswith("historico-")):
            destinos = repositorio.destinos_union(identificador, config.ventana_busqueda)
    return render(request, "revision.html", seccion="bandeja", caso=caso, opciones_campo={"motivo": [(Motivo.ACCIDENTE.value, Motivo.ACCIDENTE.value.capitalize())]},
                  campos_largos=(),
                  aviso=AVISOS.get(aviso), error=error, campo_abierto=campo, entrada=entrada or {},
                  campos_obligatorios=OBLIGATORIOS, agenda_definida=config.hora_llenado is not None,
                  destinos_union=destinos, union_abierta=union_abierta, status=status)


def abrir_excel_en_revision(request, repositorio):
    if repositorio.estado("exportacion_en_curso") == "1":
        config = configuracion(request)
        excel = ExportadorExcel(config.excel, config.hoja, config.tabla)
        repositorio.confirmar_exportacion(excel.ids_exportados())
        repositorio.guardar_estado("exportacion_en_curso", "0")


def guardar(request, identificador, datos, accion, cambios, motivo=""):
    config = configuracion(request)
    with abrir_repositorio(request, escritura=True) as repositorio:
        cargar_caso(request, repositorio, identificador)
        abrir_excel_en_revision(request, repositorio)
        servicio = RevisarIncidente(repositorio, request.app.state.catalogo, config.zonas)
        servicio.guardar(identificador, int(texto(datos, "version")), accion, revisor(request, datos),
                         cambios, motivo)


def redirigir_revision(request, identificador, aviso, campo=""):
    destino = request.url_for("ver_incidente", identificador=identificador).path + f"?aviso={aviso}"
    if campo:
        destino += f"#campo-{campo}"
    return RedirectResponse(destino, status_code=303)


def correccion_formulario(campo: str, datos: FormData, obligatorios=OBLIGATORIOS) -> dict:
    motivo = texto(datos, "motivo")
    if motivo == "otro":
        motivo = texto(datos, "otro_motivo")
    cambio = {"motivo": motivo, "enlace": texto(datos, "enlace"), "evidencia": texto(datos, "evidencia")}
    modo = texto(datos, "modo")
    if modo == "revisar":
        return cambio
    if modo == "vacio" and campo not in obligatorios:
        return cambio | {"valor": None}
    if modo != "valor":
        raise ValueError("Selecciona cómo resolver el campo.")
    if campo == "coordenadas":
        try:
            latitud, longitud = (float(texto(datos, nombre).replace(",", ".")) for nombre in ("latitud", "longitud"))
        except ValueError as error:
            raise ValueError("Indica una latitud y longitud válidas.") from error
        valor = {"latitud": latitud, "longitud": longitud,
                 "fuente": texto(datos, "fuente_coordenadas"), "precision": texto(datos, "precision")}
    else:
        valor = texto(datos, "valor")
    return cambio | {"valor": valor}


@router.get("/{identificador}", name="ver_incidente")
def ver_incidente(request: Request, identificador: str, aviso: str = ""):
    clave, _, caso = identificador.partition("-")
    if clave in conglomerado.MOTIVOS and caso.isdigit():   # su ficha está en su propia BD
        return RedirectResponse(f"/{clave}/casos/{caso}", status_code=303)
    return mostrar_caso(request, identificador, aviso=aviso)


@router.post("/{identificador}/decision", name="decision_incidente")
def decision(request: Request, identificador: str, datos: Formulario):
    accion = texto(datos, "accion")
    if accion not in ("aprobar", "descartar"):
        return mostrar_caso(request, identificador, error="Selecciona una decisión válida.", status=422)
    try:
        guardar(request, identificador, datos, accion, {}, texto(datos, "motivo"))
    except ValueError as error:
        return mostrar_caso(request, identificador, error=str(error), entrada=dict(datos), status=422)
    except (EjecucionActiva, OSError):
        return mostrar_caso(request, identificador, error="La automatización está usando la base o el Excel. Vuelve a intentarlo.",
                            entrada=dict(datos), status=409)
    return redirigir_revision(request, identificador, "aprobado" if accion == "aprobar" else "descartado")


@router.post("/{identificador}/unir", name="unir_incidente")
def unir(request: Request, identificador: str, datos: Formulario):
    destino = texto(datos, "destino")
    try:
        nombre = revisor(request, datos)
        version = int(texto(datos, "version"))
    except ValueError:
        return mostrar_caso(request, identificador, error="Comprueba el nombre del revisor y recarga la ficha.",
                            entrada=dict(datos), union_abierta=True, status=422)
    try:
        with abrir_repositorio(request, escritura=True) as repositorio:
            cargar_caso(request, repositorio, identificador)
            abrir_excel_en_revision(request, repositorio)
            repositorio.unir_por_persona(identificador, destino, version, nombre,
                                         configuracion(request).ventana_busqueda)
            config = configuracion(request)
            geo = CatalogoReferencias(config.referencias, config.consultar_ign, lugares=config.lugares)
            AlimentarIncidente(repositorio, request.app.state.catalogo, geo).ejecutar(destino)
    except ValueError as error:
        return mostrar_caso(request, identificador, error=str(error), entrada=dict(datos),
                            union_abierta=True, status=422)
    except (EjecucionActiva, OSError):
        return mostrar_caso(request, identificador, error="La automatización está usando la base o el Excel. Vuelve a intentarlo.",
                            entrada=dict(datos), union_abierta=True, status=409)
    return redirigir_revision(request, destino, "unido")


@router.post("/{identificador}/campos/{campo}", name="corregir_campo")
def corregir(request: Request, identificador: str, campo: str, datos: Formulario):
    if campo not in CAMPOS:
        return mostrar_caso(request, identificador, error="El campo solicitado no existe.", status=404)
    try:
        cambio = correccion_formulario(campo, datos)
        guardar(request, identificador, datos, "corregir", {campo: cambio})
    except ValueError as error:
        return mostrar_caso(request, identificador, error=str(error), campo=campo, entrada=dict(datos), status=422)
    except (EjecucionActiva, OSError):
        return mostrar_caso(request, identificador, error="La automatización está usando la base o el Excel. Vuelve a intentarlo.",
                            campo=campo, entrada=dict(datos), status=409)
    return redirigir_revision(request, identificador, "corregido", campo)
