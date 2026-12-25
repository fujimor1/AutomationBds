"""Mide la geocodificación sin modificar la base.

  python herramientas/evaluar_geocodificacion.py --verificados data/evaluacion_ancash.csv --sin-catalogo
  python herramientas/evaluar_geocodificacion.py --pendientes

--osm activa OpenStreetMap solo en esta ejecución. --selector usa OpenAI (OPENAI_API_KEY).
"""
import argparse
import csv
import json
import logging
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from incidentes_rss.__main__ import crear_geocodificador
from incidentes_rss.dominio.incidente import PISTAS_LITERALES, Ubicacion, pistas_de
from incidentes_rss.infraestructura.configuracion import Configuracion
from incidentes_rss.infraestructura.geografia import CatalogoUbigeo
from incidentes_rss.infraestructura.texto_geografico import distancia_metros

PROYECTO = Path(__file__).resolve().parents[1]


def mapa(lat, lon):
    return f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"


def verificados(ruta, geo, catalogo):
    errores, total = [], 0
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            total += 1
            ubicacion = catalogo.resolver(fila["departamento"], fila["provincia"], fila["distrito"])
            detalles = {campo: fila[campo] for campo in
                        ("lugar", "referencia", "ruta", "kilometro", *PISTAS_LITERALES) if fila.get(campo)}
            detalles["precision_lugar"] = "puntual"
            hallado = geo.buscar(ubicacion, pistas_de(detalles, fila.get("contexto", "")))
            nombre = fila.get("lugar") or fila.get("referencia") or ubicacion.distrito or ubicacion.provincia
            if not hallado:
                print(f"{nombre}: sin resultado")
                continue
            metros = distancia_metros((hallado.latitud, hallado.longitud),
                                      (float(fila["latitud"]), float(fila["longitud"])))
            errores.append((metros, hallado.precision))
            print(f"{nombre}: {hallado.precision}, a {metros:,.0f} m  {mapa(hallado.latitud, hallado.longitud)}")
    puntuales = [m for m, precision in errores if precision != "administrativa"]
    print(f"\nCasos: {total} | con punto específico: {len(puntuales)} | "
          f"a menos de 500 m: {sum(m <= 500 for m in puntuales)} | "
          f"a menos de 2 km: {sum(m <= 2000 for m in puntuales)}")


def pendientes(config, geo):
    uri = config.base.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        filas = db.execute("SELECT * FROM incidentes WHERE exportado=0").fetchall()
    mejoras = 0
    for fila in filas:
        detalles = json.loads(fila["detalles"])
        ubicacion = Ubicacion(fila["ubigeo"], fila["departamento"], fila["provincia"], fila["distrito"])
        if "ubicacion_en_revision" in detalles:
            hallado = geo.respaldo_administrativo(ubicacion)
        else:
            hallado = geo.buscar(ubicacion, pistas_de(detalles, fila["titulo"]))
        antes = detalles.get("precision_coordenadas", "sin punto")
        despues = hallado.precision if hallado else "sin punto"
        mejora = antes in ("administrativa", "sin punto") and despues in ("referencia", "exacta")
        mejoras += mejora
        print(f"[{fila['distrito'] or fila['provincia']}] "
              f"{detalles.get('lugar') or detalles.get('referencia') or 'sin pista'}: {antes} -> {despues}")
        if mejora:
            print(f"    {mapa(hallado.latitud, hallado.longitud)}  ({hallado.fuente[:80]})")
    print(f"\nPendientes: {len(filas)} | pasan a un punto específico: {mejoras} (verificar en el mapa)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--verificados", type=Path)
    grupo.add_argument("--pendientes", action="store_true")
    parser.add_argument("--osm", action="store_true")
    parser.add_argument("--selector", action="store_true")
    parser.add_argument("--sin-catalogo", action="store_true", help="Ignora los lugares del catálogo local")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="    aviso: %(message)s")
    config = Configuracion.cargar(PROYECTO / "config/automatizacion.toml")
    if args.osm:
        config = replace(config, consultar_osm=True)
    geo = crear_geocodificador(config, selector_activo=args.selector)
    if args.sin_catalogo:
        geo.puntos = [(fila, punto) for fila, punto in geo.puntos if fila["tipo"] != "lugar"]
    if args.pendientes:
        pendientes(config, geo)
    else:
        verificados(args.verificados, geo, CatalogoUbigeo(config.ubigeo))


if __name__ == "__main__":
    main()
