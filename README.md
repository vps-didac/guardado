# Alijo

Cosas para ver, leer, escuchar o recordar. Se mandan desde un Atajo del iPhone o
hablando con Claude, y cada una queda en un `.md`.

```
iPhone: Atajo ──┐  Cloudflare Access   ┌──────────┐
                ├──► túnel ──► :8790 ──► alijo    │──► bóveda/Alijo    ⇄ Syncthing ⇄ PC
Claude ─────────┘                      └──────────┘      fichas/ imagenes/ listas/
```

## Qué mirar al revisar

| Archivo | Qué hace |
|---|---|
| `guardado/fichas.py` | Leer, escribir y buscar fichas |
| `guardado/listas.py` | Genera `listas/` (solo pisa lo que generó él) |
| `guardado/acciones.py` | Guardar: duplicados, título, imagen |
| `guardado/kobo.py` | Importa los subrayados del Kobo y sirve la página `/kobo` |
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
- «Procesa lo nuevo»: completa título, tipo, etiquetas y describe las imágenes.

## Subrayados del Kobo

En el PC, abre `https://guardado.thehashcode.org/kobo`, conecta el Kobo por USB y
elige `.kobo/KoboReader.sqlite`. Cada libro tiene una ficha en `fichas/` (lista
"Lecturas") con `empezado`, `terminado`, «Mis notas» y «Subrayados», y cada subida
añade solo lo nuevo. También tienen ficha los libros terminados o leídos al 90 % aunque no
tengan subrayados; para apuntar otro libro, subraya algo en él. Las fechas del Kobo solo rellenan huecos: lo escrito a mano manda. Lo ya importado se apunta en
`Alijo/.kobo.json`, así que lo que borres en Obsidian no vuelve.

Del archivo solo se leen los subrayados y los títulos; se borra al terminar.

## Límites

- El conector de Claude no puede subir imágenes: van por el Atajo.
- La copia fuera de Oracle sigue pendiente; la bóveda entera debe entrar en ella.
- Muchas webs (Instagram, TikTok) no dejan leer el título: conviene añadir una nota.

## Tests

```bash
pip install -r requirements-dev.txt && python -m pytest -q
```
