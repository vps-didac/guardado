"""La web para mirar el alijo: estantería de libros, pendientes y notas.

No modifica ninguna nota. Lo único que escribe está en .web/ (oculta para
Obsidian): el orden de la cola de lectura y las portadas.
"""
import json
import logging
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

from .fichas import LINEA_PERSONA, Almacen, escribir, normaliza, slug

log = logging.getLogger(__name__)

PAGINA = Path(__file__).with_name("web.html")
AGENTE_HTTP = {"User-Agent": "alijo-personal/1.0"}
POR_PASADA = 5
MAX_PORTADA = 2_000_000


# ------------------------------------------------------------------- lectura

def _porcentaje(valor) -> int:
    """'62', 62, '62 %' -> 62. A mano se escribe de cualquier forma."""
    try:
        return min(max(int(float(str(valor).strip().rstrip("%").replace(",", "."))), 0), 100)
    except (ValueError, OverflowError):
        return 0


def _ficha(f: dict) -> dict:
    cuerpo = LINEA_PERSONA.sub("", f["cuerpo"])
    cuerpo = re.sub(r"\A\s*# .+\n?", "", cuerpo).strip()
    return {
        **{k: f[k] for k in ("id", "titulo", "tipo", "estado", "recomendado_por",
                             "enlace", "guardado", "tags")},
        "autor": str(f["meta"].get("autor") or ""),
        "leido": _porcentaje(f["meta"].get("leido")),
        "empezado": str(f["meta"].get("empezado") or ""),
        "terminado": str(f["meta"].get("terminado") or ""),
        "cuerpo": cuerpo,
    }


def _situacion(fichas: list[dict]) -> str:
    estados = {f["estado"] for f in fichas}
    if any(f["terminado"] or f["leido"] == 100 for f in fichas) or "hecho" in estados:
        return "leido"
    if any(f["leido"] or f["empezado"] for f in fichas) or "en curso" in estados:
        return "leyendo"
    return "pendiente" if "pendiente" in estados else "apuntes"


def libros(fichas: list[dict]) -> list[dict]:
    """Un libro puede tener la ficha de «quiero leerlo» y la de lectura: se ven como uno."""
    grupos: list[list[dict]] = []
    for f in sorted(fichas, key=lambda f: (f["tipo"] != "lectura", f["id"])):
        if f["tipo"] not in ("libro", "lectura"):
            continue
        for g in grupos:
            autores = {normaliza(x["autor"]) for x in g if x["autor"]}
            if (normaliza(g[0]["titulo"]) == normaliza(f["titulo"])
                    and (not f["autor"] or not autores or normaliza(f["autor"]) in autores)):
                g.append(f)
                break
        else:
            grupos.append([f])

    def primero(g, campo):
        return next((f[campo] for f in g if f[campo]), "")

    salida = []
    for g in grupos:
        # La ficha de «libro» es la más antigua de la cola: su id no cambia al empezarlo.
        base = next((f for f in g if f["tipo"] == "libro"), g[0])
        salida.append({
            "id": base["id"],
            "titulo": base["titulo"],
            **{c: primero(g, c) for c in ("autor", "recomendado_por", "empezado", "terminado", "enlace")},
            "leido": max(f["leido"] for f in g),
            "situacion": _situacion(g),
            "portada": slug(base["titulo"]),
            "fichas": [f["id"] for f in g],
        })
    return salida


def _leer_json(ruta: Path, vacio):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vacio
    return datos if isinstance(datos, type(vacio)) else vacio


def biblioteca(almacen: Almacen) -> dict:
    fichas = [_ficha(f) for f in almacen.todas()]
    orden = [i for i in _leer_json(almacen.raiz / ".web" / "orden.json", []) if isinstance(i, str)]
    puesto = {i: n for n, i in enumerate(orden)}
    lista = libros(fichas)
    # Lo que nunca se ha ordenado va al final, lo más antiguo primero.
    lista.sort(key=lambda b: (puesto.get(b["id"], len(puesto)), b["id"]))
    for b in lista:
        ruta = _portada(almacen, b["portada"])
        b["version_portada"] = ruta.stat().st_mtime_ns if ruta.is_file() else 0
    return {"fichas": fichas, "libros": lista}


def guardar_orden(almacen: Almacen, ids) -> None:
    if not (isinstance(ids, list) and len(ids) <= 5000
            and all(isinstance(i, str) and len(i) <= 100 for i in ids)):
        raise ValueError("orden no válido")
    with almacen.cerrojo:
        escribir(almacen.raiz / ".web" / "orden.json", json.dumps(list(dict.fromkeys(ids))))


# ------------------------------------------------------------------ portadas
# Open Library, una de las fuentes que usa Calibre. Solo salen título y autor.

def _portada(almacen: Almacen, clave: str) -> Path:
    return almacen.raiz / ".web" / "portadas" / f"{clave}.jpg"


def ruta_portada(almacen: Almacen, clave: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9-]{1,60}", clave):
        return None
    ruta = _portada(almacen, clave)
    return ruta if ruta.is_file() else None


def _bajar(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE_HTTP), timeout=20) as r:
        return r.read(MAX_PORTADA)


def _candidatas(titulo: str, autor: str) -> list[int]:
    consulta = {"title": titulo, "limit": 3, "lang": "es",
                "fields": "cover_i,editions,editions.cover_i,editions.language"}
    if autor:
        consulta["author"] = autor
    datos = json.loads(_bajar("https://openlibrary.org/search.json?" + urlencode(consulta)))
    espanolas, otras = [], []
    for obra in datos.get("docs", []):
        for edicion in (obra.get("editions") or {}).get("docs", []):
            if edicion.get("cover_i"):
                (espanolas if "spa" in edicion.get("language", []) else otras).append(edicion["cover_i"])
        if obra.get("cover_i"):
            otras.append(obra["cover_i"])
    return [int(c) for c in dict.fromkeys(espanolas + otras)]


def buscar_portada(almacen: Almacen, libro: dict, otra: bool = False) -> bool:
    """Guarda la portada del libro. Con otra=True pasa a la siguiente candidata.
    Los fallos de red se propagan, para volver a intentarlo más tarde."""
    indice_ruta = almacen.raiz / ".web" / "portadas.json"
    clave, busqueda = libro["portada"], f"{libro['titulo']}|{libro['autor']}"
    previo = _leer_json(indice_ruta, {}).get(clave) or {}
    if previo.get("busqueda") != busqueda:
        previo = {}
    if previo and not otra:
        return False
    candidatas = previo.get("candidatas") or _candidatas(libro["titulo"], libro["autor"])
    desde = (previo.get("elegida", -1) + 1) if otra else 0
    elegida, guardada = -1, False
    for paso in range(len(candidatas)):
        i = (desde + paso) % len(candidatas)
        try:
            imagen = _bajar(f"https://covers.openlibrary.org/b/id/{candidatas[i]}-M.jpg?default=false")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        if not imagen.startswith(b"\xff\xd8") or len(imagen) < 2000:
            continue
        ruta = _portada(almacen, clave)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(".tmp")
        temporal.write_bytes(imagen)
        temporal.replace(ruta)
        elegida, guardada = i, True
        break
    with almacen.cerrojo:
        indice = _leer_json(indice_ruta, {})
        indice[clave] = {"busqueda": busqueda, "candidatas": candidatas, "elegida": elegida}
        escribir(indice_ruta, json.dumps(indice, ensure_ascii=False))
    return guardada


def portadas_pendientes(almacen: Almacen) -> None:
    """Unas pocas por pasada, sin prisa."""
    indice = _leer_json(almacen.raiz / ".web" / "portadas.json", {})
    faltan = [b for b in libros([_ficha(f) for f in almacen.todas()])
              if (indice.get(b["portada"]) or {}).get("busqueda") != f"{b['titulo']}|{b['autor']}"]
    for libro in faltan[:POR_PASADA]:
        try:
            buscar_portada(almacen, libro)
        except (OSError, ValueError) as e:
            log.info("Portada de «%s» para luego: %s", libro["titulo"], e)
