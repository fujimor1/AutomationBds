"""Entrena el clasificador de delitos y muestra cuánto acierta.

Prueba honesta: se entrena con las noticias antiguas y se mide con el 20 % más reciente.
Uso (desde detenciones-rss):  python -X utf8 herramientas\\entrenar_clasificador.py
"""
import collections
import sys
import tomllib
from pathlib import Path

import joblib

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from detenciones_rss.dominio.delitos import ACTIVOS, PENDIENTE  # noqa: E402
from detenciones_rss.infraestructura.bd import ejemplos  # noqa: E402
from detenciones_rss.infraestructura.clasificador import elegir, entrenar  # noqa: E402
from detenciones_rss.infraestructura.texto import para_modelo  # noqa: E402


def main():
    cfg = tomllib.loads((PROYECTO / "config" / "config.toml").read_text(encoding="utf-8"))
    datos = ejemplos(PROYECTO / cfg["bd"], cfg["hoja"])
    textos, delitos = [d["texto"] for d in datos], [d["delitos"] for d in datos]
    corte = int(len(datos) * 0.8)
    modelo, nombres = entrenar(textos[:corte], delitos[:corte])
    probabilidades = modelo.predict_proba([para_modelo(t) for t in textos[corte:]])

    total, acierto, principal, con_delito = collections.Counter(), collections.Counter(), 0, 0
    dichos, correctos = collections.Counter(), collections.Counter()
    otros, otros_pendientes = 0, 0
    for fila, todos in zip(probabilidades, delitos[corte:]):
        reales = todos & set(ACTIVOS)
        elegidos = [n for n, _ in elegir(fila, nombres)]
        if reales:
            con_delito += 1
            principal += elegidos[0] in reales
        else:
            otros += 1
            otros_pendientes += elegidos == [PENDIENTE]
        total.update(reales)
        acierto.update(reales & set(elegidos))
        dichos.update(n for n in elegidos if n != PENDIENTE)
        correctos.update(reales & set(elegidos))
    print(f"Noticias: {len(datos)} | entrenamiento: {corte} | prueba: {len(datos) - corte} "
          f"(desde {datos[corte]['fecha']})")
    print(f"Con alguno de los seis delitos: principal correcto en {principal / con_delito:.1%} de {con_delito}")
    print(f"De otros delitos: {otros_pendientes} de {otros} quedan PENDIENTE\n")
    print(f"{'delito':32}{'casos':>7}{'detecta':>9}{'al decirlo acierta':>20}")
    for nombre, n in total.most_common():
        preciso = f"{correctos[nombre] / dichos[nombre]:.0%}" if dichos[nombre] else "-"
        print(f"{nombre:32}{n:7}{acierto[nombre] / n:9.0%}{preciso:>20}")

    joblib.dump(entrenar(textos, delitos), PROYECTO / cfg["modelo"])
    print(f"\nModelo guardado con todas las noticias en {cfg['modelo']}")


if __name__ == "__main__":
    main()
