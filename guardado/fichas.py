"""Las fichas: un .md por cosa guardada, con cabecera YAML.

Todo lo que sabe leer y escribir la carpeta está aquí. Los .md son la única
fuente de verdad: se pueden editar a mano desde Obsidian.
"""
import logging
import os
import re
import tempfile
import threading
import unicodedata
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

log = logging.getLogger(__name__)

ESTADOS = ("pendiente", "en curso", "hecho", "recuerdo")
TIPOS_BASE = ("película", "serie", "libro", "música", "vídeo", "artículo", "meme", "idea", "nota", "lectura")
SIN_TIPO = "sin clasificar"
_CAMPOS = ("tipo", "estado", "guardado", "enlace", "recomendado_por", "tags", "procesado", "imagen")
_ID_VALIDO = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+$")


def normaliza(texto: str) -> str:
    """Minúsculas y sin acentos, para comparar y buscar."""
    partes = unicodedata.normalize("NFKD", str(texto).casefold())
    return "".join(c for c in partes if not unicodedata.combining(c))


def slug(texto: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", normaliza(texto)).strip("-")
    return s[:50].strip("-") or "sin-titulo"


def _una_linea(texto) -> str:
    return " ".join(str(texto or "").split())


def clave_enlace(url: str) -> str:
    """Forma canónica de un enlace para detectar duplicados."""
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    basura = ("utm_", "fbclid", "gclid", "igsh", "si")
    query = [(k, v) for k, v in parse_qsl(p.query)
             if not (k.startswith("utm_") or k in basura[1:])]
    if host in ("x.com", "twitter.com"):
        host, query = "x.com", []
    return urlunsplit(("https", host, p.path.rstrip("/"), urlencode(sorted(query)), ""))


# La línea que enlaza una ficha con la persona que la recomendó.
LINEA_PERSONA = re.compile(r"(?m)^Recomendado por \[\[[^\]\n]*personas/[^\]\n]*\]\]\n?")


def nombre_archivo(persona: str) -> str:
    """El nombre de la persona, sin lo que Obsidian o Windows no admiten en un archivo."""
    return " ".join(re.sub(r'[\[\]#^|\\/:*?"<>]', " ", str(persona)).split()).strip(". ")[:60]


def escribir(ruta: Path, contenido: str) -> None:
    """Escritura atómica: Syncthing nunca ve un archivo a medias."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(contenido)
        os.chmod(tmp, 0o644)
        os.replace(tmp, ruta)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class Almacen:
    def __init__(self, raiz: Path, prefijo: str = ""):
        self.raiz = Path(raiz)
        # Ruta de la carpeta dentro de la bóveda, para que los enlaces de Obsidian acierten.
        self.prefijo = f"{prefijo.strip('/')}/" if prefijo.strip("/") else ""
        self.fichas = self.raiz / "fichas"
        self.imagenes = self.raiz / "imagenes"
        self.personas = self.raiz / "personas"
        self.fichas.mkdir(parents=True, exist_ok=True)
        self.imagenes.mkdir(parents=True, exist_ok=True)
        self.cerrojo = threading.RLock()

    # ---------------------------------------------------------------- lectura

    def _leer_archivo(self, ruta: Path) -> dict | None:
        try:
            texto = ruta.read_text(encoding="utf-8").replace("\r\n", "\n")
            m = re.match(r"\A---\n(.*?)\n---\n?(.*)\Z", texto, re.S)
            if not m:
                return None
            meta = yaml.safe_load(m.group(1)) or {}
            if not isinstance(meta, dict):
                return None
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            log.warning("No puedo leer %s: %s", ruta.name, e)
            return None
        for k, v in meta.items():
            if isinstance(v, (date, datetime)):
                meta[k] = v.isoformat()
        cuerpo = m.group(2)
        h1 = re.search(r"^# (.+)$", cuerpo, re.M)
        tags = meta.get("tags") or []
        if not isinstance(tags, list):
            tags = [tags]
        return {
            "id": ruta.stem,
            "titulo": h1.group(1).strip() if h1 else ruta.stem,
            "meta": meta,
            "cuerpo": cuerpo,
            "tipo": str(meta.get("tipo") or SIN_TIPO),
            "estado": str(meta.get("estado") or "pendiente"),
            "guardado": str(meta.get("guardado") or ""),
            "enlace": str(meta.get("enlace") or ""),
            "recomendado_por": str(meta.get("recomendado_por") or ""),
            "tags": [str(t) for t in tags],
            "procesado": bool(meta.get("procesado")),
            "imagen": str(meta.get("imagen") or ""),
        }

    def todas(self) -> list[dict]:
        rutas = (p for p in self.fichas.glob("*.md")
                 if not p.name.startswith(".") and ".sync-conflict-" not in p.name)
        fichas = [f for f in map(self._leer_archivo, rutas) if f]
        return sorted(fichas, key=lambda f: (f["guardado"], f["id"]), reverse=True)

    def leer(self, id_: str) -> dict:
        if not _ID_VALIDO.match(id_):
            raise KeyError(id_)
        ficha = self._leer_archivo(self.fichas / f"{id_}.md")
        if not ficha:
            raise KeyError(id_)
        return ficha

    def por_enlace(self, url: str) -> dict | None:
        clave = clave_enlace(url)
        return next((f for f in self.todas()
                     if f["enlace"] and clave_enlace(f["enlace"]) == clave), None)

    def tipos(self) -> list[str]:
        vistos = {normaliza(t): t for t in TIPOS_BASE}
        for f in self.todas():
            if f["tipo"] != SIN_TIPO:
                vistos.setdefault(normaliza(f["tipo"]), f["tipo"])
        return list(vistos.values())

    def tipo_canonico(self, tipo: str) -> str:
        """'Pelicula' -> 'película'; un tipo nuevo se guarda en minúsculas."""
        tipo = _una_linea(tipo).lower()[:30]
        if not tipo:
            return SIN_TIPO
        return next((t for t in self.tipos() if normaliza(t) == normaliza(tipo)), tipo)

    def buscar(self, texto="", tipo="", estado="", limite=20) -> list[dict]:
        palabras = normaliza(texto).split()
        resultados = []
        for f in self.todas():
            if tipo and normaliza(f["tipo"]) != normaliza(tipo):
                continue
            if estado and f["estado"] != estado:
                continue
            titulo = normaliza(f["titulo"])
            todo = " ".join([titulo, normaliza(f["cuerpo"]), normaliza(f["tipo"]),
                             normaliza(f["recomendado_por"]), normaliza(f["enlace"]),
                             *map(normaliza, f["tags"])])
            if all(p in todo for p in palabras):
                resultados.append((sum(p in titulo for p in palabras), f))
        resultados.sort(key=lambda r: r[0], reverse=True)   # estable: ya van por fecha
        return [f for _, f in resultados[:limite]]

    def nombres_de_personas(self) -> list[str]:
        """Quien tiene ficha en personas/ o aparece en algún «recomendado por»."""
        vistos = {}
        for p in sorted(self.personas.glob("*.md")):
            if not p.name.startswith(".") and ".sync-conflict-" not in p.name:
                vistos[normaliza(p.stem)] = p.stem
        for f in self.todas():
            nombre = nombre_archivo(f["recomendado_por"])
            if nombre:
                vistos.setdefault(normaliza(nombre), nombre)
        return list(vistos.values())

    def persona_canonica(self, nombre: str, conocidas: list[str] | None = None) -> str:
        """'mario serrano' -> 'Mario Serrano' si ya se le conoce así."""
        nombre = nombre_archivo(nombre)
        if not nombre:
            return ""
        if conocidas is None:
            conocidas = self.nombres_de_personas()
        return next((n for n in conocidas if normaliza(n) == normaliza(nombre)), nombre)

    def enlace_persona(self, nombre: str) -> str:
        # Con un punto en el nombre, Obsidian necesita la extensión.
        extension = ".md" if "." in nombre else ""
        return f"[[{self.prefijo}personas/{nombre}{extension}|{nombre}]]"

    def con_persona(self, meta: dict, cuerpo: str, conocidas: list[str] | None = None) -> str:
        """El cuerpo con el enlace a quien lo recomendó, debajo del título."""
        nombre = self.persona_canonica(meta.get("recomendado_por") or "", conocidas)
        if not nombre:
            return cuerpo
        linea = f"Recomendado por {self.enlace_persona(nombre)}\n"
        if LINEA_PERSONA.search(cuerpo):
            return LINEA_PERSONA.sub(lambda _: linea, cuerpo, count=1)
        titulo = re.search(r"(?m)^# .+$", cuerpo)
        if not titulo:
            return f"{linea}\n{cuerpo}"
        resto = cuerpo[titulo.end():].lstrip("\n")
        return f"{cuerpo[:titulo.end()]}\n\n{linea}\n{resto}"

    def enlazar_personas(self) -> None:
        """Para lo escrito a mano o guardado antes de que hubiera fichas de persona."""
        with self.cerrojo:
            conocidas = self.nombres_de_personas()
            for f in self.todas():
                if self.con_persona(f["meta"], f["cuerpo"], conocidas).rstrip() != f["cuerpo"].rstrip():
                    self._volcar(f["id"], f["meta"], f["cuerpo"])

    def nota_por_titulo(self, titulo: str) -> dict | None:
        buscado = normaliza(_una_linea(titulo))
        return next((f for f in self.todas()
                     if f["tipo"] == "nota" and normaliza(f["titulo"]) == buscado), None)

    # --------------------------------------------------------------- escritura

    def _volcar(self, id_: str, meta: dict, cuerpo: str) -> None:
        ordenado = {k: meta[k] for k in _CAMPOS if k in meta}
        ordenado.update({k: v for k, v in meta.items() if k not in ordenado})
        cuerpo = self.con_persona(meta, cuerpo)
        cabecera = yaml.safe_dump(ordenado, allow_unicode=True, sort_keys=False,
                                  default_flow_style=False, width=1000)
        escribir(self.fichas / f"{id_}.md", f"---\n{cabecera}---\n{cuerpo.rstrip()}\n")

    def crear(self, titulo: str, *, tipo="", estado="", enlace="", recomendado_por="",
              tags=(), nota="", descripcion="", imagen="", procesado=False) -> dict:
        titulo = _una_linea(titulo)[:200] or "Sin título"
        with self.cerrojo:
            tipo = self.tipo_canonico(tipo)
            if estado not in ESTADOS:
                estado = "recuerdo" if tipo in ("meme", "nota") or imagen else "pendiente"
            hoy = date.today().isoformat()
            base = id_ = f"{hoy}-{slug(titulo)}"
            n = 2
            while (self.fichas / f"{id_}.md").exists():
                id_, n = f"{base}-{n}", n + 1
            meta = {"tipo": tipo, "estado": estado, "guardado": hoy, "procesado": procesado}
            if enlace:
                meta["enlace"] = enlace
            if recomendado_por:
                meta["recomendado_por"] = self.persona_canonica(recomendado_por)
            if tags:
                meta["tags"] = [_una_linea(t) for t in tags]
            if imagen:
                meta["imagen"] = imagen
            partes = [f"# {titulo}"]
            if tipo == "lectura":
                meta.update(empezado=None, terminado=None, leido=None)      # propiedades a rellenar
                partes.append("## Mis notas")
            if imagen:
                partes.append(f"![[{self.prefijo}imagenes/{imagen}]]")
            if nota.strip():
                partes.append(nota.strip())
            if descripcion.strip():
                partes.append(f"> {_una_linea(descripcion)}")
            if tipo == "lectura":
                partes.append("## Subrayados")
            self._volcar(id_, meta, "\n\n".join(partes))
        return self.leer(id_)

    def actualizar(self, id_: str, *, titulo="", tipo="", estado="", recomendado_por="",
                   tags=None, anadir_nota="", procesado=None, empezado="", terminado="",
                   mis_notas="", autor="", leido=None) -> dict:
        """Cambia solo lo que se pasa. Nunca borra texto ni campos escritos a mano."""
        if estado and estado not in ESTADOS:
            raise ValueError(f"estado debe ser uno de: {', '.join(ESTADOS)}")
        fechas = {k: v for k, v in (("empezado", empezado), ("terminado", terminado)) if v}
        for v in fechas.values():
            date.fromisoformat(v)       # ValueError si no es AAAA-MM-DD
        with self.cerrojo:
            f = self.leer(id_)
            meta, cuerpo = f["meta"], f["cuerpo"]
            if tipo:
                meta["tipo"] = self.tipo_canonico(tipo)
            if estado:
                meta["estado"] = estado
            if recomendado_por:
                meta["recomendado_por"] = self.persona_canonica(recomendado_por)
                if (meta.get("duda") or {}).get("campo") == "recomendado_por":
                    del meta["duda"]
            if tags is not None:
                meta["tags"] = list(dict.fromkeys([*f["tags"], *map(_una_linea, tags)]))
            if procesado is not None:
                meta["procesado"] = procesado
            if titulo:
                linea = f"# {_una_linea(titulo)[:200]}"
                if re.search(r"^# .+$", cuerpo, re.M):
                    cuerpo = re.sub(r"^# .+$", lambda _: linea, cuerpo, count=1, flags=re.M)
                else:
                    cuerpo = f"{linea}\n\n{cuerpo}"
            meta.update(fechas)
            if autor:
                meta["autor"] = _una_linea(autor)
            if leido is not None:
                if not 0 <= leido <= 100:
                    raise ValueError("leido va de 0 a 100")
                meta["leido"] = leido
            if mis_notas.strip():
                # Al final de «Mis notas», que va antes de los subrayados.
                antes, marca, despues = re.split(r"(?m)^(## Subrayados)$", cuerpo, maxsplit=1) \
                    if re.search(r"(?m)^## Subrayados$", cuerpo) else (cuerpo, "", "")
                cuerpo = f"{antes.rstrip()}\n\n{mis_notas.strip()}"
                if marca:
                    cuerpo += f"\n\n{marca}{despues}"
            if anadir_nota.strip():
                cuerpo = f"{cuerpo.rstrip()}\n\n{anadir_nota.strip()}"
            self._volcar(id_, meta, cuerpo)
        return self.leer(id_)

    def anotar(self, titulo: str, texto: str, contexto: str = "") -> tuple[dict, bool]:
        """Añade una línea a la nota que crece con ese título; la crea si no existe.
        Devuelve (ficha, False) si esa línea ya estaba."""
        texto = "\n  ".join(l.strip() for l in texto.strip().splitlines() if l.strip())
        if not (_una_linea(titulo) and texto):
            raise ValueError("Hacen falta el título de la nota y el texto")
        contexto = _una_linea(contexto)
        linea = f"- {texto}" + (f" — _{contexto}_" if contexto else "")
        with self.cerrojo:
            f = self.nota_por_titulo(titulo) or self.crear(titulo, tipo="nota", procesado=True)
            cuerpo = f["cuerpo"].rstrip()
            if re.search(rf"^{re.escape(linea)} \(\d{{4}}-\d{{2}}-\d{{2}}\)$", cuerpo, re.M):
                return f, False
            ultima = cuerpo.rsplit("\n", 1)[-1]
            separador = "\n" if ultima.startswith(("- ", "  ")) else "\n\n"
            self._volcar(f["id"], f["meta"],
                         f"{cuerpo}{separador}{linea} ({date.today().isoformat()})")
        return self.leer(f["id"]), True

    def pasar_a_nota(self, id_: str, nota: str, texto: str = "", contexto: str = "") -> dict:
        """Lo de la bandeja que era una línea suelta. La ficha no se borra: va a papelera/."""
        with self.cerrojo:
            f = self.leer(id_)
            if f["procesado"] or f["imagen"] or f["enlace"] or f["tipo"] in ("nota", "lectura"):
                raise ValueError("Solo se puede pasar a nota texto suelto que siga en la bandeja")
            cuerpo = re.sub(r"\A\s*# .+\n?", "", LINEA_PERSONA.sub("", f["cuerpo"])).strip()
            destino, _ = self.anotar(nota, texto.strip() or cuerpo or f["titulo"], contexto)
            papelera = self.raiz / "papelera"
            papelera.mkdir(exist_ok=True)
            os.replace(self.fichas / f"{id_}.md", papelera / f"{id_}.md")
        return destino
