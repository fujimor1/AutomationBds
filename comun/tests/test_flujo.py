"""El llenado sobre una tabla de prueba: no usa las BD reales."""
import datetime as dt
import shutil
import tempfile
import unittest
from pathlib import Path

import openpyxl
from openpyxl.worksheet.table import Table, TableFormula

from comun.componer import crear
from comun.dominio.publicacion import Publicacion
from comun.infraestructura import excel_tabla


class Adaptador:
    hoja, tabla = "H", "T"
    enlaces_bd, hechos_bd = {"https://a.pe/vieja"}, []

    def preparar(self, bd): ...

    def procesar(self, p, fecha):
        return dict(datos={"fecha": fecha.date().isoformat(), "nombre": p.titulo}, probabilidad=1, decision="si", nota="")

    def mismo_hecho(self, a, b):
        return a["nombre"] == b["nombre"]

    def corregir(self, datos, forma):
        datos.update(forma)

    def validar(self, datos):
        return ""

    def fila(self, d, enlace):
        return {"ID_FECHA": dt.date.fromisoformat(d["fecha"]), "NOMBRE": d["nombre"], "LINK": enlace}


class FlujoTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.title = "H"
        hoja.append(["ID", "ID_FECHA", "NOMBRE", "LINK"])
        hoja.append([1, dt.date(2026, 1, 1), "Ana", "https://a.pe/vieja"])
        tabla = Table(displayName="T", ref="A1:D2")
        tabla._initialise_columns()
        for columna, nombre in zip(tabla.tableColumns, ["ID", "ID_FECHA", "NOMBRE", "LINK"]):
            columna.name = nombre
        tabla.tableColumns[0].calculatedColumnFormula = TableFormula(attr_text="ROW()-1")
        hoja.add_table(tabla)
        libro.save(self.dir / "bd.xlsx")
        self.auto = crear(self.dir, {"bd": "bd.xlsx", "base": "data/c.sqlite3",
                                     "busqueda": {"desde": "2026-01-01", "hasta": "2026-12-31"}}, Adaptador())

    def publicaciones(self):
        return [Publicacion(f"https://a.pe/{n}", t, "", "2026-12-20T10:00:00-05:00", "x")
                for n, t in (("vieja", "Ana"), ("1", "Luis"), ("2", "Luis"))]

    def test_flujo_completo(self):
        r = self.auto.consultar(self.publicaciones())
        self.assertEqual((1, 1, 1), (r["ya_en_la_bd"], r["nuevas"], r["duplicados"]))
        with self.auto.almacen() as a:
            id_ = a.lista("por_revisar")[0]["id"]
        self.assertEqual("", self.auto.guardar(id_, {}, "aprobado"))
        _, huella = self.auto.pendientes()
        with self.assertRaises(ValueError):
            self.auto.llenar("otra", "yo")
        self.assertEqual(1, self.auto.llenar(huella, "yo"))
        hoja = openpyxl.load_workbook(self.dir / "bd.xlsx")["H"]
        self.assertEqual(("=ROW()-1", "Luis"), (hoja["A3"].value, hoja["C3"].value))
        self.assertEqual("A1:D3", hoja.tables["T"].ref)
        self.assertEqual(1, len(list((self.dir / "data/respaldos_excel").glob("*.xlsx"))))
        # Repetir la escritura del mismo enlace no duplica la fila.
        excel_tabla.agregar_filas(self.dir / "bd.xlsx", "H", "T", [("https://a.pe/1", {"NOMBRE": "Luis"})])
        self.assertEqual("A1:D3", openpyxl.load_workbook(self.dir / "bd.xlsx")["H"].tables["T"].ref)

    def test_formula_que_la_tabla_no_declara(self):
        excel_tabla.agregar_filas(self.dir / "bd.xlsx", "H", "T", [("x", {"NOMBRE": excel_tabla.Calculada(5, "2+3")})])
        self.assertEqual("=2+3", openpyxl.load_workbook(self.dir / "bd.xlsx")["H"]["C3"].value)
        self.assertEqual(5, openpyxl.load_workbook(self.dir / "bd.xlsx", data_only=True)["H"]["C3"].value)

    def test_excel_abierto_no_se_toca(self):
        (self.dir / "~$bd.xlsx").write_text("")
        with self.assertRaises(excel_tabla.ExcelOcupado):
            excel_tabla.agregar_filas(self.dir / "bd.xlsx", "H", "T", [("x", {"NOMBRE": "Eva"})])


if __name__ == "__main__":
    unittest.main()
