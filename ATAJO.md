# El Atajo «Guardar»

Se monta una vez a mano en la app Atajos. Los nombres de las acciones pueden variar
un poco según la versión de iOS. **Aún no está probado en un iPhone.**

## Ajustes

Crea un atajo llamado **Guardar**. En el botón (i): activa **Mostrar en la hoja para
compartir**. En el bloque de arriba: *Recibir* **texto, URL e imágenes**; *si no hay
entrada*, **Continuar**.

Todas las peticiones (**Obtener contenido de URL**) llevan estas dos cabeceras, con
los valores del service token:

```
CF-Access-Client-Id:     …
CF-Access-Client-Secret: …
```

No compartas el atajo con nadie: lleva tu clave dentro. Si pasa, revoca el token en
Cloudflare y crea otro.

Cada **POST** es: método `POST`, cuerpo **Formulario**, a
`https://guardado.thehashcode.org/api/guardar`. Detrás de cada uno: **Obtener valor
del diccionario** `mensaje` → **Mostrar notificación** con ese valor.

## Acciones

```
Si [Entrada del atajo] tiene cualquier valor          ← has compartido algo
    Pedir texto "Nota (opcional)"
    Obtener URL de [Entrada del atajo]
    Si [URL] tiene cualquier valor                    ← enlace
        POST   compartido = URL,  nota = Nota
    Si no
        Obtener imágenes de [Entrada del atajo]
        Si [Imágenes] tiene cualquier valor           ← meme o captura
            POST   imagen = Imágenes (campo de tipo Archivo),  nota = Nota
        Si no                                         ← texto suelto
            POST   compartido = Entrada del atajo,  nota = Nota
        Fin
    Fin
Si no                                                 ← lo has abierto a mano
    Obtener contenido de https://guardado.thehashcode.org/api/tipos   (GET)
    Obtener valor del diccionario "tipos"
    Seleccionar de la lista
    Si [Elemento] es "Nueva etiqueta…"
        Pedir texto "Nueva etiqueta"   → Definir variable Tipo
    Si no
        Definir variable Tipo = Elemento
    Fin
    Pedir texto "Título"
    Pedir texto "Nota (opcional)"
    POST   tipo = Tipo,  titulo = Título,  nota = Nota
Fin
```

## Probarlo

1. Ábrelo a mano y guarda una peli: debe salir «Guardado: …».
2. Comparte un vídeo de YouTube desde su app.
3. Comparte una foto desde Fotos.

Si sale «No autorizado» o una página de inicio de sesión, revisa las dos cabeceras y
la política *Service Auth*.
