import logging

from .subir import direccion, subir

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
if not direccion():
    raise SystemExit("Falta BD_SQL_URL (o postgres/.env.bd)")
print("Nuevos en PostgreSQL:", subir())
