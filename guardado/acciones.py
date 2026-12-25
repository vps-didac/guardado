"""Lo que se puede hacer, igual para el Atajo y para Claude."""
import re

from . import enlaces, imagenes, listas
from .fichas import Almacen

_URL = re.compile(r"https?://[^\s<>\"']+")


def guardar(almacen: Almacen, *, compartido="", titulo="", tipo="", nota="",
            recomendado_por="", tags=(), imagen: bytes | None = None,
            estado="", procesado=False) -> tuple[str, dict]:
    """Devuelve (mensaje para la persona, ficha)."""
    compartido, titulo, nota = compartido.strip(), titulo.strip(), nota.strip()
    m = _URL.search(compartido)
    enlace = m.group(0).rstrip(".,;)") if m else ""
    resto = (_URL.sub("", compartido) if enlace else compartido).strip()

    if not (enlace or resto or titulo or nota or imagen):
        raise ValueError("No hay nada que guardar")

    if enlace:
        previa = almacen.por_enlace(enlace)
        if previa:
            if nota or tipo or recomendado_por or tags:
                previa = almacen.actualizar(previa["id"], tipo=tipo, anadir_nota=nota,
                                            recomendado_por=recomendado_por,
                                            tags=tags or None)
                listas.regenerar(almacen)
            return f"Ya lo tenías: {previa['titulo']}", previa

    nombre_imagen = imagenes.guardar(imagen, almacen.imagenes) if imagen else ""
    descripcion = ""
    if enlace:
        t, descripcion = enlaces.datos(enlace)
        titulo = titulo or t
    if not titulo:
        primera = (resto or nota).splitlines()[0] if (resto or nota) else ""
        titulo = primera[:80] or enlace or ("Imagen" if imagen else "Sin título")
    # Texto compartido sin enlace (una cita, un mensaje) se conserva entero.
    texto = "\n\n".join(t for t in (nota, resto if resto != titulo else "") if t)

    ficha = almacen.crear(titulo, tipo=tipo, estado=estado, enlace=enlace, nota=texto,
                          recomendado_por=recomendado_por, tags=tags,
                          descripcion=descripcion, imagen=nombre_imagen, procesado=procesado)
    listas.regenerar(almacen)
    return f"Guardado: {ficha['titulo']}", ficha
