"""Genera las notas de listas/ a partir de las fichas.

Solo toca archivos que llevan la marca de generado: una nota escrita a mano en
listas/ no se borra ni se pisa.
"""
from collections import defaultdict

from .fichas import SIN_TIPO, Almacen, escribir, nombre_archivo, normaliza, slug
from .reglas import REGLAS

MARCA = "<!-- generado por guardado: no editar, se rehace solo -->"


def _linea(f: dict, prefijo: str) -> str:
    titulo = f["titulo"].replace("[", "(").replace("]", ")").replace("|", "-")
    extra = f" · {f['recomendado_por']}" if f["recomendado_por"] else ""
    if f["tipo"] == "idea" and f["estado"] != "pendiente":
        extra += f" · {f['estado']}"
    return f"- [[{prefijo}fichas/{f['id']}|{titulo}]]{extra} ({f['guardado']})"


def construir(fichas: list[dict]) -> dict[str, list[dict]]:
    listas = defaultdict(list)
    for f in fichas:
        if f["tipo"] in ("nota", "idea", "lectura"):
            listas[{"nota": "Notas", "idea": "Ideas", "lectura": "Lecturas"}[f["tipo"]]].append(f)
        elif f["estado"] in ("pendiente", "en curso") and (f["procesado"] or f["tipo"] != SIN_TIPO):
            listas[f"Pendientes - {slug(f['tipo'])}"].append(f)
        elif f["estado"] == "recuerdo":
            listas["Recuerdos"].append(f)
        elif f["estado"] == "hecho":
            listas[f"Hecho - {slug(f['tipo'])}"].append(f)
        if not f["procesado"]:
            listas["Bandeja"].append(f)
        if isinstance(f["meta"].get("duda"), dict):
            listas["Preguntas"].append(f)
    return listas


def _pregunta(f: dict) -> str:
    duda = f["meta"]["duda"]
    opciones = " / ".join(map(str, duda.get("opciones") or []))
    return f"\n    - {duda.get('pregunta', '')}" + (f" ({opciones})" if opciones else "")


def _es_generada(ruta) -> bool:
    try:
        return MARCA in ruta.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


INICIO = "<!-- recomendaciones: se rehace solo -->"
FIN = "<!-- fin de recomendaciones -->"


def _personas(almacen: Almacen, fichas: list[dict]) -> None:
    """Una ficha por persona. Solo se rehace lo que hay entre las dos marcas."""
    suyas = defaultdict(list)
    for f in fichas:
        suyas[normaliza(nombre_archivo(f["recomendado_por"]))].append(f)
    for nombre in almacen.nombres_de_personas():
        ruta = almacen.personas / f"{nombre}.md"
        lineas = [f"{_linea({**f, 'recomendado_por': ''}, almacen.prefijo)} · {f['tipo']} · {f['estado']}"
                  for f in suyas[normaliza(nombre)]]
        bloque = "\n".join([INICIO, "## Me ha recomendado", "", *lineas, FIN])
        if not ruta.exists():
            escribir(ruta, f"# {nombre}\n\n{bloque}\n")
            continue
        texto = ruta.read_text(encoding="utf-8").replace("\r\n", "\n")
        antes, marca, resto = texto.partition(INICIO)
        _, cierre, despues = resto.partition(FIN)
        if marca and cierre:
            nuevo = antes + bloque + despues
        elif marca or not lineas:
            continue                                 # marcas rotas a mano: no se toca
        else:
            nuevo = f"{texto.rstrip()}\n\n{bloque}\n"
        if nuevo != texto:
            escribir(ruta, nuevo)


def regenerar(almacen: Almacen) -> None:
    carpeta = almacen.raiz / "listas"
    carpeta.mkdir(exist_ok=True)
    with almacen.cerrojo:
        leeme = almacen.raiz / "LEEME.md"
        texto_leeme = f"{MARCA}\n# Cómo está organizado el alijo\n\n{REGLAS}\n"
        if not leeme.exists() or (_es_generada(leeme) and leeme.read_text(encoding="utf-8") != texto_leeme):
            escribir(leeme, texto_leeme)
        almacen.enlazar_personas()
        fichas_todas = almacen.todas()
        _personas(almacen, fichas_todas)
        listas = construir(fichas_todas)
        textos = {f"{nombre}.md": "\n".join([MARCA, f"# {nombre}", "", *(_linea(f, almacen.prefijo) + (_pregunta(f) if nombre == "Preguntas" else "")
                                     for f in fichas), ""])
                  for nombre, fichas in listas.items()}
        for nombre, texto in textos.items():
            ruta = carpeta / nombre
            if ruta.exists() and (not _es_generada(ruta) or ruta.read_text(encoding="utf-8") == texto):
                continue
            escribir(ruta, texto)
        for ruta in carpeta.glob("*.md"):
            if ruta.name not in textos and _es_generada(ruta):
                ruta.unlink()
