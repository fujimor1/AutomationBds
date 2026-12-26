"""Baja el texto de los enlaces web de BD_Homicidios.xlsx para entrenar el clasificador.

Uso (desde homicidios-rss):  .venv\\Scripts\\python.exe -X utf8 herramientas\\descargar_enlaces.py
Reanuda donde se quedó: los enlaces ya guardados no se piden otra vez.
"""
import csv
import sys
import time
from pathlib import Path

import openpyxl

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

sys.path.insert(0, str(PROYECTO.parent))
from comun.infraestructura.pagina_web import descargar, es_red_social  # noqa: E402

EXCEL = PROYECTO.parent / "bds" / "BD_Homicidios.xlsx"
SALIDA = PROYECTO / "data" / "entrenamiento" / "positivos_web.csv"
CAMPOS = ["enlace", "departamento", "provincia", "movil", "titulo", "texto", "error"]
PAUSA = 2.0


def enlaces() -> list[dict]:
    hoja = openpyxl.load_workbook(EXCEL, read_only=True, data_only=True)["Homicidios"]
    filas = list(hoja.iter_rows(values_only=True))
    ix = {n: i for i, n in enumerate(filas[0])}
    vistos, salida = set(), []
    for fila in filas[1:]:
        enlace = (fila[ix["LINK"]] or "").strip()
        if not enlace or enlace in vistos or es_red_social(enlace):
            continue
        vistos.add(enlace)
        salida.append({
            "enlace": enlace,
            "departamento": (fila[ix["ID_DEPARTAMENTO"]] or "").strip(),
            "provincia": (fila[ix["ID_PROVINCIA"]] or "").strip(),
            "movil": (fila[ix["MOVIL"]] or "").strip(),
        })
    return salida


def main():
    pendientes = enlaces()
    hechos = set()
    if SALIDA.exists():
        with SALIDA.open(encoding="utf-8-sig", newline="") as f:
            hechos = {fila["enlace"] for fila in csv.DictReader(f)}
    nuevo = not SALIDA.exists()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    print(f"{len(pendientes)} enlaces web; {len(hechos)} ya descargados", flush=True)
    with SALIDA.open("a", encoding="utf-8-sig", newline="") as f:
        escritor = csv.DictWriter(f, CAMPOS)
        if nuevo:
            escritor.writeheader()
        for n, datos in enumerate((d for d in pendientes if d["enlace"] not in hechos), 1):
            try:
                pagina = descargar(datos["enlace"])
                fila = {**datos, "titulo": pagina.titulo, "texto": pagina.texto, "error": ""}
            except Exception as error:  # noqa: BLE001 - se anota y se sigue con el siguiente
                fila = {**datos, "titulo": "", "texto": "", "error": f"{type(error).__name__}: {error}"[:120]}
            escritor.writerow(fila)
            f.flush()
            if n % 20 == 0:
                print(f"  {n} procesados", flush=True)
            time.sleep(PAUSA)
    print("Listo.", flush=True)


if __name__ == "__main__":
    main()
