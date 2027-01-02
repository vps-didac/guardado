# Alijo

Cosas para ver, leer, escuchar o recordar. Se mandan desde un Atajo del iPhone o
hablando con Claude, y cada una queda en un `.md`.

```
iPhone: Atajo ──┐  Cloudflare Access   ┌──────────┐
                ├──► túnel ──► :8790 ──► alijo    │──► bóveda/Alijo    ⇄ Syncthing ⇄ PC
Claude ─────────┘                      └──────────┘      fichas/ imagenes/ listas/
```

## La web

`https://guardado.thehashcode.org/` enseña los libros (leyendo, quiero leer, leídos),
lo pendiente, las notas y un buscador. Lee los `.md` en cada visita, así que lo que
escribas en Obsidian sale al volver a la página. No modifica ninguna nota: solo
guarda en `.web/` el orden de «Quiero leer» y las portadas (de Open Library, a donde
solo salen título y autor).

## Qué mirar al revisar

| Archivo | Qué hace |
|---|---|
| `guardado/fichas.py` | Leer, escribir y buscar fichas |
| `guardado/web.py`, `web.html` | La web de lectura |
| `guardado/listas.py` | Genera `listas/` (solo pisa lo que generó él) |
| `guardado/acciones.py` | Guardar: duplicados, título, imagen |
| `guardado/kobo.py` | Importa los subrayados del Kobo y sirve la página `/kobo` |
| `guardado/agente.py` | Ordena la bandeja solo (DeepSeek), registra y deshace |
| `guardado/app.py` | Herramientas de Claude (`/mcp`) y API del Atajo (`/api`) |
| `guardado/acceso.py` | Comprueba la firma de Cloudflare Access en cada petición |
| `guardado/enlaces.py` | Título y descripción de un enlace, sin poder llegar a la red del VPS |
| `guardado/imagenes.py` | Reduce la imagen y le quita los metadatos (GPS) |

El contenedor solo monta la carpeta `Alijo/` de la bóveda, así que no ve `99_Private`. Sin configurar Access responde 401
a todo salvo `/healthz`.

## Una ficha

```
---
tipo: película
estado: pendiente        # pendiente, en curso, hecho, recuerdo
guardado: '2026-12-25'
procesado: false         # true cuando Claude la ha completado
recomendado_por: Chemi
---
# La llegada

Me la recomendó hablando de lingüística.
```

Se pueden editar a mano en Obsidian. Las listas se rehacen solas en menos de un minuto.

Las reglas de formato y de clasificación están en `guardado/reglas.py`. Claude las
recibe como instrucciones y se copian a `Alijo/LEEME.md`, para migrar en el futuro
sin depender de la memoria de nadie.

## Puesta en marcha (una vez)

### 1. VPS

```bash
cd /home/ubuntu/apps/projects
git clone https://github.com/vps-didac/guardado.git
cd guardado
cp secrets.env.example secrets.env && chmod 600 secrets.env
./deploy.sh        # arranca cerrado: falta Access
```

### 2. Cloudflare

1. **Zero Trust → Access → Service auth → Service tokens**: crea `atajo-iphone`.
   Guarda el *Client ID* y el *Client Secret* (el secreto solo se ve una vez).
2. **Access → Applications → Self-hosted**, dominio `guardado.thehashcode.org`,
   con dos políticas:
   - *Allow*: tu correo.
   - *Service Auth*: el token `atajo-iphone`.
3. En esa aplicación, **Advanced settings → Managed OAuth**: actívalo y permite
   `https://claude.ai/api/mcp/auth_callback` y
   `https://claude.com/api/mcp/auth_callback`.
4. Copia la etiqueta **AUD** de la aplicación.
5. En el túnel `oracle-dlab`, añade `guardado.thehashcode.org` → `http://localhost:8790`.
   Hazlo después de crear la aplicación.
6. Rellena `secrets.env` en el VPS y ejecuta `./deploy.sh`.

### 3. Claude

En claude.ai → Ajustes → Conectores → añadir conector personalizado, con el nombre **Alijo**:
`https://guardado.thehashcode.org/mcp`. Inicia sesión con tu correo. Queda también
en el móvil.

### 4. iPhone

Ver [ATAJO.md](ATAJO.md).

### 5. Obsidian

Las fichas viven en `Alijo/`, dentro de la bóveda, y Syncthing las lleva al PC
sin configurar nada.

## Uso con Claude

- «Mete en el alijo que Chemi me recomienda La llegada.»
- «¿Qué pelis tengo pendientes?»
- «Ya he visto Dune.»
- «Guarda la frase "…", se me ha ocurrido cocinando.» (va a la nota que toque)
- «Idea: un panel para el VPS.»
- «Busca el meme del gato de las reuniones.»
- «Revisa la bandeja»: ordena lo apuntado sin chat (Atajo o la página `/apuntar`).
- «Procesa lo nuevo»: completa título, tipo, etiquetas y describe las imágenes.

## Personas

Lo que lleva `recomendado_por` enlaza a `Alijo/personas/<nombre>.md`, que se crea sola.
La lista entre las dos marcas se rehace; lo demás de esa ficha es tuyo.

## Agente de la bandeja

Con `DEEPSEEK_API_KEY` en `secrets.env`, cada cosa que lleva 10 minutos en la bandeja
(`AGENTE_MINUTOS` lo cambia) se manda a DeepSeek una vez. Pone título, tipo, etiquetas
y una descripción, o pasa una frase suelta a su nota. Si duda (qué es, o cuál de dos
personas con el mismo nombre lo recomendó), no elige: deja la pregunta en
`listas/Preguntas.md` y Claude te la hace la próxima vez que hablen del alijo.
No borra lo que escribiste; si cambia un título apuntado a mano, deja el original
dentro de la ficha.

- **Ver qué ha hecho:** `Alijo/Registro del agente.md`.
- **Deshacer:** «deshaz lo último del agente» a Claude. Si la ficha ha cambiado
  después, no la toca.
- **Qué sale del VPS:** la ficha (texto e imagen), las reglas, los tipos, los títulos
  de las notas que crecen y los nombres de quienes recomiendan. DeepSeek guarda los datos en China y su política permite
  entrenar con ellos.
- **Apagarlo:** vacía `DEEPSEEK_API_KEY` y ejecuta `./deploy.sh`.

Para activarlo: crea una clave en <https://platform.deepseek.com>, con poco saldo
(son céntimos al mes), ponla en `secrets.env` y ejecuta `./deploy.sh`. **La primera
vez ordena también todo lo que ya esté en la bandeja.**

## Subrayados del Kobo

En el PC, abre `https://guardado.thehashcode.org/kobo`, conecta el Kobo por USB y
elige `.kobo/KoboReader.sqlite`. Cada libro tiene una ficha en `fichas/` (lista
"Lecturas") con `empezado`, `terminado`, «Mis notas» y «Subrayados», y cada subida
añade solo lo nuevo. También tienen ficha todos los libros
abiertos, aunque no tengan subrayados. `leido` es el porcentaje del Kobo y se actualiza
en cada subida.

Del archivo solo se leen los subrayados y los títulos; se borra al terminar.

## Límites

- El conector de Claude no puede subir imágenes: van por el Atajo.
- La copia fuera de Oracle sigue pendiente; la bóveda entera debe entrar en ella.
- Muchas webs (Instagram, TikTok) no dejan leer el título: conviene añadir una nota.

## Tests

```bash
pip install -r requirements-dev.txt && python -m pytest -q
```
