"""Enciende el front:  python -X utf8 -m front [--puerto 8000]   (desde la raíz del proyecto)."""
import argparse

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=8000)
    uvicorn.run("front.app:app", host="127.0.0.1", port=ap.parse_args().puerto, access_log=False)
