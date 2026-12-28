"""Entrena los dos modelos (¿es una protesta? y motivo) y muestra cuánto aciertan.

Ejemplos: los casos de la BD (solo se lee), noticias del RSS sin relación, las etiquetadas a mano
(data/entrenamiento/etiquetas_rss.csv) y lo decidido en el panel, que pesa el triple.

Uso (desde protestas-rss):  python -X utf8 herramientas\\entrenar_clasificador.py
"""
import collections
import csv
import sqlite3
import sys
from pathlib import Path

import joblib

PROYECTO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROYECTO / "src"), str(PROYECTO.parent)]

from comun import cli  # noqa: E402
from protestas_rss.dominio.reglas import decidir, evaluar  # noqa: E402
from protestas_rss.infraestructura import bd  # noqa: E402
from protestas_rss.infraestructura.clasificador import nuevo_modelo  # noqa: E402
from comun.infraestructura.texto import para_modelo  # noqa: E402

def leer(nombre):
    ruta = PROYECTO / cli.configuracion(PROYECTO).get("entrenamiento", "data/entrenamiento") / nombre
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def personas(base):
    """Lo decidido en el panel: (texto, es protesta, motivo)."""
    if not base.exists():
        return []
    with sqlite3.connect(base.as_uri() + "?mode=ro", uri=True) as db:
        return [(f"{t} {d}", int(e != "rechazado"), m) for t, d, e, m in db.execute(
            "select titulo, descripcion, estado, json_extract(datos,'$.motivo') from casos "
            "where estado in ('aprobado','exportado','rechazado')")]


def ajustar(ejemplos):
    return nuevo_modelo().fit([para_modelo(t) for t, _ in ejemplos], [e for _, e in ejemplos])


def main():
    cfg = cli.configuracion(PROYECTO)
    filas = sorted((f for f in bd.filas((PROYECTO / cfg["bd"]).resolve(), cfg["hoja"]) if f["NOMBRE_ID"]),
                   key=lambda f: f["ID_FECHA"])
    positivos = [(str(f["NOMBRE_ID"]), 1) for f in filas]
    # Se entrena con el titular solo y con el texto completo: la BD guarda titulares cortos.
    ajenas = [r for r in leer("noticias_rss.csv") if not evaluar(f"{r['titulo']} {r['descripcion']}")["hecho"]]
    negativos = [(f"{r['titulo']} {r['descripcion']}", 0) for r in ajenas] + [(r["titulo"], 0) for r in ajenas[::2]]
    manuales = [(f"{r['titulo']} {r['descripcion']}", int(r["es_protesta"] == "si")) for r in leer("etiquetas_rss.csv")
                if r["es_protesta"] in ("si", "no")]
    corte = int(len(positivos) * .8)
    print(f"Casos de la BD: {len(positivos)} | noticias ajenas: {len(ajenas)} | etiquetadas a mano: {len(manuales)}")

    # Medición: el modelo no ha visto ni el 20 % más reciente de la BD ni las etiquetadas a mano.
    prueba = ajustar(positivos[:corte] + negativos)
    for nombre, ejemplos in (("BD, 20 % más reciente (solo titular)", positivos[corte:]),
                             ("RSS a mano: protestas", [e for e in manuales if e[1]]),
                             ("RSS a mano: no lo son", [e for e in manuales if not e[1]])):
        if ejemplos:
            ps = prueba.predict_proba([para_modelo(t) for t, _ in ejemplos])[:, 1]
            print(f"  {nombre:38} {len(ejemplos):4}: prob>=0.5 {sum(ps >= .5):4} |",
                  dict(collections.Counter(decidir(p, t) for p, (t, _) in zip(ps, ejemplos))))
            if "-v" in sys.argv and "RSS" in nombre:
                for p, (t, e) in zip(ps, ejemplos):
                    if (decidir(p, t) in ("protesta", "revisar")) != bool(e) or decidir(p, t) == "revisar":
                        print("     ", decidir(p, t), round(p, 2), evaluar(t), t[:150])

    con_motivo = [(str(f["NOMBRE_ID"]), m) for f in filas if (m := bd.motivo(f["MOTIVO"]))]
    corte_m = int(len(con_motivo) * .8)
    modelo_m, nuevos = ajustar(con_motivo[:corte_m]), con_motivo[corte_m:]
    pm = modelo_m.predict_proba([para_modelo(t) for t, _ in nuevos])
    dichos = [(modelo_m.classes_[p.argmax()], p.max(), real) for p, (_, real) in zip(pm, nuevos)]
    seguros = [d for d in dichos if d[1] >= .5]
    print(f"  Motivo: acierta {sum(d == r for d, _, r in dichos) / len(dichos):.0%} de {len(dichos)}; cuando está seguro, "
          f"{sum(d == r for d, _, r in seguros) / max(1, len(seguros)):.0%} de {len(seguros)}")

    humanos = personas(PROYECTO / cfg["base"])
    final = positivos + negativos + manuales * 3 + [(t, e) for t, e, _ in humanos] * 3
    motivos = con_motivo + [(t, m) for t, e, m in humanos if e and bd.motivo(m)] * 3
    joblib.dump({"protesta": ajustar(final), "motivo": ajustar(motivos)}, PROYECTO / cfg["modelo"])
    print(f"Modelo guardado con {len(final)} ejemplos ({len(humanos)} revisados en el panel).")


if __name__ == "__main__":
    main()
