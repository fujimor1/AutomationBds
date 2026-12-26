"""¿La noticia cuenta una protesta que ya se dio o se está dando? Un anuncio no cuenta."""
import re

from comun.dominio.normalizar import legible, sin_tildes

MEDIDA = r"(?:protestas?|plant[oo]n\w*|marchas?|paros?|huelgas?|movilizacion\w*|bloqueos?|paralizacion\w*|medidas? de (?:fuerza|lucha|protesta))"
# Palabras de protesta usadas para otra cosa.
FIGURADOS = [
    r"\b(?:puesta |puso |poner |ponen |pone |pondra )?en marcha\b", r"\bmarcha atras\b", r"\bse marcha\b",
    r"\bparo cardi\w+( respiratorio)?", r"\bdesbloque\w+", r"\bbloqueador\w*",
    r"\bse movilizaba\w*( en| a bordo)?", r"\bmovilizacion de (personal|equipos?|maquinaria|recursos|brigadas|ayuda|carga)\w*",
    r"\bse moviliza\w* (para atender|en la zona ante|para (el )?rescat)\w*",
    r"\b(durante|tras|en) (las |unas |anteriores )?protestas\b", r"\borganizadores de una protesta",
    r"\bparticipacion en un paro\b", r"\bvoz de protesta\b", r"\bparalizacion (de|en) (la |las |los )?(obra|trabajos|revision)\w*",
]
# Una vía bloqueada por la naturaleza o por un vehículo no es una protesta.
NATURAL = (r"\b(huaicos?|huaycos?|desliza\w+|derrumbes?|alud|aludes|rocas?|lodo|lluvias?|quebrada|nevado|avalancha|"
           r"sismo|terremoto|accidente|choque|volcadura|nichos?)\b")
ACTORES = (r"\b(manifestantes|comuneros|pobladores|transportistas|mineros|ronderos|vecinos|trabajadores|agricultores|"
           r"pescadores|huelguistas|estudiantes|docentes)\b")
# Lo que se dice que pasará.
ANUNCIOS = [
    rf"\b(?:anunci\w+|convoc\w+|advi[re]\w+|amenaz\w+|evalua\w*|podria\w*|posibles?|preparan?|organizan?|alistan?|"
    rf"invita\w*|coordina\w*|planea\w*|proxim[oa]s?|eventual\w*)\b[^.!?]{{0,70}}?\b{MEDIDA}\b(?: \w+){{0,3}}",
    r"\b(?:acatar|iniciar|realizar|marchar|protestar|bloquear|movilizar|saldr|har|participar|tomar)(?:a|an|emos)\b[^.!?]{0,70}",
    rf"\bpara (?:el|este) (?:proximo )?(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b[^.!?]{{0,40}}\b{MEDIDA}\b",
]
# Lo que ya ocurre u ocurrió.
HECHOS = [
    r"\bprotest(?:an|aron|o|ando)\b", r"\bprotesta (?:en|frente|contra|por|ante|para)\b",
    r"\b(?:realiz|hac|hic|protagoni|desarroll|cumpl|registr|inici|efectu|reali[sz]|lleva|llevo|vienen)\w*\b[^.!?]{0,45}?"
    r"\b(?:protesta|planton|marcha|paro|huelga|movilizacion|bloqueo|paralizacion|vigilia)\b",
    r"\bacat(?:a|an|aron|o|ando)\b[^.!?]{0,40}?\b(?:paro|huelga|planton|medida|protesta|paralizacion)",
    r"\bmarch(?:an|aron|ando)\b", r"\bmarcha de protesta\b", r"\b(?:salen|salieron|estan) (?:a|en) las? calles?\b",
    r"\brecorr\w+ [^.!?]{0,40}\bcalles\b", r"\bbloque(?:a|an|aron|ando|o)\b", r"\bbloqueo de (?:la )?(?:carretera|via|panamericana)",
    r"\bbloqueo que (?:estan|vienen|realizan)\b",
    r"\b(?:toma|toman|tomaron|tomar) (?:de |del )?(?:el |la |las )?(?:local|sede|carretera|municip\w+|campus|universidad|"
    r"instalaciones|via|puente|unc|unasam|colegio)\b",
    r"\bmanifestantes\b", r"\bse moviliz(?:a|an|aron|o)\b", r"^\W*(?:movilizacion|marcha|protesta|planton|huelga|paro) de \w+",
    r"\bexpresar su protesta\b", r"\bqueman? llantas\b", r"\bcacerolazo\b", r"\bpiquetes?\b", r"\bafrontos? protestas\b",
    r"\bcon (?:fuertes )?arengas\b", r"\bplanton (?:frente|preventivo|en|por|exig)", r"\bretienen (?:a[l ]? ?)?(?:camioneta|maquinaria|alcalde|gerente|funcionari|ingenier)",
]
DEBILES = rf"\b(?:{MEDIDA}|protest\w+|vigilia|salieron a las calles)\b"


def plano(texto: str) -> str:
    return " ".join(sin_tildes(legible(texto)).lower().split())


def sin_figurados(texto: str) -> str:
    t = plano(texto)
    for patron in FIGURADOS:
        t = re.sub(patron, " ", t)
    return t


def evaluar(texto: str) -> dict:
    """hecho: consta que ocurre; senal: habla de una medida; anuncio: solo dice que ocurrirá."""
    t = sin_figurados(texto)
    if re.search(NATURAL, t) and not (re.search(ACTORES, t) and re.search(r"\b(protest\w*|exig\w+|paro|reclam\w+)\b", t)):
        t = re.sub(r"\bbloque\w+", " ", t)
    resto = t
    for patron in ANUNCIOS:
        resto = re.sub(patron, " ", resto)
    return dict(hecho=any(re.search(p, resto) for p in HECHOS), senal=bool(re.search(DEBILES, resto)),
                anuncio=resto != t)


def decidir(probabilidad: float, texto: str) -> str:
    """'protesta', 'revisar', 'anuncio' o 'no'."""
    e = evaluar(texto)
    if e["hecho"] and (e["senal"] or probabilidad >= .2) and probabilidad >= .1:
        return "protesta" if probabilidad >= .5 else "revisar"
    if e["anuncio"]:
        return "anuncio" if re.search(DEBILES, plano(texto)) else "no"
    # "Vecinos exigen..." sin decir que protestan: ellos lo registran a menudo; lo confirma una persona.
    return "revisar" if probabilidad >= (.5 if e["senal"] else .6) else "no"
