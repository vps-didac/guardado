import gzip
import io
import json
import sqlite3
import time
from contextlib import closing

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from PIL import Image
from starlette.testclient import TestClient

from guardado import acciones, agente, enlaces, listas, web
from guardado.acceso import Verificador
from guardado.app import NUEVA, crear_app
from guardado.fichas import Almacen, clave_enlace

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(**datos):
    base = {"iss": "https://equipo.cloudflareaccess.com", "aud": "AUD", "exp": time.time() + 60}
    return jwt.encode({**base, **datos}, CLAVE, algorithm="RS256")


ATAJO = {"Cf-Access-Jwt-Assertion": token(common_name="atajo.access")}


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    monkeypatch.setattr(enlaces, "datos", lambda url: ("Título de la web", "Descripción"))


@pytest.fixture
def almacen(tmp_path):
    return Almacen(tmp_path)


@pytest.fixture
def cliente(almacen):
    v = Verificador("equipo.cloudflareaccess.com", "AUD", {"yo@example.com"},
                    {"atajo.access"}, clave=CLAVE.public_key())
    with TestClient(crear_app(almacen, v, ["testserver"])) as c:
        yield c


def png():
    b = io.BytesIO()
    Image.new("RGBA", (3000, 100), (255, 0, 0, 128)).save(b, "PNG")
    return b.getvalue()


def lista(almacen, nombre):
    return (almacen.raiz / "listas" / f"{nombre}.md").read_text(encoding="utf-8")


def test_recomendacion_a_mano(almacen):
    mensaje, f = acciones.guardar(almacen, titulo="La llegada", tipo="Pelicula",
                                  recomendado_por="Chemi", nota="lingüística")
    assert mensaje == "Al alijo: La llegada"
    assert (f["tipo"], f["estado"], f["procesado"]) == ("película", "pendiente", False)
    assert f["id"] in lista(almacen, "Pendientes - pelicula")
    assert "La llegada" in persona(almacen, "Chemi")
    assert almacen.buscar("linguistica chemi")[0]["id"] == f["id"]


def test_enlaces_con_prefijo_de_la_boveda(tmp_path):
    a = Almacen(tmp_path, "Alijo")
    _, f = acciones.guardar(a, imagen=png(), nota="gato")
    assert f"![[Alijo/imagenes/{f['imagen']}]]" in f["cuerpo"]
    assert f"[[Alijo/fichas/{f['id']}|" in lista(a, "Recuerdos")


def test_marcar_como_visto_mueve_de_lista(almacen):
    _, f = acciones.guardar(almacen, titulo="Dune", tipo="libro")
    almacen.actualizar(f["id"], estado="hecho", tags=["scifi"], procesado=True)
    listas.regenerar(almacen)
    assert not (almacen.raiz / "listas" / "Pendientes - libro.md").exists()
    assert "Dune" in lista(almacen, "Hecho - libro")


def test_no_pisa_lo_escrito_a_mano(almacen):
    _, f = acciones.guardar(almacen, titulo="Dune", tipo="libro", nota="mi nota")
    ruta = almacen.fichas / f"{f['id']}.md"
    ruta.write_text(ruta.read_text().replace("tipo: libro", "tipo: libro\npuntuacion: 9"))
    almacen.actualizar(f["id"], titulo="Dune (Herbert)", anadir_nota="más")
    texto = ruta.read_text()
    assert "puntuacion: 9" in texto and "mi nota" in texto and "más" in texto
    propia = almacen.raiz / "listas" / "Pendientes - pelicula.md"
    propia.write_text("mi lista a mano")
    acciones.guardar(almacen, titulo="Heat", tipo="película")
    assert propia.read_text() == "mi lista a mano"


def test_enlace_repetido_no_duplica(almacen):
    acciones.guardar(almacen, compartido="mira https://youtu.be/abc?si=123")
    mensaje, f = acciones.guardar(almacen, compartido="https://youtu.be/abc", nota="otra")
    assert mensaje.startswith("Ya lo tenías") and "otra" in f["cuerpo"]
    assert len(almacen.todas()) == 1
    assert clave_enlace("https://twitter.com/a/status/1?s=20") == clave_enlace("https://x.com/a/status/1")


def test_ficha_rota_o_id_malicioso(almacen):
    (almacen.fichas / "rota.md").write_text("---\n: [\n---\n")
    assert almacen.todas() == []
    with pytest.raises(KeyError):
        almacen.leer("../../etc/passwd")


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/", "http://100.105.67.98/",
                                 "http://192.168.1.1/", "file:///etc/passwd", "http://[::1]/"])
def test_no_lee_la_red_interna(url):
    assert not enlaces.es_publico(url)


@pytest.mark.parametrize("cabeceras", [
    {},
    {"Cf-Access-Jwt-Assertion": "basura"},
    {"Cf-Access-Jwt-Assertion": token(email="otro@example.com")},
    {"Cf-Access-Jwt-Assertion": token(common_name="otro.access")},
    {"Cf-Access-Jwt-Assertion": token(common_name="atajo.access", aud="OTRA")},
    {"Cf-Access-Jwt-Assertion": token(common_name="atajo.access", exp=time.time() - 60)},
])
def test_sin_permiso_no_entra(cliente, cabeceras):
    for r in (cliente.get("/api/tipos", headers=cabeceras),
              cliente.post("/api/guardar", json={"titulo": "x"}, headers=cabeceras),
              cliente.post("/mcp", json={}, headers=cabeceras)):
        assert r.status_code == 401


def test_sin_configurar_no_entra_nadie(almacen):
    v = Verificador("", "", set(), set())
    with TestClient(crear_app(almacen, v, ["testserver"])) as c:
        assert c.get("/healthz").json() == {"ok": True, "configurado": False}
        assert c.get("/api/tipos", headers=ATAJO).status_code == 401


def test_atajo_etiqueta_nueva(cliente):
    r = cliente.post("/api/guardar", data={"titulo": "Kind of Blue", "tipo": "disco"}, headers=ATAJO)
    assert r.json()["mensaje"] == "Al alijo: Kind of Blue"
    tipos = cliente.get("/api/tipos", headers=ATAJO).json()["tipos"]
    assert "disco" in tipos and tipos[-1] == NUEVA


def test_atajo_imagen(cliente, almacen):
    r = cliente.post("/api/guardar", data={"nota": "gato reunión"}, headers=ATAJO,
                     files={"imagen": ("m.png", png(), "image/png")})
    assert r.status_code == 200, r.text
    f = almacen.leer(r.json()["id"])
    assert f["estado"] == "recuerdo" and f"![[imagenes/{f['imagen']}]]" in f["cuerpo"]
    assert Image.open(almacen.imagenes / f["imagen"]).size[0] == 1600
    assert "gato" in lista(almacen, "Recuerdos")


def test_atajo_errores(cliente):
    r = cliente.post("/api/guardar", data={}, headers=ATAJO)
    assert r.status_code == 400 and "NO guardado" in r.json()["mensaje"]
    r = cliente.post("/api/guardar", files={"imagen": ("m.png", b"no", "image/png")}, headers=ATAJO)
    assert r.status_code == 400


def rpc(cliente, metodo, params):
    r = cliente.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params},
                     headers={"Accept": "application/json, text/event-stream",
                              "MCP-Protocol-Version": "2025-06-18",
                              "Cf-Access-Jwt-Assertion": token(email="yo@example.com")})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_claude_por_mcp(cliente, almacen):
    nombres = {t["name"] for t in rpc(cliente, "tools/list", {})["tools"]}
    assert nombres == {"anotar", "pasar_a_nota", "guardar", "buscar", "leer", "actualizar", "sin_procesar", "tipos",
                       "cambios_del_agente", "deshacer_agente",
                       "dudas_pendientes", "resolver_duda"}
    r = rpc(cliente, "tools/call", {"name": "guardar", "arguments": {"titulo": "Heat", "tipo": "película"}})
    assert not r.get("isError")
    _, f = acciones.guardar(almacen, imagen=png(), nota="meme")
    r = rpc(cliente, "tools/call", {"name": "leer", "arguments": {"id": f["id"]}})
    assert [c["type"] for c in r["content"]] == ["text", "image"]


def test_nota_que_crece(almacen):
    f, nueva = almacen.anotar("Frases de cuñao", "eso lo arreglo yo", "en el bar")
    assert nueva and (f["tipo"], f["estado"], f["procesado"]) == ("nota", "recuerdo", True)
    g, _ = almacen.anotar("frases de cunao", "con dos cañas")
    assert g["id"] == f["id"]
    lineas = [l for l in g["cuerpo"].splitlines() if l.startswith("- ")]
    assert len(lineas) == 2 and "eso lo arreglo yo — _en el bar_" in lineas[0]
    assert almacen.anotar("Frases de cuñao", "con dos cañas")[1] is False
    listas.regenerar(almacen)
    assert f["id"] in lista(almacen, "Notas")
    assert not (almacen.raiz / "listas" / "Recuerdos.md").exists()
    assert almacen.buscar("dos cañas")[0]["id"] == f["id"]


def test_ideas_bandeja_y_leeme(almacen):
    acciones.guardar(almacen, titulo="Panel del VPS", tipo="idea", procesado=True)
    acciones.guardar(almacen, titulo="Algo raro")
    assert "Panel del VPS" in lista(almacen, "Ideas")
    assert "Algo raro" in lista(almacen, "Bandeja")
    assert "Dónde va cada cosa" in (almacen.raiz / "LEEME.md").read_text(encoding="utf-8")


def test_anotar_por_mcp(cliente, almacen):
    r = rpc(cliente, "tools/call", {"name": "anotar", "arguments":
            {"nota": "Chistes", "texto": "uno", "contexto": "cena"}})
    assert not r.get("isError")
    assert almacen.nota_por_titulo("chistes")


def base_kobo(ruta, marcas):
    ruta.unlink(missing_ok=True)
    with closing(sqlite3.connect(ruta)) as db, db:
        db.executescript("""
            CREATE TABLE content (ContentID TEXT, Title TEXT, Attribution TEXT, VolumeIndex INT,
                LastTimeStartedReading TEXT, LastTimeFinishedReading TEXT,
                ContentType INT, ReadStatus INT, ___PercentRead INT);
            CREATE TABLE Bookmark (BookmarkID TEXT, VolumeID TEXT, ContentID TEXT, Text TEXT,
                Annotation TEXT, DateCreated TEXT, ChapterProgress REAL, Hidden BOOL);
            INSERT INTO content VALUES ('libro-1', 'Momo', 'Michael Ende', -1,
                '2026-03-01T10:00:00Z', NULL, 6, 1, 40);
            INSERT INTO content VALUES ('libro-1!a.xhtml', 'a.xhtml', NULL, 0, NULL, NULL, 9, 0, 0);
            INSERT INTO content VALUES ('libro-1!a.xhtml-1', 'La ciudad', NULL, 0, NULL, NULL, 9, 0, 0);
        """)
        db.executemany("INSERT INTO Bookmark VALUES (?, 'libro-1', 'libro-1!a.xhtml', ?, ?, "
                       "'2026-12-26', ?, 'false')", marcas)
    return ruta


def subir(cliente, datos, **cabeceras):
    return cliente.post("/api/kobo", content=datos,
                        headers={**ATAJO, "Content-Type": "application/gzip", **cabeceras})


def test_kobo(cliente, almacen, tmp_path):
    marcas = [("b", "Segunda ${boom}", None, 0.5), ("a", "Primera\nfrase", "me gusta", 0.1),
              ("dogear", None, None, 0.9)]
    ruta = base_kobo(tmp_path / "k.sqlite", marcas)
    r = subir(cliente, gzip.compress(ruta.read_bytes()))
    assert r.status_code == 200, r.text
    assert r.json()["mensaje"].startswith("2 subrayados nuevos")
    [f] = almacen.todas()
    assert (f["titulo"], f["tipo"], f["meta"]["autor"]) == ("Momo", "lectura", "Michael Ende")
    assert ("## Mis notas\n\n## Subrayados\n\n### La ciudad\n\n- Primera frase ^kobo-a\n  - _me gusta_\n"
            "- Segunda $ {boom} ^kobo-b") in f["cuerpo"]
    assert "Momo" in lista(almacen, "Lecturas")
    assert (f["meta"]["empezado"], f["meta"]["terminado"]) == ("2026-03-01", None)

    # Repetir no duplica, ni resucita lo borrado a mano.
    fichero = almacen.fichas / f"{f['id']}.md"
    fichero.write_text(fichero.read_text().replace("- Segunda $ {boom} ^kobo-b", "mío"))
    assert subir(cliente, gzip.compress(ruta.read_bytes())).json()["mensaje"] == "No hay subrayados nuevos."

    # Lo nuevo y las notas puestas después se añaden al mismo libro, sin repetir capítulo.
    base_kobo(ruta, [("a", "Primera frase", "otra idea", 0.1), ("c", "Tercera", None, 0.7)])
    subir(cliente, gzip.compress(ruta.read_bytes()))
    [f] = almacen.todas()
    assert "mío\n\n- Tercera ^kobo-c" in f["cuerpo"] and "[[#^kobo-a]]: _otra idea_" in f["cuerpo"]
    assert f["cuerpo"].count("### La ciudad") == 1 and "Segunda" not in f["cuerpo"]


def test_kobo_errores(cliente, almacen):
    assert subir(cliente, gzip.compress(b"no soy una base")).status_code == 400
    assert subir(cliente, b"basura").status_code == 400
    assert subir(cliente, gzip.compress(b"x")[:-4]).status_code == 400
    assert subir(cliente, b"x", **{"Content-Type": "text/plain"}).status_code == 415
    assert cliente.post("/api/kobo", content=b"x").status_code == 401
    assert cliente.get("/kobo").status_code == 401
    assert "KoboReader.sqlite" in cliente.get("/kobo", headers=ATAJO).text
    assert almacen.todas() == []


def test_kobo_respeta_lo_escrito_a_mano(cliente, almacen, tmp_path):
    ruta = base_kobo(tmp_path / "k.sqlite", [("a", "Frase", None, 0.1)])
    subir(cliente, gzip.compress(ruta.read_bytes()))
    [f] = almacen.todas()
    almacen.actualizar(f["id"], empezado="2026-02-02", mis_notas="Me encantó")
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("UPDATE content SET LastTimeFinishedReading = '2026-04-05T12:00:00Z' "
                   "WHERE ContentID = 'libro-1'")
    r = subir(cliente, gzip.compress(ruta.read_bytes()))
    assert r.json()["mensaje"] == "No hay subrayados nuevos. Fechas anotadas en 1."
    [f] = almacen.todas()
    assert (f["meta"]["empezado"], f["meta"]["terminado"]) == ("2026-02-02", "2026-04-05")
    assert "## Mis notas\n\nMe encantó\n\n## Subrayados\n\n### La ciudad" in f["cuerpo"]
    with pytest.raises(ValueError):
        almacen.actualizar(f["id"], terminado="ayer")


def test_kobo_libros_abiertos_y_progreso(cliente, almacen, tmp_path):
    ruta = base_kobo(tmp_path / "k.sqlite", [])

    def poner(*libros):
        with closing(sqlite3.connect(ruta)) as db, db:
            db.execute("DELETE FROM content")
            for titulo, situacion, porcentaje in libros:
                db.execute("INSERT INTO content VALUES (?, ?, 'Ana', -1, NULL, NULL, 6, ?, ?)",
                           (titulo, titulo, situacion, porcentaje))
        return subir(cliente, gzip.compress(ruta.read_bytes())).json()["mensaje"]

    def leidos():
        return {f["titulo"]: f["meta"]["leido"] for f in almacen.todas()}

    mensaje = poner(("Terminado", 2, 99), ("A medias", 1, 40), ("Sin abrir", 0, 0))
    assert mensaje == ("No hay subrayados nuevos. Fichas de libros sin subrayados: 2. "
                       "Progreso actualizado en 2.")
    assert leidos() == {"Terminado": 100, "A medias": 40}

    assert poner(("A medias", 1, 55)) == "No hay subrayados nuevos. Progreso actualizado en 1."
    assert leidos()["A medias"] == 55

    # Una ficha borrada no vuelve.
    for f in almacen.todas():
        (almacen.fichas / f"{f['id']}.md").unlink()
    poner(("A medias", 1, 70))
    assert almacen.todas() == []


def test_frase_de_la_bandeja_a_nota(almacen):
    _, f = acciones.guardar(almacen, compartido="separar la obra del artista, voy a cagar")
    assert f["titulo"] in lista(almacen, "Bandeja")
    assert not (almacen.raiz / "listas" / "Pendientes - sin-clasificar.md").exists()
    nota = almacen.pasar_a_nota(f["id"], "Frases de cuñao", "separar la obra del artista", "voy a cagar")
    assert "- separar la obra del artista — _voy a cagar_" in nota["cuerpo"]
    assert (almacen.raiz / "papelera" / f"{f['id']}.md").is_file()
    assert [x["id"] for x in almacen.todas()] == [nota["id"]]


def test_no_retira_lo_que_no_es_texto_suelto(almacen):
    _, f = acciones.guardar(almacen, compartido="https://example.org/a")
    with pytest.raises(ValueError):
        almacen.pasar_a_nota(f["id"], "Chistes")


def test_pagina_apuntar(cliente):
    persona = {"Cf-Access-Jwt-Assertion": token(email="yo@example.com")}
    assert "Al alijo" in cliente.get("/apuntar", headers=persona).text
    assert cliente.get("/apuntar").status_code == 401
    r = cliente.post("/api/guardar", json={"compartido": "nachos obligatorios"},
                     headers={**persona, "Origin": "http://testserver"})
    assert r.json()["mensaje"] == "Al alijo: nachos obligatorios"
    r = cliente.post("/api/guardar", data={"compartido": "x"},
                     headers={**persona, "Origin": "https://mala.example"})
    assert r.status_code == 403


def apuntar(almacen, **datos):
    return acciones.guardar(almacen, **datos)[1]


def responde(monkeypatch, datos):
    pedidos = []

    def falso(clave, mensajes):
        pedidos.append(mensajes)
        if isinstance(datos, Exception):
            raise datos
        return datos

    monkeypatch.setattr(agente, "pedir", falso)
    return pedidos


def test_agente_completa_y_deshace(almacen, monkeypatch):
    f = apuntar(almacen, compartido="la de los aliens que hablan")
    ruta = almacen.fichas / f"{f['id']}.md"
    antes = ruta.read_text(encoding="utf-8")
    pedidos = responde(monkeypatch, {"accion": "completar", "titulo": "La llegada",
                                     "tipo": "Pelicula", "tags": ["scifi"], "descripcion": "Cine."})
    assert agente.pasada(almacen, "k", 3600) == 0               # recién apuntado: espera
    assert agente.pasada(almacen, "k", 0) == 1
    g = almacen.leer(f["id"])
    assert (g["titulo"], g["tipo"], g["procesado"]) == ("La llegada", "película", True)
    assert "Apuntado como: la de los aliens que hablan" in g["cuerpo"] and "> Cine." in g["cuerpo"]
    assert "La llegada" in (almacen.raiz / agente.NOTA_REGISTRO).read_text(encoding="utf-8")
    assert agente.pasada(almacen, "k", 0) == 0 and len(pedidos) == 1
    assert agente.deshacer(almacen).startswith("Deshecho")
    assert ruta.read_text(encoding="utf-8") == antes.replace("\n---\n", "\nagente: deshecho\n---\n", 1)
    assert f["titulo"] in lista(almacen, "Bandeja")
    assert agente.pasada(almacen, "k", 0) == 0                  # no vuelve a por ella
    with pytest.raises(ValueError):
        agente.deshacer(almacen)


def test_agente_no_deshace_sobre_cambios_tuyos(almacen, monkeypatch):
    f = apuntar(almacen, compartido="dune")
    responde(monkeypatch, {"accion": "completar", "titulo": "Dune", "tipo": "libro"})
    agente.pasada(almacen, "k", 0)
    almacen.actualizar(f["id"], anadir_nota="lo he tocado")
    with pytest.raises(ValueError):
        agente.deshacer(almacen)
    assert "lo he tocado" in almacen.leer(f["id"])["cuerpo"]


@pytest.mark.parametrize("ya_existe", [False, True])
def test_agente_pasa_a_nota_y_deshace(almacen, monkeypatch, ya_existe):
    if ya_existe:
        almacen.anotar("Frases de cuñao", "otra")
    f = apuntar(almacen, compartido="eso lo arreglo yo, en el bar")
    responde(monkeypatch, {"accion": "pasar_a_nota", "nota": "Frases de cuñao",
                           "texto": "eso lo arreglo yo", "contexto": "en el bar"})
    agente.pasada(almacen, "k", 0)
    nota = almacen.nota_por_titulo("frases de cuñao")
    assert "- eso lo arreglo yo — _en el bar_" in nota["cuerpo"]
    almacen.anotar("Frases de cuñao", "una posterior")
    agente.deshacer(almacen)
    cuerpo = almacen.leer(nota["id"])["cuerpo"]
    assert "arreglo" not in cuerpo and "una posterior" in cuerpo
    assert almacen.leer(f["id"])["procesado"] is False
    assert not (almacen.raiz / "papelera" / f"{f['id']}.md").exists()


def test_agente_no_reescribe_tus_palabras(almacen, monkeypatch):
    apuntar(almacen, compartido="separar la obra del artista")
    responde(monkeypatch, {"accion": "pasar_a_nota", "nota": "Citas", "texto": "Otra cosa inventada"})
    agente.pasada(almacen, "k", 0)
    assert "- separar la obra del artista" in almacen.nota_por_titulo("citas")["cuerpo"]


@pytest.mark.parametrize("datos", [{"accion": "dudar"}, {"accion": "borrar"}, ValueError("roto"),
                                   {"accion": "completar", "titulo": "x", "tipo": "inventado"}])
def test_agente_si_no_sirve_se_queda_en_la_bandeja(almacen, monkeypatch, datos):
    f = apuntar(almacen, compartido="algo raro")
    responde(monkeypatch, datos)
    agente.pasada(almacen, "k", 0)
    g = almacen.leer(f["id"])
    assert (g["titulo"], g["procesado"], g["meta"]["agente"]) == ("algo raro", False, "dudoso")
    assert agente.dudas(almacen)
    assert g["cuerpo"] == f["cuerpo"] and agente.cambios(almacen) == []


def test_agente_api_caida_reintenta_luego(almacen, monkeypatch):
    f = apuntar(almacen, compartido="algo")
    responde(monkeypatch, agente.Reintentar("HTTP 503"))
    assert agente.pasada(almacen, "k", 0) == 0
    assert "agente" not in almacen.leer(f["id"])["meta"]


def test_agente_peticion(almacen, monkeypatch):
    apuntar(almacen, imagen=png(), nota="gato")
    visto = {}

    def falso(pet, timeout):
        visto.update(json.loads(pet.data), auth=pet.get_header("Authorization"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": '{"accion": "dudar"}'}}]}).encode())

    monkeypatch.setattr(agente.urllib.request, "urlopen", falso)
    assert agente.pasada(almacen, "sk-prueba", 0) == 1
    assert visto["auth"] == "Bearer sk-prueba" and visto["model"] == "deepseek-flash"
    assert visto["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def persona(almacen, nombre):
    return (almacen.raiz / "personas" / f"{nombre}.md").read_text(encoding="utf-8")


def test_ficha_por_persona(almacen):
    _, f = acciones.guardar(almacen, titulo="Hail Mary", tipo="libro", recomendado_por="Mario Serrano")
    _, g = acciones.guardar(almacen, titulo="Dune", tipo="libro", recomendado_por="mario serrano")
    assert g["recomendado_por"] == "Mario Serrano"
    assert "Recomendado por [[personas/Mario Serrano|Mario Serrano]]" in f["cuerpo"]
    ruta = almacen.personas / "Mario Serrano.md"
    ruta.write_text(persona(almacen, "Mario Serrano") + "\nLe gusta la ciencia ficción.\n", encoding="utf-8")
    almacen.actualizar(f["id"], estado="hecho", recomendado_por="Mario Gómez")
    listas.regenerar(almacen)
    suya = persona(almacen, "Mario Serrano")
    assert "Dune" in suya and "Hail Mary" not in suya and "Le gusta la ciencia ficción." in suya
    assert "Hail Mary]] (" in persona(almacen, "Mario Gómez")
    cuerpo = almacen.leer(f["id"])["cuerpo"]
    assert cuerpo.count("Recomendado por") == 1 and "Mario Gómez" in cuerpo
    assert not list((almacen.raiz / "listas").glob("Recomendado*"))


def test_persona_en_fichas_escritas_a_mano(almacen):
    ruta = almacen.fichas / "2026-12-26-x.md"
    ruta.write_text("---\ntipo: libro\nrecomendado_por: Sonnet 5.6\n---\n# X\n\nmío\n", encoding="utf-8")
    listas.regenerar(almacen)
    texto = ruta.read_text(encoding="utf-8")
    assert "[[personas/Sonnet 5.6.md|Sonnet 5.6]]" in texto and "mío" in texto
    listas.regenerar(almacen)
    assert ruta.read_text(encoding="utf-8") == texto


def test_agente_apunta_quien_lo_recomienda(almacen, monkeypatch):
    f = apuntar(almacen, compartido="amanecer rojo recomendado por mario serrano")
    responde(monkeypatch, {"accion": "completar", "titulo": "Amanecer Rojo", "tipo": "libro",
                           "recomendado_por": "Mario Serrano"})
    agente.pasada(almacen, "k", 0)
    assert almacen.leer(f["id"])["recomendado_por"] == "Mario Serrano"
    assert "Amanecer Rojo" in persona(almacen, "Mario Serrano")
    agente.deshacer(almacen)
    assert almacen.leer(f["id"])["recomendado_por"] == ""
    assert "Amanecer" not in persona(almacen, "Mario Serrano").split("Me ha recomendado")[1]


@pytest.mark.parametrize("dicho", ["Mario", "Mario Serrano"])
def test_agente_pregunta_entre_dos_marios(almacen, monkeypatch, dicho):
    for quien in ("Mario Gómez", "Mario Serrano"):
        acciones.guardar(almacen, titulo=quien, tipo="libro", recomendado_por=quien, procesado=True)
    f = apuntar(almacen, compartido="hail mary recomendado por mario")
    responde(monkeypatch, {"accion": "completar", "titulo": "Hail Mary", "tipo": "libro",
                           "recomendado_por": dicho})
    agente.pasada(almacen, "k", 0)
    g = almacen.leer(f["id"])
    assert g["procesado"] and g["recomendado_por"] == ""
    [d] = agente.dudas(almacen)
    assert d["opciones"] and set(d["opciones"]) == {"Mario Gómez", "Mario Serrano"}
    assert "¿Quién te recomendó «Hail Mary»?" in lista(almacen, "Preguntas")
    agente.resolver(almacen, f["id"], "mario serrano")
    assert almacen.leer(f["id"])["recomendado_por"] == "Mario Serrano"
    assert agente.dudas(almacen) == []
    assert not (almacen.raiz / "listas" / "Preguntas.md").exists()


def test_agente_si_solo_hay_uno_es_ese(almacen, monkeypatch):
    acciones.guardar(almacen, titulo="x", tipo="libro", recomendado_por="Mario Serrano", procesado=True)
    f = apuntar(almacen, compartido="dune recomendado por mario")
    responde(monkeypatch, {"accion": "completar", "titulo": "Dune", "tipo": "libro",
                           "recomendado_por": "Mario"})
    agente.pasada(almacen, "k", 0)
    assert almacen.leer(f["id"])["recomendado_por"] == "Mario Serrano"


def test_agente_apunta_la_pregunta_cuando_duda(almacen, monkeypatch):
    f = apuntar(almacen, compartido="lo de ayer")
    responde(monkeypatch, {"accion": "dudar", "pregunta": "¿Qué es?", "opciones": ["peli", "libro"]})
    agente.pasada(almacen, "k", 0)
    [d] = agente.dudas(almacen)
    assert (d["id"], d["pregunta"], d["opciones"]) == (f["id"], "¿Qué es?", ["peli", "libro"])


YO = {"Cf-Access-Jwt-Assertion": token(email="yo@example.com")}


def test_web_junta_el_libro_y_no_toca_las_notas(cliente, almacen):
    quiero = almacen.crear("Dune", tipo="libro", procesado=True)
    otro = almacen.crear("Momo", tipo="libro", procesado=True)
    lectura = almacen.crear("Dune", tipo="lectura", estado="recuerdo", procesado=True)
    almacen.actualizar(lectura["id"], leido=40, autor="Frank Herbert", mis_notas="Me gusta")
    antes = {p.name: p.read_bytes() for p in almacen.fichas.glob("*.md")}

    libros = {b["titulo"]: b for b in cliente.get("/api/biblioteca", headers=YO).json()["libros"]}
    assert libros["Dune"]["id"] == quiero["id"]
    assert (libros["Dune"]["situacion"], libros["Dune"]["leido"]) == ("leyendo", 40)
    assert set(libros["Dune"]["fichas"]) == {quiero["id"], lectura["id"]}
    assert libros["Momo"]["situacion"] == "pendiente"

    r = cliente.post("/api/orden", json={"ids": [otro["id"], quiero["id"]]}, headers=YO)
    assert r.status_code == 200
    ids = [b["id"] for b in cliente.get("/api/biblioteca", headers=YO).json()["libros"]]
    assert ids == [otro["id"], quiero["id"]]
    assert {p.name: p.read_bytes() for p in almacen.fichas.glob("*.md")} == antes
    assert "Alijo" in cliente.get("/", headers=YO).text


def test_web_cerrada_y_sin_peticiones_ajenas(cliente, almacen):
    for ruta in ("/", "/api/biblioteca", "/portadas/dune", "/imagenes/x.jpg"):
        assert cliente.get(ruta).status_code == 401
    ajena = {**YO, "Origin": "https://otra.example"}
    assert cliente.post("/api/orden", json={"ids": []}, headers=ajena).status_code == 400
    assert cliente.post("/api/orden", data={"ids": "x"}, headers=YO).status_code == 400
    (almacen.raiz / "secreto.jpg").write_bytes(b"x")
    assert cliente.get("/imagenes/..%2Fsecreto.jpg", headers=YO).status_code == 404
    assert cliente.get("/portadas/..%2Fsecreto", headers=YO).status_code == 404


def test_portadas_y_otra_portada(cliente, almacen, monkeypatch):
    def bajar(url):
        if "search.json" in url:
            return json.dumps({"docs": [{"cover_i": 1, "editions": {"docs": [
                {"cover_i": 2, "language": ["spa"]}]}}]}).encode()
        return b"\xff\xd8" + (b"2" if "/2-M" in url else b"1") * 3000

    monkeypatch.setattr(web, "_bajar", bajar)
    f = almacen.crear("Dune", tipo="libro", procesado=True)
    web.portadas_pendientes(almacen)
    assert cliente.get("/portadas/dune", headers=YO).content[2:3] == b"2"   # la española
    assert cliente.post("/api/portada", json={"id": f["id"]}, headers=YO).status_code == 200
    assert cliente.get("/portadas/dune", headers=YO).content[2:3] == b"1"


def test_porcentaje_por_mcp(almacen):
    f = almacen.crear("Dune", tipo="libro", procesado=True)
    assert almacen.actualizar(f["id"], leido=55)["meta"]["leido"] == 55
    with pytest.raises(ValueError):
        almacen.actualizar(f["id"], leido=120)
