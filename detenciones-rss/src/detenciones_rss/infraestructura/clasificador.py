"""Clasificador local del delito. Sin servicios externos."""
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import MultiLabelBinarizer

from ..dominio.delitos import ACTIVOS, PENDIENTE
from comun.infraestructura.texto import para_modelo

UMBRAL = 0.5   # desde aquí un delito se da por presente; si ninguno llega, queda pendiente


def entrenar(textos: list[str], delitos: list[set[str]]):
    """Devuelve (modelo, nombres de categoría). Admite varios delitos por noticia.

    Las noticias de otros delitos se quedan como ejemplos de "ninguno de los seis".
    """
    binario = MultiLabelBinarizer(classes=list(ACTIVOS))
    modelo = Pipeline([
        ("texto", FeatureUnion([
            ("palabras", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("letras", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3,
                                       sublinear_tf=True)),
        ])),
        ("clase", OneVsRestClassifier(LogisticRegression(C=4, class_weight="balanced", max_iter=3000))),
    ])
    modelo.fit([para_modelo(t) for t in textos], binario.fit_transform([d & set(ACTIVOS) for d in delitos]))
    return modelo, list(binario.classes_)


def elegir(probabilidades, nombres) -> list[tuple[str, float]]:
    orden = sorted(zip(nombres, map(float, probabilidades)), key=lambda par: -par[1])
    return [par for par in orden if par[1] >= UMBRAL] or [(PENDIENTE, orden[0][1])]


class ClasificadorDelitos:
    def __init__(self, ruta: Path):
        if not Path(ruta).exists():
            raise ValueError(f"Falta el modelo {ruta}: ejecuta herramientas/entrenar_clasificador.py")
        import joblib

        self.modelo, self.nombres = joblib.load(ruta)

    def clasificar(self, texto: str) -> list[tuple[str, float]]:
        return elegir(self.modelo.predict_proba([para_modelo(texto)])[0], self.nombres)
