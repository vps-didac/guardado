"""El estándar del alijo, escrito una sola vez.

Se le da a Claude como instrucciones y se copia a Alijo/LEEME.md, para que viaje
con los datos: otro asistente, u otro programa en el futuro, solo tiene que leerlo.
"""

REGLAS = """## Formato

- `fichas/`: un `.md` por cosa, con cabecera YAML (tipo, estado, guardado, procesado
  y, si los hay, enlace, recomendado_por, tags, imagen) y el título en `# `.
- `imagenes/`: las imágenes, enlazadas desde su ficha.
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
- Antes de crear una nota que crece, buscar si ya existe una que sirva.
- El contexto que dé la persona se guarda junto a la frase.
- Las frases se guardan con sus palabras exactas, sin corregirlas.
- Si no está claro dónde va: guardarlo igual, marcado como dudoso (procesado: false).
  Queda en la lista «Bandeja» para revisarlo a mano. No preguntar solo por esto."""
