"""Título y descripción de un enlace, para que la ficha sobreviva si el enlace muere."""
import html
import ipaddress
import json
import logging
import re
import socket
import urllib.request
from urllib.parse import quote, urljoin, urlsplit

log = logging.getLogger(__name__)
MAX_BYTES = 1_000_000


def es_publico(url: str) -> bool:
    """El enlace lo pone quien comparte: no puede apuntar a la red del VPS."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        ips = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError):
        return False
    return bool(ips) and all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in ips)


class _SoloPublico(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not es_publico(urljoin(req.full_url, newurl)):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _descargar(url: str) -> str:
    if not es_publico(url):
        return ""
    pet = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (guardado)",
                                               "Accept-Language": "es,en;q=0.8"})
    with urllib.request.build_opener(_SoloPublico).open(pet, timeout=6) as r:
        charset = r.headers.get_content_charset() or "utf-8"
        return r.read(MAX_BYTES).decode(charset, errors="replace")


def _meta(pagina: str, nombre: str) -> str:
    for etiqueta in re.findall(r"<meta\b[^>]*>", pagina, re.I):
        attrs = {k.lower(): v1 or v2 for k, v1, v2 in
                 re.findall(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", etiqueta)}
        if (attrs.get("property") or attrs.get("name") or "").lower() == nombre:
            return html.unescape(attrs.get("content", "")).strip()
    return ""


def datos(url: str) -> tuple[str, str]:
    """(título, descripción). Vacíos si la web no se deja leer."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    try:
        if host in ("youtube.com", "youtu.be", "m.youtube.com", "music.youtube.com"):
            d = json.loads(_descargar(f"https://www.youtube.com/oembed?format=json&url={quote(url, safe='')}"))
            return d.get("title", ""), d.get("author_name", "")
        if host in ("x.com", "twitter.com"):
            d = json.loads(_descargar(f"https://publish.twitter.com/oembed?omit_script=1&url={quote(url, safe='')}"))
            texto = html.unescape(re.sub(r"<[^>]+>", " ", d.get("html", "")))
            return f"Tuit de {d.get('author_name', '')}".strip(), " ".join(texto.split())[:500]
        pagina = _descargar(url)
        t = re.search(r"<title[^>]*>(.*?)</title>", pagina, re.I | re.S)
        titulo = _meta(pagina, "og:title") or (html.unescape(t.group(1)) if t else "")
        desc = _meta(pagina, "og:description") or _meta(pagina, "description")
        return " ".join(titulo.split())[:200], " ".join(desc.split())[:500]
    except Exception as e:                      # una web rota nunca impide guardar
        log.info("Sin datos para %s: %s", host, e)
        return "", ""
