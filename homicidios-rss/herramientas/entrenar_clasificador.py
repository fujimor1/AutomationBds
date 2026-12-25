"""Entrena el clasificador "homicidio sí/no" y muestra cuánto acierta.

Usa: artículos de la BD (con su titular solo), publicaciones del RSS, las dudosas etiquetadas
(por_revisar_abd.csv manda sobre etiquetas_ia.csv) y lo decidido en el panel (pesa el triple).

Uso (desde homicidios-rss):  python -X utf8 herramientas\\entrenar_clasificador.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import FeatureUnion, Pipeline

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from homicidios_rss.dominio.reglas import decidir, evaluar  # noqa: E402
from homicidios_rss.infraestructura.texto import para_modelo  # noqa: E402

DATOS = PROYECTO / "data" / "entrenamiento"
MODELO = PROYECTO / "data" / "modelo_homicidios.joblib"
BASE = PROYECTO / "data" / "homicidios.sqlite3"
# Un artículo web es mucho más largo que una publicación del RSS: se usa solo su comienzo.
LARGO_ARTICULO = 500


def leer(nombre):
    ruta = DATOS / nombre
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def personas():
    """Lo decidido en el panel: aprobado o exportado = homicidio; rechazado = no."""
    if not BASE.exists():
        return []
    base = sqlite3.connect(BASE.as_uri() + "?mode=ro", uri=True)
    return [(f"{t} {d}", int(e != "rechazado")) for t, d, e in base.execute(
        "select titulo, descripcion, estado from casos where estado in ('aprobado', 'exportado', 'rechazado')")]


def cargar():
    """[(texto, etiqueta, grupo, origen)]. El grupo evita que copias de una noticia caigan en partes distintas."""
    ejemplos = []
    for fila in leer("positivos_web.csv"):
        if not fila["error"] and len(fila["texto"]) > 200:
            ejemplos.append((f"{fila['titulo']} {fila['texto'][:LARGO_ARTICULO]}", 1, fila["enlace"], "web"))
            if len(fila["titulo"]) > 25:   # el titular solo: un "sí" corto, parecido a una publicación
                ejemplos.append((fila["titulo"], 1, fila["enlace"], "titular"))
    for fila in leer("negativos_abd.csv"):
        texto = f"{fila['titulo']} {fila['descripcion']}"
        if not evaluar(texto)[0]:   # fuera los homicidios que se colaron escritos con letras disfrazadas
            ejemplos.append((texto, 0, fila["fecha"][:10], "rss"))
    humanas = {r["enlace"]: r["es_homicidio"].strip().lower() for r in leer("por_revisar_abd.csv")}
    asistente = {r["enlace"]: r["es_homicidio"] for r in leer("etiquetas_ia.csv")}
    for fila in leer("por_revisar_abd.csv"):
        marca = humanas[fila["enlace"]] or asistente.get(fila["enlace"], "")
        if marca in ("si", "sí", "no"):   # manda lo que conteste una persona
            ejemplos.append((f"{fila['titulo']} {fila['descripcion']}", int(marca != "no"),
                             fila["fecha"][:10], "rss-dudoso"))
    return ejemplos


def nuevo_modelo():
    return Pipeline([
        ("texto", FeatureUnion([
            ("palabras", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("letras", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3,
                                       sublinear_tf=True)),
        ])),
        ("clase", LogisticRegression(C=4, class_weight="balanced", max_iter=3000)),
    ])


def main():
    ejemplos = cargar()
    textos = [para_modelo(t) for t, *_ in ejemplos]
    etiquetas = [e for _, e, _, _ in ejemplos]
    print(f"Positivos: {sum(etiquetas)} | negativos: {len(etiquetas) - sum(etiquetas)}")
    if sum(etiquetas) < 30:
        sys.exit("Faltan positivos: termina la descarga (herramientas/descargar_enlaces.py).")

    # Cada texto se predice con un modelo que no vio ni ese texto ni otros de su grupo.
    probabilidades = cross_val_predict(
        nuevo_modelo(), textos, etiquetas, method="predict_proba", groups=[g for *_, g, _ in ejemplos],
        cv=StratifiedGroupKFold(5, shuffle=True, random_state=7))[:, 1]
    for origen in ("rss-dudoso", "rss", "web", "titular"):
        for clase, nombre in ((1, "homicidios"), (0, "no homicidios")):
            dichos = [decidir(p, t) for p, (t, e, _, o) in zip(probabilidades, ejemplos) if o == origen and e == clase]
            if dichos:
                print(f"  {origen:10} {nombre:13} {len(dichos):5}: homicidio={dichos.count('homicidio')} "
                      f"revisar={dichos.count('revisar')} no={dichos.count('no')}")

    humanos = personas()
    final_t = textos + [para_modelo(t) for t, _ in humanos] * 3   # lo revisado por una persona pesa el triple
    final_e = etiquetas + [e for _, e in humanos] * 3
    joblib.dump(nuevo_modelo().fit(final_t, final_e), MODELO)
    print(f"Modelo guardado con {len(final_e)} ejemplos ({len(humanos)} revisados por una persona).")


if __name__ == "__main__":
    main()
