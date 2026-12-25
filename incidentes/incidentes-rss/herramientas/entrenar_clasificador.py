"""Entrena el clasificador "accidente vehicular sí/no" y muestra cuánto acierta."""
import csv
import re
import sqlite3
import sys
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from incidentes_rss.infraestructura.local.reglas import decidir  # noqa: E402
from incidentes_rss.infraestructura.local.texto import para_modelo  # noqa: E402

MODELO = PROYECTO / "data" / "modelo_accidentes.joblib"
HOJA = PROYECTO.parent / "prueba_clasificador" / "revision" / "por_revisar.csv"


def datos_locales():
    uri = (PROYECTO / "data" / "incidentes.sqlite3").as_uri() + "?mode=ro&immutable=1"
    base = sqlite3.connect(uri, uri=True)
    historico = base.execute(
        "select titulo, motivo = 'ACCIDENTE VEHICULAR', fecha from incidentes "
        "where id like 'historico-%' and titulo <> '' order by fecha").fetchall()
    negativos, positivos = [], []
    for titulo, descripcion, estado, motivo in base.execute(
            "select titulo, descripcion, estado, motivo from publicaciones "
            "where estado <> 'historico' and length(descripcion) > 40 "
            # No aprende de sus propias respuestas.
            "and coalesce(json_extract(candidato, '$.origen'), '') <> 'local'"):
        texto = f"{titulo} {descripcion}"
        if estado in ("registrado", "vinculado"):
            positivos.append((texto, 1))
        # Solo descartes donde consta que no había accidente (no los descartados por fecha o zona).
        elif estado == "descartado" and re.search(
                r"(no (se )?(menciona|reporta|informa)|sin indicios|ni sugiere).*accidente|"
                r"accidente.*no ", motivo, re.I):
            negativos.append((texto, 0))
    return historico, negativos, positivos


def revisados():
    """Solo lo que confirmó una persona: en el panel o en la hoja de la prueba."""
    uri = (PROYECTO / "data" / "incidentes.sqlite3").as_uri() + "?mode=ro"
    base = sqlite3.connect(uri, uri=True)
    ejemplos = [
        (f"{titulo} {descripcion}", int(estado != "descartado"))
        for titulo, descripcion, estado in base.execute(
            "select p.titulo, p.descripcion, i.estado_revision from publicaciones p "
            "join incidentes i on i.id = p.incidente_id where i.id not like 'historico-%' "
            "and i.estado_revision in ('aprobado', 'descartado')")
    ]
    # Lo decidido con los botones de "Por aclarar".
    bitacora = PROYECTO / "data" / "decisiones_personas.csv"
    if bitacora.exists():
        with bitacora.open(encoding="utf-8-sig", newline="") as archivo:
            ejemplos += [(f"{f['titulo']} {f['descripcion']}", int(f["accion"] != "no_es_accidente"))
                         for f in csv.DictReader(archivo)]
    if HOJA.exists():
        with HOJA.open(encoding="utf-8-sig", newline="") as archivo:
            for fila in csv.DictReader(archivo):
                etiqueta = {"si": 1, "sí": 1, "no": 0}.get(
                    (fila.get("correcto_es_accidente") or "").strip().lower())
                if etiqueta is not None:
                    ejemplos.append((fila["contenido"], etiqueta))
    return ejemplos


def entrenar(ejemplos):
    modelo = Pipeline([
        ("texto", FeatureUnion([
            ("palabras", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("letras", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3,
                                       sublinear_tf=True)),
        ])),
        ("clase", LogisticRegression(C=4, class_weight="balanced", max_iter=3000)),
    ])
    textos = [para_modelo(t) for t, _ in ejemplos]
    return modelo.fit(textos, [e for _, e in ejemplos])


def medir(nombre, modelo, ejemplos):
    if not ejemplos:
        return
    probabilidades = modelo.predict_proba([para_modelo(t) for t, _ in ejemplos])[:, 1]
    reales = [e for _, e in ejemplos]
    # Cuenta como detectado lo que termina en "accidente" o en "revisar".
    dichos = [int(decidir(p, t) != "no") for p, (t, _) in zip(probabilidades, ejemplos)]
    vn, fp, fn, vp = confusion_matrix(reales, dichos, labels=[0, 1]).ravel()
    print(f"\n{nombre}: {len(ejemplos)} casos")
    if vp + fn:
        print(f"  accidentes detectados: {vp} de {vp + fn} ({vp / (vp + fn):.1%})")
    if vn + fp:
        print(f"  no accidentes marcados por error: {fp} de {vn + fp} ({fp / (vn + fp):.1%})")


def main():
    historico, negativos, positivos = datos_locales()
    # Prueba honesta: se entrena con lo antiguo y se mide con el 20% más reciente.
    corte = int(len(historico) * 0.8)
    previos = {para_modelo(t) for t, _, _ in historico[:corte]}
    prueba_hist = [(t, e) for t, e, _ in historico[corte:] if para_modelo(t) not in previos]
    neg_entrena, neg_prueba = train_test_split(negativos, test_size=0.25, random_state=7)
    base = [(t, e) for t, e, _ in historico[:corte]] + neg_entrena
    modelo = entrenar(base)
    print(f"Histórico: {len(historico)} | no accidentes del RSS: {len(negativos)} | "
          f"accidentes del RSS: {len(positivos)}")
    medir("Histórico reciente (textos cortos)", modelo, prueba_hist)
    medir("Publicaciones sin accidente del RSS", modelo, neg_prueba)
    medir("Accidentes del RSS que el modelo no vio", modelo, positivos)

    humanos = revisados()
    final = [(t, e) for t, e, _ in historico] + negativos + positivos + humanos * 3
    joblib.dump(entrenar(final), MODELO)
    print(f"\nModelo guardado con {len(final)} ejemplos ({len(humanos)} revisados por una persona).")


if __name__ == "__main__":
    main()
