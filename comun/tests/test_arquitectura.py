"""Las capas de cada módulo: dominio <- aplicacion <- infraestructura, y ningún módulo depende de otro."""
import ast
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MODULOS = {"incidentes": RAIZ / "incidentes" / "incidentes-rss" / "src" / "incidentes_rss",
           **{m: RAIZ / f"{m}-rss" / "src" / f"{m}_rss" for m in ("homicidios", "detenciones", "protestas")}}
# Lo que solo puede usar la infraestructura.
TECNICO = {"sqlite3", "openpyxl", "lxml", "sklearn", "joblib", "urllib.request", "comun.almacen", "comun.excel_tabla",
           "comun.fuentes", "comun.pagina_web", "comun.panel", "comun.servicio"}
PROHIBIDO = {"dominio": ("aplicacion", "infraestructura", "adaptador"), "aplicacion": ("infraestructura", "adaptador")}
COMPLETOS = ("incidentes", "protestas")   # ya tienen las tres capas


def importados(archivo: Path, paquete: Path):
    """Los módulos que importa, con los relativos resueltos."""
    partes = archivo.relative_to(paquete.parent).with_suffix("").parts
    for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            yield from (a.name for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            base = ".".join([*(partes[:-nodo.level] if nodo.level else ()), *filter(None, [nodo.module])])
            yield base
            yield from (f"{base}.{a.name}" for a in nodo.names)


def dentro(nombre: str, de: str) -> bool:
    return nombre == de or nombre.startswith(de + ".")


class ArquitecturaTests(unittest.TestCase):
    def revisar(self, paquete, carpeta, prohibidos):
        malos = {f"{a.relative_to(paquete)} -> {n}" for a in (paquete / carpeta).rglob("*.py")
                 for n in importados(a, paquete) if any(dentro(n, p) for p in prohibidos)}
        self.assertEqual(set(), malos)

    def test_las_reglas_no_dependen_de_lo_tecnico(self):
        for modulo, paquete in MODULOS.items():
            for capa, otras in PROHIBIDO.items():
                with self.subTest(modulo=modulo, capa=capa):
                    self.revisar(paquete, capa, TECNICO | {f"{paquete.name}.{o}" for o in otras})

    def test_ningun_modulo_importa_a_otro(self):
        for modulo, paquete in MODULOS.items():
            with self.subTest(modulo=modulo):
                self.revisar(paquete, ".", {p.name for p in MODULOS.values()} - {paquete.name} | {"front"})

    def test_tienen_las_tres_capas(self):
        for modulo in COMPLETOS:
            for parte in ("dominio", "aplicacion/puertos.py", "infraestructura"):
                self.assertTrue((MODULOS[modulo] / parte).exists(), f"{modulo}: falta {parte}")


if __name__ == "__main__":
    unittest.main()
