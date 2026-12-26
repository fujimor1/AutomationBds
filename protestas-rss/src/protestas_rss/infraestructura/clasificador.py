"""Modelos propios, sin servicios externos: ¿es una protesta? y ¿cuál es el motivo?"""
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from ..dominio.reglas import decidir
from .texto import para_modelo

MOTIVOS = ("Laboral", "Infraestructura", "Justicia", "Política", "Inseguridad Ciudadana", "Educación", "Servicios",
           "Medioambiente", "Asistencia social")


def nuevo_modelo():
    return Pipeline([
        ("texto", FeatureUnion([
            ("palabras", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("letras", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True)),
        ])),
        ("clase", LogisticRegression(C=4, class_weight="balanced", max_iter=3000)),
    ])


class Clasificador:
    def __init__(self, ruta: Path | None = None, *, modelos=None):
        if modelos is None:
            if ruta is None or not Path(ruta).exists():
                raise ValueError(f"Falta el modelo {ruta}: ejecuta herramientas/entrenar_clasificador.py")
            import joblib

            modelos = joblib.load(ruta)
        self.protesta, self.motivo = modelos["protesta"], modelos["motivo"]

    def clasificar(self, texto: str) -> tuple[str, float]:
        probabilidad = float(self.protesta.predict_proba([para_modelo(texto)])[0][1])
        return decidir(probabilidad, texto), round(probabilidad, 3)

    def motivo_de(self, texto: str) -> tuple[str, float]:
        probabilidades = self.motivo.predict_proba([para_modelo(texto)])[0]
        i = probabilidades.argmax()
        return str(self.motivo.classes_[i]), float(probabilidades[i])
