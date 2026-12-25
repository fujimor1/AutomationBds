from pathlib import Path
def cambia(p, viejo, nuevo):
    p = Path(p); t = p.read_text(encoding="utf-8"); assert t.count(viejo) == 1, (p.name, viejo)
    p.write_text(t.replace(viejo, nuevo), encoding="utf-8")
f = "src/incidentes_rss/infraestructura/local/frases.py"
cambia(f, '''def _primera(patron: str, texto: str) -> tuple[str, str]:
    for m in re.finditer(rf"\b({patron}) ((?:(?i:de|del|la|las|los|el) )*{NOMBRE})", texto):
        nombre = recortar(m.group(2))
        if nombre and simple(nombre.split()[-1]) not in GENERICOS:
            return f"{m.group(1)} {nombre}", nombre
    return "", ""''', '''# "el sector Salud" es un rubro, no un paraje.
RUBROS = {"salud", "educacion", "publico", "privado", "agrario", "minero", "transporte", "energia",
          "interior", "justicia", "construccion", "turismo", "productivo", "pesquero"}


def _primera(patron: str, texto: str) -> tuple[str, str]:
    for m in re.finditer(rf"\b({patron}) ((?:(?i:de|del) )?)({NOMBRE})", texto):
        nombre = recortar(m.group(3))
        if nombre and not (GENERICOS | RUBROS) & {simple(nombre), simple(nombre.split()[-1])}:
            return f"{m.group(1)} {m.group(2)}{nombre}", nombre
    return "", ""''')
cambia(f, '''    """Devuelve las pistas literales y los nombres que sirven para ubicar el distrito."""''',
 '''    """Devuelve las pistas literales y los nombres que sirven para ubicar el distrito.

    El primer nombre es el del paraje declarado (sector, caserío...), si lo hay.
    """''')

c = "src/incidentes_rss/infraestructura/local/clasificador.py"
cambia(c, '''        if self.ubicar and datos["departamento"] and not datos["distrito"]:
            if hallado := self.ubicar(datos["departamento"], datos["provincia"], nombres):''', '''        if self.ubicar and datos["departamento"] and not datos["distrito"]:
            hallado = None
            # El paraje declarado pesa más que una provincia mencionada de paso.
            if datos["centro_poblado"] and not re.search(r"(?i)\bprovincia (de|del) ", texto):
                hallado = self.ubicar(datos["departamento"], "", [datos["centro_poblado"]])
            if hallado := hallado or self.ubicar(datos["departamento"], datos["provincia"], nombres):''')
cambia(c, '''        aviso = f" ({lugar['aviso_lugar']})" if lugar["aviso_lugar"] else ""''', '''        # En todo un departamento los nombres de un tramo se repiten y señalan puntos lejanos.
        if not datos["provincia"]:
            datos.update(tramo_desde="", tramo_hasta="")
        aviso = f" ({lugar['aviso_lugar']})" if lugar["aviso_lugar"] else ""''')
