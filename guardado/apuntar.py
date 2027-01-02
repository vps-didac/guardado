"""Página para apuntar desde el PC: un cuadro de texto y un botón."""

PAGINA = """<!doctype html>
<html lang="es">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Alijo · Apuntar</title>
<style>
  :root { color-scheme: light dark }
  body { font: 16px/1.5 system-ui, sans-serif; max-width: 34rem; margin: 3rem auto; padding: 0 1rem }
  textarea { box-sizing: border-box; width: 100%; font: inherit; padding: .5rem }
  button { font: inherit; padding: .4rem 1.2rem }
  #estado { font-weight: 600 }
</style>
<h1>Al alijo</h1>
<form id="formulario">
  <textarea id="texto" rows="5" autofocus required
            placeholder="Lo que sea: una peli, una frase, un enlace…"></textarea>
  <p><button>Guardar</button> <small>o Ctrl+Intro</small></p>
</form>
<p id="estado" role="status"></p>
<p><small>Queda en la bandeja. El agente la ordena en unos minutos, si está activado;
  si no, pide a Claude «revisa la bandeja».
  <a href="/kobo">Subir subrayados del Kobo</a></small></p>
<script>
const formulario = document.getElementById("formulario"), texto = document.getElementById("texto"),
      estado = document.getElementById("estado"), boton = formulario.querySelector("button");
formulario.onsubmit = async (e) => {
  e.preventDefault();
  if (!texto.value.trim() || boton.disabled) return;
  boton.disabled = true;
  estado.textContent = "Guardando…";
  try {
    const r = await fetch("/api/guardar", {method: "POST", body: JSON.stringify({compartido: texto.value}),
                                            headers: {"Content-Type": "application/json"}});
    const respuesta = await r.json();
    estado.textContent = respuesta.mensaje;
    if (r.ok) texto.value = "";
  } catch (error) {
    // Con la sesión de Access caducada no llega JSON: el texto se queda en el cuadro.
    estado.textContent = "NO guardado. Copia el texto, recarga la página y prueba otra vez.";
  }
  boton.disabled = false;
  texto.focus();
};
texto.onkeydown = (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) formulario.requestSubmit();
};
</script>
</html>
"""
