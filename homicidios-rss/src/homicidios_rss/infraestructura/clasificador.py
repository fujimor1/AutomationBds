"""Clasificador local "¿la noticia reporta un homicidio?". Sin servicios externos."""
from pathlib import Path

from ..dominio.reglas import decidir
from .texto import para_modelo


class ClasificadorHomicidios:
    def __init__(self, modelo: Path | None = None, *, predictor=None):
        if predictor is None:
            if modelo is None or not Path(modelo).exists():
                raise ValueError(f"Falta el modelo {modelo}: ejecuta herramientas/entrenar_clasificador.py")
            import joblib

            predictor = joblib.load(modelo)
        self.predictor = predictor

    def clasificar(self, titulo: str, descripcion: str = "") -> dict:
        texto = " ".join(p for p in (titulo, descripcion) if p)
        probabilidad = float(self.predictor.predict_proba([para_modelo(texto)])[0][1])
        return {"decision": decidir(probabilidad, texto), "probabilidad": round(probabilidad, 3)}
