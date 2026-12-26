"""Lo propio de protestas; el resto del flujo está en comun/."""
import datetime as dt
import re
from pathlib import Path

from comun import pagina_web
from comun.excel_tabla import Calculada
from comun.fuentes import enlace_canonico
from comun.repetidas import coinciden

from .dominio import criterios
from .dominio.fechas import DIAS, fecha_hecho
from .dominio.lugares import clave
from .dominio.normalizar import legible
from .infraestructura import bd as registro
from .infraestructura.clasificador import MOTIVOS, Clasificador
from .infraestructura.ubicar import Ubicador

PENDIENTE = "PENDIENTE"
DIAS_MISMA = 7   # una medida que sigue varios días se registra una vez, el primer día
VACIAS = set("""para como este esta estos estas desde hasta entre sobre tras cuando donde quien segun tambien pero porque
durante mientras luego hacia contra ante bajo ancash noticia noticias video ultimo minuto lunes martes miercoles jueves
viernes sabado domingo diciembre noviembre protesta protestan realizan realizo realizaron exigen exigir grupo hechos
trabajadores pobladores vecinos medida paro planton marcha""".split())


def palabras(texto: str) -> list[str]:
    return sorted({p[:7] for p in clave(legible(texto)).split() if len(p) > 3 and not p.isdigit() and p not in VACIAS})


def titulo_de(p) -> str:
    """El titular, completo aunque RSS.app lo recorte con "..."."""
    titulo = p.titulo.strip()
    # "TRABAJADORES HACEN PLANTÓN ✅️Desde esta mañana...": el titular es el tramo en mayúsculas.
    todas = (p.descripcion or titulo).split()
    alto = next((i for i, w in enumerate(todas) if sum(c.islower() for c in w) >= 2), len(todas))
    if len(" ".join(todas[:alto])) >= 30:
        corte = todas[:alto]
        if alto < len(todas) and re.fullmatch(r"\W*[A-ZÁÉÍÓÚÑ][a-zñ]?", corte[-1]):
            corte = corte[:-1]   # el "A" o "Un" con que empieza la frase siguiente
        return re.sub(r"[^\w\s.!?\"”)»]+$", "", " ".join(corte)).strip()[:300]
    if re.search(r"(\.{3}|…)$", titulo) and p.descripcion:
        frase = re.split(r"(?<=[a-záéíóú0-9][.!?])\s|\n", p.descripcion.strip())[0]
        titulo = frase if len(frase) <= 250 else frase[:250].rsplit(" ", 1)[0]
    return titulo


class Protestas:
    titulo = "Protestas Áncash"
    tabla = "Tabla3"
    # Para el front: qué exige aprobar, de dónde sale el título y qué va debajo.
    obligatorios = {"fecha", "motivo", "provincia", "distrito", "coordenadas"}
    campo_titulo, campos_tipo, campos_largos = "nombre", ("motivo", "tipo"), {"nombre"}
    campos = [("fecha", "Fecha del primer día (AAAA-MM-DD)", None), ("nombre", "Nombre", None),
              ("provincia", "Provincia", None), ("distrito", "Distrito", None), ("lugar", "Lugar", None),
              ("motivo", "Motivo", [PENDIENTE, *MOTIVOS]), ("ente", "Quién protesta", list(criterios.ENTES)),
              *[(k, criterios.NOMBRES[k].capitalize(), list(o)) for k, (_, _, o) in criterios.CRITERIOS.items()],
              ("latitud", "Latitud", None), ("longitud", "Longitud", None)]
    columnas_lista = [("fecha", "Fecha"), ("nombre", "Nombre"), ("distrito", "Distrito"), ("motivo", "Motivo"),
                      ("tipo", "Tipo"), ("puntaje", "Puntos"), ("impacto", "Impacto")]

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg, self.sin_internet, self.hoja = raiz, cfg, sin_internet, cfg["hoja"]
        self.clasificador = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None
        self._ids, self._ids_de = {}, None

    def preparar(self, bd: Path):
        if self.clasificador is None:
            self.clasificador = Clasificador(self.raiz / self.cfg["modelo"])
        if self._leida == bd.stat().st_mtime_ns:
            return
        filas = registro.filas(bd, self.hoja)
        self.enlaces_bd = {enlace_canonico(f["LINK REFERNCIA"]) for f in filas} - {""}
        ancash = [f for f in filas if registro.es_ancash(f)]
        self.hechos_bd = [dict(fecha=f["ID_FECHA"].date().isoformat(), distrito=str(f["DISTRITO"] or ""),
                               palabras=palabras(str(f["NOMBRE_ID"] or ""))) for f in ancash]
        self.ubicador = Ubicador(self.raiz / "data", ancash)
        self._leida = bd.stat().st_mtime_ns

    def ordenar(self, publicaciones):
        """De la más antigua a la más nueva, para que el caso que queda sea el del primer día."""
        from comun.fuentes import fecha_publicacion
        return sorted(publicaciones, key=lambda p: fecha_publicacion(p.fecha))

    def procesar(self, p, publicada):
        decision, probabilidad = self.clasificador.clasificar(p.texto)
        if decision == "no":
            return "no_es_protesta"
        if decision == "anuncio":
            return "solo_anuncio"
        texto = p.texto
        if not self.sin_internet and not pagina_web.es_red_social(p.enlace):
            try:
                texto += " " + pagina_web.descargar(p.enlace).texto[:4000]
            except Exception:
                pass
        medidas, faltan = criterios.leer(texto)
        lugar = self.ubicador.ubicar(texto, medidas["tipo"])
        if lugar["en_ancash"] == "no":
            return "fuera_de_ancash"
        motivo, seguridad = self.clasificador.motivo_de(p.texto)
        datos = dict(fecha=fecha_hecho(p.texto, publicada).isoformat(), nombre=titulo_de(p),
                     provincia=lugar["provincia"] or PENDIENTE, distrito=lugar["distrito"] or PENDIENTE,
                     lugar=lugar["lugar"] or PENDIENTE, motivo=motivo, ente=criterios.ente(p.texto), **medidas,
                     latitud=lugar["latitud"], longitud=lugar["longitud"], origen=lugar["origen"],
                     palabras=palabras(p.texto[:700]), faltan=faltan)
        self._medir(datos)
        notas = []
        if decision == "revisar":
            notas.append("No está claro que sea una protesta en curso: confírmalo")
        if lugar["en_ancash"] != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        if lugar["aviso"]:
            notas.append(f"Ubicación: {lugar['aviso']}")
        if seguridad < .5:
            notas.append("Motivo poco seguro: confírmalo")
        if faltan:
            notas.append("La noticia no dice (va el valor más bajo): " + ", ".join(criterios.NOMBRES[k] for k in faltan))
        return dict(datos=datos, probabilidad=probabilidad, decision=decision, nota=" | ".join(notas))

    @staticmethod
    def _medir(datos):
        datos["puntaje"] = criterios.puntaje(datos)
        datos["impacto"] = criterios.impacto(datos["puntaje"])

    def mismo_hecho(self, a, b):
        """Mismo distrito y casi las mismas palabras, hasta una semana después del primer día."""
        try:
            dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
        except (KeyError, ValueError):
            return False
        da, db = clave(str(a.get("distrito"))), clave(str(b.get("distrito")))
        if dias > DIAS_MISMA:
            return False
        pa, pb = set(a.get("palabras") or ()), set(b.get("palabras") or ())
        menor = min(len(pa), len(pb))
        comunes = len(pa & pb)
        if da != db and clave(PENDIENTE) not in (da, db):   # otro distrito: solo si es casi la misma nota
            return dias <= 2 and comunes >= 8 and comunes / menor >= .7
        # El mismo grupo en la misma sede, con un día de diferencia: "paro" en un medio y "plantón" en otro.
        if dias <= 1 and comunes >= 3 and a.get("ente") and a.get("ente") == b.get("ente") \
                and a.get("lugar") == b.get("lugar") and clave(str(a.get("lugar"))) not in (da, clave(PENDIENTE)) \
                and not str(a.get("lugar")).startswith("Calles de"):
            return True
        return menor >= 3 and comunes >= 3 and comunes / menor >= (.4 if dias <= 2 else .5)

    def posible_repetida(self, a, b) -> bool:
        """El mismo día, y coincide lo que ambas dicen del grupo, el tipo y el distrito."""
        def visto(d):
            return (d["ente"] if d.get("ente") not in (None, "", "Ciudadanos") else None,   # "Ciudadanos": no lo dice
                    d.get("tipo") if "tipo" not in d.get("faltan", ()) else None,
                    clave(str(d["distrito"])) if d.get("distrito") not in (None, "", PENDIENTE) else None)
        return a.get("fecha") == b.get("fecha") and coinciden(*zip(visto(a), visto(b)))

    # --- lo que otra fuente del mismo hecho puede aportar (comun/alimentar.py) ---
    bloques = {k: (k,) for k in ("fecha", "motivo", "ente", *criterios.CRITERIOS)}
    contrastar = ("distrito", *criterios.CRITERIOS)

    def falta(self, datos, campo) -> bool:
        return (campo in datos.get("faltan", ()) or datos.get(campo) in (None, "", PENDIENTE)
                or (campo == "ente" and datos[campo] == "Ciudadanos"))   # "Ciudadanos": no dice quiénes

    def mejora(self, campo, datos, otro) -> bool:
        if campo == "fecha":   # cuenta el primer día
            return otro["fecha"] < datos["fecha"]
        if campo == "lugar":   # "Calles de Huaraz" o "Huaraz" frente a "UGEL de Huaraz"
            def general(d):
                return str(d["lugar"]).startswith("Calles de") or clave(d["lugar"]) in (clave(str(d.get(k))) for k in ("distrito", "provincia"))
            return general(datos) and not general(otro)
        return False

    def tras_alimentar(self, datos, tomados, devueltos):
        datos["faltan"] = [k for k in datos.get("faltan", ()) if k not in tomados] + [
            k for k in criterios.CRITERIOS if k in devueltos]
        self._medir(datos)

    def nota_vigente(self, datos, nota) -> str:
        partes = [p for p in nota.split(" | ") if p and not p.startswith("La noticia no dice")]
        if datos.get("faltan"):
            partes.append("La noticia no dice (va el valor más bajo): " + ", ".join(criterios.NOMBRES[k] for k in datos["faltan"]))
        return " | ".join(partes)

    def provisionales(self, datos, nota) -> dict:
        """Campos que conviene confirmar y por qué."""
        avisos = {k: "La noticia no lo dice: va el valor más bajo" for k in datos.get("faltan", ())}
        for parte in nota.split(" | "):
            if parte.startswith("Motivo"):
                avisos["motivo"] = "El modelo no está seguro"
            elif parte.startswith("Ubicación: "):
                avisos["distrito"] = parte.removeprefix("Ubicación: ").capitalize()
        return avisos

    def corregir(self, datos, forma):
        for k, _, opciones in self.campos:
            if k not in forma:
                continue
            v = str(forma[k] if forma[k] is not None else "").strip()
            if k in ("latitud", "longitud"):
                datos[k] = float(v) if v not in ("", "None") else None
            elif opciones and v not in opciones:
                raise ValueError(f"{k}: {v}")
            else:
                datos[k] = v or PENDIENTE
        self._medir(datos)

    def validar(self, datos) -> str:
        try:
            dt.date.fromisoformat(datos.get("fecha", ""))
        except ValueError:
            return "Revisa la fecha (AAAA-MM-DD)"
        if datos.get("motivo") not in MOTIVOS:
            return "Elige el motivo"
        if PENDIENTE in (datos.get("provincia"), datos.get("distrito")):
            return "Completa la provincia y el distrito"
        if datos.get("latitud") is None or datos.get("longitud") is None:
            return "Completa las coordenadas"
        return ""

    def _id(self, enlace) -> int:
        """El siguiente ID de la tabla. No renumera ni corrige los que ya tienen."""
        ruta = (self.raiz / self.cfg["bd"]).resolve()
        version = ruta.stat().st_mtime_ns
        if self._ids_de != version:
            self._ids, self._ids_de = {}, version
            self._mayor = max((f["ID"] for f in registro.filas(ruta, self.hoja) if isinstance(f["ID"], int)), default=0)
        return self._ids.setdefault(enlace, self._mayor + 1 + len(self._ids))

    def fila(self, d, enlace) -> dict:
        fecha = dt.date.fromisoformat(d["fecha"])
        dia, puntos = DIAS[fecha.weekday()], criterios.puntaje(d)
        fila = {
            "ID": self._id(enlace), "ID_FECHA": fecha, "NOMBRE_ID": d["nombre"], "ID_DEPARTAMENTO": "Ancash",
            "PROVINCIA": d["provincia"], "DISTRITO": d["distrito"], "LUGAR": d["lugar"], "LINK REFERNCIA": enlace,
            "LATITUD": d["latitud"], "LONGUITUD": d["longitud"], "MOTIVO": d["motivo"], "ENTE": d["ente"],
            "NIVEL DE IMPACTO": Calculada(puntos, "SUM(Tabla3[[#This Row],[TIPO]:[RESULTADOS_ECONMICOS]])"),
            "SEMANA": Calculada(dia), "DÍA": Calculada(dia),
            "CALIFICACIÓN": Calculada(criterios.impacto(puntos)),
            # Su fórmula compara "Impacto bajo" con "BAJO RIESGO" y siempre da 0: se respeta tal cual.
            "BAJO RIESGO": Calculada(0), "RIESGO MEDIO": Calculada(0), "RIESGO ALTO": Calculada(0),
        }
        for k, (columna_puntos, columna_texto, opciones) in criterios.CRITERIOS.items():
            fila[columna_puntos], fila[columna_texto] = opciones[d[k]], d[k]
        return fila
