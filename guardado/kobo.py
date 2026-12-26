"""Importa subrayados y fechas de un KoboReader.sqlite: una ficha por libro, que crece.

Solo lee las tablas Bookmark y content; el resto del fichero (que lleva datos de
la cuenta de Kobo) no se toca, y quien lo sube lo borra al terminar.
"""
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import listas
from .fichas import Almacen, escribir, normaliza

# Qué se ha importado ya: así borrar o mover un subrayado en Obsidian no lo resucita.
REGISTRO = ".kobo.json"


def _linea(texto) -> str:
    """Una sola línea, y sin «${», que SilverBullet ejecutaría como código."""
    return " ".join(str(texto or "").split()).replace("${", "$ {")


def _dia(marca) -> str:
    """'2026-03-01T23:30:00Z' -> el día en la hora local; '' si no es una fecha."""
    try:
        t = datetime.fromisoformat(str(marca).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone().date().isoformat()


def _fechas(db) -> dict[str, dict]:
    """Por libro, cuándo se empezó y se terminó, según el Kobo (a veces no lo sabe)."""
    columnas = {f[1] for f in db.execute("PRAGMA table_info(content)")}
    pares = {"empezado": "LastTimeStartedReading", "terminado": "LastTimeFinishedReading"}
    pares = {campo: col for campo, col in pares.items() if col in columnas}
    if not pares:
        return {}
    pedido = ", ".join(f"{col} AS {campo}" for campo, col in pares.items())
    return {str(f["ContentID"]): {campo: _dia(f[campo]) for campo in pares}
            for f in db.execute(f"SELECT ContentID, {pedido} FROM content")}


def leer_base(ruta: Path) -> tuple[list[dict], dict[str, dict]]:
    """Subrayados en orden de lectura, agrupados por libro, y las fechas de cada libro."""
    try:
        with closing(sqlite3.connect(ruta)) as db:
            db.row_factory = sqlite3.Row
            columnas = {f[1] for f in db.execute("PRAGMA table_info(Bookmark)")}
            avance = "b.ChapterProgress" if "ChapterProgress" in columnas else "0"
            oculto = "AND lower(coalesce(b.Hidden, 'false')) != 'true'" if "Hidden" in columnas else ""
            filas = db.execute(f"""
                SELECT b.BookmarkID AS id, b.VolumeID AS volumen, b.Text AS texto,
                       b.Annotation AS comentario, libro.Title AS titulo,
                       libro.Attribution AS autor,
                       coalesce(nullif(cap1.Title, ''), cap.Title) AS capitulo
                FROM Bookmark b
                LEFT JOIN content libro ON libro.ContentID = b.VolumeID
                LEFT JOIN content cap1 ON cap1.ContentID = b.ContentID || '-1'
                LEFT JOIN content cap ON cap.ContentID = b.ContentID
                WHERE trim(coalesce(b.Text, '')) != '' {oculto}
                ORDER BY b.VolumeID, cap.VolumeIndex, b.ContentID, {avance}, b.DateCreated
                """).fetchall()
            fechas = _fechas(db)
    except sqlite3.Error as e:
        raise ValueError("no parece un KoboReader.sqlite") from e
    salida = []
    for f in filas:
        nombre = str(f["volumen"]).rsplit("/", 1)[-1]
        capitulo = _linea(f["capitulo"])
        if re.search(r"\.x?html?\b|^file:|!", capitulo, re.I):   # nombre interno, no un título
            capitulo = ""
        salida.append({
            "id": re.sub(r"[^A-Za-z0-9-]", "-", str(f["id"])),
            "volumen": str(f["volumen"]),
            "titulo": _linea(f["titulo"]) or _linea(re.sub(r"(\.kepub)?\.(epub|pdf)$", "", nombre)),
            "autor": _linea(f["autor"]),
            "capitulo": capitulo,
            "texto": _linea(f["texto"]),
            "comentario": _linea(f["comentario"]),
        })
    return salida, fechas


def _ficha_del_libro(fichas: list[dict], s: dict) -> dict | None:
    lecturas = [f for f in fichas if f["tipo"] == "lectura"]
    for f in lecturas:
        if s["volumen"] in (f["meta"].get("kobo") or []):
            return f
    # El mismo libro cargado otra vez (otro fichero): se reconoce por título y autor.
    return next((f for f in lecturas
                 if normaliza(f["titulo"]) == normaliza(s["titulo"])
                 and normaliza(f["meta"].get("autor", "")) == normaliza(s["autor"])), None)


def importar(almacen: Almacen, ruta: Path) -> str:
    subrayados, fechas = leer_base(ruta)
    with almacen.cerrojo:
        registro_ruta = almacen.raiz / REGISTRO
        try:
            registro = json.loads(registro_ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            registro = {}
        fichas = almacen.todas()
        ya_escritos = {i for f in fichas for i in re.findall(r"\^kobo-([A-Za-z0-9-]+)", f["cuerpo"])}

        libros: dict[str, list[dict]] = {}
        comentados = []
        for s in subrayados:
            if s["id"] not in registro and s["id"] not in ya_escritos:
                libros.setdefault(s["volumen"], []).append(s)
            elif s["comentario"] and s["comentario"] != registro.get(s["id"], s["comentario"]):
                comentados.append(s)        # la nota se escribió o cambió después
            registro[s["id"]] = s["comentario"]

        tocados, nuevos = set(), 0
        for volumen, lista in libros.items():
            primero = lista[0]
            f = _ficha_del_libro(almacen.todas(), primero)
            if not f:
                f = almacen.crear(primero["titulo"], tipo="lectura", estado="recuerdo",
                                  procesado=True)
                f["meta"]["autor"] = primero["autor"]
            volumenes = f["meta"].get("kobo") or []
            f["meta"]["kobo"] = list(dict.fromkeys([*volumenes, volumen]))
            cuerpo = f["cuerpo"].rstrip()
            if not re.search(r"^## Subrayados$", cuerpo, re.M):
                cuerpo += "\n\n## Subrayados"
            titulos = re.findall(r"^### (.+)$", cuerpo, re.M)
            capitulo = titulos[-1] if titulos else ""
            separador = "\n\n"
            if re.search(r"^ *- .*\Z", cuerpo.rsplit("\n", 1)[-1]):
                separador = "\n"
            for s in lista:
                if s["capitulo"] and s["capitulo"] != capitulo:
                    capitulo = s["capitulo"]
                    cuerpo += f"\n\n### {capitulo}"
                    separador = "\n\n"
                cuerpo += f"{separador}- {s['texto']} ^kobo-{s['id']}"
                if s["comentario"]:
                    cuerpo += f"\n  - _{s['comentario']}_"
                separador = "\n"
                nuevos += 1
            almacen._volcar(f["id"], f["meta"], cuerpo)
            tocados.add(f["id"])

        for s in comentados:
            f = _ficha_del_libro(almacen.todas(), s)
            if f:
                almacen.actualizar(f["id"], anadir_nota=
                                   f"Nota del Kobo sobre [[#^kobo-{s['id']}]]: _{s['comentario']}_")
                tocados.add(f["id"])

        # Las fechas solo rellenan huecos: lo que se haya puesto a mano manda.
        fechados = 0
        for f in almacen.todas():
            if f["tipo"] != "lectura":
                continue
            huecos = {}
            for volumen in f["meta"].get("kobo") or []:
                for campo, dia in fechas.get(volumen, {}).items():
                    if dia and not f["meta"].get(campo):
                        huecos[campo] = dia
            if huecos:
                almacen._volcar(f["id"], {**f["meta"], **huecos}, f["cuerpo"])
                fechados += 1

        escribir(registro_ruta, json.dumps(registro, ensure_ascii=False, indent=0))
    listas.regenerar(almacen)
    mensaje = "No hay subrayados nuevos."
    if tocados:
        mensaje = (f"{nuevos} subrayados nuevos y {len(comentados)} notas cambiadas, "
                   f"en {len(tocados)} libros.")
    return mensaje + (f" Fechas anotadas en {fechados}." if fechados else "")


PAGINA = """<!doctype html>
<html lang="es">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Alijo · Kobo</title>
<style>
  body { font: 16px/1.5 system-ui, sans-serif; max-width: 34rem; margin: 3rem auto; padding: 0 1rem }
  code { background: #8882; padding: 0 .25em }
  #estado { font-weight: 600 }
</style>
<h1>Subrayados del Kobo</h1>
<ol>
  <li>Conecta el Kobo por USB y pulsa «Conectar» en su pantalla.</li>
  <li>Elige <code>KoboReader.sqlite</code>, en la carpeta <code>.kobo</code> del Kobo.
      Si no la ves, activa «Elementos ocultos» en el Explorador de Windows.</li>
</ol>
<input type="file" id="archivo" accept=".sqlite">
<p id="estado" role="status"></p>
<p>Solo se añade lo nuevo. El archivo se borra del servidor al terminar.</p>
<script>
const archivo = document.getElementById("archivo"), estado = document.getElementById("estado");
archivo.onchange = async () => {
  if (!archivo.files[0]) return;
  archivo.disabled = true;
  try {
    estado.textContent = "Comprimiendo…";
    const gz = archivo.files[0].stream().pipeThrough(new CompressionStream("gzip"));
    const cuerpo = await new Response(gz).blob();
    estado.textContent = "Subiendo…";
    const r = await fetch("/api/kobo", {method: "POST", body: cuerpo,
                                         headers: {"Content-Type": "application/gzip"}});
    estado.textContent = (await r.json()).mensaje;
  } catch (e) {
    estado.textContent = "No se ha podido subir. Recarga la página y prueba otra vez.";
  }
  archivo.disabled = false;
  archivo.value = "";
};
</script>
</html>
"""
