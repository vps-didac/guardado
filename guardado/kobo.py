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


def _titulo(titulo, volumen) -> str:
    """El título del Kobo o, si no lo tiene, el nombre del fichero."""
    nombre = str(volumen).rsplit("/", 1)[-1]
    return _linea(titulo) or _linea(re.sub(r"(\.kepub)?\.(epub|pdf)$", "", nombre))


def _libros(db) -> dict[str, dict]:
    """Lo que el Kobo sabe de cada libro: título, fechas (a veces faltan) y cuánto se ha leído."""
    columnas = {f[1] for f in db.execute("PRAGMA table_info(content)")}

    def col(nombre):
        return nombre if nombre in columnas else "NULL"

    solo_libros = "WHERE ContentType = 6" if "ContentType" in columnas else ""
    filas = db.execute(f"""
        SELECT ContentID AS volumen, Title AS titulo, Attribution AS autor,
               {col("LastTimeStartedReading")} AS empezado,
               {col("LastTimeFinishedReading")} AS terminado,
               {col("ReadStatus")} AS situacion, {col("___PercentRead")} AS porcentaje
        FROM content {solo_libros}""")
    def leido(f) -> int:
        return 100 if f["situacion"] == 2 else min(max(int(f["porcentaje"] or 0), 0), 100)

    return {str(f["volumen"]): {
        "volumen": str(f["volumen"]),
        "titulo": _titulo(f["titulo"], f["volumen"]),
        "autor": _linea(f["autor"]),
        "empezado": _dia(f["empezado"]),
        "terminado": _dia(f["terminado"]),
        "leido": leido(f),
        "abierto": f["situacion"] in (1, 2) or leido(f) > 0,
    } for f in filas}


def leer_base(ruta: Path) -> tuple[list[dict], dict[str, dict]]:
    """Subrayados en orden de lectura, agrupados por libro, y los datos de cada libro."""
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
            datos = _libros(db)
    except sqlite3.Error as e:
        raise ValueError("no parece un KoboReader.sqlite") from e
    salida = []
    for f in filas:
        capitulo = _linea(f["capitulo"])
        if re.search(r"\.x?html?\b|^file:|!", capitulo, re.I):   # nombre interno, no un título
            capitulo = ""
        salida.append({
            "id": re.sub(r"[^A-Za-z0-9-]", "-", str(f["id"])),
            "volumen": str(f["volumen"]),
            "titulo": _titulo(f["titulo"], f["volumen"]),
            "autor": _linea(f["autor"]),
            "capitulo": capitulo,
            "texto": _linea(f["texto"]),
            "comentario": _linea(f["comentario"]),
        })
    return salida, datos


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
    subrayados, datos = leer_base(ruta)
    with almacen.cerrojo:
        registro_ruta = almacen.raiz / REGISTRO
        try:
            registro = json.loads(registro_ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            registro = {}
        fichas = almacen.todas()
        ya_escritos = {i for f in fichas for i in re.findall(r"\^kobo-([A-Za-z0-9-]+)", f["cuerpo"])}

        # Libros que ya tuvieron ficha: si la borraste, no se vuelve a crear.
        conocidos = {s["volumen"] for s in subrayados if s["id"] in registro}
        conocidos |= {v for f in fichas for v in f["meta"].get("kobo") or []}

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

        sin_subrayar = 0
        for volumen, libro in datos.items():
            if not libro["abierto"] or volumen in conocidos or f"libro:{volumen}" in registro:
                continue
            f = _ficha_del_libro(almacen.todas(), libro)
            if not f:
                f = almacen.crear(libro["titulo"], tipo="lectura", estado="recuerdo",
                                  procesado=True)
                f["meta"]["autor"] = libro["autor"]
                sin_subrayar += 1
            f["meta"]["kobo"] = list(dict.fromkeys([*(f["meta"].get("kobo") or []), volumen]))
            almacen._volcar(f["id"], f["meta"], f["cuerpo"])

        # Las fechas solo rellenan huecos: lo que se haya puesto a mano manda.
        # El porcentaje, en cambio, es el del Kobo y se actualiza.
        fechados = avanzados = 0
        for f in almacen.todas():
            if f["tipo"] != "lectura":
                continue
            huecos = {}
            for volumen in f["meta"].get("kobo") or []:
                registro[f"libro:{volumen}"] = ""
                for campo in ("empezado", "terminado"):
                    dia = datos.get(volumen, {}).get(campo)
                    if dia and not f["meta"].get(campo):
                        huecos[campo] = dia
            # Si hay dos copias del mismo libro, cuenta la más avanzada.
            leido = max((datos.get(v, {}).get("leido", 0) for v in f["meta"].get("kobo") or []),
                        default=0)
            cambios = dict(huecos)
            if leido and leido != f["meta"].get("leido"):
                cambios["leido"] = leido
                avanzados += 1
            if cambios:
                almacen._volcar(f["id"], {**f["meta"], **cambios}, f["cuerpo"])
                fechados += bool(huecos)

        escribir(registro_ruta, json.dumps(registro, ensure_ascii=False, indent=0))
    listas.regenerar(almacen)
    mensaje = "No hay subrayados nuevos."
    if tocados:
        mensaje = (f"{nuevos} subrayados nuevos y {len(comentados)} notas cambiadas, "
                   f"en {len(tocados)} libros.")
    if sin_subrayar:
        mensaje += f" Fichas de libros sin subrayados: {sin_subrayar}."
    if avanzados:
        mensaje += f" Progreso actualizado en {avanzados}."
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
<p>También entran los libros abiertos sin subrayados. Se añade lo nuevo y se actualiza el porcentaje leído. El archivo se borra del servidor al terminar.</p>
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
