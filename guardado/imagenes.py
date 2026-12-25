"""Guarda una imagen comprimida. Se recodifica siempre: fuera metadatos (GPS incluido)."""
import io
import uuid
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()                          # fotos HEIC del iPhone
Image.MAX_IMAGE_PIXELS = 50_000_000
MAX_LADO = 1600


def guardar(datos: bytes, carpeta: Path) -> str:
    """Devuelve el nombre del archivo creado. ValueError si no es una imagen."""
    try:
        img = Image.open(io.BytesIO(datos))
        formato = img.format
        nombre = f"{date.today().isoformat()}-{uuid.uuid4().hex[:8]}"
        if formato == "GIF" and getattr(img, "is_animated", False):
            img.verify()                        # los GIF animados se dejan como están
            (carpeta / f"{nombre}.gif").write_bytes(datos)
            return f"{nombre}.gif"
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_LADO, MAX_LADO))
        if img.mode != "RGB":
            rgba = img.convert("RGBA")
            img = Image.new("RGB", rgba.size, "white")
            img.paste(rgba, mask=rgba.getchannel("A"))
        img.save(carpeta / f"{nombre}.jpg", "JPEG", quality=82)
        return f"{nombre}.jpg"
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("El archivo no es una imagen que sepa leer") from e
