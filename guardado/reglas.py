"""El estándar del alijo, escrito una sola vez.

Se le da a Claude como instrucciones y se copia a Alijo/LEEME.md, para que viaje
con los datos: otro asistente, u otro programa en el futuro, solo tiene que leerlo.
"""

REGLAS = """## Formato

- `fichas/`: un `.md` por cosa, con cabecera YAML (tipo, estado, guardado, procesado
  y, si los hay, enlace, recomendado_por, tags, imagen) y el título en `# `.
- `papelera/`: fichas de la bandeja que se pasaron a una nota. Se puede vaciar.
- `imagenes/`: las imágenes, enlazadas desde su ficha.
- `personas/`: una ficha por persona que recomienda algo. Lo que hay entre las marcas se
  rehace solo; fuera de ellas se puede escribir. Se usa el nombre completo para no
  confundir a dos personas: si alguien dice solo un nombre
  que comparten varias, se pregunta cuál.
- `.web/`: lo propio de la web (orden de la cola y portadas). No son notas.
- `listas/`: índices que se generan solos a partir de las fichas. Se pueden borrar.
- Estados: pendiente, en curso, hecho, recuerdo.

## Dónde va cada cosa

La persona no tiene que acordarse: decide quien guarda, salvo que ella diga dónde.

- Películas, series, libros, música, vídeos, artículos, memes: una ficha de ese tipo.
- Algo que construir o hacer: una ficha de tipo `idea`, una por idea.
- Frases, chistes, citas, ocurrencias: se añaden como una línea a una nota que
  crece (tipo `nota`), por ejemplo «Frases de cuñao», «Chistes» o «Citas».
- Reflexiones: si son cortas, línea en la nota «Reflexiones»; si tienen desarrollo,
  ficha propia de tipo `nota`.
- Subrayados y notas de lectura: una ficha de tipo `lectura` por libro, que crece,
  con las propiedades `empezado`, `terminado` y `leido` (porcentaje), una sección «Mis notas» (lo que
  opina la persona) y otra «Subrayados» (citas del libro).
  Si la persona dice por dónde va un libro, se apunta en `leido` (y `empezado` o `terminado`).
  Los del Kobo entran solos desde la página /kobo. Los de papel u otro lector
  (p. ej. una foto de la página) se añaden con actualizar a la ficha de ese libro,
  buscándola antes; se guarda el texto, no la foto. Si una frase sirve para
  soltarla en otro momento, además se anota en la nota que toque, citando el libro.
- Antes de crear una nota que crece, buscar si ya existe una que sirva.
- El contexto que dé la persona se guarda junto a la frase.
- Las frases se guardan con sus palabras exactas, sin corregirlas.
- Si no está claro dónde va: guardarlo igual, marcado como dudoso (procesado: false).
  Queda en la lista «Bandeja» para revisarlo a mano. No preguntar solo por esto."""
