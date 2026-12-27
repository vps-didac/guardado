# El Atajo «Alijo»

Se monta una vez a mano en la app Atajos. Hazlo en dos partes: con la primera ya
puedes apuntar. Los nombres de las acciones pueden variar un poco según la versión
de iOS. **Aún no está probado en un iPhone.**

## Antes: tu clave

Necesitas dos valores del service token `atajo-iphone`:

- **Client ID** (acaba en `.access`). Está en `secrets.env` del VPS, en
  `ACCESS_SERVICE_IDS`.
- **Client Secret**. Cloudflare solo lo enseña al crearlo. Si no lo guardaste:
  1. Zero Trust → Access → Service auth → Service tokens: crea `atajo-iphone-2`.
     Hazlo desde Safari en el iPhone para poder copiar y pegar.
  2. En la aplicación `guardado`, en la política **Service Auth**, pon el token nuevo.
  3. En el VPS, pon el Client ID nuevo en `ACCESS_SERVICE_IDS` y ejecuta `./deploy.sh`.

No compartas el atajo con nadie: lleva tu clave dentro. Si pasa, borra el token en
Cloudflare y crea otro.

## Parte 1: apuntar una frase

Crea un atajo llamado **Alijo** y añade estas acciones en orden:

1. **Pedir entrada** (texto): «¿Qué guardo?». En el teclado puedes dictar.
2. **Obtener contenido de URL**: `https://guardado.thehashcode.org/api/guardar`.
   Despliega la acción y pon:
   - Método: **POST**
   - Cabeceras: `CF-Access-Client-Id` y `CF-Access-Client-Secret`, con tus valores.
   - Cuerpo de la solicitud: **Formulario**. Un campo de **texto** llamado
     `compartido`, con valor *Entrada proporcionada*.
3. **Obtener valor del diccionario**: la clave `mensaje`.
4. **Mostrar notificación** con ese valor.

Pruébalo: debe salir «Al alijo: …». Si sale «No autorizado» o una página de inicio
de sesión, revisa las dos cabeceras y la política *Service Auth*.

Para tenerlo a un toque: el widget de la app Atajos, o **Ajustes → Accesibilidad →
Tocar → Tocar atrás**.

## Parte 2: el menú Compartir

En el botón (i) activa **Mostrar en la hoja para compartir**. En el bloque de arriba:
*Recibir* **texto, URL e imágenes**; *si no hay entrada*, **Continuar**.

Envuelve lo anterior así. Cada **POST** es como el de la parte 1, cambiando los
campos, y va seguido de las acciones 3 y 4.

```
Si [Entrada del atajo] tiene cualquier valor          ← has compartido algo
    Pedir entrada "Nota (opcional)"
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
    (las acciones de la parte 1)
Fin
```

Pruébalo compartiendo un vídeo de YouTube y una foto.

## Ordenar

Lo que guardas así queda en la bandeja. Cuando quieras, dile a Claude «revisa la
bandeja» y pone tipo, etiquetas y título, o pasa las frases a su nota.
